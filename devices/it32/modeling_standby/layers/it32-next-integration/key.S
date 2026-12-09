.syntax unified
.thumb
.cpu cortex-m4
.section .text.geometry,"ax",%progbits
.global bounds
.thumb_func
bounds:
    ldr r2, =0x1000fce9
    ldrb r2, [r2]
    cbnz r2, level_rect
    cmp r1, #17
    bgt footer_rect
    b.w link_cell
footer_rect:
    subs r1, #18
    ldr r2, =0x0808cb94
    add r2, r2, r1, lsl #1
    ldrh r1, [r2]
    strh r1, [r0]
    ldrh r1, [r2,#2]
    subs r1, #3
    strh r1, [r0,#4]
    movs r2, #132
    movs r3, #169
    b put_y
level_rect:
    cmp r1, #16
    bgt header_rect
    movs r2, #10
    sdiv r3, r1, r2
    mls r1, r3, r2, r1        @ cell on this half
    movs r2, #5
    sdiv r3, r1, r2
    mls r1, r3, r2, r1        @ row
    movs r2, #160
    muls r3, r2, r3            @ x
    movs r2, #28
    muls r2, r1, r2
    adds r2, #32               @ y
    b grid_x
header_rect:
    cmp r1, #21
    ite eq
    moveq r3, #0
    movne r3, #160
    movs r2, #0
grid_x:
    strh r3, [r0]
    adds r3, #159
    strh r3, [r0,#4]
    adds r3, r2, #27
    cmp r2, #0                 @ grid y = 32 + 28*r never equals zero
    it eq
    moveq r3, #30
put_y:
    strh r2, [r0,#2]
    strh r3, [r0,#6]
    bx lr
.ltorg
// The footer uses the same edge table as bounds().
footer:
    cmp r1, #169
    bhi miss
    ldr r2, =0x0808cb94
    movs r3, #18
    cmp r0, #2
    blo miss
next_edge:
    ldrh r1, [r2, #2]!
    cmp r0, r1
    blo footer_hit
    adds r3, #1
    b next_edge                 @ caller checked x < 320
footer_hit:
    subs r1, #3
    cmp r0, r1
    bhi miss
    mov r0, r3
    bx lr
.ltorg
.section .text.key,"ax",%progbits
.global key_at
.thumb_func
key_at:
    cmp.w r0, #320
    bhs miss
    ldr r2, =0x1000fce9
    ldrb r3, [r2]
    cbz r3, home
    cmp r1, #30
    bls header
    subs r1, #32
    cmp r1, #140               @ old rectangle includes y=170 and 171
    bhs miss
    movs r3, #28
    udiv r1, r1, r3
    cmp r0, #160
    it hs
    addhs r1, #5
    ldrb r0, [r2, #1]
    movs r3, #10
    mla r0, r0, r3, r1
    cmp r0, #17
    blo done
miss:
    movs r0, #255
    bx lr
header:
    cmp r0, #160
    movs r0, #21
    it hs
    addhs r0, #1
    bx lr
home:
    cmp r1, #132
    bhs footer
    subs r0, #2
    subs r1, #4
    cmp.w r0, #312
    bhs miss
    cmp r1, #126
    bhs miss
    movs r2, #52
    udiv r3, r0, r2
    mls r0, r3, r2, r0
    cmp r0, #50
    bhs miss
    movs r2, #42
    udiv r0, r1, r2
    mls r1, r0, r2, r1
    cmp r1, #40
    bhs miss
    movs r2, #6
    mla r0, r0, r2, r3
done:
    bx lr
.ltorg
