"""Sync all 16 groups in the iT32 hot-shoe B6 and TEST paths, and gate OFF."""

from it32_all_shoot_ui import ENABLE_ADDRESS, ENABLE_VALUE, mount_check_asm

FLASH_BASE = 0x0800C000

TEST_SYNC_CALL_REL = 0x0803042A - FLASH_BASE
B6_EARLY_HOOK_REL = 0x0802991C - FLASH_BASE
B6_SKIP_HOOK_REL = 0x08029936 - FLASH_BASE

SCOPED_B1_CALL_RELS = (
    0x08029270 - FLASH_BASE,
    0x08029380 - FLASH_BASE,
    0x0802955C - FLASH_BASE,
    0x0802DAA4 - FLASH_BASE,
    0x0802DACA - FLASH_BASE,
)

SCOPED_BC_CALL_RELS = (0x08029590 - FLASH_BASE, 0x08029C6E - FLASH_BASE)


def install_it32_all_shoot_radio(img, *, all_mounts=False, preset_pending=None):
    """Inject and wire the iT32 All-Shoot ON/OFF radio hooks."""
    assert bytes(img.data[TEST_SYNC_CALL_REL:TEST_SYNC_CALL_REL + 4]) == bytes.fromhex("f6 f7 01 ff")
    assert bytes(img.data[B6_EARLY_HOOK_REL:B6_EARLY_HOOK_REL + 4]) == bytes.fromhex("75 48 41 78")
    assert bytes(img.data[B6_SKIP_HOOK_REL:B6_SKIP_HOOK_REL + 4]) == bytes.fromhex("48 79 01 28")

    mount_check = mount_check_asm("state_unqualified", all_mounts, "r0")
    max_manual_power = getattr(img, "max_manual_power", 130)
    clamp_r7 = (
        f"""
        cmp     r7, #{max_manual_power}
        it      hi
        movhi   r7, #{max_manual_power}"""
        if max_manual_power < 130
        else ""
    )
    if all_mounts:
        c9_check = """
        @ Validate [0x200000c9]: 0 for Canon (mount == 1), 1 for other mounts
        ldr     r0, =0x200000bc
        ldrb    r1, [r0]
        ldr     r0, =0x200000c9
        ldrb    r0, [r0]
        cmp     r1, #1
        ite     eq
        moveq   r1, #0
        movne   r1, #1
        cmp     r0, r1
        bne     state_unqualified"""
        sync_mirror = """
    @ sync_abc_mode_mirror: mirror A/B/C (and Canon D) mode into [0x20001451 + 6*slot]
    sync_abc_mode_mirror:
        ldr     r0, =0x200000c9
        ldrb    r3, [r0]
        ldr     r1, =0x20000afa
        adds    r1, r1, r3
        movs    r0, #6
        mul     r0, r3, r0
        ldr     r2, =0x20001451
        adds    r2, r2, r0
        ldrb    r0, [r1, #0]
        strb    r0, [r2, #0]
        ldrb    r0, [r1, #1]
        strb    r0, [r2, #6]
        ldrb    r0, [r1, #2]
        strb    r0, [r2, #12]
        cmp     r3, #0
        bne     sync_mirror_done
        ldrb    r0, [r1, #3]
        strb    r0, [r2, #18]
    sync_mirror_done:
        bx      lr"""
        send_group_header = """
    @ send_all_16_groups: common 16-group sync with dynamic base index [0x200000c9]
    send_all_16_groups:
        push.w  {r4-r9, r12, lr}
        ldr     r0, =0x200000c9
        ldrb    r8, [r0]
        movs    r4, #0

    group_loop:
        @ Legal group mapping: r5 = idx + C9, except idx >= 6 subtract 16
        add     r5, r4, r8
        cmp     r4, #6
        it      hs
        subhs   r5, r5, #16

        cmp     r4, #4
        bhs     added_group

        @ Stock A-D (idx 0..3): slot = idx + C9 (r5), mode 0x20000afa[slot], power 0x1000ff20[slot]
        ldr     r0, =0x20000afa
        ldrb    r6, [r0, r5]
        ldr     r0, =0x1000ff20
        ldrb    r7, [r0, r5]

        cmp     r6, #0
        bne     check_manual
        cmp     r4, #3
        bne     send_ttl
        cmp     r8, #0
        bne     send_off
        b       send_ttl

    check_manual:
        cmp     r6, #1
        beq     send_manual
        b       send_off

    added_group:
        @ Additional pairs at 0x1000ffa0 (mode 1 manual, else off; never TTL)
        subs    r0, r4, #4
        lsls    r0, r0, #1
        ldr     r1, =0x1000ffa0
        adds    r1, r1, r0
        ldrb    r6, [r1, #0]
        ldrb    r7, [r1, #1]
        cmp     r6, #1
        beq     send_manual_nomirror
        b       send_off

    send_ttl:
        @ Update stock mode mirror [0x20001451 + 6 * slot]
        movs    r1, #6
        mul     r0, r5, r1
        ldr     r1, =0x20001451
        strb    r6, [r1, r0]

        mov     r0, r5
        movs    r1, #0xb1
        movs    r2, #0
        bl      0x08022dbc
        b       next_group

    send_manual:
        @ Update stock mode mirror [0x20001451 + 6 * slot]
        movs    r1, #6
        mul     r0, r5, r1
        ldr     r1, =0x20001451
        strb    r6, [r1, r0]"""
        send_all_pop = "pop.w   {r4-r9, r12, pc}"
    else:
        c9_check = """
        @ Validate [0x200000c9] == 1
        ldr     r0, =0x200000c9
        ldrb    r0, [r0]
        cmp     r0, #1
        bne     state_unqualified"""
        sync_mirror = """
    @ sync_abc_mode_mirror: mirror A/B/C mode into [0x20001451 + 6*slot]
    sync_abc_mode_mirror:
        ldr     r1, =0x20000afb
        ldr     r2, =0x20001451
        ldrb    r0, [r1, #0]
        strb    r0, [r2, #6]
        ldrb    r0, [r1, #1]
        strb    r0, [r2, #12]
        ldrb    r0, [r1, #2]
        strb    r0, [r2, #18]
        bx      lr"""
        send_group_header = """
    @ send_all_16_groups: common 16-group sync (retains stock layout)
    send_all_16_groups:
        push.w  {r4-r7, r12, lr}
        movs    r4, #0

    group_loop:
        @ Legal group mapping: r5 = (idx + 1), except >= 6 subtract 16
        adds    r5, r4, #1
        cmp     r4, #6
        it      hs
        subhs   r5, r5, #16

        cmp     r4, #4
        bhs     added_group

        @ Stock A-D (idx 0..3): mode 0x20000afb, power 0x1000ff21
        ldr     r0, =0x20000afb
        ldrb    r6, [r0, r4]
        ldr     r0, =0x1000ff21
        ldrb    r7, [r0, r4]

        cmp     r6, #0
        bne     check_manual
        cmp     r4, #3
        beq     send_off
        b       send_ttl

    check_manual:
        cmp     r6, #1
        beq     send_manual
        b       send_off

    added_group:
        @ Additional pairs at 0x1000ffa0 (mode 1 manual, else off; never TTL)
        subs    r0, r4, #4
        lsls    r0, r0, #1
        ldr     r1, =0x1000ffa0
        adds    r1, r1, r0
        ldrb    r6, [r1, #0]
        ldrb    r7, [r1, #1]
        cmp     r6, #1
        beq     send_manual_nomirror
        b       send_off

    send_ttl:
        @ Update stock mode mirror [0x20001451 + 6 * (idx + 1)]
        adds    r0, r4, #1
        movs    r1, #6
        mul     r0, r0, r1
        ldr     r1, =0x20001451
        strb    r6, [r1, r0]

        mov     r0, r5
        movs    r1, #0xb1
        movs    r2, #0
        bl      0x08022dbc
        b       next_group

    send_manual:
        @ Update stock mode mirror [0x20001451 + 6 * (idx + 1)]
        adds    r0, r4, #1
        movs    r1, #6
        mul     r0, r0, r1
        ldr     r1, =0x20001451
        strb    r6, [r1, r0]"""
        send_all_pop = "pop.w   {r4-r7, r12, pc}"

    preset_entry = "b.w preset_sync_now" if preset_pending is not None else ""
    clear_preset_pending = ""
    preset_sync = ""
    if preset_pending is not None:
        # The preset build uses the relocated hot-shoe mode records.
        sync_mirror = sync_mirror.replace("0x20001451", "0x1000ffc0")
        send_group_header = send_group_header.replace("0x20001451", "0x1000ffc0")
        clear_preset_pending = f"""
            ldr r0, ={preset_pending:#x}
            movs r1, #0
            strb r1, [r0]
        """
        preset_sync = f"""
        preset_sync_now:
            push {{r4, lr}}
            bl check_state
            cmp r0, #{0 if max_manual_power < 130 else 1}
            {"beq" if max_manual_power < 130 else "bne"} preset_sync_defer
            bl send_all_16_groups
            movs r0, #1
            pop {{r4, pc}}
        preset_sync_defer:
            movs r0, #0
            pop {{r4, pc}}
        """

    asm = f"""
        @ Cave entry table (Thumb-2 b.w: +0, +4, +8, +12, +16)
        b.w     entry_test
        b.w     entry_b6_early
        b.w     entry_b6_skip
        b.w     entry_gate_b1
        b.w     entry_gate_bc
        {preset_entry}

    @ check_state: leaf helper -> r0 = 0 (unqualified), 1 (OFF), 2 (ON)
    check_state:
        {mount_check}

        @ Validate wireless UI TX == 1
        ldr     r0, =0x20000be3
        ldrb    r0, [r0]
        cmp     r0, #1
        bne     state_unqualified

        @ Validate native RF TX == 3
        ldr     r0, =0x20000828
        ldrb    r0, [r0]
        cmp     r0, #3
        bne     state_unqualified

        @ Validate Gr not Multi: ([0x20000af9] & 3) != 2
        ldr     r0, =0x20000af9
        ldrb    r0, [r0]
        and     r0, r0, #3
        cmp     r0, #2
        beq     state_unqualified

{c9_check}

        @ Validate no RF inhibit: [0x200000a5] bit 7 == 0
        ldr     r0, =0x200000a5
        ldrb    r0, [r0]
        tst     r0, #0x80
        bne     state_unqualified

        ldr     r0, ={ENABLE_ADDRESS:#x}
        ldrb    r0, [r0]
        cmp     r0, #{ENABLE_VALUE}
        beq     state_on
        movs    r0, #1
        bx      lr

    state_on:
        movs    r0, #2
        bx      lr

    state_unqualified:
        movs    r0, #0
        bx      lr

{sync_mirror}

{send_group_header}

    send_manual_nomirror:
        cmp     r7, #{max_manual_power}
        it      hi
        movhi   r7, #{max_manual_power}

        mov     r0, r5
        movs    r1, #0xb1
        movs    r2, #1
        bl      0x08022dbc
        movs    r0, #200
        bl      0x08036c28

        mov     r0, r5
        movs    r1, #0xbc
        mov     r2, r7
        bl      0x08022dbc
        b       next_group

    send_off:
        mov     r0, r5
        movs    r1, #0xb1
        movs    r2, #1
        bl      0x08022dbc
        movs    r0, #200
        bl      0x08036c28

        mov     r0, r5
        movs    r1, #0xbc
        movs    r2, #0xff
        bl      0x08022dbc

    next_group:
        movs    r0, #200
        bl      0x08036c28

        adds    r4, r4, #1
        cmp     r4, #16
        blo     group_loop

        {clear_preset_pending}
        {send_all_pop}

    @ +0: entry_test (replaces BL 0x08027230 at 0x0803042a)
    entry_test:
        push.w  {{r0-r3, r12, lr}}
        bl      check_state
        cmp     r0, #0
        beq     test_unqualified
        cmp     r0, #2
        bne     test_hss_tail
        bl      send_all_16_groups

    test_hss_tail:
        pop.w   {{r0-r3, r12, lr}}
        push.w  {{r4-r8, sb, sl, lr}}
        ldr     r7, =0x20000af9
        b.w     0x0802737c

    test_unqualified:
        pop.w   {{r0-r3, r12, lr}}
        b.w     0x08027230

    @ +4: entry_b6_early (hook at 0x0802991c before shoe type dispatch)
    entry_b6_early:
        push.w  {{r0-r3, r12, lr}}
        bl      check_state
        cmp     r0, #2
        beq     b6_early_on
        cmp     r0, #1
        bne     b6_early_done
        bl      sync_abc_mode_mirror
        b       b6_early_done

    b6_early_on:
        bl      send_all_16_groups

    b6_early_done:
        pop.w   {{r0-r3, r12, lr}}
        ldr     r0, =0x20001420
        ldrb    r1, [r0, #1]
        b.w     0x08029920

    @ +8: entry_b6_skip (hook at 0x08029936; skip bulk sync if qualified)
    entry_b6_skip:
        push.w  {{r0-r3, r12, lr}}
        bl      check_state
        cmp     r0, #0
        beq     b6_skip_unqualified

        @ Preserve native B2 metadata when [r1, #5] == 1
        ldr     r1, [sp, #4]
        ldrb    r0, [r1, #5]
        cmp     r0, #1
        bne     b6_skip_done
        ldr     r0, =0x200009f7
        ldrb    r2, [r0]
        movs    r1, #0xb2
        movs    r0, #0x50
        bl      0x08022dbc
        movs    r0, #200
        bl      0x08036c28

    b6_skip_done:
        pop.w   {{r0-r3, r12, lr}}
        b.w     0x080299b6

    b6_skip_unqualified:
        pop.w   {{r0-r3, r12, lr}}
        ldrb    r0, [r1, #5]
        cmp     r0, #1
        b.w     0x0802993a

    @ +12: entry_gate_b1 (skip manual B1 when r2 != 0 and qualified)
    entry_gate_b1:
        cmp     r2, #0
        beq     gate_tail_stock
        push.w  {{r0-r3, r12, lr}}
        bl      check_state
        cmp     r0, #0
        beq     gate_restore_stock
        pop.w   {{r0-r3, r12, pc}}

    @ +16: entry_gate_bc (skip B6 per-group BC when qualified)
    entry_gate_bc:
        push.w  {{r0-r3, r12, lr}}
        bl      check_state
        cmp     r0, #0
        beq     gate_restore_stock
        pop.w   {{r0-r3, r12, pc}}

    gate_restore_stock:
        pop.w   {{r0-r3, r12, lr}}
    gate_tail_stock:
        b.w     0x08022dbc
        {preset_sync}
        .ltorg
    """

    cave_rel = img.inject(asm, "iT32 V1.18 All-Shoot ON/OFF radio hooks")

    img.jump(B6_EARLY_HOOK_REL, cave_rel + 4, "Sync Gr parameters before the B6 mode dispatch")
    img.jump(B6_SKIP_HOOK_REL, cave_rel + 8, "Bypass duplicate group sync in Gr")

    sync_calls = (
        (TEST_SYNC_CALL_REL, 0, 0x08027230, "Gate group synchronization before TEST fires"),
        *((site, 12, 0x08022dbc, "Gate duplicate manual group-mode packets")
          for site in SCOPED_B1_CALL_RELS),
        *((site, 16, 0x08022dbc, "Gate duplicate manual group-power packets")
          for site in SCOPED_BC_CALL_RELS),
    )
    for site, entry, target, reason in sync_calls:
        instruction = img.instruction(site)
        assert (instruction.mnemonic, instruction.op_str) == ("bl", f"#{target:#x}")
        img.change(site, img.assemble(site, f"bl {img.addr(cave_rel + entry)}"), reason)

    return cave_rel + 20 if preset_pending is not None else None
