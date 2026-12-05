import struct

from group_font_glyphs import extend_group_font, scaled_group_font
from receiver_group_palette import paint_group_picker


MANUAL = 0x1000ff20
MULTI = 0x1000ff34
METERING = 0x1000ff48


def extend_receiver_arrays(img):
    # Each native array needs seventeen slots including the local one.
    # Leave the sender's state at 0x1000ffa0 and its working records intact.
    img.change(0x3f366, img.assemble(0x3f366, "movw r1, #0xff20"),
               "Reserve six-letter and ten-digit receiver state after the display heap")
    # Include references introduced by the earlier sender patches.
    reference_area = (*range(0x260, 0x58a00, 4), *range(0x90274, img.free, 4))
    for original, extended in (
        (0x20000b05, MANUAL),
        (0x20000b11, MULTI),
        (0x20000b4b, METERING),
        (0x2000098c, 0x1000ff5c),
        (0x20000992, 0x1000ff70),
    ):
        for offset in range(6):
            pointer = struct.pack("<I", original + offset)
            for at in reference_area:
                if img.data[at:at+4] == pointer:
                    img.change(at, struct.pack("<I", extended + offset),
                               "Point firmware at the expanded receiver group array")

    defaults = img.inject(f"""
        push {{r0-r4,lr}}
        movs r0, #70
        ldr r1, ={MANUAL+6:#x}
        ldr r2, ={MULTI+6:#x}
        movs r3, #11
        movs r4, #0
        ldr ip, ={METERING+6:#x}
    next_slot:
        strb r0, [r1], #1
        strb r0, [r2], #1
        strb r4, [ip], #1
        subs r3, #1
        bne next_slot
        pop.w {{r0-r4,lr}}
        ldr ip, =0x20000ae0
        b.w 0x80151c8
    """, "Initialize the receiver's additional groups to the native manual and Multi defaults")
    img.jump(0x91c4, defaults, "Initialize all seventeen receiver group slots")

    for at, start, zero, continuation in (
        (0x239aa, "r1", "r0", 0x802f9b4),
        (0x24fc8, "r0", "r4", 0x8030fd2),
    ):
        for offset in range(0, 10, 2):
            assert img.instruction(at + offset).mnemonic == "strb"
        clear = img.inject(f"""
            push {{r2,r3}}
            mov r2, {start}
            movs r3, #17
        next_slot:
            strb {zero}, [r2], #1
            subs r3, #1
            bne next_slot
            pop {{r2,r3}}
            b.w {continuation:#x}
        """, "Clear all seventeen TTL metering slots during receiver reset")
        img.jump(at, clear, "Reset TTL metering for all receiver groups")


def patch_receiver_addressing(img):
    # Keep the six original logical indices. The ten digits follow F in RAM
    # and in the popup. The wireless address itself stays 0–9 or 0x0a–0x0f.
    for at, prefix, suffix in (
        (0x8596, "subs r0, r0, r1", "ldr r1, =0x2000082a\nb.w 0x801459c"),
        (0x22c84, "ldrb r0, [r0]\nsubs r0, r0, r3", "b.w 0x802ec8e"),
        (0x49e5c, "ldrb r0, [r2]\nsubs r0, r0, r1", "b.w 0x8055e66"),
    ):
        to_wire = img.inject(f"""
            {prefix}
            cmp r0, #6
            ite lo
            addlo r0, #10
            subhs r0, #6
            {suffix}
        """, "Encode the logical receiver group as the native wireless address")
        img.jump(at, to_wire, "Support digit addresses when updating the receiver group")

    for at, reg, prefix, suffix in (
        (0x17cfa, "r0", "", "add r0, r1\nb.w 0x8023cfe"),
        (0x49904, "r1", "", "add r0, r1\nldr r1, =0x20000b3b\nb.w 0x805590a"),
    ):
        to_index = img.inject(f"""
            {prefix}
            cmp {reg}, #10
            ite lo
            addlo {reg}, #6
            subhs {reg}, #10
            {suffix}
        """, "Decode the native wireless address into the receiver group index")
        img.jump(at, to_index, "Restore or highlight any of the sixteen receiver groups")

    for at in (0x20c48, 0x49e68, 0x4d0ce):
        source = "r5" if at == 0x4d0ce else "r4"
        assert img.instruction(at).op_str == f"r0, {source}, #0xa"
        img.change(at, img.assemble(at, f"mov.w r0, {source}"), "Validate the full receiver address byte")
        assert img.instruction(at + 4).op_str == "r0, #5"
        img.change(at + 4, img.assemble(at + 4, "cmp r0, #16"), "Allow receiver addresses 0 through 15")

    assert img.instruction(0x4d4b2).op_str == img.instruction(0x4d4b6).op_str == "r0, #5"
    img.change(0x4d4b2, img.assemble(0x4d4b2, "cmp r0, #16"), "Preserve the selected receiver group across modes")
    img.change(0x4d4b6, img.assemble(0x4d4b6, "movs r0, #16"), "Clamp the receiver index to the last valid slot")


def patch_receiver_chooser(img):
    # The popup's original bold font already includes digits. The smaller
    # badge keeps its exact original A–F glyphs and receives matching digits.
    badge_pointer = 0x49fd4
    assert struct.unpack_from("<I", img.data, badge_pointer)[0] == 0x0807867c
    badge = extend_group_font(img, 0x0807867c, 0x0807a6e8, "0123456789", match_letter="D")
    img.change(badge_pointer, struct.pack("<I", badge), "Draw bold digits on the Receiver badge")
    grid_font = 0x0807a6e8
    small_f = scaled_group_font(img, grid_font, grid_font, "F", f_adjustment=(0.92, 3))
    format_label = img.inject(f"""
        cmp r4, #5
        bne original
        push {{r0-r2,lr}}
        ldr r1, ={small_f:#x}
        movs r2, #0
        bl 0x804ff04
        pop.w {{r0-r2,lr}}
    original:
        b.w 0x804ac0a
    """, "Align the smaller bold F with the other Receiver letters")
    # Keep the first four widget pointers in their native table. Find the
    # extra controls by walking the popup's child array after title/back.
    assert img.instruction(0x4e884).op_str == "r4, #4"
    img.change(0x4e884, img.assemble(0x4e884, "cmp r4, #16"), "Build sixteen receiver group buttons")
    img.change(0x4e814, img.assemble(0x4e814, "mov.w r8, #42"), "Fit two receiver group rows")
    img.change(0x4e818, img.assemble(0x4e818, "movs r0, #36\nstr r0, [sp]"),
               "Use equal-width group buttons")

    for at, slot, stock_call, target, continuation in (
        (0x4e836, 0x58, 0x804fed8, 0x804fed8, 0x805a83c),
        (0x4e87a, 0x68, 0x804ac0a, img.base + format_label, 0x805a880),
    ):
        assert img.instruction(at).mnemonic == "str"
        assert img.instruction(at + 2).op_str == f"#{stock_call:#x}"
        gate = img.inject(f"""
            cmp r4, #4
            it lo
            strlo r0, [r5,#{slot}]
            bl {target:#x}
            b.w {continuation:#x}
        """, "Preserve the four original receiver widget slots")
        img.change(at, img.assemble(at, f"b.w {img.addr(gate)}\nnop"),
                   "Keep extra receiver group widgets in the popup child array")

    glyph = img.inject("""
        cmp r4, #6
        ite lo
        addlo.w r2, r4, #0x41
        addhs.w r2, r4, #0x2a
        b.w 0x805a878
    """, "Label the group buttons A–F and 0–9")
    img.jump(0x4e874, glyph, "Draw the native letter or digit for the group")

    position = img.inject("""
        movs r4, #0
    next_button:
        ldr r0, [r6,#0x54]
        adds r1, r4, #2
        bl 0x804cbc0
        and r1, r4, #7
        movs r2, #39
        mul r1, r1, r2
        adds r1, #5
        lsrs r2, r4, #3
        movs r3, #48
        mul r2, r2, r3
        adds r2, #44
        bl 0x804fa1a
        adds r4, #1
        cmp r4, #16
        blo next_button
        b.w 0x805a8b0
    """, "Place sixteen receiver group buttons in two rows")
    img.jump(0x4e888, position, "Lay out all receiver groups")

    select = img.inject("""
        ldr r2, [r5,#0x64]
        cmp r2, r4
        beq select_d
        push {r0,r1,r3,r6,r7,lr}
        movs r6, #4
        ldr r7, [r5,#0x54]
    next_button:
        mov r0, r7
        adds r1, r6, #2
        bl 0x804cbc0
        cmp r0, r4
        beq select_extra
        adds r6, #1
        cmp r6, #16
        blo next_button
        pop.w {r0,r1,r3,r6,r7,lr}
        b.w 0x802ec7e
    select_extra:
        mov r2, r6
        pop.w {r0,r1,r3,r6,r7,lr}
        ldrb.w ip, [r1]
        add r2, ip
        b.w 0x802ec7c
    select_d:
        ldrb r2, [r1]
        adds r2, #3
        b.w 0x802ec7c
    """, "Route any extra receiver group through the native setter")
    img.jump(0x22c70, select, "Select the extra receiver group buttons")

    assert img.instruction(0x4d0f2).op_str == "r4, #0"
    assert img.instruction(0x4d0f4).op_str == "r7, r5, #0xa"
    assert img.instruction(0x43dfa).op_str == "r1, #0x30"
    assert img.instruction(0x43e10).op_str == "r1, #0x32"
    body = paint_group_picker(0x54, "0x804cbc0", "0x804fdc8", "0x804fdea",
                             "0x804fe0c", "0x804feec")
    highlight = img.inject(body, "Color all Receiver groups from the original palette")
    img.jump(0x4d0f2, highlight, "Color all Receiver groups and outline the active tile")


def patch_receiver_e(img):
    extend_receiver_arrays(img)
    patch_receiver_addressing(img)
    patch_receiver_chooser(img)
