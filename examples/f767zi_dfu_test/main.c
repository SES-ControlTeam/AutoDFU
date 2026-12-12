/* NUCLEO-F767ZI test firmware for AutoDFU (bare metal, HSI 16 MHz).
 *  - Blinks LD1 (PB0).
 *  - Prints a banner with the build time on USART3 (ST-LINK virtual COM port, 115200 8N1).
 *  - Enters the system DFU bootloader when it receives "DFU" or when B1 (PC13) is pressed.
 *  - Replies to "VER" with the banner.
 */
#include <stdint.h>
#include "dfu_entry.h"

#define REG(addr) (*(volatile uint32_t *)(addr))

#define RCC_AHB1ENR REG(0x40023830u)
#define RCC_APB1ENR REG(0x40023840u)

#define GPIOB 0x40020400u
#define GPIOC 0x40020800u
#define GPIOD 0x40020C00u
#define MODER(p) REG((p) + 0x00u)
#define IDR(p)   REG((p) + 0x10u)
#define ODR(p)   REG((p) + 0x14u)
#define AFRH(p)  REG((p) + 0x24u)

#define USART3 0x40004800u
#define U_CR1 REG(USART3 + 0x00u)
#define U_BRR REG(USART3 + 0x0Cu)
#define U_ISR REG(USART3 + 0x1Cu)
#define U_ICR REG(USART3 + 0x20u)
#define U_RDR REG(USART3 + 0x24u)
#define U_TDR REG(USART3 + 0x28u)

static const char banner[] = "f767zi_dfu_test built " __DATE__ " " __TIME__ "\r\n";

static void uart_puts(const char *s)
{
    while (*s) {
        while (!(U_ISR & (1u << 7))) { } /* TXE */
        U_TDR = (uint8_t)*s++;
    }
    while (!(U_ISR & (1u << 6))) { } /* TC */
}

static void hw_init(void)
{
    RCC_AHB1ENR |= (1u << 1) | (1u << 2) | (1u << 3); /* GPIOB, GPIOC, GPIOD */
    RCC_APB1ENR |= (1u << 18);                        /* USART3 */
    (void)RCC_APB1ENR;

    MODER(GPIOB) = (MODER(GPIOB) & ~3u) | 1u;          /* PB0 output */
    MODER(GPIOC) &= ~(3u << 26);                       /* PC13 input */

    /* PD8 = TX, PD9 = RX, AF7 */
    MODER(GPIOD) = (MODER(GPIOD) & ~(0xFu << 16)) | (0xAu << 16);
    AFRH(GPIOD) = (AFRH(GPIOD) & ~0xFFu) | 0x77u;

    U_BRR = (16000000u + 115200u / 2u) / 115200u;
    U_CR1 = (1u << 3) | (1u << 2) | 1u;                /* TE, RE, UE */
}

int main(void)
{
    hw_init();
    uart_puts(banner);

    char line[8];
    uint32_t len = 0, tick = 0;
    for (;;) {
        if (++tick >= 400000u) {
            tick = 0;
            ODR(GPIOB) ^= 1u;
        }
        if (IDR(GPIOC) & (1u << 13)) {
            uart_puts("DFU (button)\r\n");
            dfu_request_and_reset();
        }
        if (U_ISR & (1u << 3)) {
            U_ICR = (1u << 3); /* clear overrun */
        }
        if (U_ISR & (1u << 5)) {
            char c = (char)U_RDR;
            if (c == '\r' || c == '\n') {
                if (len == 3 && line[0] == 'D' && line[1] == 'F' && line[2] == 'U') {
                    uart_puts("OK DFU\r\n");
                    dfu_request_and_reset();
                }
                if (len == 3 && line[0] == 'V' && line[1] == 'E' && line[2] == 'R') {
                    uart_puts(banner);
                }
                len = 0;
            } else if (len < sizeof line) {
                line[len++] = c;
            }
        }
    }
}
