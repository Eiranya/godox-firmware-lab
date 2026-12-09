.syntax unified
.cpu cortex-m4
.thumb

/* The tile has already compared its id (r3) against the native focus.
 * Its incoming LR here is opacity 255, not a return address. */
.section .draw_site,"ax",%progbits
.global draw_site
.thumb_func
draw_site:
    b.w choose_frame

/* Shared instruction just after recording a gesture direction.
 * r4 is the pointer id on entry to this move, r0 its new value. */
.section .direction_site,"ax",%progbits
.global direction_site
.thumb_func
direction_site:
    b.w direction_feedback

.section .frame,"ax",%progbits
.thumb_func
choose_frame:
    cmp     r3, #17
    bhs     white
    ldr     r0, =0x1000fce8          /* model.active */
    ldrb    r2, [r0, #1]            /* page */
    cmp     r2, #1
    bne     white
    ldrb    r2, [r0, #4]            /* SET editing */
    cbnz    r2, check_enabled
    ldrb    r2, [r0, #6]            /* touch_down */
    cbz     r2, white
    ldrb    r2, [r0, #9]            /* pointer (row or gesture owner) */
    cmp     r2, r3
    bne     white
check_enabled:
    mov     r0, r3
    bl      slider_mask             /* same read-only membership used to paint the row */
    mov     r1, r5                  /* address of the original area on tile's stack */
    mov.w   ip, #0                  /* callback_required */
    mov.w   lr, #255                /* opacity */
    cbz     r0, white
    movw    r2, #0xffe0             /* bright yellow in native RGB565 */
    b       draw
white:
    movw    r2, #0xffff
draw:
    mov     r0, r4                  /* original draw context */
    b.w     tile_continue           /* radius, fill and both corner masks are native */

.thumb_func
direction_feedback:
    cmp     r4, r0
    beq     dispatch                /* ordinary move or previously claimed direction */
    cmp     r4, #17
    bhs     dispatch
    ldrb    r1, [r7]                /* r7 = &model.page in move_touch */
    cmp     r1, #1
    bne     dispatch
    ldrb    r1, [r7, #2]            /* focus */
    cmp     r1, r4
    bne     dispatch
    push    {r0, r1}                /* preserve direction and 8-byte stack alignment */
    bl      invalidate              /* schedule a redraw as soon as the row loses touch */
    pop     {r0, r1}
dispatch:
    sub.w   r1, r0, #23             /* displaced instruction, immediately before CMP/TBB */
    b.w     direction_continue
    .ltorg
