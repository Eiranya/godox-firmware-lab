"""Show and manage iT32 preset tile in the native quick menu."""

from it32_presets import PRESET_BASE

PRESET_UI_STATE = PRESET_BASE + 0x10
PRESET_FOCUS = 0x0C
PRESET_PRESS = 0x0D

ADDR_BRAND = 0x200000BC
ADDR_WIRELESS = 0x20000BE3
ADDR_MODE = 0x20000AF9
ADDR_DRAWER_OPEN = 0x20000DB4
ADDR_DRAWER_PARENT = 0x20000C88
ADDR_ENCODER = 0x20001050

FN_TILE_BTN_CREATE = 0x0805712C
FN_LV_OBJ_CLEAR_FLAG = 0x0804C0BE
FN_LV_OBJ_CLEAR_STATE = 0x0804C138
FN_LV_OBJ_INVALIDATE = 0x0804E398
FN_TILE_LABEL_CREATE = 0x0805745C
FN_GET_WHITE_RGB565 = 0x08042B7A
FN_LV_OBJ_IS_VALID = 0x0804E4B4
FN_LV_OBJ_DEL = 0x0804C1F8
FN_LV_OBJ_ADD_EVENT_CB = 0x0804B6F0
FN_LV_OBJ_SET_BORDER_WIDTH = 0x0804FE0C
FN_LV_GROUP_FOCUS_OBJ = 0x0804842C
FN_LV_OBJ_ADD_STATE = 0x0804B806
ADDR_DRAWER_GROUP = 0x20001058
TARGET_LV_LABEL_SET_TEXT = 0x0804AB8C

TILE_FONT = 0x0806FFD0
TILE_X = 10
TILE_Y = 384
TILE_W = 300
TILE_H = 54
TILE_STYLE = 1
TILE_CLEAR_FLAGS = 0x414
TILE_LABEL_ALIGN_CENTER = 9

LV_EVENT_ALL = 0
LV_EVENT_PRESSED = 1
LV_EVENT_PRESS_LOST = 3
LV_EVENT_SHORT_CLICKED = 4
LV_EVENT_LONG_PRESSED = 5
LV_EVENT_RELEASED = 8
LV_EVENT_DEFOCUSED = 15
LV_EVENT_DRAW_MAIN_END = 22
LV_EVENT_DELETE = 33
LV_STATE_FOCUS_KEY = 4

HIT_SLOT_MAX = 61
HIT_GO_MAX = 111
HIT_SAVE_MAX = 176
HIT_DEL_MAX = 226


def install_preset_ui(img, activate):
    """Inject the iT32 preset strip UI helper and return its file offset."""
    activate_addr = img.addr(activate)
    cave = img.inject(
        f"""
        preset_ui_setup:
            push {{r4-r8, lr}}
            ldr r4, ={PRESET_UI_STATE:#x}
            ldr r1, ={ADDR_DRAWER_PARENT:#x}
            ldr r5, [r1]
            cmp r5, #0
            beq setup_done

            movs r7, #0
            ldr r0, [r4, #0x00]
            cmp r0, #0
            beq check_role_gates
            bl {FN_LV_OBJ_IS_VALID:#x}
            cmp r0, #0
            beq validate_stale
            ldr r0, [r4, #0x00]
            ldr r1, [r0, #4]
            cmp r1, r5
            bne forget_strip
            ldr r0, [r4, #0x04]
            cmp r0, #0
            beq validate_stale
            bl {FN_LV_OBJ_IS_VALID:#x}
            cmp r0, #0
            beq validate_stale
            ldr r0, [r4, #0x04]
            ldr r1, [r0, #4]
            ldr r0, [r4, #0x00]
            cmp r1, r0
            bne forget_strip
            movs r7, #1
            b check_role_gates

        validate_stale:
            bl cleanup_strip
            b check_role_gates

        forget_strip:
            @ The pointer may now refer to a different native widget.
            movs r0, #0
            str r0, [r4, #0x00]
            str r0, [r4, #0x04]
            str r0, [r4, #0x08]
            strh r0, [r4, #{PRESET_FOCUS}]

        check_role_gates:
            bl check_gates
            cmp r0, #0
            bne gates_ok

            cmp r7, #0
            beq setup_done
            bl cleanup_strip
            b setup_done

        gates_ok:
            movs r0, #3
            bl {activate_addr}
            mov r6, r0

            cmp r7, #0
            beq create_strip

            ldr r1, [r4, #0x08]
            cmp r6, r1
            beq setup_done
            str r6, [r4, #0x08]
            mov r0, r6
            mov r1, r4
            bl update_label
            b setup_done

        create_strip:
            mov.w r0, #-1
            str r0, [r4, #0x08]

            mov r0, r5
            mov r1, r6
            bl create_tile
            cmp r0, #0
            beq create_fail
            str r0, [r4, #0x00]
            str r1, [r4, #0x04]
            str r6, [r4, #0x08]
            b setup_done

        create_fail:
            bl cleanup_strip

        setup_done:
            pop {{r4-r8, pc}}

        check_gates:
            ldr r1, ={ADDR_BRAND:#x}
            ldrb r0, [r1]
            cmp r0, #0
            beq gates_fail
            cmp r0, #6
            beq gates_fail
            cmp r0, #7
            bhi gates_fail
            ldr r1, ={ADDR_WIRELESS:#x}
            ldrb r0, [r1]
            cmp r0, #1
            bne gates_fail
            ldr r1, ={ADDR_MODE:#x}
            ldrb r0, [r1]
            and r0, r0, #3
            cmp r0, #2
            beq gates_fail
            movs r0, #1
            bx lr
        gates_fail:
            movs r0, #0
            bx lr

        cleanup_strip:
            push {{r4-r6, lr}}
            ldr r0, [r4, #0x00]
            cmp r0, #0
            beq cleanup_zero
            bl {FN_LV_OBJ_IS_VALID:#x}
            cmp r0, #0
            beq cleanup_zero
            ldr r0, [r4, #0x00]
            bl {FN_LV_OBJ_DEL:#x}

        cleanup_zero:
            movs r0, #0
            str r0, [r4, #0x00]
            str r0, [r4, #0x04]
            strh r0, [r4, #{PRESET_FOCUS}]
            mov.w r0, #-1
            str r0, [r4, #0x08]
            pop {{r4-r6, pc}}

        build_label_buf:
            push {{r4-r8, lr}}
            tst r0, #0x20
            bne build_error
            tst r0, #0x10
            bne build_again
            adr.w r2, str_tmpl_save
            b build_copy
        build_again:
            adr.w r2, str_tmpl_again
            b build_copy
        build_error:
            adr.w r2, str_tmpl_error
        build_copy:
            mov r3, r1
            ldm r2!, {{r4, r5, r6, r7}}
            stm r3!, {{r4, r5, r6, r7}}
            ldm r2!, {{r4, r5, r6, r7}}
            stm r3!, {{r4, r5, r6, r7}}

            and r2, r0, #7
            adds r2, r2, #49
            strb r2, [r1, #1]
            tst r0, #8
            ite ne
            movne r2, #43
            moveq r2, #32
            strb r2, [r1, #2]
            pop {{r4-r8, pc}}

        create_tile:
            push {{r4-r8, lr}}
            mov r4, r0
            mov r6, r1

            sub sp, sp, #16
            movw r0, #{TILE_W}
            str r0, [sp, #0]
            movs r0, #{TILE_H}
            str r0, [sp, #4]
            movs r0, #{TILE_STYLE}
            str r0, [sp, #8]
            mov r0, r4
            movs r1, #0
            movs r2, #{TILE_X}
            movw r3, #{TILE_Y}
            bl {FN_TILE_BTN_CREATE:#x}
            add sp, sp, #16
            mov r7, r0
            cmp r7, #0
            beq create_tile_fail

            mov r0, r7
            movw r1, #{TILE_CLEAR_FLAGS:#x}
            bl {FN_LV_OBJ_CLEAR_FLAG:#x}
            @ The physical encoder reader needs the key-focus state. Suppress
            @ the native full-width border through its existing local style.
            mov r0, r7
            movs r1, #0
            movs r2, #{LV_STATE_FOCUS_KEY}
            bl {FN_LV_OBJ_SET_BORDER_WIDTH:#x}

            sub sp, sp, #32
            mov r0, r6
            mov r1, sp
            bl build_label_buf

            bl {FN_GET_WHITE_RGB565:#x}
            mov r2, sp
            sub sp, sp, #16
            ldr r1, ={TILE_FONT:#x}
            str r1, [sp, #0]
            str r0, [sp, #4]
            str r2, [sp, #8]
            mov r0, r7
            movs r1, #{TILE_LABEL_ALIGN_CENTER}
            movs r2, #0
            movs r3, #0
            bl {FN_TILE_LABEL_CREATE:#x}
            add sp, sp, #48
            mov r5, r0
            cmp r5, #0
            beq create_tile_del

            mov r0, r7
            adr.w r1, preset_click_cb
            orr r1, r1, #1
            movs r2, #{LV_EVENT_ALL}
            mov r3, r5
            bl {FN_LV_OBJ_ADD_EVENT_CB:#x}
            cmp r0, #0
            beq create_tile_del

            mov r0, r7
            mov r1, r5
            pop {{r4-r8, pc}}

        create_tile_del:
            mov r0, r7
            bl {FN_LV_OBJ_DEL:#x}
        create_tile_fail:
            movs r0, #0
            movs r1, #0
            pop {{r4-r8, pc}}


        preset_click_cb:
            push {{r4-r8, lr}}
            ldr r4, [r0, #4]
            ldrb r6, [r0, #8]
            ldr r7, [r0, #0x10]
            ldr r5, ={PRESET_UI_STATE:#x}
            ldr r0, [r5]
            cmp r0, r4
            bne cb_done

            cmp r6, #{LV_EVENT_DEFOCUSED}
            beq cb_defocus
            cmp r6, #{LV_EVENT_DRAW_MAIN_END}
            beq cb_draw
            cmp r6, #{LV_EVENT_DELETE}
            beq cb_delete
            cmp r6, #{LV_EVENT_RELEASED}
            beq cb_release
            cmp r6, #{LV_EVENT_PRESS_LOST}
            beq cb_release
            cmp r6, #{LV_EVENT_PRESSED}
            beq cb_press
            cmp r6, #{LV_EVENT_SHORT_CLICKED}
            beq cb_short
            cmp r6, #{LV_EVENT_LONG_PRESSED}
            beq cb_long
            b cb_done

        cb_defocus:
            ldrh r0, [r5, #{PRESET_FOCUS}]
            cmp r0, #0
            beq cb_done
            movs r0, #0
            strh r0, [r5, #{PRESET_FOCUS}]
            b cb_redraw

        cb_delete:
            movs r0, #0
            str r0, [r5]
            str r0, [r5, #4]
            str r0, [r5, #8]
            strh r0, [r5, #{PRESET_FOCUS}]
            b cb_done

        cb_release:
            ldrb r0, [r5, #{PRESET_PRESS}]
            cmp r0, #0
            beq cb_done
            movs r0, #0
            strb r0, [r5, #{PRESET_PRESS}]
            b cb_redraw

        cb_press:
            mov r0, r4
            movs r1, #0x20
            bl {FN_LV_OBJ_CLEAR_STATE:#x}
            bl input_zone
            strb r0, [r5, #{PRESET_PRESS}]
        cb_redraw:
            mov r0, r4
            bl {FN_LV_OBJ_INVALIDATE:#x}
            b cb_done

        cb_short:
            bl input_zone
            cmp r0, #0
            beq cb_done
            mov r8, r0
            bl focus_touch_zone
            subs r8, r8, #1
            cmp r8, #2
            bhi cb_done
            b cb_invoke

        cb_long:
            bl input_zone
            cmp r0, #4
            blo cb_done
            ldrb r1, [r5, #{PRESET_PRESS}]
            cmp r0, r1
            bne cb_done
            mov r8, r0
            bl focus_touch_zone
            adds r8, r8, #2

        cb_invoke:
            bl check_gates
            cmp r0, #0
            beq cb_done
            mov r0, r8
            bl {activate_addr}
            ldr r1, [r5, #8]
            cmp r0, r1
            beq cb_done
            str r0, [r5, #8]
            mov r1, r5
            bl update_label
            b cb_done

        focus_touch_zone:
            push {{r4, lr}}
            mov r4, r0
            cbz r7, focus_touch_done
            ldr r1, ={ADDR_ENCODER:#x}
            ldr r1, [r1]
            cmp r7, r1
            beq focus_touch_done
            ldr r0, [sp]
            ldr r1, ={ADDR_DRAWER_GROUP:#x}
            ldr r1, [r1]
            cbz r1, focus_touch_mark
            bl {FN_LV_GROUP_FOCUS_OBJ:#x}
            ldr r0, [sp]
            movs r1, #{LV_STATE_FOCUS_KEY}
            bl {FN_LV_OBJ_ADD_STATE:#x}
        focus_touch_mark:
            strb r4, [r5, #{PRESET_FOCUS}]
            ldr r0, [sp]
            bl {FN_LV_OBJ_INVALIDATE:#x}
        focus_touch_done:
            pop {{r4, pc}}

        cb_draw:
            cmp r7, #0
            beq cb_done
            movs r3, #0
            ldrb r2, [r5, #{PRESET_PRESS}]
            cmp r2, #0
            ite ne
            movne r3, #1
            ldrbeq r2, [r5, #{PRESET_FOCUS}]
            subs r2, r2, #1
            cmp r2, #4
            bhi cb_done
            mov r0, r4
            mov r1, r7
            pop {{r4-r8, lr}}
            b draw_zone

        cb_done:
            pop {{r4-r8, pc}}

        input_zone:
            ldr r0, ={ADDR_DRAWER_OPEN:#x}
            ldrb r0, [r0]
            cmp r0, #1
            bne no_zone
            cbz r7, no_zone
            ldr r0, ={ADDR_ENCODER:#x}
            ldr r0, [r0]
            cmp r7, r0
            itt eq
            ldrbeq r0, [r5, #{PRESET_FOCUS}]
            bxeq lr

            ldrsh r1, [r7, #8]
            ldrsh r2, [r4, #0x14]
            subs r1, r1, r2
            cmp r1, #{TILE_W}
            bhs no_zone
            ldrsh r2, [r7, #0x0a]
            ldrsh r0, [r4, #0x16]
            subs r2, r2, r0
            cmp r2, #{TILE_H}
            bhs no_zone

            adr.w r2, zone_edges
            movs r0, #1
        zone_search:
            ldrh.w r3, [r2, r0, lsl #1]
            cmp r1, r3
            it lo
            bxlo lr
            adds r0, r0, #1
            b zone_search

        no_zone:
            movs r0, #0
            bx lr

        @ r0 object, r1 draw context, r2 zone (0..4), r3 pressed.
        draw_zone:
            push {{r4-r8, lr}}
            sub sp, sp, #64
            mov r4, r0
            mov r5, r1
            mov r6, r2
            mov r7, r3

            mov r0, sp
            movs r1, #0
            add r2, sp, #56
        zero_rect:
            str r1, [r0], #4
            cmp r0, r2
            blo zero_rect

            cmp r7, #0
            bne paint_pressed_bounds
            ldr r0, ={PRESET_UI_STATE:#x}
            ldr r0, [r0, #0x08]
            tst r0, #0x20
            bne underline_use_error
            tst r0, #0x10
            bne underline_use_again
            tst r0, #0x08
            bne underline_save_is_occ
            adr.w r0, underline_save_empty
            b underline_load_bounds
        underline_save_is_occ:
            adr.w r0, underline_save_occ
            b underline_load_bounds
        underline_use_again:
            tst r0, #0x08
            bne underline_again_is_occ
            adr.w r0, underline_again_empty
            b underline_load_bounds
        underline_again_is_occ:
            adr.w r0, underline_again_occ
            b underline_load_bounds
        underline_use_error:
            tst r0, #0x08
            bne underline_error_is_occ
            adr.w r0, underline_error_empty
            b underline_load_bounds
        underline_error_is_occ:
            adr.w r0, underline_error_occ
        underline_load_bounds:
            add r0, r0, r6, lsl #2
            ldrsh r1, [r4, #0x14]
            ldrh r2, [r0]
            ldrh r3, [r0, #2]
            cmp r6, #0
            bne underline_apply_x
            ldr r0, ={PRESET_UI_STATE:#x}
            ldr r0, [r0, #0x08]
            tst r0, #0x08
            bne underline_apply_x
            and r0, r0, #7
            cmp r0, #0
            beq underline_apply_x
            cmp r0, #3
            ite eq
            addeq r3, r3, #4
            addne r3, r3, #3
        underline_apply_x:
            add r2, r2, r1
            strh r2, [sp, #56]
            add r3, r3, r1
            strh r3, [sp, #60]
            b paint_underline

        paint_pressed_bounds:
            adr.w r0, zone_edges
            add r0, r0, r6, lsl #1
            ldrsh r1, [r4, #0x14]
            ldrh r2, [r0]
            add r2, r2, r1
            adds r2, r2, #4
            strh r2, [sp, #56]
            ldrh r2, [r0, #2]
            add r2, r2, r1
            subs r2, r2, #5
            strh r2, [sp, #60]
            b paint_pressed

        paint_underline:
            ldrsh r2, [r4, #0x1a]
            subs r0, r2, #6
            subs r2, r2, #3
            movs r1, #2
            movw r3, #0xfda0
            b paint_zone
        paint_pressed:
            ldrsh r2, [r4, #0x1a]
            ldrsh r0, [r4, #0x16]
            adds r0, r0, #4
            subs r2, r2, #4
            movs r1, #4
            movw r3, #0x4a63
        paint_zone:
            strh r0, [sp, #58]
            strh r2, [sp, #62]
            strh r1, [sp]
            movs r0, #255
            strb r0, [sp, #3]
            strh r3, [sp, #4]
            mov r0, r5
            mov r1, sp
            add r2, sp, #56
            ldr r3, [r5, #0x10]
            blx r3
            add sp, sp, #64
            pop {{r4-r8, pc}}

        .balign 2
        zone_edges:
            .hword 0, {HIT_SLOT_MAX}, {HIT_GO_MAX}, {HIT_SAVE_MAX}, {HIT_DEL_MAX}, {TILE_W}
        underline_save_empty:
            .hword 28, 47, 74, 97, 116, 161, 180, 206, 225, 273
        underline_save_occ:
            .hword 24, 58, 78, 101, 120, 165, 184, 210, 229, 277
        underline_again_empty:
            .hword 27, 46, 73, 96, 115, 166, 181, 207, 226, 274
        underline_again_occ:
            .hword 23, 57, 77, 100, 119, 170, 185, 211, 230, 278
        underline_error_empty:
            .hword 36, 55, 82, 105, 125, 149, 172, 198, 217, 265
        underline_error_occ:
            .hword 32, 66, 86, 109, 129, 153, 176, 202, 221, 269

        update_label:
            push {{r4-r6, lr}}
            mov r4, r0
            mov r5, r1
            ldr r0, [r5, #0x04]
            cmp r0, #0
            beq upd_done
            sub sp, sp, #32
            mov r0, r4
            mov r1, sp
            bl build_label_buf
            ldr r0, [r5, #0x04]
            mov r1, sp
            bl {TARGET_LV_LABEL_SET_TEXT:#x}
            add sp, sp, #32
        upd_done:
            pop {{r4-r6, pc}}

        .balign 4
        str_tmpl_save:
            .asciz "P1+   Go   Save   Del   Clear"
            .balign 4
        str_tmpl_again:
            .asciz "P1+   Go   Again  Del   Clear"
            .balign 4
        str_tmpl_error:
            .asciz "P1+   Go   Err    Del   Clear"
            .balign 4
        .ltorg
        """,
        "iT32 preset strip quick-menu UI",
    )
    return cave
