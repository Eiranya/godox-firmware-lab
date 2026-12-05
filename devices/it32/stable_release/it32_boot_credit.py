"""Add the credit to both iT32 V1.18 startup screens."""

import struct

# 21px, 4bpp glyphs rasterized from Noto Sans SC Medium,
# sorted by Unicode codepoint: '-', '件', '固', '改', '汪', '洋', '编'.
_BOOT_CREDIT_GLYPHS = (
    {
        "point": 45, "advance": 128, "width": 6, "height": 2, "x": 1, "y": 5,
        "hex": (
            "ffffffffffff"
        ),
    },
    {
        "point": 20214, "advance": 336, "width": 20, "height": 20, "x": 0, "y": -2,
        "hex": (
            "00004d600000dd0000000000af50ac20ff0000000001fe10ef10ff0000000008f902fc00ff000000001ff307ffeeffee"
            "ee90008ff00bffffffffffa003fff02fd000ff0000000cfff09f8000ff0000007ffff0bf2000ff0000002f7df0040000"
            "ff000000070df0000000ff000000000df0dffffffffffff9000df0deeeeeffeeeee9000df0000000ff000000000df000"
            "0000ff000000000df0000000ff000000000df0000000ff000000000df0000000ff000000000df0000000ff000000000d"
            "f0000000ff000000"
        ),
    },
    {
        "point": 22266, "advance": 336, "width": 19, "height": 19, "x": 1, "y": -2,
        "hex": (
            "2ddddddddddddddddd32fffffffffffffffff42fd0000004300000cf42fd000000fd00000cf42fd000000fd00000cf42"
            "fd0affffffffffacf42fd069999ff99996cf42fd000000fd00000cf42fd000000fd00000cf42fd00dffffffff00cf42f"
            "d00df88888ef00cf42fd00df00000df00cf42fd00df00000df00cf42fd00dffffffff00cf42fd0068888888800cf42fd"
            "0000000000000cf42fffffffffffffffff42ffdddddddddddddff42fd0000000000000cf40"
        ),
    },
    {
        "point": 25913, "advance": 336, "width": 20, "height": 20, "x": 1, "y": -2,
        "hex": (
            "0000000000077200000034444444000ef20000009fffffff003fd00000006aaaaaff006f90000000000000ff00fffddd"
            "ddd0000000ff02fffffffff0000000ff08ff0006fb00000000ff0dff1009f8007fffffff7fff500cf5007ffeeeefff9f"
            "a01ff1007f9000007b0ee05fb0007f9000000109f5bf70007f9000000004fffe10007f9000000000cff800007f90005a"
            "0000cff300007f949eff1004fffb00009fffffa5006ffbefb100fffd71002aff903efd40ff400001eff80003dfe21000"
            "00007c3000001950"
        ),
    },
    {
        "point": 27754, "advance": 336, "width": 20, "height": 20, "x": 1, "y": -2,
        "hex": (
            "0030000000000000000007fc400000000000000005cffb2aeeeeeeeeeee10005dd1aeeefffeeeee1000013000001ff00"
            "0000000000000001ff000000182000000001ff000000affa30000001ff00000016eff2000001ff00000000189005ddde"
            "ffddddb000000006ffffffffffd0000022000001ff0000000000be200001ff0000000004fe100001ff000000001df500"
            "0001ff000000009fc0000001ff00000004ff30000001ff0000001df800affffffffffff62dd1009ddddeffddddd50130"
            "0000000000000000"
        ),
    },
    {
        "point": 27915, "advance": 336, "width": 20, "height": 20, "x": 0, "y": -2,
        "hex": (
            "003000004b300002b60005fc30007fc00008f90002bff8000df6001ee2000006fe2005f9008f80000000341eeffeeeff"
            "fee50000001ffffffffffff50a4000000000ff0000007ff910000000ff00000006efd2000000ff000000002bd106ffff"
            "ffffff9000002005ddddffdddd80000050000000ff0000000004f8000000ff000000000bf5aeeeeeffeeeeeb004fd0bf"
            "fffffffffffc00bf70000000ff00000004fe10000000ff0000000df700000000ff0000001be100000000ff0000000030"
            "00000000ff000000"
        ),
    },
    {
        "point": 32534, "advance": 336, "width": 20, "height": 20, "x": 0, "y": -2,
        "hex": (
            "0002b50000005c5000000006f90000003fa00000000cf3006ffaaffaaaa0003fb0009ffffffffff000af31309fc00000"
            "0df002fb08f59fc000000df00bf22fe19ffffffffff06fffff609ffaaaaaaaa02fdcfe009fc000000000010bf300affc"
            "cccccff3007f8000bfffefeffff404ff7aa0cffd1f1f24f43ffffea0effd1f1f24f41fd73001ffff9f9facf401000474"
            "fffffffffff40016dfe8fcfd1f1f24f429effa3cf7fd1f1f24f45fe9203fe1fd1f1f24f41710009f80fd1f1e59f30000"
            "000600fc00001fc1"
        ),
    },
)

_CREDIT_TEXT = "固件改编-汪洋".encode("utf-8") + b"\x00"
# 21px 4bpp LVGL font prefix: line_height=26 (0x1a), base_line=5 (0x05).
_FONT_PREFIX = bytes.fromhex("957a0408997904081a00050000fe0100")
# Large 4bpp LVGL font prefix: same callbacks (0x08047a95, 0x08047999),
# line_height=40 (0x28), base_line=6 (0x06), subpx=0, bpp=4.
_LARGE_FONT_PREFIX = bytes.fromhex("957a0408997904082800060000fe0100")

# 35px Noto Sans SC Medium at natural proportions, packed at 4bpp.
_LARGE_BOOT_CREDIT_GLYPHS = (
    {
        "point": 45, "advance": 208, "width": 9, "height": 4, "x": 2, "y": 9,
        "hex": (
            "666666666fffffffffffffffffffffffffff"
        ),
    },
    {
        "point": 20214, "advance": 560, "width": 33, "height": 32, "x": 1, "y": -3,
        "hex": (
            "00000001eb6100000000ddd400000000000000007ffe000520000fff50000000000000000dff8003ffe100fff5000000"
            "0000000005fff2007ffd000fff5000000000000000cffb000aff9000fff5000000000000004fff4000eff5000fff5000"
            "00000000000cffc0003fff6444fff944444440000006fff40007ffffffffffffffffff100001efff0000cfffffffffff"
            "fffffff10000affff0003fffffffffffffffffff10006fffff000affb00000fff500000000002efffff002fff500000f"
            "ff50000000001dffffff00bffd000000fff50000000008fffbfff019ff5000000fff50000000001efd3fff0002800000"
            "00fff500000000007e22fff000000000000fff500000000000302fff003444444444fff944444444300002fff00cffff"
            "fffffffffffffffffa00002fff00cfffffffffffffffffffffa00002fff00cfffffffffffffffffffffa00002fff0000"
            "00000000fff500000000000002fff000000000000fff500000000000002fff000000000000fff500000000000002fff0"
            "00000000000fff500000000000002fff000000000000fff500000000000002fff000000000000fff500000000000002f"
            "ff000000000000fff500000000000002fff000000000000fff500000000000002fff000000000000fff5000000000000"
            "02fff000000000000fff500000000000002fff000000000000fff500000000000002fff000000000000fff5000000000"
        ),
    },
    {
        "point": 22266, "advance": 560, "width": 31, "height": 31, "x": 2, "y": -3,
        "hex": (
            "1fffffffffffffffffffffffffffff31fffffffffffffffffffffffffffff31fffffffffffffffffffffffffffff31ff"
            "f41111111111111111111114fff31fff3000000001bbb0000000004fff31fff3000000001fff1000000004fff31fff30"
            "00000001fff1000000004fff31fff3000000001fff1000000004fff31fff30dffffffffffffffffff14fff31fff30dff"
            "ffffffffffffffff14fff31fff30bddddddefffdddddddd14fff31fff3000000001fff1000000004fff31fff30000000"
            "01fff1000000004fff31fff3000000001fff1000000004fff31fff3000788889fff8888881004fff31fff3000effffff"
            "ffffffff2004fff31fff3000effffffffffffff2004fff31fff3000eff000000000fff2004fff31fff3000eff0000000"
            "00fff2004fff31fff3000eff000000000fff2004fff31fff3000eff000000000fff2004fff31fff3000effffffffffff"
            "ff2004fff31fff3000effffffffffffff2004fff31fff30008888888888888881004fff31fff30000000000000000000"
            "004fff31fff30000000000000000000004fff31fffffffffffffffffffffffffffff31ffffffffffffffffffffffffff"
            "fff31fffffffffffffffffffffffffffff31fff41111111111111111111115fff31fff30000000000000000000004fff"
            "30"
        ),
    },
    {
        "point": 25913, "advance": 560, "width": 33, "height": 33, "x": 1, "y": -3,
        "hex": (
            "0000000000000000000441000000000000000000000000000000cff700000000000122222222222200000fff40000000"
            "0000affffffffffff00003fff100000000000affffffffffff00007ffc000000000000affffffffffff0000bff800000"
            "00000001222222226fff0001fff51111111111000000000004fff0005ffffffffffffff000000000004fff000affffff"
            "ffffffff000000000004fff001fffffffffffffff000000000004fff007fff2000007ffe00000000000004fff00dfff5"
            "00000affb00001566333336fff07ffff900000dff800005ffffffffffff1effffc00001fff500005ffffffffffffafff"
            "fff20005fff200005fffffffffffffffabff70009ffd000005fff1111111118fe26ffc000dff9000005fff0000000000"
            "9601fff203fff4000005fff00000000000000bff808ffe0000005fff000000000000006ffe1eff90000005fff0000000"
            "00000001effdfff30000005fff0000000000000009fffffb00000005fff0000000000000002fffff400000005fff0000"
            "0015b0000000dfffe000000005fff00004aeff2000002fffff100000005fff049efffff300001cfffffb00000006fffd"
            "ffffffe810001cfffffffa000000cffffffffa5000004efffc2efffb10003ffffffd710000019ffffc103efffd4000ff"
            "ffa400000017effffb10003effffa20df82000000003fffff90000002dfffe3032000000000007ffd40000000019ff40"
            "000000000000000c710000000000047000"
        ),
    },
    {
        "point": 27754, "advance": 560, "width": 33, "height": 33, "x": 1, "y": -3,
        "hex": (
            "000320000000000000000000000000000001efb50000000000000000000000000000bffffc4000122222222222222222"
            "210004bfffffb10bffffffffffffffffffd000003cffff70bffffffffffffffffffd00000005dfc00bffffffffffffff"
            "ffffd000000001a30000000000fff600000000000000000000000000000fff600000000000000000000000000000fff6"
            "00000000000000000000000000000fff600000000005a40000000000000000fff60000000001effd500000000000000f"
            "ff60000000007fffffd5000000000000fff600000000003afffffa00000000000fff60000000000003bfff8000000000"
            "00fff6000000000000005ed00004ffffffffffffffffff800000001300004ffffffffffffffffff800000000000004ff"
            "ffffffffffffffff8000000000000002222222fff822222221000000001c20000000000fff600000000000000009fd20"
            "00000000fff60000000000000003fff7000000000fff6000000000000000bffe1000000000fff6000000000000005fff"
            "60000000000fff600000000000001effd00000000000fff600000000000009fff400000000000fff60000000000004ff"
            "fb000000000000fff6000000000000dfff2000000000000fff6000000000008fff80002666666666fffc66666666204f"
            "ffd10005fffffffffffffffffffff60afff500005fffffffffffffffffffff600afa000004ccccccccccccccccccccc5"
            "0008200000000000000000000000000000"
        ),
    },
    {
        "point": 27915, "advance": 560, "width": 33, "height": 33, "x": 1, "y": -3,
        "hex": (
            "00000000000000054000000000551000000077000000005dfe100000000eff7000005ffd50000002effa00000005fff3"
            "00000cffffa1000007fff4000000cffa00000007efffe400000dffc000004fff2000000002cffff200006fff40000cff"
            "9000000000008ff8011111ff931116fff21111000000005a00affffffffffffffffffff000000000000affffffffffff"
            "ffffffff000000000000affffffffffffffffffff003920000000011111114fff31111111101dffb300000000000004f"
            "ff20000000006fffffa2000000000004fff2000000000029fffff600000000004fff20000000000003cfff50008fffff"
            "ffffffffffffc00000006e800008fffffffffffffffffc000000002000008fffffffffffffffffc00000000000000111"
            "11115fff411111110000000032000000000004fff2000000000000000be300000000004fff2000000000000003fff300"
            "00000004fff200000000000000affe10000000004fff300000000000002fff80cfffffffffffffffffffffb00009fff2"
            "0cfffffffffffffffffffffb0002fffa00cfffffffffffffffffffffb0009fff3002333333336fff5333333332002fff"
            "b0000000000004fff2000000000009fff40000000000004fff200000000003fffc00000000000004fff20000000000bf"
            "ff500000000000004fff200000000006efc000000000000004fff2000000000002c4000000000000004fff2000000000"
            "00000000000000000004fff20000000000"
        ),
    },
    {
        "point": 32534, "advance": 560, "width": 32, "height": 33, "x": 1, "y": -3,
        "hex": (
            "00000061000000000000049400000000000005ffb10000000000cffb0000000000000affb000000000006fff30000000"
            "00000eff5000000000001eff9000000000006ffd000008effddddffffdddddd10000cff700000afffffffffffffffff1"
            "0003ffe100000afffffffffffffffff1000aff7001000affd00000000000fff1002ffe102f920affd00000000000fff1"
            "00aff7009ffa0affd00000000000fff103ffd002fff30afffffffffffffffff11cff746fff900afffffffffffffffff1"
            "bffffffffe200afffdddddddddddddd19ffffffff8000affd0000000000000003ffc9dffd1000bffd000000000000000"
            "04001eff40000bfff888888888889fc40000aff900000cfffffffffffffffff80005ffd100000dfffffffffffffffff8"
            "002eff4025500effffd02ff01ff11ff801cfffbeffb00fffffc01ff01ff11ff82fffffffffc02fffffc01ff01ff11ff8"
            "7ffffffc96204fffffc01ff01ff11ff82fff851000007ffffff8aff89ff99ff80a20000000109ffcfffffffffffffff8"
            "000000017da0dff9fffffffffffffff80000039effd2fff5ffc01ff01ff11ff80016cfffffb7fff1ffc01ff01ff11ff8"
            "4aefffffa30cffb0ffc01ff01ff11ff8affffe82002fff50ffc01ff01ff11ff87ffd710000affe00ffc01ff01ff11ff8"
            "3c50000002fff700ffc01ff01ff47ff700000000004dd000ffc01aa01996fff50000000000013000ffc000000002fe80"
        ),
    },
)


def _build_lvgl_font_asset(img, glyphs, font_prefix, *, bpp=4, include_text=False):
    """Reserve a compact LVGL font (and optionally the UTF-8 credit string)."""
    base = img.base + img.free
    bitmaps = bytearray()
    records = bytearray(16)  # Glyph ID 0 (reserved)

    for glyph in glyphs:
        bitmap_offset = len(bitmaps)
        bitmap = bytes.fromhex(glyph["hex"])
        assert len(bitmap) == (glyph["width"] * glyph["height"] * bpp + 7) // 8
        bitmaps.extend(bitmap)
        records.extend(
            struct.pack(
                "<IIHHhh",
                bitmap_offset,
                glyph["advance"],
                glyph["width"],
                glyph["height"],
                glyph["x"],
                glyph["y"],
            )
        )

    glyph_table = (len(bitmaps) + 3) & ~3
    unicode_table = glyph_table + len(records)

    first = glyphs[0]["point"]
    distances = [g["point"] - first for g in glyphs]
    unicode_data = struct.pack(f"<{len(distances)}H", *distances)

    cmap = (unicode_table + len(unicode_data) + 3) & ~3
    cmap_data = struct.pack(
        "<IHHIIHBx",
        first,
        distances[-1] + 1,
        1,
        base + unicode_table,
        0,
        len(distances),
        3,
    )

    font_data = cmap + 20
    tf_dsc = struct.pack(
        "<IIIIHHI",
        base,
        base + glyph_table,
        base + cmap,
        0,
        0,
        (bpp << 9) | 1,
        0,
    )

    font_offset = font_data + 24
    font_struct = font_prefix + struct.pack("<III", base + font_data, 0, 0)

    text_offset = font_offset + 28

    payload = bytes(bitmaps).ljust(glyph_table, b"\x00") + records + unicode_data
    payload = payload.ljust(cmap, b"\x00")
    payload += cmap_data + tf_dsc + font_struct
    if include_text:
        payload += _CREDIT_TEXT

    offset = img.reserve(payload, f"Compact {bpp}bpp LVGL boot credit font")
    font_addr = img.base + offset + font_offset
    if include_text:
        return font_addr, img.base + offset + text_offset
    return font_addr


def install_it32_boot_credit(img):
    """Wrap the iT32 V1.18 startup lock overlay constructor to add a credit label."""
    font_addr, text_addr = _build_lvgl_font_asset(img, _BOOT_CREDIT_GLYPHS, _FONT_PREFIX, bpp=4, include_text=True)
    large_font_addr = _build_lvgl_font_asset(img, _LARGE_BOOT_CREDIT_GLYPHS, _LARGE_FONT_PREFIX, bpp=4)

    wrapper = img.inject(
        f"""
        push {{r4, r5, r6, lr}}
        bl 0x0805b6f4
        mov r4, r0
        ldr r0, =0x20000C34
        ldr r5, [r0]
        cbz r5, done
        bl 0x08042b7a
        sub sp, #16
        ldr r1, =0x{font_addr:08x}
        str r1, [sp, #0]
        str r0, [sp, #4]
        ldr r1, =0x{text_addr:08x}
        str r1, [sp, #8]
        mov r0, r5
        movs r1, #9
        ldr r2, =0x200000D8
        ldrb r2, [r2]
        ldr r3, =0x2000152C
        ldrb r2, [r3, r2]
        cmp r2, #0
        ite eq
        moveq r2, #54
        movne r2, #60
        rsbs r2, r2, #0
        movs r3, #53
        bl 0x0805745c
        add sp, #16
    done:
        mov r0, r4
        pop {{r4, r5, r6, pc}}
        """,
        "Add immutable boot-screen credit label below dial unlock prompt",
    )

    call_sites = (
        (0x0802D6F2, "Wrap scene switch lock overlay constructor for boot credit label"),
        (0x0805756C, "Wrap startup lock overlay constructor for boot credit label"),
    )
    for call_addr, desc in call_sites:
        call_offset = call_addr - img.base
        insn = img.instruction(call_offset)
        assert insn.mnemonic == "bl" and insn.op_str.lower() == "#0x805b6f4", (
            hex(call_addr),
            insn.mnemonic,
            insn.op_str,
        )
        img.change(
            call_offset,
            img.assemble(call_offset, f"bl {img.addr(wrapper)}"),
            desc,
        )

    timer_cb = img.inject(
        """
        push {r4, lr}
        ldr r4, [r0, #0x0c]
        cbz r4, cb_done
        mov r0, r4
        bl 0x0804e4b4
        cbz r0, cb_done
        mov r0, r4
        pop {r4, lr}
        b.w 0x0804c1f8
    cb_done:
        pop {r4, pc}
        """,
        "Delete normal-boot credit overlay after one-shot timer",
    )

    normal_wrapper = img.inject(
        f"""
        push {{r4, r5, r6, lr}}
        bl 0x08059f6c
        mov r4, r0
        ldr r0, =0x20000be3
        ldrb r0, [r0]
        cmp r0, #1
        bne skip_boot_focus
        ldr r0, =0x20000af9
        ldrb r0, [r0]
        and r0, r0, #3
        cmp r0, #2
        beq skip_boot_focus
        ldr r0, =0x200000bc
        ldrb r0, [r0]
        cmp r0, #1
        blo skip_boot_focus
        cmp r0, #5
        bhi skip_boot_focus
        bl 0x0803e128
        ldr r0, =0x200019e8
        ldr r0, [r0]
        cbz r0, skip_boot_focus
        movs r1, #0
        bl 0x0804cbc0
        cbz r0, skip_boot_focus
        movs r1, #4
        bl 0x0804b806
    skip_boot_focus:
        movs r0, #0
        bl 0x08042fbe
        cbz r0, normal_done
        bl 0x0804c1e0
        mov r5, r0
        cbz r5, normal_done
        movs r1, #0
        ldr r2, =0xfffff
        bl 0x0804f35c
        mov r0, r5
        movw r1, #320
        movs r2, #172
        bl 0x0804fae0
        mov r0, r5
        movs r1, #9
        movs r2, #0
        movs r3, #0
        bl 0x0804b8ca
        mov r0, r5
        movs r1, #0
        movs r2, #0
        bl 0x0804fdc8
        mov r0, r5
        movs r1, #255
        movs r2, #0
        bl 0x0804fde0
        mov r0, r5
        movw r1, #0x2010
        bl 0x0804c0be
        mov r0, r5
        movs r1, #2
        bl 0x0804b792
        bl 0x08042b7a
        sub sp, #16
        ldr r1, =0x{large_font_addr:08x}
        str r1, [sp, #0]
        str r0, [sp, #4]
        ldr r1, =0x{text_addr:08x}
        str r1, [sp, #8]
        mov r0, r5
        movs r1, #9
        mvn r2, #0
        movs r3, #0
        bl 0x0805745c
        add sp, #16
        cbz r0, cleanup_overlay
        ldr r0, ={img.addr(timer_cb)}
        orr r0, r0, #1
        movw r1, #1000
        mov r2, r5
        bl 0x08053424
        cbz r0, cleanup_overlay
        movs r1, #1
        bl 0x0805362e
        b normal_done
    cleanup_overlay:
        mov r0, r5
        bl 0x0804c1f8
    normal_done:
        mov r0, r4
        pop {{r4, r5, r6, pc}}
        """,
        "Show one-second full-LCD credit overlay on unlocked normal startup",
    )

    normal_boot_addr = 0x0805757C
    normal_boot_offset = normal_boot_addr - img.base
    insn = img.instruction(normal_boot_offset)
    assert insn.mnemonic == "bl" and insn.op_str.lower() == "#0x8059f6c", (
        hex(normal_boot_addr),
        insn.mnemonic,
        insn.op_str,
    )
    img.change(
        normal_boot_offset,
        img.assemble(normal_boot_offset, f"bl {img.addr(normal_wrapper)}"),
        "Wrap unlocked normal startup main call for one-second boot credit overlay",
    )
