# Current Status

The image boots from a floppy in QEMU and reaches the C kernel.

- BIOS reads 16 sectors from the floppy starting at sector 2 with retries, disk resets, and a short-read check. The build rejects empty kernel binaries and binaries over 8,192 bytes.
- The A20 line is enabled before leaving real mode via BIOS `int 0x15` (`AX=0x2401`), with a Fast A20 port `0x92` fallback that skips `0xFF` reads and masks bit 0 off so CPU fast reset is never triggered.
- A minimal GDT is installed.
- The CPU switches into 32-bit protected mode.
- The entry code at `0x1000` clears `.bss` and calls the freestanding C kernel.
- The kernel writes a message directly to VGA text memory.

`make check` verifies image size limits, bootloader A20 and QMP helper tests, and VGA output in headless QEMU. It checks the text and attribute bytes written by the kernel, so a valid boot signature alone cannot pass CI.

Next milestones are long mode, interrupts, hardware input, memory management, and scheduling.
