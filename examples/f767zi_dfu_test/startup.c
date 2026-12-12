#include <stdint.h>
#include "dfu_entry.h"

extern uint32_t _sidata, _sdata, _edata, _sbss, _ebss, _estack;
int main(void);

__attribute__((section(".noinit"))) volatile uint32_t dfu_request;

#define RCC_CFGR   (*(volatile uint32_t *)0x40023808u)
#define SCB_VTOR   (*(volatile uint32_t *)0xE000ED08u)

void Reset_Handler(void)
{
    dfu_check_and_jump();

    /* Started by the bootloader's "go" instead of a reset (clocks still on the
     * PLL, USB and interrupts set up): reset so the app starts from a clean state. */
    if ((RCC_CFGR & 0xCu) != 0u) {
        SCB_AIRCR = 0x05FA0004u;
        for (;;) { }
    }

    SCB_VTOR = 0x08000000u;
    for (uint32_t *s = &_sidata, *d = &_sdata; d < &_edata;) {
        *d++ = *s++;
    }
    for (uint32_t *d = &_sbss; d < &_ebss;) {
        *d++ = 0;
    }
    main();
    for (;;) { }
}

void Default_Handler(void)
{
    for (;;) { }
}

__attribute__((section(".isr_vector"), used))
static void (*const vectors[16])(void) = {
    (void (*)(void))(&_estack),
    Reset_Handler,
    Default_Handler, Default_Handler, Default_Handler, Default_Handler, Default_Handler,
    0, 0, 0, 0,
    Default_Handler, Default_Handler, 0, Default_Handler, Default_Handler,
};
