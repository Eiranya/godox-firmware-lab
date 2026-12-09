.syntax unified
.cpu cortex-m4
.thumb
.section .encoder,"ax",%progbits
.global encoder
.thumb_func
encoder:
.Lstart:
    // Keep the OEM's two ordered GPIOC IDR word reads (PC9 first, PC7 second).
    ldr.n r1, [pc, #0xa4]
    ldr r2, [r1]
    ubfx r0, r2, #9, #1
    ldr r1, [r1]
    ubfx r1, r1, #7, #1
    orr.w r0, r0, r1, lsl #1
    ldr.w ip, [pc, #0x98]
    ldrb.w r2, [ip, #5]
    cmp r2, #3
    it eq
    cmpeq r0, #3
    // BEQ to OEM store-and-return at 0x080143f4.
    .short 0xd000 + ((0x70 - (. - .Lstart) - 4) / 2)
    lsls r1, r2, #26
    lsrs r1, r1, #24
