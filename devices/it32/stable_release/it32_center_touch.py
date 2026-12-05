"""Filter center touches on the native and extended iT32 sliders.

The binder takes the slider in r0 and the native row index (0–3) or the
extension sentinel (0xff) in r1. Both use the same gesture classifier.
The native path calls its mode adapter, while extended sliders expose the
matched short tap through the eligibility function (slider r0, boolean r0).
"""

LV_OBJ_CLEAR_FLAG = 0x0804C0BE
LV_OBJ_ADD_EVENT_CB = 0x0804B6F0
LV_INDEV_GET_ACT = 0x080494CC
LV_INDEV_GET_POINT = 0x08049500


def _build_event_cb_asm(mode_callback_abs):
    """Build Thumb-2 assembly for the LV_EVENT_ALL center-touch filter.

    State is stored in slider->user_data at [obj, #0x10]:
      bit 0: pressed in center (96 <= x <= 267)
      bit 1: dragged (>=5px) or press_lost / value_changed
      bit 2: eligible short-click
      bit 3: gesture bubbling temporarily disabled
      bit 4: horizontal adjustment recognized
      bit 5: scroll_chain_ver temporarily disabled
      bits 8..19: start_x (12-bit)
      bits 20..31: start_y (12-bit)
    """
    return f"""
    push {{r4, r5, r6, lr}}
    sub sp, #8
    mov r4, r0
    ldrb r5, [r4, #8]
    bic r5, r5, #0x80
    ldr r6, [r4, #4]

    cmp r5, #1
    beq .L_pressed
    cmp r5, #2
    beq .L_pressing
    cmp r5, #3
    beq .L_press_lost
    cmp r5, #8
    beq .L_released
    cmp r5, #0x1c
    beq .L_invalidate
    cmp r5, #4
    beq .L_short_clicked
    b .L_done

.L_pressed:
    ldr r5, [r6,#0x10]
    bl .L_restore_bubble
    movs r0, #0
    str r0, [r6, #0x10]
    bl 0x{LV_INDEV_GET_ACT:08x}
    cmp r0, #0
    beq .L_done
    mov r1, sp
    bl 0x{LV_INDEV_GET_POINT:08x}
    ldrsh r2, [sp, #0]
    ldrsh r3, [sp, #2]
    cmp r2, #96
    blt .L_done
    cmp r2, #268
    bge .L_done
    ubfx r2, r2, #0, #12
    ubfx r3, r3, #0, #12
    lsls r2, r2, #8
    lsls r3, r3, #20
    orrs r2, r2, r3
    orrs r2, r2, #1
    str r2, [r6, #0x10]
    b .L_done

.L_pressing:
    ldr r5, [r6, #0x10]
    tst r5, #1
    beq .L_done
    tst r5, #0x12
    bne .L_done
    bl 0x{LV_INDEV_GET_ACT:08x}
    cmp r0, #0
    beq .L_mark_drag
    mov r1, sp
    bl 0x{LV_INDEV_GET_POINT:08x}
    ldrsh r2, [sp, #0]
    ldrsh r3, [sp, #2]
    ubfx r0, r5, #8, #12
    ubfx r1, r5, #20, #12
    subs r2, r2, r0
    it mi
    rsbmi r2, r2, #0
    subs r3, r3, r1
    it mi
    rsbmi r3, r3, #0
    cmp r3, #5
    blo .L_check_horiz
    adds r0, r3, #2
    cmp r2, r0
    bls .L_mark_drag
.L_check_horiz:
    cmp r2, #8
    blo .L_done
    adds r0, r3, #4
    cmp r2, r0
    blo .L_done
    orr r5, r5, #0x12
    ldr r0, [r4, #12]
    cmp r0, #0xff
    beq .L_keep_drag_focus
    ldr r0, [r6, #4]
    bl 0x0804842c
.L_keep_drag_focus:
    mov r0, r6
    mov.w r1, #0x8000
    bl 0x0804dd00
    cbz r0, .L_check_scroll_chain
    mov r0, r6
    mov.w r1, #0x8000
    bl 0x0804c0be
    orr r5, r5, #8
.L_check_scroll_chain:
    mov r0, r6
    mov.w r1, #0x200
    bl 0x0804dd00
    cbz r0, .L_store_done
    mov r0, r6
    mov.w r1, #0x200
    bl 0x0804c0be
    orr r5, r5, #0x20
    b .L_store_done
.L_mark_drag:
    orr r5, r5, #2
    b .L_store_done

.L_press_lost:
    ldr r5, [r6, #0x10]
    bl .L_restore_bubble
    b .L_press_invalidate
.L_released:
    ldr r5, [r6, #0x10]
    bl .L_restore_bubble
    b .L_store_done
.L_invalidate:
    ldr r5, [r6, #0x10]
.L_press_invalidate:
    orr r5, r5, #2
    bic r5, r5, #4
    b .L_store_done

.L_short_clicked:
    ldr r5, [r6, #0x10]
    bic r5, r5, #4
    and r0, r5, #3
    cmp r0, #1
    bne .L_store_done
    bl 0x{LV_INDEV_GET_ACT:08x}
    cmp r0, #0
    beq .L_store_done
    mov r1, sp
    bl 0x{LV_INDEV_GET_POINT:08x}
    ldrsh r2, [sp, #0]
    ldrsh r3, [sp, #2]
    cmp r2, #96
    blt .L_store_done
    cmp r2, #268
    bge .L_store_done
    ubfx r0, r5, #8, #12
    ubfx r1, r5, #20, #12
    subs r2, r2, r0
    bpl .L_sc_dx_pos
    rsbs r2, r2, #0
.L_sc_dx_pos:
    cmp r2, #5
    bge .L_sc_dragged
    subs r3, r3, r1
    bpl .L_sc_dy_pos
    rsbs r3, r3, #0
.L_sc_dy_pos:
    cmp r3, #5
    bge .L_sc_dragged
    orr r5, r5, #4
    str r5, [r6, #0x10]
    ldr r0, [r4, #12]
    cmp r0, #0xff
    beq .L_done
    ldr r3, =0x{mode_callback_abs:08x}
    mov r0, r4
    add sp, #8
    pop {{r4, r5, r6, lr}}
    bx r3
.L_sc_dragged:
    orr r5, r5, #2
.L_store_done:
    str r5, [r6, #0x10]
.L_done:
    add sp, #8
    pop {{r4, r5, r6, pc}}

.L_restore_bubble:
    movs r1, #0
    tst r5, #8
    it ne
    orrne r1, r1, #0x8000
    tst r5, #0x20
    it ne
    orrne r1, r1, #0x200
    cbz r1, .L_restore_ret
    bic r5, r5, #0x28
    mov r0, r6
    b.w 0x0804b792
.L_restore_ret:
    bx lr
"""


def install_it32_center_touch(img, mode_callback):
    """Inject center-touch gesture filter and slider binders into img."""
    mode_callback_abs = img.base + mode_callback + 1

    event_cb = img.inject(
        _build_event_cb_asm(mode_callback_abs),
        "Filter center touches on all slider widgets",
    )

    bind_center = img.inject(
        f"""
        push {{r4, r5, r6, lr}}
        mov r4, r0
        mov r5, r1
        movs r1, #4
        bl 0x{LV_OBJ_CLEAR_FLAG:08x}
        mov r0, r4
        ldr r1, =0x{img.base + event_cb + 1:08x}
        movs r2, #0
        mov r3, r5
        bl 0x{LV_OBJ_ADD_EVENT_CB:08x}
        pop {{r4, r5, r6, pc}}
        """,
        "Bind the common slider touch handler",
    )

    eligible_off = img.inject(
        """
        ldr r0, [r0, #0x10]
        ubfx r0, r0, #2, #1
        bx lr
        """,
        "it32_center_touch_eligible",
    )
    # The stock Gr driver explicitly focuses the slider's row on PRESS,
    # even with CLICK_FOCUSABLE cleared. Leave that focus to short release
    # for center taps while preserving the other stock press actions.
    defer_press_focus = img.inject("""
        ldr r1, =0x20000be3
        ldrb r1, [r1]
        cmp r1, #1
        bne stock_focus
        ldr r1, =0x20000af9
        ldrb r1, [r1]
        ands r1, r1, #3
        cmp r1, #2
        beq stock_focus
        ldr.w r1, [sl,#0x10]
        tst r1, #1
        it ne
        bxne lr
    stock_focus:
        b.w 0x0804842c
    """, "Defer native Gr center focus until short release")
    press_focus = 0x19DFC
    assert img.instruction(press_focus).op_str == "#0x804842c"
    img.change(press_focus, img.assemble(press_focus, f"bl {img.addr(defer_press_focus)}"),
               "Prevent native Gr slider presses from changing the selected row")

    return bind_center, eligible_off


def install_gr_vertical_scroll_threshold(img):
    """Lower LVGL scroll_limit from 10px to 4px for clear vertical swipes in Gr list."""
    hook_off = 0x266CC  # 0x080326CC from base 0x0800C000
    ins0 = img.instruction(hook_off)
    ins1 = img.instruction(hook_off + 2)
    assert ins0.mnemonic == "ldrb" and ins0.op_str == "r0, [r0, #0x18]"
    assert ins1.mnemonic == "str" and ins1.op_str == "r0, [sp, #0x14]"

    helper = img.inject(
        """
        ldrb r0, [r0, #0x18]
        push {r1, r2, r3, lr}
        cmp r0, #4
        bls .L_done

        ldrsh r1, [r4, #0x18]
        ldrsh r2, [r4, #0x14]
        adds r1, r1, r2
        cmp r1, #0
        it lt
        rsblt r1, r1, #0

        ldrsh r2, [r4, #0x1a]
        ldrsh r3, [r4, #0x16]
        adds r2, r2, r3
        cmp r2, #0
        it lt
        rsblt r2, r2, #0

        adds r1, r1, #2
        cmp r2, r1
        blo .L_done

        ldr r1, =0x20000be3
        ldrb r1, [r1]
        cmp r1, #1
        bne .L_done
        ldr r1, =0x20000af9
        ldrb r1, [r1]
        ands r1, r1, #3
        cmp r1, #2
        beq .L_done

        ldr r1, =0x200019e8
        ldr r1, [r1]
        cmp r1, #0
        beq .L_done
        ldr r2, [r4, #0x24]
    .L_walk:
        cmp r2, #0
        beq .L_done
        cmp r2, r1
        beq .L_use_5
        ldr r2, [r2, #4]
        b .L_walk
    .L_use_5:
        movs r0, #4
    .L_done:
        pop {r1, r2, r3, lr}
        str r0, [sp, #0x14]
        b.w 0x080326d0
        """,
        "Lower Gr list vertical scroll_limit to 4px",
    )
    img.change(
        hook_off,
        img.assemble(hook_off, f"b.w {img.addr(helper)}"),
        "Hook LVGL scroll_limit for clear vertical swipes in Gr list",
    )
    install_gr_vertical_scroll_fling(img)


def install_gr_vertical_scroll_fling(img):
    """Scale Gr vertical drag by ~20% and enable smooth bounded fling."""
    live_hook_off = 0x26A58   # 0x08032A58: bl #0x803b4d4 (elastic_diff)
    snap_hook_off = 0x26C7E   # 0x08032C7E: bl #0x804d12e (get_snap_y)
    kick_hook_off = 0x33A1A   # 0x0803FA1A: str.w sb, [r4, #0x24]

    live_ins = img.instruction(live_hook_off)
    assert live_ins.size == 4 and live_ins.mnemonic == "bl" and live_ins.op_str == "#0x803b4d4"

    snap_ins = img.instruction(snap_hook_off)
    assert snap_ins.size == 4 and snap_ins.mnemonic == "bl" and snap_ins.op_str == "#0x804d12e"

    kick_ins = img.instruction(kick_hook_off)
    assert kick_ins.size == 4 and kick_ins.mnemonic in ("str", "str.w") and kick_ins.op_str == "sb, [r4, #0x24]"

    is_gr_root = img.inject(
        """
        ldr r12, =0x20000be3
        ldrb r12, [r12]
        cmp r12, #1
        bne .L_not_gr
        ldr r12, =0x20000af9
        ldrb r12, [r12]
        ands r12, r12, #3
        cmp r12, #2
        beq .L_not_gr_ne
        ldr r12, =0x200019e8
        ldr r12, [r12]
        cmp r12, #0
        beq .L_not_gr_ne
        cmp r0, r12
        bx lr
    .L_not_gr_ne:
        movs r12, #1
        cmp r12, #0
    .L_not_gr:
        bx lr
        """,
        "Check if r0 is Gr root in active Gr list scene",
    )

    live_helper = img.inject(
        f"""
        push {{r5, r6, lr}}
        bl {img.addr(is_gr_root)}
        bne .L_live_tail
        ldrsh r5, [r4, #6]
        subs r6, r5, r1
        movs r12, #77
        mul r5, r5, r12
        mul r6, r6, r12
        asr r5, r5, #6
        asr r6, r6, #6
        subs r1, r5, r6
    .L_live_tail:
        pop {{r5, r6, lr}}
        b.w 0x0803b4d4
        """,
        "Scale live vertical Gr drag displacement by ~30%",
    )
    img.change(
        live_hook_off,
        img.assemble(live_hook_off, f"bl {img.addr(live_helper)}"),
        "Hook LVGL live vertical elastic_diff for Gr root",
    )

    snap_helper = img.inject(
        f"""
        push {{lr}}
        bl {img.addr(is_gr_root)}
        bne .L_snap_stock
        movs r0, #0
        pop {{pc}}
    .L_snap_stock:
        pop {{lr}}
        b.w 0x0804d12e
        """,
        "Bypass vertical snap during native throw for Gr root",
    )
    img.change(
        snap_hook_off,
        img.assemble(snap_hook_off, f"bl {img.addr(snap_helper)}"),
        "Hook LVGL throw get_snap_y for Gr root",
    )

    kick_helper = img.inject(
        f"""
        str.w r9, [r4, #0x24]
        push {{r0, r1, r2, lr}}
        ldrb r0, [r4, #0x40]
        and r0, r0, #0x0f
        cmp r0, #0x0c
        bne .L_kick_done
        mov r0, r8
        bl {img.addr(is_gr_root)}
        bne .L_kick_done
        ldrsh r0, [r4, #0x1e]
        cmp r0, #0
        beq .L_kick_done
        mov r1, r0
        cmp r1, #0
        it lt
        rsblt r1, r1, #0
        cmp r1, #5
        blt .L_kick_done
        movs r2, #77
        mul r1, r1, r2
        lsrs r1, r1, #6
        cmp r1, #28
        it gt
        movgt r1, #28
        cmp r0, #0
        it lt
        rsblt r1, r1, #0
        strh r1, [r4, #0x1e]
    .L_kick_done:
        pop {{r0, r1, r2, pc}}
        """,
        "Boost fast vertical release velocity by ~20% (capped at 28) for Gr root",
    )
    img.change(
        kick_hook_off,
        img.assemble(kick_hook_off, f"bl {img.addr(kick_helper)}"),
        "Hook LVGL release throw velocity for Gr root",
    )

    elastic_snap_off = 0x2F4F4  # 0x0803B4F4: bl #0x804d12e (get_snap_y in elastic_diff)
    elastic_snap_ins = img.instruction(elastic_snap_off)
    assert elastic_snap_ins.size == 4 and elastic_snap_ins.mnemonic == "bl" and elastic_snap_ins.op_str == "#0x804d12e"
    img.change(
        elastic_snap_off,
        img.assemble(elastic_snap_off, f"bl {img.addr(snap_helper)}"),
        "Route elastic_diff get_snap_y through Gr root snap bypass",
    )

    for snap_delay_off, snap_delay_desc in (
        (0x18564, "Change initial Gr row snap timer delay from 350ms to 600ms"),  # 0x08024564
        (0x19692, "Change rearmed Gr row snap timer delay from 350ms to 600ms"),  # 0x08025692
    ):
        snap_delay_ins = img.instruction(snap_delay_off)
        assert (
            snap_delay_ins.size == 4
            and snap_delay_ins.mnemonic in ("mov", "mov.w")
            and snap_delay_ins.op_str == "r1, #0x15e"
        )
        img.change(
            snap_delay_off,
            img.assemble(snap_delay_off, "mov.w r1, #0x258"),
            snap_delay_desc,
        )

    press_focus_helper = img.inject(
        f"""
        push {{r4, lr}}
        mov r4, r0
        cbz r0, .L_pf_stock
        ldr r0, [r0, #4]
        cbz r0, .L_pf_stock
        bl {img.addr(is_gr_root)}
        beq .L_pf_skip
    .L_pf_stock:
        mov r0, r4
        pop {{r4, lr}}
        b.w 0x0804842c
    .L_pf_skip:
        pop {{r4, pc}}
        """,
        "Skip press auto-focus for direct children of Gr root",
    )
    for pf_off in (0x3362E, 0x336E2):  # 0x0803F62E, 0x0803F6E2: bl #0x804842c
        pf_ins = img.instruction(pf_off)
        assert pf_ins.size == 4 and pf_ins.mnemonic == "bl" and pf_ins.op_str == "#0x804842c"
        img.change(
            pf_off,
            img.assemble(pf_off, f"bl {img.addr(press_focus_helper)}"),
            "Skip press auto-focus for direct children of Gr root",
        )

    short_click_off = 0x33AF0  # 0x0803FAF0: bl #0x80478e0 (SHORT_CLICKED signal)
    sc_ins = img.instruction(short_click_off)
    assert sc_ins.size == 4 and sc_ins.mnemonic == "bl" and sc_ins.op_str == "#0x80478e0"
    short_click_helper = img.inject(
        f"""
        push {{r0, r1, r2, lr}}
        cbz r0, .L_sc_tail
        ldr r1, [r0, #0x1c]
        tst r1, #4
        beq .L_sc_tail
        ldr r0, [r0, #4]
        cbz r0, .L_sc_tail
        bl {img.addr(is_gr_root)}
        bne .L_sc_tail
        ldr r0, [sp, #0]
        bl 0x0804842c
    .L_sc_tail:
        pop {{r0, r1, r2, lr}}
        b.w 0x080478e0
        """,
        "Defer Gr root direct-child focus until SHORT_CLICKED",
    )
    img.change(
        short_click_off,
        img.assemble(short_click_off, f"bl {img.addr(short_click_helper)}"),
        "Defer Gr root direct-child focus until SHORT_CLICKED",
    )

    fling_scroll_off = 0x26D4A  # 0x08032D4A: bl #0x804f51c (lv_obj_scroll_by)
    fling_scroll_ins = img.instruction(fling_scroll_off)
    assert fling_scroll_ins.size == 4 and fling_scroll_ins.mnemonic == "bl" and fling_scroll_ins.op_str == "#0x804f51c"
    fling_scroll_helper = img.inject(
        f"""
        push {{lr}}
        bl {img.addr(is_gr_root)}
        pop {{lr}}
        beq .L_fling_raw
        b.w 0x0804f51c
    .L_fling_raw:
        b.w 0x080331b0
        """,
        "Use _lv_obj_scroll_by_raw for Gr root vertical fling ticks",
    )
    img.change(
        fling_scroll_off,
        img.assemble(fling_scroll_off, f"bl {img.addr(fling_scroll_helper)}"),
        "Skip redundant SCROLL_BEGIN/END and anim cancel on Gr root fling ticks",
    )
    install_gr_wide_horizontal_edit(img)
    install_gr_bar_highlight_and_timer_safety(img)


def install_gr_wide_horizontal_edit(img):
    """Allow horizontal drag anywhere in Gr list body when yellow edit focus is active."""
    pressing_off = 0x33770     # 0x0803F770: bl #0x80478e0
    press_lock_off = 0x334E6   # 0x0803F4E6: bl #0x804dd00
    release_off = 0x339EC      # 0x0803F9EC: cmp.w r8, #0
    native_press_off = 0x19DEE  # 0x08025DEE: bl #0x802c684
    native_release_off = 0x19E28  # 0x08025E28: bl #0x802c684

    pressing_ins = img.instruction(pressing_off)
    assert pressing_ins.size == 4 and pressing_ins.mnemonic == "bl" and pressing_ins.op_str == "#0x80478e0"

    press_lock_ins = img.instruction(press_lock_off)
    assert press_lock_ins.size == 4 and press_lock_ins.mnemonic == "bl" and press_lock_ins.op_str == "#0x804dd00"

    release_ins = img.instruction(release_off)
    assert release_ins.size == 4 and release_ins.mnemonic in ("cmp", "cmp.w") and release_ins.op_str == "r8, #0"

    native_press_ins = img.instruction(native_press_off)
    assert native_press_ins.size == 4 and native_press_ins.mnemonic == "bl" and native_press_ins.op_str == "#0x802c684"

    adjust_power = img.inject(
        """
        push {r4, r5, lr}
        mov r4, r0
        mov r5, r1
        ldr r2, =0x200019ec
        movs r3, #0
    .L_adj_native_loop:
        ldr r0, [r2, r3, lsl #2]
        cmp r0, r4
        beq .L_adj_native_hit
        adds r3, #1
        cmp r3, #4
        blo .L_adj_native_loop
        ldr r0, =0x20001058
        ldr r0, [r0]
        mov r1, r5
        pop {r4, r5, lr}
        b.w 0x080486b6
    .L_adj_native_hit:
        ldr r0, =0x20000aea
        strb r3, [r0]
        ldr r4, =0x20000b1a
        ldrb r2, [r4]
        push {r2}
        movs r0, #0x11
        strb r0, [r4]
        cmp r5, #19
        beq .L_adj_darker
        bl 0x0801d860
        b .L_adj_restore
    .L_adj_darker:
        bl 0x0801493c
    .L_adj_restore:
        pop {r2}
        strb r2, [r4]
        pop {r4, r5, pc}
        """,
        "Adjust focused Gr row power via native rotary or extended group key",
    )

    pressing_helper = img.inject(
        f"""
        push {{r0, r1, r2, r3, r5, r6, r7, lr}}
        ldr r0, [r4, #0x2c]
        cmp r0, #0
        bne .L_pr_stock
        ldrb r0, [r4, #0x41]
        tst r0, #0x80
        bne .L_pr_scope

        @ Reject taps and clear vertical strokes before calling LVGL.
        ldrsh r7, [r4, #0x18]
        ldrsh r0, [r4, #0x14]
        adds r7, r7, r0
        mov r2, r7
        cmp r2, #0
        it lt
        rsblt r2, r2, #0
        cmp r2, #6
        blt .L_pr_stock
        ldrsh r0, [r4, #0x1a]
        ldrsh r1, [r4, #0x16]
        adds r0, r0, r1
        it mi
        rsbmi r0, r0, #0
        adds r0, #4
        cmp r2, r0
        blt .L_pr_stock
    .L_pr_scope:
        ldr r0, =0x20000be3
        ldrb r0, [r0]
        cmp r0, #1
        bne .L_pr_stock
        ldr r0, =0x20000af9
        ldrb r0, [r0]
        ands r0, r0, #3
        cmp r0, #2
        beq .L_pr_stock
        ldr r0, =0x20000db4
        ldrb r0, [r0]
        cmp r0, #0
        bne .L_pr_stock
        ldr r0, =0x20000bde
        ldrb r0, [r0]
        cmp r0, #0
        bne .L_pr_stock

        ldr r5, =0x200019e8
        ldr r5, [r5]
        cmp r5, #0
        beq .L_pr_stock

        ldr r0, =0x20001058
        ldr r6, [r0]
        cmp r6, #0
        beq .L_pr_stock
        mov r0, r6
        bl 0x08048540
        cmp r0, #0
        beq .L_pr_stock
        mov r0, r6
        bl 0x0804854c
        mov r6, r0
        cmp r6, #0
        beq .L_pr_stock
        ldr r0, [r6, #4]
        cmp r0, r5
        bne .L_pr_stock

        ldrb r0, [r4, #0x41]
        tst r0, #0x80
        beq .L_pr_try_claim

        ldr r0, [r4, #0x34]
        cmp r0, r6
        bne .L_pr_swallow
        ldrsh r0, [r4, #4]
        ldrsh r1, [r4, #0x38]
        subs r2, r0, r1
        cmp r2, #7
        bge .L_pr_step_right
        cmn r2, #7
        ble .L_pr_step_left
        b .L_pr_swallow
    .L_pr_step_right:
        strh r0, [r4, #0x38]
        mov r0, r6
        movs r1, #20
        bl {img.addr(adjust_power)}
        b .L_pr_swallow
    .L_pr_step_left:
        strh r0, [r4, #0x38]
        mov r0, r6
        movs r1, #19
        bl {img.addr(adjust_power)}
        b .L_pr_swallow

    .L_pr_try_claim:
        mov r0, r7
        ldr r1, [sp, #0]
    .L_pr_walk:
        cmp r1, r5
        beq .L_pr_found_row
        cmp r1, #0
        beq .L_pr_stock
        ldr r2, [r1, #4]
        cmp r2, r5
        beq .L_pr_found_row
        mov r1, r2
        b .L_pr_walk

    .L_pr_found_row:
        ldrsh r2, [r4, #4]
        cmp r1, r6
        bne .L_pr_claim
        subs r3, r2, r0
        cmp r3, #96
        blt .L_pr_claim
        cmp r3, #268
        blt .L_pr_stock

    .L_pr_claim:
        ldrb r3, [r4, #0x41]
        orr r3, r3, #0x80
        strb r3, [r4, #0x41]
        str r6, [r4, #0x34]
        strh r2, [r4, #0x38]
        cmp r0, #0
        ite gt
        movgt r1, #20
        movle r1, #19
        mov r0, r6
        bl {img.addr(adjust_power)}

    .L_pr_swallow:
        pop {{r0, r1, r2, r3, r5, r6, r7, lr}}
        b.w 0x0803f93c

    .L_pr_stock:
        ldrb r0, [r4, #0x41]
        tst r0, #0x80
        bne .L_pr_swallow
        pop {{r0, r1, r2, r3, r5, r6, r7, lr}}
        bl 0x080478e0
        b.w 0x0803f774
        """,
        "Claim wide horizontal drag in Gr list when yellow edit focus is active",
    )
    img.change(
        pressing_off,
        img.assemble(pressing_off, f"b.w {img.addr(pressing_helper)}"),
        "Hook LV_EVENT_PRESSING for wide horizontal edit in Gr list",
    )

    press_lock_helper = img.inject(
        """
        ldrb r12, [r4, #0x41]
        tst r12, #0x80
        beq .L_pl_stock
        movs r0, #1
        bx lr
    .L_pl_stock:
        b.w 0x0804dd00
        """,
        "Treat wide horizontal edit as press-locked",
    )
    img.change(
        press_lock_off,
        img.assemble(press_lock_off, f"bl {img.addr(press_lock_helper)}"),
        "Prevent pointer retargeting during claimed wide horizontal edit",
    )

    release_helper = img.inject(
        """
        ldrb r12, [r4, #0x41]
        tst r12, #0x80
        beq .L_rel_stock
        bic r12, r12, #0x80
        strb r12, [r4, #0x41]
        b.w 0x0803fa1a
    .L_rel_stock:
        cmp.w r8, #0
        b.w 0x0803f9f0
        """,
        "Clear wide horizontal edit flag on release without click/scroll",
    )
    img.change(
        release_off,
        img.assemble(release_off, f"b.w {img.addr(release_helper)}"),
        "Skip click/scroll cleanup after claimed wide horizontal edit",
    )

    native_press_helper = img.inject(
        """
        push {lr}
        ldr r0, =0x20000be3
        ldrb r0, [r0]
        cmp r0, #1
        bne .L_np_stock
        ldr r0, =0x20000af9
        ldrb r0, [r0]
        ands r0, r0, #3
        cmp r0, #2
        beq .L_np_stock
        ldr r0, =0x20001058
        ldr r0, [r0]
        cbz r0, .L_np_stock
        bl 0x08048540
        cbz r0, .L_np_stock
        bl 0x080494cc
        cbz r0, .L_np_stock
        ldr r0, [r0]
        cbz r0, .L_np_stock
        ldrb r0, [r0]
        cmp r0, #1
        beq .L_np_skip
    .L_np_stock:
        pop {lr}
        b.w 0x0802c684
    .L_np_skip:
        pop {pc}
        """,
        "Skip native row press reset when pointer presses while Gr edit is active",
    )
    img.change(
        native_press_off,
        img.assemble(native_press_off, f"bl {img.addr(native_press_helper)}"),
        "Preserve yellow edit focus on native row pointer press",
    )

    native_release_ins = img.instruction(native_release_off)
    assert native_release_ins.size == 4 and native_release_ins.mnemonic == "bl"
    assert native_release_ins.op_str == "#0x802c684"
    native_release_helper = img.inject(
        """
        push {r0, lr}
        bl 0x080494cc
        cbz r0, .L_nr_stock
        ldrb r0, [r0, #0x45]
        tst r0, #0x80
        bne .L_nr_keep_edit
    .L_nr_stock:
        pop {r0, lr}
        b.w 0x0802c684
    .L_nr_keep_edit:
        pop {r0, pc}
        """,
        "Keep yellow focus when the source slider releases during a wide power drag",
    )
    img.change(
        native_release_off,
        img.assemble(native_release_off, f"bl {img.addr(native_release_helper)}"),
        "Skip native release defocus for a claimed Gr power drag",
    )


def install_gr_bar_highlight_and_timer_safety(img):
    """Sync native M/A/B/C progress-bar orange highlight with LVGL edit focus and guard 600ms snap timer."""
    focus_sites = (
        0x3C730,  # 0x08048730: lv_group_set_editing FOCUSED on current row
        0x3C474,  # 0x08048474: lv_group_focus_obj exiting edit FOCUSED on old row
        0x3C4B0,  # 0x080484B0: lv_group_focus_obj DEFOCUSED
        0x3C4E4,  # 0x080484E4: lv_group_focus_obj FOCUSED on new row
    )
    for off in focus_sites:
        ins = img.instruction(off)
        assert ins.size == 4 and ins.mnemonic == "bl" and ins.op_str == "#0x80478e0"

    focus_highlight_helper = img.inject(
        """
        push {r0, r1, r4, r5, r6, lr}
        bl 0x080478e0
        mov r5, r0
        cmp r5, #1
        bne .L_fh_ret
        ldr r0, =0x20001058
        ldr r0, [r0]
        cmp r0, r4
        bne .L_fh_ret
        ldr r1, =0x20000be3
        ldrb r1, [r1]
        cmp r1, #1
        bne .L_fh_ret
        ldr r1, =0x20000af9
        ldrb r1, [r1]
        ands r1, r1, #3
        cmp r1, #2
        beq .L_fh_ret
        ldr r2, [sp, #0]
        ldr r3, =0x200019ec
        movs r6, #0
    .L_fh_loop:
        ldr r1, [r3, r6, lsl #2]
        cmp r1, r2
        beq .L_fh_found
        adds r6, r6, #1
        cmp r6, #4
        blo .L_fh_loop
        b .L_fh_ret
    .L_fh_found:
        movs r1, #28
        mul r6, r6, r1
        ldr r3, =0x20001a50
        ldr r4, [r3, r6]
        cbz r4, .L_fh_ret
        ldr r1, [sp, #4]
        cmp r1, #14
        bne .L_fh_grey
        bl 0x08048540
        cbz r0, .L_fh_grey
        movw r6, #0xfce1
        b .L_fh_apply
    .L_fh_grey:
        movw r6, #0x2945
    .L_fh_apply:
        mov r0, r4
        mov.w r1, #0x20000
        movs r2, #0x20
        bl 0x0804d950
        uxth r0, r0
        cmp r0, r6
        beq .L_fh_ret
        mov r0, r4
        mov r1, r6
        mov.w r2, #0x20000
        bl 0x0804fdc8
    .L_fh_ret:
        mov r0, r5
        add sp, #8
        pop {r4, r5, r6, pc}
        """,
        "Sync native M/A/B/C bar orange/grey highlight on LVGL group focus/edit events",
    )
    for off in focus_sites:
        img.change(
            off,
            img.assemble(off, f"bl {img.addr(focus_highlight_helper)}"),
            "Update native M/A/B/C bar highlight on LVGL group focus/edit dispatch",
        )

    scroll_begin_bar_off = 0x18536  # 0x08024536: bl #0x804fdc8
    sb_ins = img.instruction(scroll_begin_bar_off)
    assert sb_ins.size == 4 and sb_ins.mnemonic == "bl" and sb_ins.op_str == "#0x804fdc8"
    scroll_begin_bar_helper = img.inject(
        """
        push {r0, r1, r2, r3, r5, lr}
        ldr r3, =0x20000be3
        ldrb r3, [r3]
        cmp r3, #1
        bne .L_sb_apply
        ldr r3, =0x20000af9
        ldrb r3, [r3]
        ands r3, r3, #3
        cmp r3, #2
        beq .L_sb_apply
        ldr r3, =0x20000b1a
        ldrb r3, [r3]
        tst r3, #0x10
        beq .L_sb_chk_edit
        ldr r3, =0x20000aea
        ldrb r3, [r3]
        cmp r3, r4
        beq .L_sb_orange
    .L_sb_chk_edit:
        ldr r5, =0x20001058
        ldr r5, [r5]
        cbz r5, .L_sb_apply
        mov r0, r5
        bl 0x08048540
        cbz r0, .L_sb_apply
        mov r0, r5
        bl 0x0804854c
        cbz r0, .L_sb_apply
        ldr r3, =0x200019ec
        ldr r3, [r3, r4, lsl #2]
        cmp r0, r3
        bne .L_sb_apply
    .L_sb_orange:
        movw r1, #0xfce1
        str r1, [sp, #4]
    .L_sb_apply:
        pop {r0, r1, r2, r3, r5, lr}
        b.w 0x0804fdc8
        """,
        "Preserve active native M/A/B/C bar orange highlight across SCROLL_BEGIN",
    )
    img.change(
        scroll_begin_bar_off,
        img.assemble(scroll_begin_bar_off, f"bl {img.addr(scroll_begin_bar_helper)}"),
        "Wrap SCROLL_BEGIN bar color setter to preserve active orange highlight",
    )

    timer_active_off = 0x1968A  # 0x0802568A: ldr r0, [r0]; ldrb r0, [r0, #4]
    ta_ins1 = img.instruction(timer_active_off)
    ta_ins2 = img.instruction(timer_active_off + 2)
    assert ta_ins1.size == 2 and ta_ins1.mnemonic == "ldr" and ta_ins1.op_str == "r0, [r0]"
    assert ta_ins2.size == 2 and ta_ins2.mnemonic == "ldrb" and ta_ins2.op_str == "r0, [r0, #4]"
    timer_active_helper = img.inject(
        """
        ldr r0, [r0]
        cbz r0, .L_ta_ret0
        ldrb r1, [r0, #4]
        cbnz r1, .L_ta_ret_r1
        ldr r2, =0x20000be3
        ldrb r2, [r2]
        cmp r2, #1
        bne .L_ta_ret0
        ldr r2, =0x20000af9
        ldrb r2, [r2]
        ands r2, r2, #3
        cmp r2, #2
        beq .L_ta_ret0
        ldr r2, =0x200019e8
        ldr r2, [r2]
        cbz r2, .L_ta_ret0
        ldr r3, [r0, #0x30]
        cmp r3, r2
        bne .L_ta_ret0
        movs r0, #1
        bx lr
    .L_ta_ret_r1:
        mov r0, r1
        bx lr
    .L_ta_ret0:
        movs r0, #0
        bx lr
        """,
        "Rearm 600ms snap timer while Gr root is still actively scrolling",
    )
    img.change(
        timer_active_off,
        img.assemble(timer_active_off, f"bl {img.addr(timer_active_helper)}"),
        "Check Gr scroll_obj in 600ms snap timer active-touch guard",
    )
