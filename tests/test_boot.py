"""Unit tests for the QMP boot verification helper and boot/boot.asm A20 setup."""

import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BOOT_ASM = REPO_ROOT / "boot" / "boot.asm"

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


def parse_boot_asm(source):
    """Parse NASM lines into (bits_mode, current_label, text) entries."""
    entries = []
    bits_mode = None
    global_label = None
    current_label = None
    for raw_line in source.splitlines():
        line = raw_line.split(";", 1)[0].strip()
        if not line:
            continue
        bits_match = re.fullmatch(r"bits\s+(16|32)", line, re.IGNORECASE)
        if bits_match:
            bits_mode = int(bits_match.group(1))
            entries.append((bits_mode, current_label, line.lower()))
            continue
        label_match = re.match(r"^(\.?[A-Za-z_][A-Za-z0-9_]*):(.*)$", line)
        if label_match:
            name, rest = label_match.group(1), label_match.group(2).strip()
            if name.startswith("."):
                if global_label is None:
                    raise AssertionError(f"Local label {name} without global label")
                current_label = f"{global_label}{name}"
            else:
                global_label = name
                current_label = name
            entries.append((bits_mode, current_label, f"{current_label}:"))
            if rest:
                entries.append((bits_mode, current_label, rest))
            continue
        entries.append((bits_mode, current_label, line))
    return entries


def _parse_int(token):
    token = token.strip().lower()
    if token.endswith("h"):
        return int(token[:-1], 16)
    return int(token, 0)


def run_enable_a20(entries, *, int15_cf, int15_ah, port92_in):
    """Execute the parsed 16-bit enable_a20 routine against mocked BIOS/I/O."""
    program = []
    labels = {}
    in_routine = False
    for bits_mode, label, text in entries:
        if text == "enable_a20:":
            in_routine = True
            labels["enable_a20"] = len(program)
            continue
        if not in_routine:
            continue
        if text.endswith(":"):
            target = text[:-1]
            if not target.startswith("enable_a20."):
                break
            labels[target] = len(program)
            continue
        if bits_mode != 16:
            raise AssertionError(f"Expected enable_a20 in 16-bit mode, saw bits {bits_mode}")
        program.append(text)
        if text.lower() == "ret":
            break

    if not program or program[-1].lower() != "ret":
        raise AssertionError("enable_a20 routine missing or does not end with ret")

    ax = 0
    cf = False
    zf = False
    int15_calls = []
    port92_reads = 0
    port92_writes = []
    pc = 0
    steps = 0

    def resolve(target):
        if target.startswith("."):
            target = f"enable_a20{target}"
        if target not in labels:
            raise AssertionError(f"Unknown jump target in enable_a20: {target}")
        return labels[target]

    while pc < len(program):
        steps += 1
        if steps > 100:
            raise AssertionError("Infinite loop detected while executing enable_a20")
        instr = program[pc]
        pc += 1
        parts = instr.split(None, 1)
        op = parts[0].lower()
        operands = [o.strip() for o in parts[1].split(",")] if len(parts) > 1 else []

        if op == "mov" and operands[0].lower() == "ax":
            ax = _parse_int(operands[1]) & 0xFFFF
        elif op == "int":
            vector = _parse_int(operands[0])
            if vector != 0x15:
                raise AssertionError(f"Unexpected interrupt vector in enable_a20: {vector:#x}")
            int15_calls.append(ax)
            cf = bool(int15_cf)
            ax = ((int15_ah & 0xFF) << 8) | (ax & 0xFF)
        elif op == "jc":
            if cf:
                pc = resolve(operands[0])
        elif op == "jnc":
            if not cf:
                pc = resolve(operands[0])
        elif op in ("jz", "je"):
            if zf:
                pc = resolve(operands[0])
        elif op in ("jnz", "jne"):
            if not zf:
                pc = resolve(operands[0])
        elif op == "test":
            lhs, rhs = operands[0].lower(), operands[1].lower()
            if lhs == "ah" and rhs == "ah":
                val = (ax >> 8) & 0xFF
                res = val & val
            elif lhs == "al":
                res = (ax & 0xFF) & (_parse_int(rhs) & 0xFF)
            else:
                raise AssertionError(f"Unsupported test instruction: {instr}")
            zf = res == 0
            cf = False
        elif op == "in" and operands[0].lower() == "al" and _parse_int(operands[1]) == 0x92:
            port92_reads += 1
            ax = (ax & 0xFF00) | (port92_in & 0xFF)
        elif op == "cmp" and operands[0].lower() == "al":
            diff = (ax & 0xFF) - (_parse_int(operands[1]) & 0xFF)
            zf = (diff & 0xFF) == 0
            cf = diff < 0
        elif op == "or" and operands[0].lower() == "al":
            al = (ax & 0xFF) | (_parse_int(operands[1]) & 0xFF)
            ax = (ax & 0xFF00) | al
            zf = al == 0
            cf = False
        elif op == "and" and operands[0].lower() == "al":
            al = (ax & 0xFF) & (_parse_int(operands[1]) & 0xFF)
            ax = (ax & 0xFF00) | al
            zf = al == 0
            cf = False
        elif op == "out" and _parse_int(operands[0]) == 0x92 and operands[1].lower() == "al":
            port92_writes.append(ax & 0xFF)
        elif op == "ret":
            return {
                "int15_calls": int15_calls,
                "port92_reads": port92_reads,
                "port92_writes": port92_writes,
            }
        else:
            raise AssertionError(f"Unsupported instruction in enable_a20: {instr}")

    raise AssertionError("enable_a20 fell off the end without ret")


class BootloaderA20Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = BOOT_ASM.read_text(encoding="utf-8")
        cls.entries = parse_boot_asm(cls.source)

    def test_enable_a20_called_in_real_mode_before_protected_mode_switch(self):
        read_ok = [
            (bits, text.lower())
            for bits, label, text in self.entries
            if label == "start.read_ok" and not text.endswith(":")
        ]
        instructions = [text for _bits, text in read_ok]
        self.assertTrue(all(bits == 16 for bits, _text in read_ok))

        a20_idx = instructions.index("call enable_a20")
        cli_idx = instructions.index("cli")
        lgdt_idx = next(i for i, ins in enumerate(instructions) if ins.startswith("lgdt "))
        cr0_idx = next(i for i, ins in enumerate(instructions) if ins == "mov cr0, eax")
        far_jmp_idx = next(
            i for i, ins in enumerate(instructions) if ins.startswith("jmp code_seg:")
        )

        self.assertLess(a20_idx, cli_idx)
        self.assertLess(cli_idx, lgdt_idx)
        self.assertLess(lgdt_idx, cr0_idx)
        self.assertLess(cr0_idx, far_jmp_idx)

        a20_modes = {
            bits
            for bits, label, _text in self.entries
            if label == "enable_a20" or (label and label.startswith("enable_a20."))
        }
        self.assertEqual(a20_modes, {16})
        self.assertIn("dw 0xaa55", self.source.lower())

    def test_bios_int15_success_skips_fast_a20_port_92(self):
        result = run_enable_a20(self.entries, int15_cf=False, int15_ah=0x00, port92_in=0x00)
        self.assertEqual(result["int15_calls"], [0x2401])
        self.assertEqual(result["port92_reads"], 0)
        self.assertEqual(result["port92_writes"], [])

    def test_bios_int15_nonzero_ah_without_cf_falls_back_to_port_92(self):
        result = run_enable_a20(self.entries, int15_cf=False, int15_ah=0x86, port92_in=0x01)
        self.assertEqual(result["int15_calls"], [0x2401])
        self.assertEqual(result["port92_reads"], 1)
        self.assertEqual(result["port92_writes"], [0x02])

    def test_fast_a20_fallback_masks_bit_0_and_guards_ff_across_all_bytes(self):
        for initial in range(256):
            with self.subTest(port92_in=f"0x{initial:02x}"):
                result = run_enable_a20(
                    self.entries, int15_cf=True, int15_ah=0x86, port92_in=initial
                )
                self.assertEqual(result["int15_calls"], [0x2401])
                self.assertEqual(result["port92_reads"], 1)
                if initial == 0xFF or (initial & 0x02):
                    self.assertEqual(result["port92_writes"], [])
                else:
                    expected = (initial | 0x02) & 0xFE
                    self.assertEqual(result["port92_writes"], [expected])
                    self.assertEqual(expected & 0x02, 0x02)
                    self.assertEqual(expected & 0x01, 0x00)

    def test_fast_a20_source_masks_bit_0_after_setting_bit_1_and_before_out(self):
        routine = [
            text.lower()
            for _bits, label, text in self.entries
            if (label == "enable_a20" or (label and label.startswith("enable_a20.")))
            and not text.endswith(":")
        ]
        in_idx = routine.index("in al, 0x92")
        cmp_ff_idx = routine.index("cmp al, 0xff")
        or_idx = next(
            i for i, ins in enumerate(routine)
            if ins in ("or al, 0x02", "or al, 0x2", "or al, 2")
        )
        and_idx = routine.index("and al, 0xfe")
        out_idx = routine.index("out 0x92, al")

        self.assertLess(in_idx, cmp_ff_idx)
        self.assertLess(cmp_ff_idx, or_idx)
        self.assertLess(or_idx, and_idx)
        self.assertLess(and_idx, out_idx)


if __name__ == "__main__":
    unittest.main()
