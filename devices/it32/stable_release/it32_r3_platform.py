from pathlib import Path
import struct

from it32_center_touch import install_it32_center_touch

from firmware_work import Image


def power_table(img, addr, length, refs, *, packed=False, fixed_prefix=False, rows=1, stride=None, extra_steps=20):
    start = addr - img.base
    data = bytearray()
    mask = 0x3ff if packed else 0xffff
    for row in range(rows):
        vals = struct.unpack_from(f"<{length}H", img.original, start + 2 * length * row)
        smallest, one_stop_up = vals[0] & mask, vals[10] & mask
        ratio = smallest / one_stop_up if 0 < smallest < one_stop_up else 0.78
        extension = [
            vals[0] if fixed_prefix else (vals[0] & ~mask) | max(1, round(smallest * ratio ** (step / 10)))
            for step in range(extra_steps, 0, -1)
        ]
        entries = extension + list(vals)
        if stride is not None:
            entries += [0] * (stride - len(entries))
        data.extend(struct.pack(f"<{len(entries)}H", *entries))
    table = img.reserve(data, "Two additional manual stops in flash timing table")
    for reference in refs:
        assert struct.unpack_from("<I", img.original, reference)[0] == addr
        img.ptr(reference, table, "Expanded timing table")


def lower_table_it32(img, addr, length, refs, **kwargs):
    max_manual_power = getattr(img, "max_manual_power", 130)
    if "stride" in kwargs:
        kwargs["stride"] = 112 if max_manual_power == 100 else 144
    kwargs.setdefault("extra_steps", 20 if max_manual_power == 100 else 50)
    power_table(img, addr, length, refs, **kwargs)


def stride_it32(img, s, d, tmp, first, second):
    max_manual_power = getattr(img, "max_manual_power", 130)
    if max_manual_power == 100:
        ops = ((first, f"rsb {tmp}, {s}, {s}, lsl #3"), (second, f"lsl.w {d}, {tmp}, #4"))
        desc = "112-entry timing row stride"
    else:
        ops = ((first, f"add.w {tmp}, {s}, {s}, lsl #3"), (second, f"lsl.w {d}, {tmp}, #4"))
        desc = "144-entry timing row stride"
    for at, patch in ops:
        b = img.assemble(at, patch)
        assert len(b) == 4
        img.change(at, b, desc)


def patch_bars(img):
    # The thin yellow bar is 1+depth, while the interactive slider tracks
    # either deci-EV (100/130 positions) or third-EV (30/39 positions).
    max_manual_power = getattr(img, "max_manual_power", 130)
    third_steps = 30 if max_manual_power == 100 else 39
    Image.imm(img, 71, max_manual_power + 1, [0x4d3fa,0x4d574,0x4d754], "Yellow manual-power bar range")
    Image.imm(img, 70, max_manual_power, [0x4d408,0x4d582,0x4d766,0x4d2c6,0x4d43c,0x4d444,
                            0x4d5ae,0x4d5b6,0x4d802,0x4d80a,0x4d80e], "Manual-power bar and slider bounds")
    Image.imm(img, 21, third_steps, [0x4d2ca,0x4d426,0x4d42e,0x4d5a0,0x4d5a8,
                           0x4d784,0x4d78c,0x4d790,0x198ae,0x198b2,0x198f2,0x198fa,
                           0x19a76,0x19a7a,0x19a7c,0x1a508,0x1a50c,0x1a54c,
                           0x1a550,0x1a562,0x1a566,0x1a568,0x1ebb4,0x1ebb8,
                           0x1ebf8,0x1ebfc,0x1ec0e,0x1ec12,0x1ec14], "Third-EV sliders track extended stops")


def patch_display(img):
    max_manual_power = getattr(img, "max_manual_power", 130)
    if max_manual_power == 100:
        main = img.inject("""
            cmp r0, #90
            bhi small
            rsb.w r0, r0, #90
            b.w 0x8020078
        small:
            ldr r2, =0x20000e28
            cmp r0, #100
            it hi
            movhi r0, #100
            rsb.w r1, r0, #100
            mov.w r0, #1024
            strb r1, [r2,#4]
            strh r0, [r2,#0x16]
            b.w 0x8020130
        """, "Display 1/1024 on body and master manual pages")
        img.jump(0x14074, main, "Extended manual denominator")
        rx = img.inject("""
            cmp r0, #90
            bhi small
            rsb.w r0, r0, #90
            b.w 0x802124a
        small:
            mov.w r0, #1024
            strh r0, [r1,#0x18]
            b.w 0x80212de
        """, "Display 1/1024 on radio receiver page")
        img.jump(0x15246, rx, "Extended receiver denominator")
        return
    main = img.inject("""
        cmp r0, #90
        bhi small
        rsb.w r0, r0, #90
        b.w 0x8020078
    small:
        ldr r2, =0x20000e28
        cmp r0, #100
        bhi over_1024
        rsb.w r1, r0, #100
        mov.w r0, #1024
        b show
    over_1024:
        cmp r0, #110
        bhi over_2048
        rsb.w r1, r0, #110
        mov.w r0, #2048
        b show
    over_2048:
        cmp r0, #120
        bhi over_4096
        rsb.w r1, r0, #120
        mov.w r0, #4096
        b show
    over_4096:
        rsb.w r1, r0, #130
        mov.w r0, #8192
    show:
        strb r1, [r2,#4]
        strh r0, [r2,#0x16]
        b.w 0x8020130
    """, "Display 1/1024..1/8192 on body and master manual pages")
    img.jump(0x14074, main, "Extended manual denominator")
    rx = img.inject("""
        cmp r0, #90
        bhi small
        rsb.w r0, r0, #90
        b.w 0x802124a
    small:
        cmp r0, #100
        bhi rx_2048
        mov.w r0, #1024
        b rx_show
    rx_2048:
        cmp r0, #110
        bhi rx_4096
        mov.w r0, #2048
        b rx_show
    rx_4096:
        cmp r0, #120
        bhi rx_8192
        mov.w r0, #4096
        b rx_show
    rx_8192:
        mov.w r0, #8192
    rx_show:
        strh r0, [r1,#0x18]
        b.w 0x80212de
    """, "Display 1/1024..1/8192 on radio receiver page")
    img.jump(0x15246, rx, "Extended receiver denominator")


def patch_group_touch(img, badge_target, edit_outline):
    confirm_row = img.inject("""
        push {r4-r6,lr}
        mov r4, r0
        bl 0x804cd88
        cbz r0, confirm_done
        mov r5, r0
        bl 0x804854c
        cmp r0, r4
        beq confirm_target
        ldr r1, =0x20000b1a
        movs r2, #0
        strb r2, [r1]
        mov r0, r5
        movs r1, #0
        bl 0x80486f4
    confirm_target:
        mov r0, r4
        bl 0x804842c
        mov r0, r4
        movs r1, #6
        bl 0x804b806
        mov r0, r5
        movs r1, #1
        bl 0x80486f4
    confirm_done:
        pop {r4-r6,pc}
    """, "Confirm a sender row and leave the previous row's edit state")
    touch_action = img.inject(f"""
        push {{r4,lr}}
        mov r4, r0
        bl 0x804cd88
        cbz r0, touch_done
        bl 0x804854c
        cmp r0, r4
        bne touch_select
        movs r0, #1
        pop {{r4,pc}}
    touch_select:
        mov r0, r4
        bl {img.addr(confirm_row)}
    touch_done:
        movs r0, #0
        pop {{r4,pc}}
    """, "Select another sender row or request a mode change on the current row")

    # Enter the stock main Gr long-press mode update with the selected row.
    # Keep its call frame, accessory limits, display refresh and send path.
    callback = img.inject(f"""
        push {{r0,lr}}
        push.w {{r0,r4-r11,lr}}
        ldr r1, [r0,#12]
        cmp r1, #4
        bhs ignore
        ldr r2, =0x20000bde
        ldrb r2, [r2]
        cbnz r2, ignore
        ldr r2, =0x20000af9
        ldrb r2, [r2]
        ands r2, r2, #3
        cmp r2, #2
        beq ignore
        ldr r8, =0x20000aea
        strb r1, [r8]
        ldr r0, =0x200019ec
        ldr.w r0, [r0,r1,lsl #2]
        bl {img.addr(touch_action)}
        cbz r0, ignore
        movs r4, #0xff
        ldr r7, =0x20000da4
        mov.w r11, #1
        mov.w r9, #0
        adr.w r0, finish_badge
        adds r0, #1
        str r0, [sp,#36]
        b.w 0x8025d4a
    ignore:
        pop.w {{r3,r4-r11,lr}}
        pop {{r0,pc}}
    finish_badge:
        @ The stock mode change clears the key-focus state. Confirm the
        @ tapped row after the release and clear the previous edit.
        ldr r0, [sp]
        ldr r1, [r0,#12]
        ldr r0, =0x200019ec
        ldr.w r0, [r0,r1,lsl #2]
        bl {img.addr(confirm_row)}
        pop {{r0,pc}}
    """, "Select a native Gr row first and cycle its mode on subsequent taps")

    bind_center, eligible = install_it32_center_touch(img, callback)

    # Register the stock records' mode adapter on the original group names.
    register = img.inject(f"""
        push.w {{r0-r4,lr}}
        cmp r4, #4
        bhs done
        ldr r0, [r5,#4]
        bl {img.addr(edit_outline)}
        ldr r0, [r5,#4]
        ldr r1, [r5,#0x14]
        bl {img.addr(badge_target)}
        ldr r1, ={img.base + callback + 1:#x}
        movs r2, #4
        mov r3, r4
        bl 0x804b6f0
        ldr r0, =0x200019e8
        rsb r1, r4, r4, lsl #3
        add.w r0, r0, r1, lsl #2
        ldr r0, [r0,#0x64]
        mov r1, r4
        bl {img.addr(bind_center)}
    done:
        pop.w {{r0-r4,lr}}
        b.w 0x804fed8
    """, "Attach one click handler to each native Gr group badge")
    at = 0x19302
    assert img.instruction(at).mnemonic == "bl"
    assert img.instruction(at).op_str == "#0x804fed8"
    img.change(at, img.assemble(at, f"bl {img.addr(register)}"), "Register native Gr badge touch during row construction")
    patch_native_group_rotary(img)
    return bind_center, eligible, touch_action, confirm_row


def patch_native_group_rotary(img):
    shared = img.inject("""
        push {r0-r3,r4-r7,r12,lr}
        ldr r4, =0x20000b1a
        ldrb r5, [r4]
        cbnz r5, passthrough
        ldr r0, =0x20000be3
        ldrb r0, [r0]
        cmp r0, #1
        bne passthrough
        ldr r0, =0x20000828
        ldrb r0, [r0]
        cmp r0, #3
        bne passthrough
        ldr r0, =0x20000af9
        ldrb r0, [r0]
        ands r0, r0, #3
        cmp r0, #2
        beq passthrough
        ldr r0, =0x20000db4
        ldrb r0, [r0]
        cbnz r0, passthrough
        ldr r0, =0x20000bde
        ldrb r0, [r0]
        cbnz r0, passthrough
        ldr r0, =0x20001058
        ldr r5, [r0]
        cbz r5, passthrough
        mov r0, r5
        bl 0x8048540
        cbz r0, passthrough
        mov r0, r5
        bl 0x804854c
        cbz r0, passthrough
        ldr r1, =0x200019ec
        movs r2, #0
    find_native_row:
        ldr.w r3, [r1,r2,lsl #2]
        cmp r0, r3
        beq matched_native_row
        adds r2, #1
        cmp r2, #4
        blo find_native_row
    passthrough:
        pop {r0-r3,r4-r7,r12,lr}
        bx r12
    matched_native_row:
        ldr r0, =0x20000aea
        strb r2, [r0]
        movs r0, #0x11
        strb r0, [r4]
        ldr r0, [sp,#32]
        blx r0
        movs r0, #0
        strb r0, [r4]
        pop {r0-r3,r4-r7,r12,pc}
    """, "Shared native Gr rotary wrapper for LVGL touch edit")

    for addr, target, target_thumb, note in (
        (0x080144FE, "#0x801d860", 0x0801D861, "Hook native Gr brighter rotary tick"),
        (0x08014516, "#0x801493c", 0x0801493D, "Hook native Gr darker rotary tick"),
    ):
        at = addr - img.base
        stub = img.inject(f"""
            ldr r12, ={target_thumb:#x}
            b.w {img.addr(shared)}
        """, f"{note} stub")
        assert img.instruction(at).mnemonic == "bl"
        assert img.instruction(at).op_str == target
        img.change(at, img.assemble(at, f"bl {img.addr(stub)}"), note)

    set_exit = img.inject("""
        push {r0-r1,r4-r6,lr}
        mov r4, r0
        ldr r0, =0x20001050
        ldr r0, [r0]
        cmp r5, r0
        bne passthrough_state
        ldr r0, =0x20000be3
        ldrb r0, [r0]
        cmp r0, #1
        bne passthrough_state
        ldr r0, =0x20000828
        ldrb r0, [r0]
        cmp r0, #3
        bne passthrough_state
        ldr r0, =0x20000af9
        ldrb r0, [r0]
        ands r0, r0, #3
        cmp r0, #2
        beq passthrough_state
        ldr r0, =0x20000db4
        ldrb r0, [r0]
        cbnz r0, passthrough_state
        ldr r0, =0x20000bde
        ldrb r0, [r0]
        cbnz r0, passthrough_state
        ldr r0, =0x20001058
        ldr r6, [r0]
        cbz r6, passthrough_state
        mov r0, r6
        bl 0x8048540
        cbz r0, passthrough_state
        mov r0, r6
        bl 0x804854c
        cmp r0, r4
        bne passthrough_state
        ldr r1, =0x200019ec
        movs r2, #0
    find_native_exit:
        ldr.w r3, [r1,r2,lsl #2]
        cmp r0, r3
        beq matched_native_exit
        adds r2, #1
        cmp r2, #4
        blo find_native_exit
    passthrough_state:
        pop {r0-r1,r4-r6,lr}
        b.w 0x804dd18
    matched_native_exit:
        mov r0, r6
        movs r1, #0
        bl 0x80486f4
        movs r0, #1
        add sp, #8
        pop {r4-r6,pc}
    """, "Exit LVGL touch edit on physical SET for native Gr rows")

    at = 0x0802C278 - img.base
    assert img.instruction(at).mnemonic == "bl"
    assert img.instruction(at).op_str == "#0x804dd18"
    img.change(at, img.assemble(at, f"bl {img.addr(set_exit)}"), "Hook native Gr physical SET state check")


def patch_sender_d_link(img):
    # The immediately following SRAM block is the raw accessory command
    # buffer. Move the per-group six-byte working records to a dedicated area
    # reset by the firmware's scatter loader.
    base = 0x1000ffc0
    image_addr = struct.pack("<I",0x20001451)
    refs = [0xd074,0x11124,0x114e0,0x1171c,0x18014,0x1c960,0x1d20c,0x1d63c,0x1db0c,0x326a4]
    assert refs == [i for i in range(0,0x58a00,4) if img.original[i:i+4] == image_addr]
    for ref in refs:
        img.change(ref, struct.pack("<I",base), "Relocate the group records away from the hotshoe RX buffer")
    img.change(0x3f366, img.assemble(0x3f366,"movw r1, #0xffa0"), "Reserve extended sender state and the group records after the display heap")

    max_manual_power = getattr(img, "max_manual_power", 130)
    # Preserve the appended D1 mode/power pair, limited to Manual and OFF.
    out = img.inject(f"""
        cmp r2, #4
        bhs after_c
        b.w 0x8028768
    after_c:
        ldr r0, =0x200000bc
        ldrb r0, [r0]
        cmp r0, #2
        blo out_done
        cmp r0, #7
        bhi out_done
        cmp r0, #6
        beq out_done
        ldr r0, =0x200000c9
        ldrb r0, [r0]
        cmp r0, #1
        bne out_done
        ldr r0, =0x200000cf
        ldrb r0, [r0]
        cmp r0, #4
        bne out_done
        ldr r0, =0x20000afe
        ldrb r1, [r0]
        ldr r0, =0x20000b09
        ldrb r0, [r0]
        cmp r0, #{max_manual_power}
        bls valid_power
        movs r0, #70
        b report_off
    valid_power:
        cmp r1, #1
        beq write_arg
    report_off:
        movs r1, #2
    write_arg:
        strb.w r1, [r8,#0x15]
        strb.w r0, [r8,#0x16]
    out_done:
        b.w 0x80287e2
    """, "Populate the fifth hotshoe group record")
    img.jump(0x1c7de, out, "Report D using the original hotshoe frame format")

    # Keep the stock B7 copy loop. Protect against stale TTL state even if a
    # reply arrives before the added row has normalized its saved mode.
    skip = img.inject("""
        cmp r0, #4
        bne stock_ttl
        cmp r1, #1
        bne stock_ttl
        ldr r2, =0x200000bc
        ldrb r2, [r2]
        cmp r2, #2
        blo stock_ttl
        cmp r2, #7
        bhi stock_ttl
        cmp r2, #6
        beq stock_ttl
        b.w 0x8029c78
    stock_ttl:
        add.w r2, ip, r3, lsl #1
        b.w 0x8029b80
    """, "Suppress TTL power for the added manual/off D")
    assert img.instruction(0x1db7c).op_str == "r2, ip, r3, lsl #1"
    img.jump(0x1db7c, skip, "Keep native TTL and reject legacy TTL for added D")


def patch_canon_gr_power(img):
    max_manual_power = img.max_manual_power
    hook = 0x11070
    assert bytes(img.data[hook - 2:hook + 4]) == bytes.fromhex("5a 29 88 bf 5a 21")
    # The Canon Gr B0 handler has already compared the incoming manual power
    # in r1 with the legacy 1/512 limit. Keep a lower local setting on that echo.
    power = img.inject(f"""
        bne clamp_power
        push {{r3}}
        ldr ip, =0x20000afa
        ldrb.w r3, [ip, r2]
        cmp r3, #1
        bne restore_packet
        ldr ip, =0x1000ff20
        ldrb.w r3, [ip, r2]
        cmp r3, #90
        bls restore_packet
        cmp r3, #{max_manual_power}
        it ls
        movls r1, r3
    restore_packet:
        pop {{r3}}
    clamp_power:
        cmp r1, #{max_manual_power}
        it hi
        movhi r1, #{max_manual_power}
        b.w 0x0801d074
        .ltorg
    """, "Preserve extended Canon Gr manual power during hotshoe updates")
    img.jump(hook, power, "Use the extended range for Canon Gr B0 manual power")


def patch_canon_single_power(img):
    max_manual_power = img.max_manual_power
    hook = 0x110d6
    assert bytes(img.data[hook - 2:hook + 4]) == bytes.fromhex("5a 28 88 bf 5a 20")
    # The preceding CMP leaves r0 compared to the old 1/512 limit. The
    # native continuation stores the result into the Wi-Off power slot at r5.
    power = img.inject(f"""
        bne clamp_power
        ldr ip, =0x20000828
        ldrb.w ip, [ip]
        cmp ip, #0
        bne clamp_power
        ldr ip, =0x20000af9
        ldrb.w ip, [ip]
        and.w ip, ip, #3
        cmp ip, #1
        bne clamp_power
        ldrb.w ip, [r5]
        cmp ip, #90
        bls clamp_power
        cmp ip, #{max_manual_power}
        it ls
        movls r0, ip
    clamp_power:
        cmp r0, #{max_manual_power}
        it hi
        movhi r0, #{max_manual_power}
        b.w 0x0801d0da
        .ltorg
    """, "Preserve extended Canon Wi-Off single M power during hotshoe updates")
    img.jump(hook, power, "Use the extended range for Canon single B0 manual power")
