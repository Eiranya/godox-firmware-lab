"""Show and toggle iT32 All-Shoot from the native quick menu."""

from group_font_glyphs import font_with_fallback
from it32_sender_memory import HOOK_RESTORE

ENABLE_ADDRESS = 0x1000FF84
ENABLE_VALUE = 0xA5
TILE_PTR_ADDRESS = 0x1000FF88

HOOK_HEADER_LABEL = 0x080253D2
HOOK_HEADER_LABEL_ORIG = bytes.fromhex("25 f0 db fb")
TARGET_LV_LABEL_SET_TEXT = 0x0804AB8C
STOCK_GR_STRING = 0x0802564C
HEADER_NATIVE_FONT = 0x0806B22C
HEADER_FALLBACK_FONT = 0x08070B78
FN_LV_OBJ_GET_STYLE_PROP = 0x0804D950
FN_LV_OBJ_SET_STYLE_TEXT_FONT = 0x0804FF04
FN_REFRESH_GR_HEADER = 0x080253B4

HOOK_MENU_OPEN = 0x080159F6
HOOK_MENU_OPEN_ORIG = bytes.fromhex("32 f0 a9 fd")
TARGET_MENU_OPEN_ORIG = 0x0804854C

ADDR_BRAND = 0x200000BC
ADDR_WIRELESS = 0x20000BE3
ADDR_MODE = 0x20000AF9
ADDR_DRAWER_OPEN = 0x20000DB4
ADDR_DRAWER_PARENT = 0x20000C88

FN_TILE_BTN_CREATE = 0x0805712C
FN_LV_OBJ_CLEAR_FLAG = 0x0804C0BE
FN_TILE_LABEL_CREATE = 0x0805745C
FN_GET_WHITE_RGB565 = 0x08042B7A
FN_LV_OBJ_IS_VALID = 0x0804E4B4
FN_LV_OBJ_DEL = 0x0804C1F8
FN_LV_OBJ_ADD_EVENT_CB = 0x0804B6F0

TILE_FONT = 0x0806FFD0
TILE_X = 10
TILE_Y = 324
TILE_W = 300
TILE_H = 54
TILE_STYLE = 1
TILE_CLEAR_FLAGS = 0x404
TILE_LABEL_ALIGN_CENTER = 9
LV_EVENT_SHORT_CLICKED = 4


def mount_check_asm(fail_label, all_mounts, addr_reg):
    """Validate the body runtime mount before entering the shared Gr paths."""
    load_mount = f"ldr {addr_reg}, ={ADDR_BRAND:#x}\n    ldrb r0, [{addr_reg}]"
    if not all_mounts:
        return f"""{load_mount}
            cmp r0, #2
            bne {fail_label}"""
    return f"""{load_mount}
            cmp r0, #0
            beq {fail_label}
            cmp r0, #6
            beq {fail_label}
            cmp r0, #7
            bhi {fail_label}"""


def install_it32_all_shoot_ui(img, *, all_mounts=False, preset_setup=None, preset_handler=None, touch_focus=None):
    header_at = HOOK_HEADER_LABEL - img.base
    menu_at = HOOK_MENU_OPEN - img.base
    assert bytes(img.data[header_at:header_at + 4]) == HOOK_HEADER_LABEL_ORIG
    assert bytes(img.data[menu_at:menu_at + 4]) == HOOK_MENU_OPEN_ORIG

    restore_at = HOOK_RESTORE - img.base
    restore = img.instruction(restore_at)
    assert restore.mnemonic == "b.w"
    boot_cave = img.inject(f"""
        push {{r0, r1}}
        ldr r0, ={ENABLE_ADDRESS:#x}
        mov.w r1, #0
        strb r1, [r0]
        ldr r0, ={TILE_PTR_ADDRESS:#x}
        str r1, [r0]
        pop {{r0, r1}}
        b.w {restore.op_str.removeprefix('#')}
    """, "Initialize the All-Shoot switch and quick-menu button")
    img.jump(restore_at, boot_cave, "Initialize All-Shoot before restoring Gr settings")

    fallback_font = font_with_fallback(img, HEADER_NATIVE_FONT, HEADER_FALLBACK_FONT)
    mount_check = mount_check_asm("gates_fail", all_mounts, "r1")
    setup_preset_row = ""
    retry_preset_radio = ""
    if preset_setup is not None:
        setup_preset_row = f"""
            movs r0, #4
            bl {img.addr(preset_handler)}
            bl {img.addr(preset_setup)}
        """
        retry_preset_radio = f"""
            ldrb r0, [r5]
            cmp r0, #0
            bne cb_done
            movs r0, #5
            bl {img.addr(preset_handler)}
        """
    call_touch_focus = ""
    if touch_focus is not None:
        call_touch_focus = f"""
            ldr r0, [r4, #4]
            mov r1, r4
            bl {img.addr(touch_focus)}
        """
    cave = img.inject(
        f"""
        b.w header_hook
        b.w menu_open_hook

        check_gates:
            {mount_check}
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

        header_hook:
            ldr r2, ={STOCK_GR_STRING:#x}
            cmp r1, r2
            beq header_is_gr
            b.w {TARGET_LV_LABEL_SET_TEXT:#x}
        header_is_gr:
            push {{r4, r5, r6, lr}}
            mov r4, r0
            mov r5, r1
            bl check_gates
            cmp r0, #0
            beq header_passthrough

            mov r0, r4
            movs r1, #0
            movs r2, #0x57
            bl {FN_LV_OBJ_GET_STYLE_PROP:#x}
            ldr r1, ={HEADER_NATIVE_FONT:#x}
            cmp r0, r1
            bne header_font_ok
            mov r0, r4
            ldr r1, ={fallback_font:#x}
            movs r2, #0
            bl {FN_LV_OBJ_SET_STYLE_TEXT_FONT:#x}

        header_font_ok:
            ldr r1, ={ENABLE_ADDRESS:#x}
            ldrb r0, [r1]
            cmp r0, #{ENABLE_VALUE:#x}
            beq header_use_plus
            adr.w r1, str_gr_minus
            b header_apply
        header_use_plus:
            adr.w r1, str_gr_plus
        header_apply:
            mov r0, r4
            pop {{r4, r5, r6, lr}}
            b.w {TARGET_LV_LABEL_SET_TEXT:#x}

        header_passthrough:
            mov r0, r4
            mov r1, r5
            pop {{r4, r5, r6, lr}}
            b.w {TARGET_LV_LABEL_SET_TEXT:#x}

        menu_open_hook:
            push {{r4, r5, r6, r7, r8, lr}}
            mov r4, r0

            ldr r1, ={ADDR_DRAWER_PARENT:#x}
            ldr r5, [r1]
            cmp r5, #0
            beq menu_done

            ldr r1, ={TILE_PTR_ADDRESS:#x}
            ldr r6, [r1]
            cmp r6, #0
            beq menu_check_gates

            mov r0, r6
            bl {FN_LV_OBJ_IS_VALID:#x}
            cmp r0, #0
            beq menu_clear_stale
            ldr r0, [r6, #4]
            cmp r0, r5
            beq menu_check_gates

        menu_clear_stale:
            ldr r1, ={TILE_PTR_ADDRESS:#x}
            movs r0, #0
            str r0, [r1]
            movs r6, #0

        menu_check_gates:
            bl check_gates
            cmp r0, #0
            bne menu_qualified

            cmp r6, #0

            beq menu_done
            ldr r1, ={TILE_PTR_ADDRESS:#x}
            movs r0, #0
            str r0, [r1]
            mov r0, r6
            bl {FN_LV_OBJ_DEL:#x}
            b menu_done

        menu_qualified:
            cmp r6, #0
            bne menu_done

            sub sp, sp, #16
            movw r0, #{TILE_W}
            str r0, [sp, #0]
            movs r0, #{TILE_H}
            str r0, [sp, #4]
            movs r0, #{TILE_STYLE}
            str r0, [sp, #8]
            mov r0, r5
            movs r1, #0
            movs r2, #{TILE_X}
            movw r3, #{TILE_Y}
            bl {FN_TILE_BTN_CREATE:#x}
            add sp, sp, #16
            mov r6, r0
            cmp r6, #0
            beq menu_done

            mov r0, r6
            movw r1, #{TILE_CLEAR_FLAGS:#x}
            bl {FN_LV_OBJ_CLEAR_FLAG:#x}

            @ Match the native drawer's white label color and centered alignment.
            bl {FN_GET_WHITE_RGB565:#x}
            mov r7, r0

            ldr r1, ={ENABLE_ADDRESS:#x}
            ldrb r0, [r1]
            cmp r0, #{ENABLE_VALUE:#x}
            beq menu_str_on
            adr.w r8, str_tile_off
            b menu_make_label
        menu_str_on:
            adr.w r8, str_tile_on

        menu_make_label:
            sub sp, sp, #16
            ldr r0, ={TILE_FONT:#x}
            str r0, [sp, #0]
            str r7, [sp, #4]
            str r8, [sp, #8]
            mov r0, r6
            movs r1, #{TILE_LABEL_ALIGN_CENTER}
            movs r2, #0
            movs r3, #0
            bl {FN_TILE_LABEL_CREATE:#x}
            add sp, sp, #16
            mov r7, r0
            cmp r7, #0
            beq menu_create_fail

            mov r0, r6
            adr.w r1, tile_click_cb
            orr r1, r1, #1
            movs r2, #{LV_EVENT_SHORT_CLICKED}
            mov r3, r7
            bl {FN_LV_OBJ_ADD_EVENT_CB:#x}
            cmp r0, #0
            beq menu_create_fail

            ldr r1, ={TILE_PTR_ADDRESS:#x}
            str r6, [r1]
            b menu_done

        menu_create_fail:
            mov r0, r6
            bl {FN_LV_OBJ_DEL:#x}

        menu_done:
            {setup_preset_row}
            mov r0, r4
            pop {{r4, r5, r6, r7, r8, lr}}
            b.w {TARGET_MENU_OPEN_ORIG:#x}

        tile_click_cb:
            push {{r4, r5, r6, lr}}
            mov r4, r0

            ldr r0, [r4, #4]
            ldr r1, ={TILE_PTR_ADDRESS:#x}
            ldr r1, [r1]
            cmp r1, #0
            beq cb_done
            cmp r0, r1
            bne cb_done

            ldr r1, ={ADDR_DRAWER_OPEN:#x}
            ldrb r0, [r1]
            cmp r0, #1
            bne cb_done

            bl check_gates
            cmp r0, #0
            beq cb_done
            {call_touch_focus}

            ldr r5, ={ENABLE_ADDRESS:#x}
            ldrb r0, [r5]
            cmp r0, #{ENABLE_VALUE:#x}
            beq cb_turn_off
            movs r0, #{ENABLE_VALUE:#x}
            strb r0, [r5]
            adr.w r1, str_tile_on
            b cb_update_label
        cb_turn_off:
            movs r0, #0
            strb r0, [r5]
            adr.w r1, str_tile_off

        cb_update_label:
            ldr r0, [r4, #0x0c]
            cmp r0, #0
            beq cb_refresh_header
            bl {TARGET_LV_LABEL_SET_TEXT:#x}

        cb_refresh_header:
            bl {FN_REFRESH_GR_HEADER:#x}
            {retry_preset_radio}

        cb_done:
            pop {{r4, r5, r6, pc}}

        .balign 4
        str_gr_plus:
            .asciz "Gr+"
        .balign 4
        str_gr_minus:
            .asciz "Gr-"
        .balign 4
        str_tile_on:
            .asciz "All-Shoot ON"
        .balign 4
        str_tile_off:
            .asciz "All-Shoot OFF"
        .ltorg
        """,
        "iT32 All-Shoot tile and Gr status indicator",
    )
    img.change(header_at, img.assemble(header_at, f"bl {img.addr(cave)}"),
               "Display the All-Shoot state in the Gr header")
    img.change(menu_at, img.assemble(menu_at, f"bl {img.addr(cave + 4)}"),
               "Add the All-Shoot control when the quick menu opens")
