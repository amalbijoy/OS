"""Unit tests for the QMP boot verification helper."""

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot  # noqa: E402


class FakeStdin(io.StringIO):
    def __init__(self, on_write=None):
        super().__init__()
        self.on_write = on_write
        self.requests = []

    def write(self, data):
        if self.on_write is not None:
            self.on_write(data)
        return super().write(data)

    def flush(self):
        content = self.getvalue()
        if content:
            self.requests.extend(json.loads(line) for line in content.splitlines())
            self.seek(0)
            self.truncate(0)


class FakeVM:
    def __init__(self, lines, *, on_write=None, returncode=None):
        self.stdin = FakeStdin(on_write=on_write)
        self.stdout = io.StringIO("".join(f"{line}\n" for line in lines))
        self.returncode = returncode

    def poll(self):
        return self.returncode


def vga_cells(text, attr=boot.DEFAULT_ATTR):
    out = bytearray()
    for byte in text:
        out.append(byte)
        out.append(attr)
    return bytes(out)


class BootHelperTests(unittest.TestCase):
    def test_check_screen_accepts_expected_text_and_attr(self):
        with tempfile.TemporaryDirectory() as directory:
            dump = Path(directory) / "vga.bin"

            def handle_write(data):
                if "pmemsave" in data:
                    dump.write_bytes(vga_cells(boot.MESSAGE))

            vm = FakeVM(
                [
                    json.dumps({"QMP": {"version": {}}}),
                    json.dumps({"event": "RESUME"}),
                    json.dumps({"return": {}}),
                    json.dumps({"return": {}}),
                ],
                on_write=handle_write,
            )
            boot.check_screen(vm, dump, timeout=0.2)
            self.assertEqual(vm.stdin.requests[0], {"execute": "qmp_capabilities"})
            self.assertEqual(vm.stdin.requests[1]["execute"], "pmemsave")

    def test_check_screen_rejects_wrong_attribute_byte(self):
        with tempfile.TemporaryDirectory() as directory:
            dump = Path(directory) / "vga.bin"
            dump.write_bytes(vga_cells(boot.MESSAGE, attr=0xFF))
            vm = FakeVM([
                json.dumps({"QMP": {}}),
                json.dumps({"return": {}}),
                json.dumps({"return": {}}),
                json.dumps({"return": {}}),
            ])
            with self.assertRaises(TimeoutError) as ctx:
                boot.check_screen(vm, dump, timeout=0)
            self.assertIn("attrs were", str(ctx.exception))

    def test_check_screen_rejects_missing_greeting(self):
        with tempfile.TemporaryDirectory() as directory:
            vm = FakeVM([json.dumps({"return": {}})])
            with self.assertRaisesRegex(RuntimeError, "Missing QEMU monitor greeting"):
                boot.check_screen(vm, Path(directory) / "vga.bin", timeout=0)

    def test_command_reports_qmp_error_and_missing_return(self):
        vm = FakeVM([json.dumps({"error": {"desc": "boom"}})])
        with self.assertRaisesRegex(RuntimeError, "pmemsave failed"):
            boot.command(vm, "pmemsave", val=0)

        vm_bad = FakeVM([json.dumps({"unexpected": 1})])
        with self.assertRaisesRegex(RuntimeError, "unexpected reply"):
            boot.command(vm_bad, "qmp_capabilities")

    def test_receive_rejects_invalid_and_non_dict_json(self):
        vm_bad_json = FakeVM(["not-json"])
        with self.assertRaisesRegex(RuntimeError, "Invalid JSON"):
            boot.receive(vm_bad_json)

        vm_list = FakeVM(["[1, 2, 3]"])
        with self.assertRaisesRegex(RuntimeError, "Unexpected QEMU monitor reply"):
            boot.receive(vm_list)

    def test_main_rejects_empty_argv(self):
        with self.assertRaises(SystemExit):
            boot.main([])

    def test_command_handles_broken_pipe(self):
        def fail_write(_data):
            raise BrokenPipeError("broken pipe")

        vm = FakeVM([], on_write=fail_write, returncode=1)
        with self.assertRaisesRegex(RuntimeError, r"QEMU exited while sending.*returncode=1"):
            boot.command(vm, "qmp_capabilities")

    def test_main_preserves_error_when_stdin_breaks_on_close(self):
        real_check_screen = boot.check_screen

        def fail_after_exit(vm, _dump):
            vm.wait(timeout=5)
            # Trigger a real BrokenPipeError so close() flush also fails.
            boot.command(vm, "qmp_capabilities")

        boot.check_screen = fail_after_exit
        try:
            with self.assertRaisesRegex(RuntimeError, "QEMU exited while sending"):
                boot.main([sys.executable, "-c", "import sys; sys.exit(1)"])
        finally:
            boot.check_screen = real_check_screen


if __name__ == "__main__":
    unittest.main()
