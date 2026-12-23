ASM := nasm
CC := gcc
LD := ld
OBJCOPY := objcopy
QEMU := qemu-system-x86_64
PYTHON := python3

BUILD_DIR := build
BOOT_BIN := $(BUILD_DIR)/boot.bin
KERNEL_ENTRY_OBJ := $(BUILD_DIR)/kernel_entry.o
KERNEL_OBJ := $(BUILD_DIR)/kernel.o
KERNEL_DEP := $(KERNEL_OBJ:.o=.d)
KERNEL_ELF := $(BUILD_DIR)/kernel.elf
KERNEL_BIN := $(BUILD_DIR)/kernel.bin
IMAGE := $(BUILD_DIR)/main_floppy.img

# One BIOS read starting at sector 2 of the first floppy track.
override KERNEL_SECTORS := 16
BOOT_CMD := $(QEMU) -drive "if=floppy,format=raw,readonly=on,file=$(IMAGE)" -boot order=a

.DELETE_ON_ERROR:
.PHONY: all run check clean

all: $(IMAGE)

$(BUILD_DIR):
	mkdir -p "$(BUILD_DIR)"

$(BOOT_BIN): boot/boot.asm Makefile | $(BUILD_DIR)
	$(ASM) -DKERNEL_SECTORS=$(KERNEL_SECTORS) -f bin "$<" -o "$@"

$(KERNEL_ENTRY_OBJ): kernel/entry.asm Makefile | $(BUILD_DIR)
	$(ASM) -f elf32 "$<" -o "$@"

$(KERNEL_OBJ): kernel/kernel.c Makefile | $(BUILD_DIR)
	$(CC) -m32 -ffreestanding -fno-pie -fno-stack-protector -fno-asynchronous-unwind-tables -O2 -Wall -Wextra -MMD -MP -c "$<" -o "$@"

$(KERNEL_ELF): $(KERNEL_ENTRY_OBJ) $(KERNEL_OBJ) kernel/linker.ld Makefile
	$(LD) -m elf_i386 -T kernel/linker.ld -o "$@" "$(KERNEL_ENTRY_OBJ)" "$(KERNEL_OBJ)"

$(KERNEL_BIN): $(KERNEL_ELF) Makefile
	$(OBJCOPY) -O binary "$<" "$@"

$(IMAGE): $(BOOT_BIN) $(KERNEL_BIN) Makefile
	@set -eu; \
	if [ "$$(wc -c < "$(BOOT_BIN)")" -ne 512 ] || \
	   [ "$$(od -An -tx1 -j510 -N2 "$(BOOT_BIN)" | tr -d '[:space:]')" != 55aa ]; then \
		echo "Expected a 512-byte boot sector ending in 55 aa" >&2; exit 1; \
	fi; \
	bytes=$$(wc -c < "$(KERNEL_BIN)"); limit=$$(($(KERNEL_SECTORS) * 512)); \
	if [ "$$bytes" -lt 1 ] || [ "$$bytes" -gt "$$limit" ]; then \
		echo "Kernel is $$bytes bytes. Bootloader accepts 1 to $$limit bytes." >&2; exit 1; \
	fi
	cat "$(BOOT_BIN)" "$(KERNEL_BIN)" > "$@"
	truncate -s 1440K "$@"

run: $(IMAGE)
	$(BOOT_CMD)

check: $(IMAGE)
	@test "$$(wc -c < "$(IMAGE)")" -eq 1474560
	$(PYTHON) tests/test_image.py -v
	$(PYTHON) tests/test_boot.py -v
	$(PYTHON) tests/boot.py $(BOOT_CMD)

clean:
	rm -rf "$(BUILD_DIR)"

-include $(KERNEL_DEP)
