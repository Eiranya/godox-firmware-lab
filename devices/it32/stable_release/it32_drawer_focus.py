"""Extend the native iT32 drawer focus order with its two custom controls."""

from it32_all_shoot_ui import ADDR_DRAWER_OPEN, ADDR_DRAWER_PARENT, TILE_PTR_ADDRESS
from it32_preset_ui import PRESET_FOCUS, PRESET_PRESS, PRESET_UI_STATE

DRAWER_GROUP = 0x20001058
APPEND_NATIVE_ITEM = 0x0803E11C
ENCODER_PREV = 0x0803F448
ENCODER_NEXT = 0x0803F472

GROUP_ADD = 0x08048330
GROUP_FOCUS = 0x0804854C
GROUP_FOCUS_OBJ = 0x0804842C
GROUP_NEXT = 0x08048400
GROUP_PREV = 0x08048508
OBJ_ADD_FLAG = 0x0804B792
OBJ_ADD_STATE = 0x0804B806
OBJ_IS_VALID = 0x0804E4B4
OBJ_INVALIDATE = 0x0804E398
SCROLL_ON_FOCUS = 0x400

NATIVE_TILE_EVENT_HOOK = 0x08015BF0
NATIVE_TILE_EVENT_TARGET = 0x08061B6C
INDEV_POINTER = 0x2000104C
LV_EVENT_SHORT_CLICKED = 4
LV_STATE_FOCUS_KEY = 4


def install_drawer_focus(img):
    cave = img.inject(
        f"""
        b.w append_drawer
        b.w encoder_next
        b.w encoder_prev
        b.w native_tile_event_hook
        b.w touch_focus_helper

        append_drawer:
            push {{r4-r8, lr}}
            mov r4, r0
            bl {GROUP_ADD:#x}
            ldr r7, ={PRESET_UI_STATE:#x}
            movs r0, #0
            strb r0, [r7, #{PRESET_FOCUS}]
            strb r0, [r7, #{PRESET_PRESS}]
            cbz r4, append_done
            ldr r5, ={ADDR_DRAWER_PARENT:#x}
            ldr r5, [r5]
            cbz r5, append_done
            ldr r0, ={TILE_PTR_ADDRESS:#x}
            ldr r6, [r0]
            bl add_drawer_item
            ldr r6, [r7]
            bl add_drawer_item
        append_done:
            pop {{r4-r8, pc}}

        add_drawer_item:
            push {{r8, lr}}
            cbz r6, add_item_done
            mov r0, r6
            bl {OBJ_IS_VALID:#x}
            cbz r0, add_item_done
            ldr r1, [r6, #4]
            cmp r1, r5
            bne add_item_done
            mov r0, r6
            movw r1, #{SCROLL_ON_FOCUS:#x}
            bl {OBJ_ADD_FLAG:#x}
            mov r0, r4
            mov r1, r6
            bl {GROUP_ADD:#x}
        add_item_done:
            pop {{r8, pc}}

        encoder_next:
            movs r1, #1
            b encoder_step
        encoder_prev:
            mov.w r1, #-1
        encoder_step:
            push {{r4-r8, lr}}
            mov r4, r0
            mov r5, r1
            ldr r2, ={DRAWER_GROUP:#x}
            ldr r2, [r2]
            cmp r4, r2
            bne stock_step
            ldr r2, ={ADDR_DRAWER_OPEN:#x}
            ldrb r2, [r2]
            cmp r2, #1
            bne stock_step
            ldr r6, ={PRESET_UI_STATE:#x}
            ldr r7, [r6]
            cbz r7, stock_step
            bl {GROUP_FOCUS:#x}
            mov r8, r0
            cmp r8, r7
            bne change_object
            ldrb r1, [r6, #{PRESET_FOCUS}]
            cbz r1, enter_strip
            adds r1, r1, r5
            cmp r1, #1
            blt change_object
            cmp r1, #5
            ble set_zone

        change_object:
            bl step_native
            mov r0, r4
            bl {GROUP_FOCUS:#x}
            cmp r0, r7
            bne step_done
            cmp r8, r7
            beq step_done
        enter_strip:
            cmp r5, #0
            ite gt
            movgt r1, #1
            movle r1, #5
        set_zone:
            strb r1, [r6, #{PRESET_FOCUS}]
            mov r0, r7
            bl {OBJ_INVALIDATE:#x}
            b step_done

        stock_step:
            bl step_native
        step_done:
            pop {{r4-r8, pc}}

        step_native:
            mov r0, r4
            cmp r5, #0
            blt step_prev
            b.w {GROUP_NEXT:#x}
        step_prev:
            b.w {GROUP_PREV:#x}

        native_tile_event_hook:
            push {{r0, r4, r5, lr}}
            mov r1, r0
            ldr r0, [r1, #4]
            bl touch_focus_helper
            pop {{r0, r4, r5, lr}}
            b.w {NATIVE_TILE_EVENT_TARGET:#x}

        @ r0 = target lv_obj_t *, r1 = lv_event_t *
        touch_focus_helper:
            push {{r4, r5, r6, lr}}
            mov r4, r0
            mov r5, r1
            cbz r4, tf_done
            cbz r5, tf_done
            ldrb r0, [r5, #8]
            cmp r0, #{LV_EVENT_SHORT_CLICKED}
            bne tf_done
            ldr r0, [r5, #0x10]
            cbz r0, tf_done
            ldr r1, ={INDEV_POINTER:#x}
            ldr r1, [r1]
            cmp r0, r1
            bne tf_done
            ldr r0, ={ADDR_DRAWER_OPEN:#x}
            ldrb r0, [r0]
            cmp r0, #1
            bne tf_done
            ldr r0, [r4, #4]
            ldr r1, ={ADDR_DRAWER_PARENT:#x}
            ldr r1, [r1]
            cmp r0, r1
            bne tf_done
            mov r0, r4
            bl {GROUP_FOCUS_OBJ:#x}
            mov r0, r4
            movs r1, #{LV_STATE_FOCUS_KEY}
            bl {OBJ_ADD_STATE:#x}
        tf_done:
            pop {{r4, r5, r6, pc}}
        .ltorg
        """,
        "Use the native drawer group and five subitems of the existing preset strip",
    )
    for address, opcode, stock, target in (
        (APPEND_NATIVE_ITEM, "b.w", GROUP_ADD, cave),
        (ENCODER_NEXT, "bl", GROUP_NEXT, cave + 4),
        (ENCODER_PREV, "bl", GROUP_PREV, cave + 8),
        (NATIVE_TILE_EVENT_HOOK, "bl", NATIVE_TILE_EVENT_TARGET, cave + 12),
    ):
        offset = address - img.base
        insn = img.instruction(offset)
        assert (insn.mnemonic, insn.op_str) == (opcode, f"#{stock:#x}"), insn
        img.change(offset, img.assemble(offset, f"{opcode} {img.addr(target)}"),
                   "Extend the native quick-menu dial order")
    return cave + 16
