# Hand-written stand-in for the makefile STM32CubeIDE generates in <config>/.
# Run from this folder: make all

TARGET  := f767zi_dfu_test
CC      := arm-none-eabi-gcc
SIZE    := arm-none-eabi-size
SRCS    := ../main.c ../startup.c
LDSCRIPT := ../STM32F767ZITX_FLASH.ld

CFLAGS  := -mcpu=cortex-m7 -mthumb -mfloat-abi=soft -Os -g3 -Wall -Wextra \
           -ffunction-sections -fdata-sections -ffreestanding -fno-builtin
LDFLAGS := -T$(LDSCRIPT) -nostartfiles -nostdlib -Wl,--gc-sections -Wl,-Map=$(TARGET).map -lgcc

all: $(TARGET).elf

$(TARGET).elf: $(SRCS) ../dfu_entry.h $(LDSCRIPT) makefile
	$(CC) $(CFLAGS) $(SRCS) $(LDFLAGS) -o $@
	$(SIZE) $@

.PHONY: all
