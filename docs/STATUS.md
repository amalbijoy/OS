# Current Status

The image boots from a floppy in QEMU and reaches the C kernel.

- BIOS reads 16 sectors from the floppy starting at sector 2 with retries, disk resets, and a short-read check. The build rejects empty kernel binaries and binaries over 8,192 bytes.
- A minimal GDT is installed.
- The CPU switches into 32-bit protected mode.
- The entry code at `0x1000` clears `.bss` and calls the freestanding C kernel.
- The kernel writes a message directly to VGA text memory.

`make check` tests the image layout and boots the image in QEMU. It checks the text written by the kernel, so a valid boot signature alone cannot pass CI.

Next milestones are long mode, interrupts, hardware input, memory management, and scheduling.
