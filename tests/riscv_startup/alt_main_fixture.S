/* Synthetic alt_main probe; NEVER the official OSSC main program.
 * Linked with the unmodified official v1.12 crt0.boot_E.S and linker layout.
 * Emits text via guest instructions -> Avalon -> I2C SPI -> LCD model.
 */
.section .text
.globl alt_main
alt_main:
    lui x6, 0x21
    addi x6, x6, 0x40
    li x7, 0x80
    sw x7, 8(x6)
    li x7, 0x20
    sw x7, 0xa0(x6)
    la x5, fixture_message
1:
    lbu x7, 0(x5)
    beq x7, x0, fixture_done
    sw x7, 12(x6)
    li x7, 0x1c
    sw x7, 16(x6)
    addi x5, x5, 1
    j 1b
.globl fixture_done
fixture_done:
    j fixture_done
.section .rodata
fixture_message:
    .asciz "STARTUP FIXTURE"
.section .bss
    .balign 4
fixture_bss:
    .space 16
