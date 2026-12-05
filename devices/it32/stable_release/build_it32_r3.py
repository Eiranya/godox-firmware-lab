from pathlib import Path
import hashlib
import json
import re

import firmware_work as stock
from group_font_glyphs import extend_group_font
from it32_menu_restore import install_it32_menu_restore
from it32_sender_memory import patch_sender_memory
from it32_r3_platform import (
    lower_table_it32, stride_it32, patch_bars, patch_display, patch_group_touch,
    patch_sender_d_link, patch_canon_gr_power, patch_canon_single_power,
)
from it32_receiver_e import patch_receiver_e


def install_power_step(img, entry, tail, stock_max):
    max_manual_power = getattr(img, "max_manual_power", 130)
    if max_manual_power == 100:
        grid_bytes = "67,70,73,77,80,83,87,90,93,97,100"
        grid_count = 11
        grid_last = 10
    else:
        assert max_manual_power == 130
        grid_bytes = "67,70,73,77,80,83,87,90,93,97,100,103,107,110,113,117,120,123,127,130"
        grid_count = 20
        grid_last = 19
    source = f"""
        cmp r1, #70
        blo stock_step
        cmp r1, #255
        beq stock_step
        cmp r1, #{max_manual_power}
        it hi
        movhi r1, #{max_manual_power}
        cmp r2, #3
        beq third
        cmp r2, #1
        beq linear
        cmp r2, #10
        bne finish
    linear:
        cmp r0, #0
        beq brighter_linear
        adds r1, r1, r2
        cmp r1, #{max_manual_power}
        it hi
        movhi r1, #{max_manual_power}
        b finish
    brighter_linear:
        subs r1, r1, r2
        b finish
    third:
        push {{r2,r3}}
        adr r3, grid
        cmp r0, #0
        beq brighter
        movs r2, #0
    darker_loop:
        ldrb r0, [r3,r2]
        cmp r0, r1
        bhi choose
        adds r2, #1
        cmp r2, #{grid_count}
        blo darker_loop
        b restore
    brighter:
        movs r2, #{grid_last}
    brighter_loop:
        ldrb r0, [r3,r2]
        cmp r0, r1
        blo choose
        subs r2, #1
        bpl brighter_loop
        b restore
    choose:
        mov r1, r0
    restore:
        pop {{r2,r3}}
    finish:
        b.w 0x802e676
    stock_step:
        cmp r0, #0
        bne stock_darker
        b.w 0x802e518
    stock_darker:
        cmp r1, #255
        b.w 0x802e508
    .align 2
    grid:
        .byte {grid_bytes}
    """
    assert (entry, tail, stock_max) == (0x22504, 0x22676, 70)
    img.jump(entry, img.inject(source, "Extended adjustment preserves r2/r3"), "Manual power step entry")
    # The stock full-EV path below 70 already reaches the extension at 79.
    # The stock 1/3-EV negative branch must return through the original table.


def install_native_d(img):
    group_font = extend_group_font(img, 0x08078DA4, 0x0807A6E8, "0123456789F", match_letter="D")
    edit_outline = img.inject("""
        push {r4-r6,lr}
        mov r4, r0
        ldr r0, =0x00fd9f0a
        bl 0x8042aa0
        mov r5, r0
        mov r0, r4
        mov r1, r5
        movs r2, #14
        bl 0x804fdea
        mov r0, r4
        movs r1, #0x36
        mov r2, r5
        movs r3, #14
        pop.w {r4-r6,lr}
        b.w 0x804f900
    """, "Keep the stock white focus outline and use yellow while editing")
    badge_target = img.inject("""
        @ Cover the visible name pane with a transparent click target above
        @ the neighboring plus button's extended hit area.
        push {r4-r6,lr}
        sub sp, #8
        mov r5, r1
        bl 0x804c1e0
        mov r4, r0
        movs r1, #0x14
        bl 0x804c0be
        mov r0, r4
        movs r1, #2
        bl 0x804b792
        mov r0, r4
        movs r1, #46
        movs r2, #65
        bl 0x804fae0
        movs r0, #0
        str r0, [sp]
        mov r0, r4
        mov r1, r5
        movs r2, #9
        movs r3, #0
        bl 0x804b8e6
        mov r0, r4
        movs r1, #0
        movs r2, #0
        bl 0x804fde0
        mov r0, r4
        movs r1, #0
        movs r2, #0x20
        bl 0x804fde0
        mov r0, r4
        movs r1, #0
        movs r2, #0
        bl 0x804fe0c
        mov r0, r4
        add sp, #8
        pop {r4-r6,pc}
    """, "Cover the entire visible Gr name pane with a transparent touch target")
    bind_center_touch, center_click_eligible, sender_touch, confirm_row = patch_group_touch(img, badge_target, edit_outline)
    save_menu_state, restore_menu_state = install_it32_menu_restore(img)
    source = """
    start_row:
        cmp r4, #5
        beq finish_row
        push {r0-r3,r5,lr}
        movs r5, #3
        ldr r0, =0x200000bc
        ldrb r0, [r0]
        cmp r0, #1
        blo no_row
        it eq
        moveq r5, #4
        cmp r0, #7
        bhi no_row
        cmp r0, #6
        beq no_row
        ldr r0, =0x200000c9
        ldrb r0, [r0]
        @ Canon starts at E with stock slot base zero; other mounts start at D with base one.
        rsb.w r1, r5, #4
        cmp r0, r1
        bne no_row
        @ During an animated entry to Gr, the previous screen still owns
        @ its widgets. Wait for LVGL to delete it before appending rows.
        ldr r0, =0x20000bdc
        ldrb r1, [r0,#1]
        cbz r1, allocate_row
        ldrb r1, [r0,#7]
        cmp r1, #1
        bne allocate_row
        ldrb r1, [r0,#9]
        cbz r1, allocate_row
        ldr r1, [r0,#0x78]
        ldr r0, =0x1000ffbc
        str r1, [r0]
        b no_row
    allocate_row:
        movw r0, #0x144
        bl 0x804b18c
        cbz r0, no_row
        ldr r1, =0x200019e8
        ldr r1, [r1]
        mov r6, r0
        str r1, [r6]
        strb.w r5, [r6,#0x115]
        mov r1, r5
        mov r0, r6
        bl bind_group
        pop {r0-r3,r5,lr}
        @ Reuse stock row index four for all private control pointers.
        @ Pass each private slot's vertical position to the row constructor.
        movs r4, #4
        movs r1, #0x45
        mov.w r0, #0x13c
        strd r0, r1, [sp]
        movs r2, #2
        str r2, [sp,#8]
        ldr r0, =0x200000bc
        ldrb r0, [r0]
        ldrb.w r3, [r6,#0x115]
        cmp r0, #1
        it ne
        addne r3, #1
        rsb r0, r3, r3, lsl #3
        add.w r3, r0, r3, lsl #6
        movs r1, #0
        b.w 0x8025192

    bind_group:
        strb.w r1, [r0,#0x114]
        mov r3, r1
        cmp r3, #3
        bne extra_state
        ldr r1, =0x20000afe
        ldr r2, =0x20000b09
        b row_state
    extra_state:
        ldr r1, =0x1000ffa0
        subs r2, r3, #4
        add.w r1, r1, r2, lsl #1
        adds r2, r1, #1
    row_state:
        strd r1, r2, [r0,#0x10c]
        bx lr
    no_row:
        pop {r0-r3,r5,lr}
    finish_rows:
        ldr r6, =0x200019e8
        b.w 0x8024fd0

    finish_row:
        push {r4-r6,lr}
        mov r4, r6
        ldr r5, [r4, #0x14]
        adr.w r1, d_event
        adds r1, #1
        mov r0, r5
        movs r2, #0
        add.w r3, r4, #0x118
        bl 0x804b6f0
        mov r0, r5
        bl SENDER_EDIT_OUTLINE
        @ Use the native D/E/F palette entries for the three private row
        @ slots, independently of the constructor index and focus outline.
        ldrb.w r2, [r4,#0x115]
        ldr r1, =0x20000d88
        ldrh.w r1, [r1,r2,lsl #1]
        ldr r0, [r4,#0x54]
        movs r2, #0
        bl 0x804fdc8
        mov r0, r5
        ldr r1, [r4,#0x24]
        bl SENDER_BADGE_TARGET
        bl attach_click
        ldrb.w r1, [r4,#0x115]
        cmp r1, #5
        bne show_group_name
        @ Keep the native group font's size and add only missing glyphs.
        ldr r0, [r4,#0x44]
        ldr r1, =SENDER_GROUP_FONT
        movs r2, #0
        bl 0x804ff04
    show_group_name:
        bl render_group_name
        @ The invisible touch slider spans x=50 through 317, under both
        @ 48-pixel buttons. Map the range to the free space between them
        @ (x=96 through 268) using the native slider's main-part padding.
        ldr r0, [r4, #0xd4]
        movs r1, #46
        movs r2, #0
        bl 0x804feba
        ldr r0, [r4, #0xd4]
        movs r1, #50
        movs r2, #0
        bl 0x804fec4
        ldr r0, [r4, #0xd4]
        movs r1, #0xff
        bl BIND_CENTER_TOUCH
        ldr r0, [r4, #0xd4]
        adr.w r1, d_event
        adds r1, #1
        movs r2, #0
        add.w r3, r4, #0x118
        bl 0x804b6f0
        ldr r0, [r4, #0xe4]
        bl attach_click
        ldr r0, [r4, #0x104]
        bl attach_click

        @ Share the small event record with the numeric rows. The letter
        @ render path also retains the full native constructor's layout.
        add.w r0, r4, #0x118
        ldr r1, [r4,#0x24]
        ldr r3, [r4,#0xc4]
        str r5, [r0]
        strd r1, r3, [r0,#4]
        ldrd r1, r2, [r4,#0xd4]
        strd r1, r2, [r0,#12]
        ldr r1, [r4,#0xe4]
        ldr.w r2, [r4,#0x104]
        strd r1, r2, [r0,#20]
        ldrd r1, r2, [r4,#0x10c]
        strd r1, r2, [r0,#28]
        ldrb.w r1, [r4,#0x114]
        str r1, [r0,#36]
        str r4, [r0,#40]
        mov r6, r4
        mov r4, r0
        bl normalize_mode
        bl d_count
        mov r0, r4
        bl render
        mov r4, r6
        bl register_row_focus
        ldrb.w r0, [r4,#0x115]
        cmp r0, #5
        bne add_next_letter
        bl build_numeric_rows
        pop {r4-r6,lr}
        b finish_rows
    add_next_letter:
        pop {r4-r6,lr}
        push {r0-r3,r5,lr}
        adds r5, r0, #1
        b allocate_row

    register_row_focus:
        push {r4,lr}
        ldr r0, =0x200019e8
        ldr r0, [r0,#16]
        bl 0x804cd88
        cbz r0, register_row_done
        mov r1, r5
        bl 0x8048330
    register_row_done:
        pop {r4,pc}

    normalize_mode:
        ldrd r1, r0, [r4,#28]
        ldrb r1, [r1]
        ldrb r2, [r0]
        cmp r2, #130
        bhi init_default_power
        cbnz r1, init_valid_power
        ldrb.w r3, [r4,#36]
        cmp r3, #3
        beq init_off
    init_default_power:
        movs r2, #70
        strb r2, [r0]
        b init_off
    init_valid_power:
        cmp r1, #1
        beq init_mode
        @ Turn old TTL and invalid states off, keeping any stored manual power.
    init_off:
        movs r1, #2
    init_mode:
        b store_mode

    render_group_name:
        push {r4,lr}
        sub sp, #8
        ldr r0, [r4,#0x44]
        ldrb.w r2, [r4,#0x114]
        cmp r2, #5
        ite ls
        addls r2, #65
        addhi r2, #42
        adr.w r1, group_format
        bl 0x804ac0a
        @ Restore the stock label alignment after changing its width.
        mvn r0, #2
        str r0, [sp]
        ldr r0, [r4,#0x44]
        ldr r1, [r4,#0x24]
        movs r2, #9
        movs r3, #0
        bl 0x804b8e6
        add sp, #8
        pop {r4,pc}

    build_numeric_rows:
        @ Each numerical group has its own vertical row and settings. Use a
        @ single power label so all ten rows fit in the original LVGL heap.
        push.w {r4-r8,lr}
        movs r6, #6
    build_numeric_row:
        movs r0, #48
        bl 0x804b18c
        cmp r0, #0
        beq build_numeric_done
        mov r4, r0
        str r6, [r4,#36]
        ldr r1, =0x1000ffa0
        subs r2, r6, #4
        add.w r1, r1, r2, lsl #1
        adds r2, r1, #1
        strd r1, r2, [r4,#28]
        movs r0, #0
        str r0, [r4,#40]
        ldr r8, =0x200019e8
        ldr r0, =0x200000bc
        ldrb r0, [r0]
        cmp r0, #1
        ite eq
        moveq r3, r6
        addne r3, r6, #1
        movs r0, #71
        muls r3, r0, r3
        mov r7, r3
        ldr r0, [r8]
        bl 0x8041b08
        mov r5, r0
        str r5, [r4]
        movw r1, #316
        movs r2, #69
        bl 0x804fae0
        mov r0, r5
        movs r1, #2
        mov r2, r7
        bl 0x804fa1a
        @ Reuse the first native row's main background color.
        ldr r0, [r8,#4]
        movs r1, #0
        movs r2, #0x20
        bl 0x804d950
        mov r1, r0
        mov r0, r5
        movs r2, #0
        bl 0x804fdc8
        mov r0, r5
        movs r1, #0
        movs r2, #0
        bl 0x804fed8
        bl 0x8042868
        mov r1, r0
        mov r0, r5
        movs r2, #0
        bl 0x804fdea
        mov r0, r5
        movs r1, #0
        movs r2, #0x20
        bl 0x804fe16
        @ Resolve the native border width so white and yellow focus states
        @ have the same visible two-pixel border as the existing rows.
        ldr r0, [r8,#4]
        movs r1, #0
        movs r2, #0x32
        bl 0x804d950
        mov r1, r0
        mov r0, r5
        movs r2, #0
        bl 0x804fe0c
        mov r0, r5
        bl SENDER_EDIT_OUTLINE
        mov r0, r5
        movw r1, #0xffff
        movs r2, #6
        bl 0x804fdea
        @ The two-pixel inner border already supplies the focus frame.
        @ Disable the theme outline in the focused states.
        mov r0, r5
        movs r1, #0x35
        movs r2, #0
        movs r3, #6
        bl 0x804f900
        mov r0, r5
        movs r2, #0
        bl attach_data_event
        @ The numeric rows handle horizontal drags on their existing
        @ background. No hidden slider widget is needed for each digit.
        mov r0, r5
        movs r1, #4
        bl 0x804c0be
        movs r0, #0
        str r0, [r4,#12]
        str r0, [r4,#16]
        str r0, [r4,#44]
        str r0, [r4,#4]
        str r0, [r4,#8]
        str r0, [r4,#20]
        str r0, [r4,#24]
        bl normalize_mode
        mov r0, r4
        bl render_numeric
        bl register_row_focus
        adds r6, #1
        cmp r6, #16
        blo build_numeric_row
    build_numeric_done:
        pop.w {r4-r8,pc}

    render_numeric:
        ldr r0, [r0]
        b.w 0x804e398
    .ltorg

    attach_click:
        movs r2, #4
        add.w r3, r4, #0x118
        b attach_common
    attach_data_event:
        mov r3, r4
    attach_common:
        adr.w r1, d_event
        adds r1, #1
        b.w 0x804b6f0

    d_count:
        ldrb.w r0, [r4,#36]
        cmp r0, #3
        it ne
        bxne lr
        ldr r0, =0x200000cf
        ldrb r1, [r0]
        cmp r1, #3
        itt eq
        moveq r1, #4
        strbeq r1, [r0]
        ldr r0, =0x1000ffdb
        ldrb r1, [r0]
        orr r1, r1, #0x80
        strb r1, [r0]
        bx lr

    find_table:
        push {r4,lr}
        mov r1, r0
        ldr r0, =0x200019e8
        ldr r0, [r0]
        cbz r0, absent
        bl 0x804cbc0
        cbz r0, absent
        ldr r0, [r0,#8]
        cbz r0, absent
        ldr r0, [r0,#12]
        cbz r0, absent
        ldr r2, [r0]
        adr.w r1, d_event
        adds r1, #1
        cmp r1, r2
        bne absent
        ldr r0, [r0,#4]
        pop {r4,pc}
    absent:
        movs r0, #0
        pop {r4,pc}

    add_to_stock_focus:
        bl add_focus
        b.w 0x803e1b0
    add_focus:
        push {r4-r6,lr}
        movs r4, #4
    add_focus_next:
        mov r0, r4
        bl find_table
        cbz r0, focus_done
        ldr r1, [r0]
        ldr r0, =0x20001058
        ldr r0, [r0]
        bl 0x8048330
        adds r4, #1
        cmp r4, #17
        blo add_focus_next
    focus_done:
        pop {r4-r6,pc}

    refresh_screen:
        push {r4,lr}
        bl 0x8024fd0
        movs r4, #4
    refresh_next:
        mov r0, r4
        bl find_table
        cbz r0, refresh_done
        bl render
        adds r4, #1
        cmp r4, #17
        blo refresh_next
    refresh_done:
        pop {r4,pc}

    after_screen_load:
        push {r4-r6,lr}
        mov r4, r0
        ldr r5, =0x1000ffbc
        ldr r6, [r5]
        cmp r4, r6
        bne finish_screen_load
        cbz r6, finish_screen_load
        movs r0, #0
        str r0, [r5]
        ldr r0, =0x20000bdc
        ldr r1, [r0,#0x78]
        cmp r1, r4
        bne finish_screen_load
        ldrb r0, [r0,#7]
        cmp r0, #1
        bne finish_screen_load
        bl append_loaded_rows
        bl 0x803e128
        bl RESTORE_MENU_STATE
        INITIAL_M_FOCUS_CODE
    finish_screen_load:
        mov r0, r4
        pop.w {r4-r6,lr}
        b.w 0x804e398

    leave_sender:
        @ Release the outgoing private rows before building a new screen.
        @ The four stock rows remain available for the normal animation.
        push {r4-r6,lr}
        mov r6, r0
        ldr r0, =0x20000be4
        ldrb r0, [r0]
        cmp r0, #1
        bne clear_sender_focus
        cmp r4, #3
        blo clear_departed_menu
        cmp r4, #7
        bhi clear_departed_menu
        bl SAVE_MENU_STATE
        b clear_sender_focus
    clear_departed_menu:
        ldr r0, =0x1000ffb8
        movs r1, #0
        str r1, [r0]
    clear_sender_focus:
        mov r0, r6
        bl 0x80485bc
        ldr r0, =0x20000be4
        ldrb r0, [r0]
        cmp r0, #1
        bne leave_sender_done
        ldr r0, =0x200019e8
        ldr r4, [r0]
        cbz r4, leave_sender_done
        mov r0, r4
        bl 0x804e4b4
        cbz r0, leave_sender_done
        mov r0, r4
        bl 0x804cbe6
        mov r5, r0
    leave_sender_row:
        subs r5, #1
        cmp r5, #4
        blo leave_sender_done
        mov r0, r5
        bl find_table
        cbz r0, leave_sender_done
        ldr r0, [r0]
        bl 0x804c1f8
        b leave_sender_row
    leave_sender_done:
        pop {r4-r6,pc}

    append_loaded_rows:
        @ Supply the stock Gr builder's saved registers, local arguments
        @ and continuation while keeping the native four rows intact.
        push.w {r4-r11,lr}
        sub sp, #12
        ldr r6, =0x200019e8
        ldr r8, =0x20000d74
        ldr sl, =0x00383838
        ldr fp, =0x20000bdc
        ldr lr, =0x802535f
        push {r0-r3,r5,lr}
        ldr r0, =0x200000bc
        ldrb r0, [r0]
        cmp r0, #1
        ite eq
        moveq r5, #4
        movne r5, #3
        b allocate_row

    render:
        ldr r1, [r0,#40]
        cmp r1, #0
        beq.w render_numeric
        mov r0, r1
        push {r4-r6,lr}
        sub sp, #24
        mov r4, r0
        ldr r0, [r4,#0x10c]
        ldrb r5, [r0]
        ldr r0, [r4,#0x110]
        ldrb r0, [r0]
        cmp r5, #1
        it ne
        movne r0, #255
        str r0, [sp,#16]
        add r0, sp, #16
        str r0, [sp,#12]
        ldrd r1, r2, [r4,#0xd4]
        strd r1, r2, [sp]
        ldr r0, [r4,#0xdc]
        str r0, [sp,#8]
        add.w r0, r4, #0xc4
        ldm r0, {r0,r1,r2,r3}
        bl 0x8020010
        add.w r0, r4, #0x118
        mov r1, r5
        bl set_d_bars
        movw r6, #0x39c7
        cmp r5, #2
        it eq
        movweq r6, #0x2945
        ldr r0, [r4,#0x24]
        mov r1, r6
        movs r2, #0
        bl 0x804fdc8
        ldr r0, [r4,#0x34]
        mov r1, r6
        movs r2, #0
        bl 0x804fdc8
        @ The native Gr badge keeps the same text color in both modes
        @ and halves its opacity when the group is off.
        ldr r0, [r4,#0x44]
        movs r1, #0x56
        cmp r5, #1
        ite eq
        moveq r2, #0xff
        movne r2, #0x7f
        movs r3, #0
        bl 0x804f900
        @ Keep the original power buttons available only in Manual.
        movw r6, #0xb793
        cmp r5, #1
        it eq
        movweq r6, #0xc0bf
        movt r6, #0x0804
        ldr r0, [r4,#0xe4]
        movs r1, #1
        blx r6
        ldr.w r0, [r4,#0x104]
        movs r1, #1
        blx r6
        add sp, #24
        pop {r4-r6,pc}

    set_d_bars:
        push {r4-r7,lr}
        sub sp, #4
        mov r4, r0
        mov r5, r1
        cmp r5, #1
        bne off_bars
        ldr r0, [r4,#32]
        ldrb r0, [r0]
        rsb.w r7, r0, #130
        movs r6, #131
        ldr r0, [r4,#16]
        mov r1, r6
        adds r2, r7, #1
        bl bar_value
        ldr r0, =0x20000115
        ldrb r0, [r0]
        cbz r0, tenth_bar
        movs r0, #77
        muls r7, r0, r7
        adds r7, #128
        lsrs r7, r7, #8
        movs r6, #39
        b write_slider
    tenth_bar:
        movs r6, #130
        b write_slider
    off_bars:
        movs r6, #130
        movs r7, #0
        ldr r0, [r4,#16]
        mov r1, r6
        mov r2, r7
        bl bar_value
    write_slider:
        ldr r0, [r4,#12]
        cbz r0, bars_finished
        mov r1, r6
        mov r2, r7
        bl bar_value
    bars_finished:
        add sp, #4
        pop {r4-r7,pc}
    bar_value:
        push {r4,r5,r6,lr}
        mov r4, r0
        mov r5, r2
        mov r2, r1
        movs r1, #0
        bl 0x804193c
        mov r0, r4
        mov r1, r5
        movs r2, #0
        pop.w {r4-r6,lr}
        b.w 0x80419d8
    d_event:
        push.w {r4-r8,lr}
        mov r8, r0
        ldr r4, [r0,#12]
        bl 0x8047854
        mov r6, r0
        mov r0, r8
        bl 0x804785c
        ldr r5, [r4]
        cmp r0, r5
        bne child_click
        ldr r0, [r4,#40]
        cbnz r0, row_event
        cmp r6, #1
        beq numeric_press
        cmp r6, #2
        beq numeric_drag
        cmp r6, #3
        beq numeric_release
        cmp r6, #8
        beq numeric_release
        cmp r6, #4
        beq numeric_power_click
        cmp r6, #0x18
        beq numeric_paint
    row_event:
        cmp r6, #0x21
        beq delete
        cmp r6, #14
        beq focused
        cmp r6, #15
        beq defocused
        cmp r6, #4
        beq click_row
        cmp r6, #5
        beq physical_set_hold
        cmp r6, #6
        beq physical_set_hold
        cmp r6, #13
        bne event_done
        ldr r0, [r8,#16]
        cbz r0, event_done
        ldr r0, [r0]
        cmp r0, #19
        beq darker
        cmp r0, #20
        beq brighter_power
        cmp r0, #10
        beq click_row
        b event_done
    delete:
        mov r0, r5
        bl 0x804860c
        ldr r0, [r4,#40]
        cmp r0, #0
        it eq
        moveq r0, r4
        bl 0x804b33c
        b event_done
    focused:
        mov r0, r5
        movs r1, #6
        bl 0x804b806
        mov r0, r5
        movs r1, #1
        bl 0x804f7b0
        mov r0, r5
        bl 0x804cd88
        cmp r0, #0
        beq.w event_done
        bl 0x8048540
        mov r2, r0
        mov r0, r4
        movs r1, #2
        bl update_bar_highlight
        b event_done
    defocused:
        movs r0, #0
        strb r0, [r4,#37]
        mov r0, r4
        movs r1, #2
        movs r2, #0
        bl update_bar_highlight
        mov r0, r5
        movs r1, #6
        bl 0x804c138
        b event_done
    click_row:
        mov r0, r5
        bl 0x804cd88
        movs r7, r0
        beq event_done
        bl 0x804854c
        cmp r0, r5
        bne set_focus
        mov r0, r7
        bl 0x8048540
        eor r1, r0, #1
        mov r0, r7
        bl 0x80486f4
        b event_done
    set_focus:
        bl select_d
        b event_done
    physical_set_hold:
        @ Factory Gr changes mode on the first long-press repeat. Keep
        @ the arm byte beside the group ID and ignore pointer long-presses.
        bl 0x80494cc
        cmp r0, #0
        beq.w event_done
        ldr r0, [r0]
        cmp r0, #0
        beq.w event_done
        ldrb r0, [r0]
        cmp r0, #4
        bne.w event_done
        mov r0, r5
        bl 0x804cd88
        cmp r0, #0
        beq.w event_done
        bl 0x804854c
        cmp r0, r5
        bne.w event_done
        cmp r6, #5
        beq arm_physical_set
        ldrb r0, [r4,#37]
        cmp r0, #0
        beq.w event_done
        movs r0, #0
        strb r0, [r4,#37]
        b.w toggle_mode
    arm_physical_set:
        movs r0, #1
        strb r0, [r4,#37]
        b.w event_done
    numeric_paint:
        @ Draw compact control details on the row. The ten rows share the
        @ draw implementation and require no per-row bar or button widgets.
        mov r0, r8
        bl 0x8047860
        cmp r0, #0
        beq.w numeric_paint_done
        mov r8, r0
        sub sp, #64
        mov r0, sp
        bl 0x8044b00
        ldr r0, [r4,#28]
        ldrb r0, [r0]
        cmp r0, #1
        ite eq
        movweq r0, #0x39c7
        movwne r0, #0x2945
        strh.w r0, [sp,#4]
        movs r0, #2
        movs r1, #2
        @ The native pane is 46 pixels wide with its final two pixels
        @ covered by the adjoining power area.
        movs r2, #44
        movs r3, #65
        bl numeric_rectangle
        ldrb r1, [r4,#36]
        subs r1, #6
        ldr r0, =0x20000d74
        ldrh.w r0, [r0,r1,lsl #1]
        strh.w r0, [sp,#4]
        movs r0, #18
        movs r1, #51
        movs r2, #14
        movs r3, #4
        bl numeric_rectangle
        ldr r0, [r4,#28]
        ldrb r0, [r0]
        cmp r0, #1
        bne numeric_paint_text
        movw r0, #0xffff
        strh.w r0, [sp,#4]
        movs r0, #60
        movs r1, #32
        movs r2, #20
        movs r3, #4
        bl numeric_rectangle
        movw r0, #280
        movs r1, #32
        movs r2, #20
        movs r3, #4
        bl numeric_rectangle
        movw r0, #288
        movs r1, #24
        movs r2, #4
        movs r3, #20
        bl numeric_rectangle
        ldr r0, [r4,#32]
        ldrb r0, [r0]
        rsb.w r0, r0, #131
        movw r1, #270
        mul r0, r0, r1
        movs r1, #131
        udiv r6, r0, r1
        @ The native bar's track is transparent. Use the same indicator
        @ color as the letter rows and the native bar's radius.
        ldrb r0, [r4,#38]
        bl drag_bar_color
        strh.w r0, [sp,#4]
        ldr r7, =0x200019e8
        ldr r7, [r7,#0x68]
        mov r0, r7
        mov.w r1, #0x20000
        movs r2, #0x0b
        bl 0x804d950
        strh r0, [sp]
        movs r0, #44
        movs r1, #61
        mov r2, r6
        movs r3, #6
        bl numeric_rectangle
    numeric_paint_text:
        mov     r0, sp
        bl      0x8043b64
        ldr.w   r0, =SENDER_GROUP_FONT
        str     r0, [sp]
        ldr     r0, =0x200019e8
        ldr     r0, [r0, #0x38]
        movs    r1, #0
        movs    r2, #0x55
        bl      0x804d950
        strh    r0, [sp, #12]
        ldr     r0, [r4, #28]
        ldrb    r0, [r0]
        cmp     r0, #1
        itt     ne
        movne   r0, #0x7f
        strbne  r0, [sp, #26]
        movs    r0, #2
        strb    r0, [sp, #28]

        ldrh    r0, [r5, #0x14]
        ldrh    r1, [r5, #0x16]
        adds    r2, r0, #2
        strh    r2, [sp, #56]
        add.w    r2, r1, #19
        strh    r2, [sp, #58]
        add.w    r2, r0, #47
        strh    r2, [sp, #60]
        add.w    r2, r1, #43
        strh    r2, [sp, #62]

        ldrb    r0, [r4, #36]
        subs    r0, #6
        lsls    r0, r0, #1
        ldr.w   r3, =digits
        adds    r3, r3, r0
        bl      numeric_label

        movw    r0, #0xffff
        strh    r0, [sp, #12]
        movs    r0, #0xff
        strb    r0, [sp, #26]
        ldr     r0, [r4, #28]
        ldrb    r0, [r0]
        cmp     r0, #1
        bne     numeric_paint_off

        ldr     r0, [r4, #32]
        ldrb    r0, [r0]
        movw    ip, #0xcccd
        mul     r1, r0, ip
        lsrs    r1, r1, #19
        add.w   r2, r1, r1, lsl #2
        sub.w   r2, r0, r2, lsl #1
        str     r2, [sp, #32]

        cbz     r2, numeric_den_ready
        adds    r1, r1, #1
    numeric_den_ready:
        ldr.w   r0, =numeric_denominators
        add.w   r3, r0, r1, lsl #3
        ldrb    r2, [r3, #5]
        movw    r0, #351
        subs    r0, r0, r2
        lsrs    r0, r0, #1
        str     r0, [sp, #36]
        str     r2, [sp, #40]

        ldr.w   r1, =0x0807bee4
        movs    r2, #17
        str     r2, [sp, #44]
        movs    r2, #51
        str     r2, [sp, #48]
        ldr     r2, [sp, #40]
        adds    r2, r0, r2
        subs    r2, r2, #1
        bl      numeric_segment

        ldr.w   r3, =numeric_numerator
        ldr.w   r1, =0x08070160
        ldr     r0, [sp, #36]
        sub.w    r0, r0, #25
        add.w    r2, r0, #12
        mov.w   ip, #32
        str     ip, [sp, #44]
        mov.w   ip, #49
        str     ip, [sp, #48]
        bl      numeric_segment

        ldr.w   r3, =numeric_slash
        ldr.w   r1, =0x0807009c
        ldr     r0, [sp, #36]
        sub.w    r0, r0, #11
        add.w    r2, r0, #8
        mov.w   ip, #33
        str     ip, [sp, #44]
        mov.w   ip, #49
        str     ip, [sp, #48]
        bl      numeric_segment

        ldr     r2, [sp, #32]
        cbz     r2, numeric_paint_exit
        ldr.w   r0, =numeric_fractions
        add.w   r3, r0, r2, lsl #3
        ldr.w   r1, =0x08070b78
        ldr     r0, [sp, #36]
        ldr     r2, [sp, #40]
        adds    r0, r0, r2
        adds    r0, r0, #3
        add.w    r2, r0, #43
        mov.w   ip, #33
        str     ip, [sp, #44]
        mov.w   ip, #50
        str     ip, [sp, #48]
        bl      numeric_segment
        b       numeric_paint_exit

    numeric_paint_off:
        ldr.w   r3, =off_text
        ldr.w   r1, =0x0807bee4
        movs    r0, #135
        movs    r2, #214
        mov.w   ip, #17
        str     ip, [sp, #44]
        mov.w   ip, #51
        str     ip, [sp, #48]
        bl      numeric_segment

    numeric_paint_exit:
        add     sp, #64
        b       numeric_paint_done

    numeric_segment:
        str     r1, [sp]
        ldrh    ip, [r5, #0x14]
        adds    r0, r0, ip
        strh    r0, [sp, #56]
        adds    r2, r2, ip
        strh    r2, [sp, #60]
        ldrh    ip, [r5, #0x16]
        ldr     r0, [sp, #44]
        adds    r0, r0, ip
        strh    r0, [sp, #58]
        ldr     r0, [sp, #48]
        adds    r0, r0, ip
        strh    r0, [sp, #62]
        b       numeric_label

        .align 2
    numeric_denominators:
        DENOMINATOR_RECORDS

    numeric_numerator:
        .asciz "1"
    numeric_slash:
        .asciz "/"
        .align 2
    numeric_fractions:
        .asciz  "+0.0"
        .byte   0, 0, 0
        .asciz  "+0.9"
        .byte   0, 0, 0
        .asciz  "+0.8"
        .byte   0, 0, 0
        .asciz  "+0.7"
        .byte   0, 0, 0
        .asciz  "+0.6"
        .byte   0, 0, 0
        .asciz  "+0.5"
        .byte   0, 0, 0
        .asciz  "+0.4"
        .byte   0, 0, 0
        .asciz  "+0.3"
        .byte   0, 0, 0
        .asciz  "+0.2"
        .byte   0, 0, 0
        .asciz  "+0.1"
        .byte   0, 0, 0
    .align 2
    numeric_paint_done:
        b event_done

    numeric_label:
        push {r4,lr}
        ldr r4, [r8,#8]
        cbz r4, numeric_label_draw
        ldrsh r0, [sp,#66]
        ldrsh r1, [sp,#70]
        ldr r2, [sp,#8]
        cbz r2, numeric_label_pad
        ldrsh r2, [r2,#8]
        adds r2, r0, r2
        subs r2, #1
        cmp r2, r1
        it gt
        movgt r1, r2
    numeric_label_pad:
        subs r0, #2
        adds r1, #2
        ldrsh r2, [r4,#2]
        cmp r1, r2
        blt numeric_label_skip
        ldrsh r2, [r4,#6]
        cmp r0, r2
        bgt numeric_label_skip
    numeric_label_draw:
        add r1, sp, #8
        add r2, sp, #64
        sub sp, #8
        movs r0, #0
        str r0, [sp]
        mov r0, r8
        bl 0x804359c
        add sp, #8
    numeric_label_skip:
        pop {r4,pc}

    numeric_rectangle:
        ldrsh.w ip, [r5,#0x14]
        add r0, ip
        ldrsh.w ip, [r5,#0x16]
        add r1, ip
        strh.w r0, [sp,#56]
        strh.w r1, [sp,#58]
        adds r2, r2, r0
        subs r2, #1
        adds r3, r3, r1
        subs r3, #1
        strh.w r2, [sp,#60]
        strh.w r3, [sp,#62]
        push {r4}
        ldr r4, [r8,#8]
        cbz r4, numeric_rect_draw
        ldrsh.w ip, [r4,#2]
        cmp r3, ip
        blt numeric_rect_skip
        ldrsh.w ip, [r4,#6]
        cmp r1, ip
        bgt numeric_rect_skip
        ldrsh.w ip, [r4,#0]
        cmp r2, ip
        blt numeric_rect_skip
        ldrsh.w ip, [r4,#4]
        cmp r0, ip
        bgt numeric_rect_skip
    numeric_rect_draw:
        pop {r4}
        mov r0, r8
        mov r1, sp
        add r2, sp, #56
        b.w 0x8044ad4
    numeric_rect_skip:
        pop {r4}
        bx lr

    numeric_press:
        bl numeric_restore_bubble
        mov r0, r4
        movs r1, #1
        movs r2, #0
        bl update_bar_highlight
        bl numeric_touch_point
        str r0, [r4,#44]
        b event_done
    numeric_drag:
        ldr r7, [r4,#44]
        tst.w r7, #0x40000000
        bne event_done
        bl numeric_touch_point
        uxth r8, r0
        lsrs r0, r0, #16
        uxth r1, r7
        cmp r1, #50
        blo event_done
        subs r1, r8, r1
        it mi
        rsbmi r1, r1, #0
        ubfx r2, r7, #16, #12
        subs r2, r0, r2
        it mi
        rsbmi r2, r2, #0
        tst.w r7, #0x80000000
        bne numeric_drag_value
        cmp r2, #5
        blo numeric_drag_threshold
        adds r0, r2, #2
        cmp r1, r0
        bls numeric_drag_cancel
    numeric_drag_threshold:
        cmp r1, #8
        blo event_done
        adds r0, r2, #4
        cmp r1, r0
        blo event_done
        orr r7, r7, #0x80000000
        str r7, [r4,#44]
        uxth r0, r7
        cmp r0, #96
        blo numeric_drag_value
        cmp r0, #268
        bhs numeric_drag_value
        ldr r0, [r4,#28]
        ldrb r0, [r0]
        cmp r0, #1
        bne numeric_drag_value
        mov r0, r5
        mov.w r1, #0x8000
        bl 0x804dd00
        cbz r0, numeric_check_chain
        mov r0, r5
        mov.w r1, #0x8000
        bl 0x804c0be
        orr r7, r7, #0x20000000
        str r7, [r4,#44]
    numeric_check_chain:
        mov r0, r5
        mov.w r1, #0x200
        bl 0x804dd00
        cbz r0, numeric_drag_value
        mov r0, r5
        mov.w r1, #0x200
        bl 0x804c0be
        orr r7, r7, #0x10000000
        str r7, [r4,#44]
    numeric_drag_value:
        ldr r0, [r4,#28]
        ldrb r0, [r0]
        cmp r0, #1
        bne event_done
        subs r0, r8, #96
        it mi
        movmi r0, #0
        cmp r0, #172
        it hi
        movhi r0, #172
        ldr r1, =0x20000115
        ldrb r1, [r1]
        cmp r1, #0
        ite eq
        moveq r2, #130
        movne r2, #39
        mul r0, r0, r2
        adds r0, #86
        @ This fixed-point product divides the bounded input by 172.
        ldr r2, =97542
        mul r0, r0, r2
        lsrs r6, r0, #24
        cbz r1, numeric_drag_tenth
        adr.w r0, slide_depths
        ldrb r6, [r0,r6]
    numeric_drag_tenth:
        rsb.w r6, r6, #130
        b store_slider_power
    numeric_drag_cancel:
        orr r7, r7, #0x40000000
        str r7, [r4,#44]
        b event_done
    numeric_release:
        bl numeric_restore_bubble
        b clear_drag_highlight
    numeric_restore_bubble:
        ldr r0, [r4,#44]
        cmn r0, #1
        it eq
        bxeq lr
        movs r1, #0
        tst r0, #0x20000000
        it ne
        orrne r1, r1, #0x8000
        tst r0, #0x10000000
        it ne
        orrne r1, r1, #0x200
        cbz r1, numeric_restore_done
        bic r0, r0, #0x30000000
        str r0, [r4,#44]
        mov r0, r5
        b.w 0x804b792
    numeric_restore_done:
        bx lr
    numeric_power_click:
        ldr r0, [r4,#44]
        @ The native input API reports (-1,-1) for encoder SET.
        cmn r0, #1
        beq click_row
        tst.w r0, #0xc0000000
        bne event_done
        uxth r0, r0
        cmp r0, #50
        blo name_click
        cmp r0, #96
        blo darker
        cmp r0, #268
        bhs brighter_power
        b name_click
    numeric_touch_point:
        push {r4,lr}
        sub sp, #8
        bl 0x80494cc
        mov r1, sp
        bl 0x8049500
        ldr r0, [sp]
        add sp, #8
        pop {r4,pc}
    .ltorg

    child_click:
        cmp r6, #3
        beq child_slider_release
        cmp r6, #8
        beq child_slider_release
        cmp r6, #0x1c
        beq slide_event
        cmp r6, #4
        bne event_done
        ldr r1, [r4,#12]
        cmp r0, r1
        bne child_side_click
        bl CENTER_CLICK_ELIGIBLE
        cbnz r0, name_click
        b event_done
    child_slider_release:
        ldr r1, [r4,#12]
        cmp r0, r1
        bne event_done
    clear_drag_highlight:
        mov r0, r4
        movs r1, #1
        movs r2, #0
        bl update_bar_highlight
        b event_done
    child_side_click:
        ldr r1, [r4,#20]
        cmp r0, r1
        beq brighter_power
        ldr r1, [r4,#24]
        cmp r0, r1
        beq darker
    name_click:
        mov r0, r5
        bl SENDER_TOUCH_ACTION
        cmp r0, #0
        beq event_done
        mov r0, r5
        bl SENDER_CONFIRM_ROW
        b toggle_mode
    darker:
        movs r1, #1
        b adjust
    brighter_power:
        movs r1, #0
    adjust:
        mov r0, r4
        bl power_change
        b event_done
    slide_event:
        ldr r1, [r4,#12]
        cmp r0, r1
        bne.w event_done
        bl 0x8041918
        mov r6, r0
        ldr r0, [r4,#28]
        ldrb r0, [r0]
        cmp r0, #1
        bne event_done
        ldr r0, =0x20000115
        ldrb r0, [r0]
        cbz r0, slide_tenth
        cmp r6, #39
        it hi
        movhi r6, #39
        adr.w r0, slide_depths
        ldrb r6, [r0,r6]
    slide_tenth:
        cmp r6, #130
        it hi
        movhi r6, #130
        rsb.w r6, r6, #130
    store_slider_power:
        ldr r0, [r4,#32]
        ldrb r1, [r0]
        cmp r1, r6
        beq event_done
        strb r6, [r0]
        bl 0x802a1d4
        mov r0, r4
        movs r1, #1
        movs r2, #1
        bl update_bar_highlight
        bl select_d
        mov r0, r4
        bl render
        mov r2, r6
        bl send_group_power
        b event_done
    toggle_mode:
        mov r0, r4
        bl mode_change
    event_done:
        pop.w {r4-r8,pc}

    update_bar_highlight:
        ldrb r3, [r0,#38]
        cmp r2, #0
        ite eq
        biceq r2, r3, r1
        orrne r2, r3, r1
        cmp r2, r3
        it eq
        bxeq lr
        strb r2, [r0,#38]
        cmp r3, #0
        ite eq
        moveq r3, #0
        movne r3, #1
        cmp r2, #0
        ite eq
        moveq r1, #0
        movne r1, #1
        cmp r1, r3
        it eq
        bxeq lr
        push {r4,lr}
        mov r4, r0
        ldr r0, [r4,#16]
        cbz r0, redraw_drag_highlight
        mov r0, r1
        bl drag_bar_color
        mov r1, r0
        ldr r0, [r4,#16]
        mov.w r2, #0x20000
        pop.w {r4,lr}
        b.w 0x804fdc8
    redraw_drag_highlight:
        mov r0, r4
        pop.w {r4,lr}
        b.w render_numeric

    drag_bar_color:
        @ Match the live indicator at 0x8025b62 and the reset at 0x802c6c6.
        cbz r0, idle_drag_color
        ldr r0, =0x00fd9f0a
        b.w 0x8042aa0
    idle_drag_color:
        movw r0, #0x2945
        bx lr

    select_d:
        push {r4,lr}
        mov r0, r5
        bl 0x804cd88
        movs r4, r0
        beq select_done
        bl 0x804854c
        cmp r0, r5
        beq select_done
        mov r0, r4
        movs r1, #0
        bl 0x80483ec
        ldr r0, =0x20000b1a
        movs r1, #0
        strb r1, [r0]
        mov r0, r5
        bl 0x804842c
    select_done:
        pop {r4,pc}

    power_change:
        push {r4-r6,lr}
        mov r4, r0
        mov r0, r1
        ldr r1, [r4,#28]
        ldrb r1, [r1]
        cmp r1, #1
        bne adjusted
        ldr r5, [r4,#32]
        ldr r2, =0x20000115
        ldrb r1, [r5]
        ldrb r2, [r2]
        cmp r2, #0
        ite eq
        moveq r2, #1
        movne r2, #3
        bl 0x802e504
        ldrb r1, [r5]
        cmp r1, r0
        beq redraw_power
        strb r0, [r5]
        bl 0x802a1d4
    redraw_power:
        bl d_count
        mov r0, r4
        bl render
        ldrb r2, [r5]
        bl send_group_power
    adjusted:
        pop {r4-r6,pc}

    mode_change:
        push {r4-r6,lr}
        mov r4, r0
        ldr r0, [r4,#28]
        ldrb r5, [r0]
        cmp r5, #1
        ite eq
        moveq r5, #2
        movne r5, #1
        mov r1, r5
        bl store_mode
        bl 0x802a1d4
        bl d_count
        mov r0, r4
        bl render
        ldrb.w r0, [r4,#36]
        movs r1, #0xb1
        movs r2, #1
        bl send_group
        movs r0, #200
        bl 0x8036c28
        ldr r0, [r4,#32]
        cmp r5, #1
        ite eq
        ldrbeq r2, [r0]
        movne r2, #255
        bl send_group_power
        pop {r4-r6,pc}

    store_mode:
        ldr r0, [r4,#28]
        strb r1, [r0]
        ldrb.w r0, [r4,#36]
        cmp r0, #3
        it ne
        bxne lr
        cmp r1, #1
        ite eq
        moveq r2, #1
        movne r2, #0
        ldr r0, =0x20000b40
        strb r2, [r0]
        ldr r0, =0x200009fa
        ldrb r1, [r0]
        cbz r2, disable_d
        orr r1, r1, #16
        b save_mask
    disable_d:
        bic r1, r1, #16
    save_mask:
        strb r1, [r0]
        bx lr

    send_group_power:
        ldrb.w r0, [r4,#36]
        movs r1, #0xbc
    send_group:
        @ A-F use wire 0x0a-0x0f. Logical ordinals 6-15 use wire 0x00-0x09.
        cmp r0, #5
        it hi
        subhi r0, #16
        ldr r3, =0x200000c9
        ldrb r3, [r3]
        add r0, r3
        b.w 0x8022dbc

    sync_extra:
        @ The original group-count loop ends before E/F and the numeric
        @ groups. Sync the private entries separately after the stock loop.
        ldr r0, =0x20000be3
        ldrb r0, [r0]
        cmp r0, #1
        bne sync_done
        ldr r0, =0x20000af9
        ldrb r0, [r0]
        and r0, r0, #3
        cmp r0, #2
        beq sync_done
        ldr r0, =0x200000bc
        ldrb r0, [r0]
        cmp r0, #1
        blo sync_done
        cmp r0, #7
        bhi sync_done
        cmp r0, #6
        beq sync_done
        ldr r0, =0x200000c9
        ldrb r0, [r0]
        cmp r0, #1
        bne sync_done
        movs r4, #4
        ldr r5, =0x1000ffa0
    sync_next:
        movs r0, #200
        bl 0x8036c28
        mov r0, r4
        movs r1, #0xb1
        movs r2, #1
        bl send_group
        movs r0, #200
        bl 0x8036c28
        movs r2, #255
        ldrb r0, [r5]
        cmp r0, #1
        bne sync_power
        ldrb r0, [r5,#1]
        cmp r0, #130
        it ls
        movls r2, r0
    sync_power:
        mov r0, r4
        movs r1, #0xbc
        bl send_group
        adds r5, #2
        adds r4, #1
        cmp r4, #16
        blo sync_next
    sync_done:
        pop.w {r4-r8,sb,sl,lr}
        b.w 0x8019058

    .align 2
    group_format:
        .asciz "%c"
    .align 2
    off_text:
        .asciz "OFF"
    digits:
        .asciz "0","1","2","3","4","5","6","7","8","9"
    .align 2
    slide_depths:
        .byte 0,3,7,10,13,17,20,23,27,30,33,37,40,43,47,50
        .byte 53,57,60,63,67,70,73,77,80,83,87,90,93,97,100,103,107,110,113,117,120,123,127,130
    .align 2
    """
    max_manual_power = getattr(img, "max_manual_power", 130)
    denominators = []
    for stop in range(11 if max_manual_power == 100 else 14):
        denominator = str(1 << stop)
        cell_width = 27 * len(denominator)
        pad = f".space {4 - len(denominator)}\n" if len(denominator) < 4 else ""
        denominators.append(f'.asciz "{denominator}"\n{pad}.byte {cell_width}, 0, 0')
    if max_manual_power == 100:
        source = (source
                  .replace("#130", "#100")
                  .replace("#131", "#101")
                  .replace("#39", "#30")
                  .replace(".byte 53,57,60,63,67,70,73,77,80,83,87,90,93,97,100,103,107,110,113,117,120,123,127,130",
                           ".byte 53,57,60,63,67,70,73,77,80,83,87,90,93,97,100"))
    source = (source.replace("DENOMINATOR_RECORDS", "\n".join(denominators))
              .replace("SENDER_GROUP_FONT", f"{group_font:#x}")
              .replace("SENDER_BADGE_TARGET", img.addr(badge_target))
              .replace("SENDER_EDIT_OUTLINE", img.addr(edit_outline))
              .replace("BIND_CENTER_TOUCH", img.addr(bind_center_touch))
              .replace("CENTER_CLICK_ELIGIBLE", img.addr(center_click_eligible))
              .replace("SENDER_TOUCH_ACTION", img.addr(sender_touch))
              .replace("SENDER_CONFIRM_ROW", img.addr(confirm_row))
              .replace("SAVE_MENU_STATE", img.addr(save_menu_state))
              .replace("RESTORE_MENU_STATE", img.addr(restore_menu_state))
              .replace("INITIAL_M_FOCUS_CODE", """
        cbnz r0, finish_screen_load
        ldr r0, =0x20000be3
        ldrb r0, [r0]
        cmp r0, #1
        bne finish_screen_load
        ldr r0, =0x20000af9
        ldrb r0, [r0]
        and r0, r0, #3
        cmp r0, #2
        beq finish_screen_load
        ldr r0, =0x200000bc
        ldrb r0, [r0]
        cmp r0, #1
        blo finish_screen_load
        cmp r0, #7
        bhi finish_screen_load
        cmp r0, #6
        beq finish_screen_load
        ldr r0, =0x200019e8
        ldr r0, [r0]
        cbz r0, finish_screen_load
        movs r1, #0
        bl 0x0804cbc0
        cbz r0, finish_screen_load
        mov r6, r0
        bl 0x0804842c
        ldr r0, =0x20001058
        ldr r0, [r0]
        cbz r0, finish_screen_load
        movs r1, #0
        bl 0x080486f4
        mov r0, r6
        movs r1, #4
        bl 0x0804b806
""" if getattr(img, "initial_m_focus", False) else ""))
    source = re.sub(r"\bldr (r\d+), =", r"ldr.w \1, =", source)
    # Assemble a small branch table to recover the internal entry points.
    entries = ("start_row", "add_to_stock_focus", "refresh_screen", "sync_extra", "after_screen_load", "leave_sender")
    table = "".join(f"b.w {entry}\n" for entry in entries)
    at = img.inject(".cpu cortex-m4\n" + table + source, "Build extra groups with the stock Gr row constructor")

    def hook_call(offset, dest, target, note):
        assert img.instruction(offset).op_str == f"#{img.addr(target)}"
        img.change(offset, img.assemble(offset, f"bl {img.addr(dest)}"), note)

    hook_call(0x1935A, at, 0x18FD0, "Append sender groups after the original Gr rows")
    hook_call(0x195F8, at + 8, 0x18FD0, "Refresh extended sender groups with the Gr panel")
    hook_call(0x2164C, at + 20, 0x3C5BC, "Release outgoing extended Gr rows before constructing the next screen")
    assert img.instruction(0xd054).mnemonic.startswith("pop")
    img.jump(0xd054, at + 12, "Sync extra groups without increasing stock sender array bounds")
    assert img.instruction(0x4df3a).op_str == "#0x804e398"
    img.jump(0x4df3a, at + 16, "Append the extra sender rows after the old screen is deleted")
    # Use the existing two-byte gap before the alternate Multi handler by
    # replacing the branch and preceding conditional branch as a pair.
    assert img.instruction(0x32172).mnemonic == "blo"
    assert img.instruction(0x32174).op_str == "#0x803e1b0"
    trampoline = img.inject(f"""
        bhs append_d
        b.w 0x803e160
    append_d:
        b.w {img.addr(at + 4)}
    """, "Register the extended rows after the stock Gr focus loop")
    img.jump(0x32172, trampoline, "Append the extended groups to the stock focus order")
    # At the continuation, the function restores the saved caller LR.
    assert img.instruction(0x321B6).mnemonic.startswith("pop")


def build(*, x5n_all_shoot=False, all_mounts=False, presets=False, max_manual_power=130):
    assert max_manual_power in (100, 130)
    original_image = stock.Image

    class It32Image(original_image):
        def assemble(self, at, source):
            fixups = []

            def mark(match):
                placeholder = bytes((0x5a, 0xa6, len(fixups), 0xce))
                fixups.append((placeholder, match.group(1), int(match.group(2), 16)))
                return ".byte " + ",".join(hex(x) for x in placeholder)

            code = re.sub(r"(?m)^[ \t]*(bl|b\.w)[ \t]+(0x[0-9a-f]+)[ \t]*$", mark, source)
            data = bytearray(super().assemble(at, code))
            for placeholder, opcode, destination in fixups:
                assert data.count(placeholder) == 1
                offset = data.index(placeholder)
                branch = super().assemble(at + offset, f"{opcode} {destination:#x}")
                assert len(branch) == 4
                ins = next(stock.DIS.disasm(branch, self.base + at + offset))
                assert int(ins.op_str[1:],16) == destination
                data[offset:offset+4] = branch
            return bytes(data)

        def imm(self, old, new, offsets, desc):
            offsets = [p for p in offsets if p not in (0x18d70,0x18d82,0x17b62,0x17b66)]
            target = {90: max_manual_power, 91: max_manual_power + 1}.get(new, new)
            return super().imm(old,target,offsets,desc)

    It32Image.max_manual_power = max_manual_power
    It32Image.initial_m_focus = presets
    stock.Image = It32Image
    stock.new_power_step = install_power_step
    stock.install_nikon_d_group = install_native_d
    stock.lower_table = lower_table_it32
    stock.change_stride = stride_it32
    image = stock.build_it32()
    image.imm(70, 90, [0x13d86, 0x13de8, 0x13dfc, 0x13e5e], "Periodic manual power validation")
    image.imm(70, 90, [0x15208, 0x15210], "Manual radio receiver power display")
    image.imm(70, 90, [0x17f02, 0x17f06], "Restore saved local manual power")
    patch_bars(image)
    patch_display(image)
    patch_sender_d_link(image)
    patch_receiver_e(image)
    patch_sender_memory(image)
    if x5n_all_shoot or all_mounts:
        from it32_all_shoot_radio import install_it32_all_shoot_radio
        from it32_all_shoot_ui import install_it32_all_shoot_ui

        if presets:
            from it32_drawer_focus import install_drawer_focus
            from it32_presets import OFF_RADIO_PEND, PRESET_BASE, PRESET_SIZE, install_presets
            from it32_preset_storage import install_preset_storage
            from it32_preset_ui import install_preset_ui

            assert all_mounts
            pool = 0x3f366
            assert image.instruction(pool).op_str == "r1, #0xff20"
            image.change(pool, image.assemble(pool, f"movw r1, #{0xff20 - PRESET_SIZE:#x}"),
                         "Reserve the preset cache outside the display heap")
            sync_now = install_it32_all_shoot_radio(
                image, all_mounts=all_mounts, preset_pending=PRESET_BASE + OFF_RADIO_PEND)
            preset_store = install_preset_storage(image)
            activate = install_presets(image, sync_now, preset_store)
            menu_setup = install_preset_ui(image, activate)
            touch_focus = install_drawer_focus(image)
            install_it32_all_shoot_ui(image, all_mounts=all_mounts, preset_setup=menu_setup,
                                      preset_handler=activate, touch_focus=touch_focus)
            from it32_boot_credit import install_it32_boot_credit
            from it32_center_touch import install_gr_vertical_scroll_threshold
            install_it32_boot_credit(image)
            install_gr_vertical_scroll_threshold(image)
        else:
            install_it32_all_shoot_radio(image, all_mounts=all_mounts)
            install_it32_all_shoot_ui(image, all_mounts=all_mounts)
    patch_canon_gr_power(image)
    patch_canon_single_power(image)
    digest_offset = 0xe1000
    image.change(digest_offset, hashlib.md5(image.data[:digest_offset]).digest(), "G3 trailer MD5")
    assert len(image.data) == len(image.original)
    assert image.data[:0x260] == image.original[:0x260]
    assert image.data[0xe1010:] == image.original[0xe1010:]
    return image


if __name__ == "__main__":
    result = build()
    output = Path(__file__).resolve().parent
    (output / "iT32-r3.candidate.bin").write_bytes(result.data)
    (output / "iT32-r3.patches.json").write_text(json.dumps(result.changes, indent=2), encoding="utf-8")
    print(hex(result.free), hashlib.sha256(result.data).hexdigest())
