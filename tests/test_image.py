"""Exercise the actual image recipe with synthetic boot sectors and kernels."""

import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BOOT = bytes(510) + b"\x55\xaa"
LIMIT = 16 * 512


class ImageTests(unittest.TestCase):
    def build(self, kernel, boot=BOOT, *, error=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "boot.bin").write_bytes(boot)
            (root / "kernel.bin").write_bytes(kernel)
            # Skip assembly and linking only. Make must package these exact inputs.
            result = subprocess.run(
                ["make", f"BUILD_DIR={root}", "-o", str(root / "boot.bin"),
                 "-o", str(root / "kernel.bin"), "all"],
                cwd=REPO_ROOT, capture_output=True, text=True, timeout=30,
            )
            image = root / "main_floppy.img"
            if error is not None:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)
                self.assertFalse(image.exists())
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(image.read_bytes(), (boot + kernel).ljust(1440 * 1024, b"\0"))

    def test_one_byte_kernel(self):
        self.build(b"K")

    def test_last_loadable_byte(self):
        self.build(b"K" * (LIMIT - 1) + b"!")

    def test_one_byte_too_large(self):
        self.build(b"K" * (LIMIT + 1), error="Kernel is 8193 bytes")

    def test_empty_kernel(self):
        self.build(b"", error="Kernel is 0 bytes")

    def test_invalid_boot_sector(self):
        swapped = bytes(510) + b"\xaa\x55"
        for boot in (b"", BOOT[1:], BOOT + b"!", bytes(512), swapped):
            with self.subTest(length=len(boot), tail=boot[-2:].hex()):
                self.build(b"K", boot, error="512-byte boot sector")


if __name__ == "__main__":
    unittest.main()
