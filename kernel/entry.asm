bits 32

global _start
extern kernel_main
extern __bss_start, __bss_end

section .text.entry alloc exec nowrite progbits
_start:
    ; A flat binary has no loader to clear uninitialized C globals.
    cld
    xor eax, eax
    mov edi, __bss_start
    mov ecx, __bss_end
    sub ecx, edi
    rep stosb
    call kernel_main

.hang:
    cli
    hlt
    jmp .hang

section .note.GNU-stack noalloc noexec nowrite progbits
