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


def receive(vm):
    for line in vm.stdout:
        reply = json.loads(line)
        if "event" not in reply:
            return reply
    raise RuntimeError("QEMU exited or timed out while waiting for the monitor")


def command(vm, name, **arguments):
    request = {"execute": name, "arguments": arguments}
    print(json.dumps(request), file=vm.stdin, flush=True)
    reply = receive(vm)
    if "error" in reply:
        raise RuntimeError(f"{name} failed: {reply['error']}")
    return reply["return"]


def check_screen(vm, dump):
    if "QMP" not in receive(vm):
        raise RuntimeError("Missing QEMU monitor greeting")
    command(vm, "qmp_capabilities")
    deadline = time.monotonic() + 15
    while True:
        command(vm, "pmemsave", val=VGA, size=len(MESSAGE) * 2, filename=str(dump))
        # VGA alternates character and color bytes.
        text = dump.read_bytes()[::2]
        if text == MESSAGE:
            print("QEMU VGA:", text.decode("ascii"))
            return
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Kernel message missing. Last VGA text was {text!r}")
        time.sleep(0.1)


def main(argv):
    args = argv + ["-accel", "tcg", "-display", "none", "-nic", "none",
                   "-serial", "none", "-no-reboot", "-qmp", "stdio"]
    with tempfile.TemporaryDirectory() as directory, subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as vm:
        # Also bound a stalled monitor read or a QEMU that never starts.
        watchdog = Timer(25, vm.kill)
        watchdog.start()
        try:
            check_screen(vm, Path(directory) / "vga.bin")
        finally:
            vm.kill()
            watchdog.cancel()


if __name__ == "__main__":
    main(sys.argv[1:])
