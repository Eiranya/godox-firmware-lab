.syntax unified
.cpu cortex-m4
.thumb
.text
.global screen_multiplier
.thumb_func
screen_multiplier:
    ldr r1, =0x200000a0
    ldrb.w r2, [r1, #0x72]       @ Native confirmation state has priority.
    cmp r2, #1
    beq long_timeout
    ldr r3, =0x2000152c
    ldrb.w r2, [r1, #0x36]       @ Screen setting index.
    ldrb r0, [r3, r2]
    cmp r0, #4
    beq follow
    bhi repair_setting
    cbz r0, thirty_seconds
    lsls r0, r0, #1
    bx lr
repair_setting:
    ldrb.w r2, [r1, #0x36]       @ Same volatile re-read as the existing BIN.
    movs r0, #1
    strb r0, [r3, r2]
    movs r0, #2
    bx lr
follow:
    ldrb.w r2, [r1, #0x34]
    ldrb r2, [r3, r2]
    cbnz r2, thirty_seconds
    ldrb.w r2, [r1, #0x72]
    cbnz r2, thirty_seconds
    ldrb r2, [r1, #1]            @ A1 bit 3 cancels STOP in the board's 20 ms callback.
    lsls r2, r2, #28
    bmi thirty_seconds
    ldrb.w r2, [r1, #0xa43]      @ Camera activity (AE3).
    cbnz r2, thirty_seconds
    ldrb.w r2, [r1, #0x788]      @ RF role (828).
    cmp r2, #2
    beq thirty_seconds
    cmp r2, #4
    beq thirty_seconds
    ldrb.w r3, [r1, #0xae3]      @ Optical trigger enable (B83).
    cbz r3, eligible
    ldrb.w r3, [r1, #0xa59]      @ Flash mode (AF9).
    cbnz r2, eligible
    and r3, r3, #3
    cmp r3, #1
    beq thirty_seconds
eligible:
    movs r0, #0
    bx lr
long_timeout:
    movs r0, #120
    bx lr
thirty_seconds:
    movs r0, #1
    bx lr
.ltorg
