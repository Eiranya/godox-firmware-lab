def install_it32_menu_restore(img):
    """Install save/restore hooks for iT32 Gr scroll, focus row, and edit state."""

    save_asm = """
    push {r4-r7, lr}
    sub sp, sp, #4

    ldr r0, =0x20000be3
    ldrb r0, [r0]
    cmp r0, #1
    bne save_done

    ldr r0, =0x20000af9
    ldrb r0, [r0]
    ands r0, r0, #3
    cmp r0, #2
    beq save_done

    ldr r0, =0x200000bc
    ldrb r0, [r0]
    cmp r0, #1
    blo save_done
    cmp r0, #7
    bhi save_done
    cmp r0, #6
    beq save_done

    ldr r0, =0x200019e8
    ldr r4, [r0]
    cmp r4, #0
    beq save_done
    mov r0, r4
    bl 0x0804e4b4
    cmp r0, #0
    beq save_done

    ldr r0, =0x20001058
    ldr r5, [r0]
    cmp r5, #0
    beq save_done

    mov r0, r5
    bl 0x0804854c
    mov r6, r0
    cmp r6, #0
    beq save_done

    mov r0, r4
    bl 0x0804cbe6
    mov r7, r0
    cmp r7, #0
    beq save_done

    movs r3, #0
save_find_loop:
    cmp r3, r7
    bge save_done
    mov r0, r4
    mov r1, r3
    str r3, [sp]
    bl 0x0804cbc0
    ldr r3, [sp]
    cmp r0, r6
    beq save_found
    adds r3, r3, #1
    b save_find_loop

save_found:
    cmp r3, #255
    bgt save_done
    mov r6, r3

    mov r0, r5
    bl 0x08048540
    ands r0, r0, #1
    lsls r0, r0, #1
    orrs r0, r0, #1
    ldr r1, =0x200000bc
    ldrb r1, [r1]
    orr r0, r0, r1, lsl #2
    lsls r7, r0, #24

    lsls r6, r6, #16
    orrs r7, r7, r6

    ldr r0, [r4, #8]
    cmp r0, #0
    beq save_done
    ldrsh r0, [r0, #0x12]
    rsbs r0, r0, #0
    cmp r0, #0
    bge save_y_ok
    movs r0, #0
save_y_ok:
    uxth r0, r0
    orrs r7, r7, r0

    ldr r0, =0x1000ffb8
    str r7, [r0]

save_done:
    add sp, sp, #4
    pop {r4-r7, pc}
    """

    restore_asm = """
    push {r4-r7, lr}
    sub sp, sp, #4
    movs r0, #0
    str r0, [sp]

    ldr r0, =0x1000ffb8
    ldr r6, [r0]
    lsrs r1, r6, #24
    tst r1, #1
    beq restore_done

    ldr r1, =0x20000be3
    ldrb r1, [r1]
    cmp r1, #1
    bne restore_clear

    ldr r1, =0x20000af9
    ldrb r1, [r1]
    ands r1, r1, #3
    cmp r1, #2
    beq restore_clear

    ldr r1, =0x200000bc
    ldrb r1, [r1]
    ubfx r2, r6, #26, #3
    cmp r1, r2
    bne restore_clear

    ldr r1, =0x200019e8
    ldr r4, [r1]
    cmp r4, #0
    beq restore_clear
    mov r0, r4
    bl 0x0804e4b4
    cmp r0, #0
    beq restore_clear

    ldr r1, =0x20001058
    ldr r5, [r1]
    cmp r5, #0
    beq restore_clear

    mov r0, r4
    bl 0x0804cbe6
    ubfx r1, r6, #16, #8
    cmp r1, r0
    bge restore_clear

    mov r0, r4
    bl 0x0804cbc0
    cmp r0, #0
    beq restore_clear
    mov r7, r0

    mov r0, r7
    bl 0x0804842c

    lsrs r1, r6, #25
    ands r1, r1, #1
    mov r0, r5
    bl 0x080486f4

    uxth r1, r6
    mov r0, r4
    movs r2, #0
    bl 0x0804f844
    movs r0, #1
    str r0, [sp]

restore_clear:
    ldr r0, =0x1000ffb8
    movs r1, #0
    str r1, [r0]

restore_done:
    ldr r0, [sp]
    add sp, sp, #4
    pop {r4-r7, pc}
    """

    save_entry = img.inject(save_asm, "it32_gr_save_state")
    restore_entry = img.inject(restore_asm, "it32_gr_restore_state")

    save_hook_asm = f"""
    push {{r0-r4, lr}}
    ldrb r0, [r5, #0x10]
    cmp r0, #1
    bne save_hook_tail
    bl {img.addr(save_entry)}
save_hook_tail:
    pop {{r0-r4, lr}}
    b.w 0x080486f4
    """

    restore_hook_asm = f"""
    push {{r4, lr}}
    bl 0x08036828
    ldrb r1, [r5, #0x10]
    cmp r1, #0
    bne restore_hook_done
    mov r4, r0
    bl {img.addr(restore_entry)}
    mov r0, r4
restore_hook_done:
    pop {{r4, pc}}
    """

    save_hook_off = img.inject(save_hook_asm, "it32_menu_open_save_hook")
    restore_hook_off = img.inject(restore_hook_asm, "it32_menu_close_restore_hook")

    for at, old, dest, purpose in (
        (0x99BA, "#0x80486f4", save_hook_off, "Capture Gr before opening the quick menu"),
        (0x9B1E, "#0x8036828", restore_hook_off, "Restore Gr when closing the quick menu"),
    ):
        instruction = img.instruction(at)
        assert instruction.mnemonic == "bl" and instruction.op_str == old
        img.change(at, img.assemble(at, f"bl {img.addr(dest)}"), purpose)

    return (save_entry, restore_entry)
