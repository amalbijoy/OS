ENTRY(_start)

SECTIONS
{
    . = 0x1000;

    .text : {
        KEEP(*(.text.entry))
        *(.text*)
    }
    ASSERT(_start == 0x1000, "The bootloader jumps to the first byte of the kernel")

    .rodata : {
        *(.rodata*)
    }

    .data : {
        *(.data*)
    }

    .bss (NOLOAD) : {
        __bss_start = .;
        *(.bss*)
        *(COMMON)
        __bss_end = .;
    }
    ASSERT(__bss_end <= 0x7C00, "Kernel memory overlaps the boot sector")
}
