/* Jump into the STM32 system bootloader (USB DFU) from application firmware.
 *
 * Pattern: set a flag in RAM that survives reset, reset the MCU, and jump to the
 * bootloader at the very start of Reset_Handler, while every peripheral is still
 * in its reset state.
 *
 * System memory address per series (AN2606), e.g.
 *   F4: 0x1FFF0000   F7 (F76x/F77x): 0x1FF00000   G4: 0x1FFF0000   H743/753: 0x1FF09800
 */
#ifndef DFU_ENTRY_H
#define DFU_ENTRY_H

#include <stdint.h>

#ifndef DFU_SYSMEM_ADDR
#define DFU_SYSMEM_ADDR 0x1FF00000u /* STM32F76x/F77x */
#endif

#define DFU_MAGIC 0xDF00B007u

extern volatile uint32_t dfu_request;

#define SCB_AIRCR (*(volatile uint32_t *)0xE000ED0Cu)

/* Ask for DFU: the next boot goes to the system bootloader. Does not return. */
static inline void dfu_request_and_reset(void)
{
    dfu_request = DFU_MAGIC;
    __asm volatile ("dsb");
    SCB_AIRCR = 0x05FA0004u; /* SYSRESETREQ */
    for (;;) { }
}

/* Call first thing in Reset_Handler. Returns only if no DFU was requested. */
static inline void dfu_check_and_jump(void)
{
    if (dfu_request != DFU_MAGIC) {
        return;
    }
    dfu_request = 0;
    uint32_t sp = *(volatile uint32_t *)DFU_SYSMEM_ADDR;
    uint32_t pc = *(volatile uint32_t *)(DFU_SYSMEM_ADDR + 4u);
    __asm volatile ("msr msp, %0\n\tbx %1" : : "r"(sp), "r"(pc) : "memory");
    for (;;) { }
}

#endif
