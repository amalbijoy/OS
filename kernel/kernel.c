#include <stdint.h>

enum {
    VGA_WIDTH = 80u,
    VGA_HEIGHT = 25u,
    VGA_CELLS = VGA_WIDTH * VGA_HEIGHT,
    VGA_ATTR_DEFAULT = 0x07u,
};

static volatile uint16_t *const VGA = (volatile uint16_t *)0xB8000;

static void write_string(const char *text) {
    if (!text) {
        return;
    }
    uint32_t i = 0;
    while (text[i] != '\0' && i < VGA_CELLS) {
        VGA[i] = (uint16_t)(unsigned char)text[i] | ((uint16_t)VGA_ATTR_DEFAULT << 8);
        i++;
    }
}

void kernel_main(void) {
    write_string("OS: kernel started in 32-bit protected mode.");
}
