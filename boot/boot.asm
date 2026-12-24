org 0x7C00
bits 16

KERNEL_LOAD_ADDR equ 0x1000
KERNEL_READ_RETRIES equ 3

%if KERNEL_SECTORS < 1 || KERNEL_SECTORS > 17
    %error "Kernel read must fit in sectors 2 through 18 of the first track"
%endif

start:
    cli
    xor ax, ax
    mov ds, ax
    mov es, ax
    mov ss, ax
    mov sp, 0x7C00
    cld
    sti

    ; DL still holds the BIOS boot drive. Read into ES:BX with resets/retries.
    mov di, KERNEL_READ_RETRIES
.read_retry:
    push dx
    push di
    xor ax, ax
    mov es, ax
    mov bx, KERNEL_LOAD_ADDR
    mov ah, 0x02
    mov al, KERNEL_SECTORS
    mov ch, 0
    mov cl, 2
    mov dh, 0
    int 0x13
    pop di
    pop dx
    jc .read_failed
    cmp al, KERNEL_SECTORS
    je .read_ok

.read_failed:
    dec di
    jz disk_error
    push dx
    push di
    xor ax, ax
    int 0x13
    pop di
    pop dx
    jmp .read_retry

.read_ok:
    ; Enable the A20 line before leaving 16-bit real mode.
    call enable_a20

    ; Load a flat GDT and switch to 32-bit protected mode.
    cli
    xor ax, ax
    mov ds, ax
    lgdt [gdt_descriptor]

    mov eax, cr0
    or eax, 0x1
    mov cr0, eax

    jmp CODE_SEG:protected_mode

enable_a20:
    ; Try the BIOS A20 service first (CF=0, AH=0 on success).
    mov ax, 0x2401
    int 0x15
    jc .fast_a20
    test ah, ah
    jz .done

.fast_a20:
    ; Fall back to Fast A20 via System Control Port A (0x92).
    in al, 0x92
    cmp al, 0xFF
    je .done
    test al, 0x02
    jnz .done
    or al, 0x02
    and al, 0xFE            ; Mask bit 0 so CPU fast reset is never triggered.
    out 0x92, al

.done:
    ret

disk_error:
    cld
    xor ax, ax
    mov ds, ax
    mov si, disk_error_message
.print:
    lodsb
    test al, al
    jz .halt
    mov ah, 0x0E
    mov bh, 0
    int 0x10
    jmp .print

.halt:
    cli
    hlt
    jmp .halt

bits 32
protected_mode:
    mov ax, DATA_SEG
    mov ds, ax
    mov es, ax
    mov fs, ax
    mov gs, ax
    mov ss, ax
    mov esp, 0x90000

    ; _start never returns. Preserve 16-byte stack alignment for its C call.
    jmp KERNEL_LOAD_ADDR

align 8
gdt_start:
    dq 0x0000000000000000
    dq 0x00CF9A000000FFFF
    dq 0x00CF92000000FFFF
gdt_end:

gdt_descriptor:
    dw gdt_end - gdt_start - 1
    dd gdt_start

CODE_SEG equ gdt_start + 8 - gdt_start
DATA_SEG equ gdt_start + 16 - gdt_start

disk_error_message db "Disk read failed.", 0

times 510-($-$$) db 0
dw 0xAA55
