"""Paint receiver group pickers using each flash's native address palette."""


def paint_group_picker(popup_slot, child, background, border, border_width, text):
    # At the original paint loop, r0 points to the RGB565 palette and r5
    # holds the active wireless address. The popup widgets use A–F then 0–9.
    return f"""
        mov sb, r0
        mov r7, r5
        movs r4, #0
    next_tile:
        ldr.w r0, [r8,#{popup_slot:#x}]
        cmp r0, #0
        beq paint_done
        adds r1, r4, #2
        bl {child}
        cmp r0, #0
        beq paint_done
        mov r6, r0
        cmp r4, #6
        ite lo
        addlo.w r5, r4, #10
        subhs.w r5, r4, #6
        ldrh.w sl, [sb,r5,lsl #1]
        cmp r5, r7
        beq set_background
        @ Shift the three RGB565 components separately to half brightness.
        movw r1, #0x7bef
        and.w sl, r1, sl, lsr #1
    set_background:
        mov r0, r6
        mov r1, sl
        movs r2, #0
        bl {background}
        mov r0, r6
        mov r1, sl
        movs r2, #1
        bl {background}
        mov r0, r6
        movs r2, #0
        movs r1, #0
        cmp r5, r7
        bne set_border_width
        movw r1, #0xffff
        bl {border}
        mov r0, r6
        movs r2, #0
        movs r1, #2
    set_border_width:
        bl {border_width}
        mov r0, r6
        movs r1, #0
        bl {child}
        movw r1, #0xffff
        cmp r5, r7
        bne set_text
        @ The saturated C and 2 tiles need white text. Other selected
        @ colors have higher contrast with black text.
        cmp r5, #2
        beq set_text
        cmp r5, #12
        it ne
        movne r1, #0
    set_text:
        movs r2, #0
        bl {text}
        adds r4, #1
        cmp r4, #16
        blo next_tile
    paint_done:
        pop.w {{r4-r10,pc}}
    """
