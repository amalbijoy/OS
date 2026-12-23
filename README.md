# OS

> Early-stage hobby operating-system project exploring the boot process, x86 protected mode, and a tiny freestanding C kernel.

## Current status

The current image boots through a hand-written 16-bit BIOS boot sector and reaches a minimal 32-bit kernel. On a successful boot, the screen shows `OS: kernel started in 32-bit protected mode.`

### Implemented features

- Boot sector assembled at the BIOS load address `0x7C00`
- Boot signature `0xAA55`
- BIOS disk read of the first **16 sectors** after the boot sector into memory at `0x1000`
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
| `make check` | Test image boundaries and verify the kernel message in headless QEMU |
| `make clean` | Remove generated files |

GitHub Actions runs the same checks. The boot test reads VGA text memory at `0xB8000` through the QEMU monitor. A missing message, an early exit or a timeout fails the check.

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
