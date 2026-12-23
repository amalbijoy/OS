"""Boot the normal floppy image and read VGA text via QEMU's monitor."""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from threading import Timer

MESSAGE = b"OS: kernel started in 32-bit protected mode."
VGA = 0xB8000
DEFAULT_ATTR = 0x07


def receive(vm):
    for line in vm.stdout:
        try:
            reply = json.loads(line)
        except json.JSONDecodeError as error:
            raise RuntimeError(f"Invalid JSON from QEMU monitor: {line!r}") from error
        if not isinstance(reply, dict):
            raise RuntimeError(f"Unexpected QEMU monitor reply: {reply!r}")
        if "event" not in reply:
            return reply
    raise RuntimeError("QEMU exited or timed out while waiting for the monitor")


def command(vm, name, **arguments):
    request = {"execute": name}
    if arguments:
        request["arguments"] = arguments
    try:
        print(json.dumps(request), file=vm.stdin, flush=True)
    except OSError as error:
        raise RuntimeError(
            f"QEMU exited while sending {name} (returncode={vm.poll()})"
        ) from error
    reply = receive(vm)
    if "error" in reply:
        raise RuntimeError(f"{name} failed: {reply['error']}")
    if "return" not in reply:
        raise RuntimeError(f"{name} returned unexpected reply: {reply!r}")
    return reply["return"]


def check_screen(vm, dump, timeout=15):
    expected_attrs = bytes([DEFAULT_ATTR]) * len(MESSAGE)
    expected_size = len(MESSAGE) * 2
    if "QMP" not in receive(vm):
        raise RuntimeError("Missing QEMU monitor greeting")
    command(vm, "qmp_capabilities")
    deadline = time.monotonic() + timeout
    while True:
        command(vm, "pmemsave", val=VGA, size=expected_size, filename=str(dump))
        raw = dump.read_bytes()
        if len(raw) != expected_size:
            raise RuntimeError(
                f"Expected {expected_size} VGA bytes, got {len(raw)}"
            )
        # VGA alternates character and color bytes.
        text = raw[::2]
        attrs = raw[1::2]
        if text == MESSAGE and attrs == expected_attrs:
            print("QEMU VGA:", text.decode("ascii"))
            return
        if time.monotonic() >= deadline:
            raise TimeoutError(
                f"Kernel message missing or misstyled. "
                f"Last VGA text was {text!r}, attrs were {attrs.hex()}"
            )
        time.sleep(0.1)


def _kill_quietly(vm):
    try:
        vm.kill()
    except OSError:
        pass


def main(argv):
    if not argv:
        raise SystemExit("Usage: boot.py <qemu-command> [args...]")
    args = argv + ["-accel", "tcg", "-display", "none", "-nic", "none",
                   "-serial", "none", "-no-reboot", "-qmp", "stdio"]
    with tempfile.TemporaryDirectory() as directory:
        vm = subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8",
        )
        # Also bound a stalled monitor read or a QEMU that never starts.
        watchdog = Timer(25, _kill_quietly, args=(vm,))
        watchdog.daemon = True
        watchdog.start()
        try:
            check_screen(vm, Path(directory) / "vga.bin")
        finally:
            watchdog.cancel()
            watchdog.join(timeout=1)
            _kill_quietly(vm)
            for stream in (vm.stdin, vm.stdout):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
            try:
                vm.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _kill_quietly(vm)
                vm.wait()


if __name__ == "__main__":
    main(sys.argv[1:])
