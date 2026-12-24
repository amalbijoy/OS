# OS

> Early-stage hobby operating-system project exploring the boot process, x86 protected mode, and a tiny freestanding C kernel.

## Current status

The current image boots through a hand-written 16-bit BIOS boot sector and reaches a minimal 32-bit kernel. On a successful boot, the screen shows `OS: kernel started in 32-bit protected mode.`

### Implemented features

- Boot sector assembled at the BIOS load address `0x7C00`
- Boot signature `0xAA55`
- BIOS read of **16 sectors** into `0x1000`, starting immediately after the boot sector
- Up to three read attempts, with a disk reset between attempts if the BIOS reports an error or returns too few sectors
- A20 line enablement via BIOS `int 0x15` (`AX=0x2401`) with a Fast A20 port `0x92` fallback (skipping `0xFF` reads and masking bit 0 off so CPU fast reset is never triggered)
- Minimal GDT setup
- Transition from 16-bit real mode to 32-bit protected mode
- Freestanding C kernel entry point
- Direct VGA text-mode output
- 1,440 KiB floppy image generation
- QEMU run target

The build accepts a flat kernel binary of 1 to 8,192 bytes. The BIOS reads 16 sectors of 512 bytes each, so any additional bytes would stay on disk. Interrupts, long mode, memory management, drivers, scheduling, filesystems, and user mode are not implemented yet.

## Build and run

### Prerequisites

- NASM
- GNU Make
- GCC with 32-bit support
- GNU binutils
- QEMU with `qemu-system-x86_64` to run or test the image
- Python 3 to run the checks (standard library only)

On Linux Mint or Ubuntu, these commands install the tools.

```bash
sudo apt update
sudo apt install make nasm gcc-multilib binutils qemu-system-x86 python3
```

| Command | Result |
| --- | --- |
| `make` | Build `build/main_floppy.img` |
| `make run` | Boot the image as a read-only floppy in QEMU |
| `make check` | Test image size limits and verify VGA output in headless QEMU |
| `make clean` | Remove generated files |

GitHub Actions runs the same checks. The [boot test](tests/boot.py) reads VGA memory at `0xB8000` through the QEMU monitor. It checks each character of the kernel message and the corresponding `0x07` display attribute. The test fails if QEMU exits early or the expected bytes do not appear before the timeout.

Note: `Makefile` recipes quote shell paths, but GNU Make splits target and prerequisite lists on whitespace, so `BUILD_DIR` and target paths must not contain spaces.

## Repository layout

```text
OS/
├── boot/
│   └── boot.asm
├── kernel/
│   ├── entry.asm
│   ├── kernel.c
│   └── linker.ld
├── docs/
│   ├── ROADMAP.md
│   └── STATUS.md
├── tests/
│   ├── boot.py
│   ├── test_boot.py
│   └── test_image.py
├── Makefile
└── README.md
```

The `build/` directory is generated locally and is not part of the source tree.

## Architecture

### Boot sequence

```text
BIOS
  ↓
boot.asm (16-bit real mode)
  ↓
load kernel to 0x1000
  ↓
enable A20 line
  ↓
install GDT
  ↓
enter 32-bit protected mode
  ↓
kernel/entry.asm
  ↓
kernel/kernel.c
  ↓
VGA text memory
```

## Engineering notes

The bootloader jumps to `0x1000`. The linker keeps `_start` there and rejects a kernel that would overlap the boot sector in memory. The entry code clears `.bss` before calling `kernel_main` with a 16-byte aligned stack.

See [docs/STATUS.md](docs/STATUS.md) for the current milestone and [docs/ROADMAP.md](docs/ROADMAP.md) for planned work.

## License

See [LICENSE](LICENSE).
