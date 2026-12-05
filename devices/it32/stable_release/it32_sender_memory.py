"""Persist the twelve expanded iT32 sender groups alongside stock settings.

The stock journal uses 25 consecutive 80-byte snapshots at 0x0800b800.
The sidecar lives immediately before it in the same erased settings sector.
The stock writer, sector erase policy, and 80-byte records remain compatible.
"""

BASE = 0x0800C000
NATIVE_JOURNAL = 0x0800B800
COMP_JOURNAL = 0x0800B600
AUX_JOURNAL = 0x0800B790
AUX_MAGIC = 0x56320000
FNV_SEED_V2 = (0x811C9DC5 ^ 0x49543332) ^ 0x56320000
RAM_PAIRS = 0x1000FFA0
NATIVE_IDX_ADDR = 0x2000081E
NATIVE_SHADOW = 0x200011A8

HOOK_CMP = 0x0801FF26
HOOK_CMP_SAME = 0x0801FF48
HOOK_CMP_DIFF = 0x0801FF2A

HOOK_WRITE = 0x0802A268
HOOK_WRITE_RET = 0x0802A26C
FN_FLASH_LOCK = 0x08019DA8
FN_FLASH_PROG = 0x08019DBC

HOOK_RESTORE = 0x08023A18
HOOK_RESTORE_RET = 0x08023A1C
FN_STOCK_RESTORE = 0x080407BC

HOOK_RESET = 0x08015144
HOOK_RESET_CONT = 0x08015148
HOOK_RESTORE_D = 0x08023F92
HOOK_RESTORE_D_CONT = 0x08023F96

FNV_SEED = 0x811C9DC5 ^ 0x49543332


def build_asm_source(max_manual_power=130):
    pack_clamp = (
        f"""
    cmp r0, #130
    bls pack_clamp_max
    movs r0, #70
    b pack_apply_mode
pack_clamp_max:
    cmp r0, #{max_manual_power}
    it hi
    movhi r0, #{max_manual_power}"""
        if max_manual_power < 130
        else """
    cmp r0, #130
    bls pack_apply_mode
    movs r0, #70"""
    )
    restore_clamp = (
        f"""
    cmp r3, #{max_manual_power}
    it hi
    movhi r3, #{max_manual_power}"""
        if max_manual_power < 130
        else ""
    )
    return f"""
    .cpu cortex-m4
    b.w hook_cmp
    b.w hook_write
    b.w hook_restore
    b.w hook_reset
    b.w restore_added_d

/* Helper: pack 12 RAM pairs (0x{RAM_PAIRS:08x}) into 12 raw power bytes at r0.
 * Returns r0 = 1 if all 12 pairs are default OFF/70, else 0.
 * Returns r1 = aux_word (0x{AUX_MAGIC:08x} | 12-bit MODE_M mask).
 * Clobbers r2, r3, r12.
 */
pack_ram:
    push {{r4, r5, r6, lr}}
    mov r4, r0
    ldr r1, =0x{RAM_PAIRS:08x}
    movs r2, #0
    movs r3, #1
    ldr r5, =0x{AUX_MAGIC:08x}
pack_loop:
    ldrb r12, [r1], #1
    ldrb r0, [r1], #1
    cmp r12, #1
    beq pack_chk_pwr
    cmp r12, #2
    beq pack_chk_pwr
    movs r0, #70
    b pack_store
pack_chk_pwr:{pack_clamp}
pack_apply_mode:
    cmp r12, #1
    bne pack_chk_def
    movs r6, #1
    lsl r6, r6, r2
    orr r5, r5, r6
    movs r3, #0
    b pack_store
pack_chk_def:
    cmp r0, #70
    beq pack_store
    movs r3, #0
pack_store:
    strb r0, [r4], #1
    adds r2, r2, #1
    cmp r2, #12
    bne pack_loop
    mov r0, r3
    mov r1, r5
    pop {{r4, r5, r6, pc}}

/* Helper: FNV-1a over 80 bytes at r0 + 12 bytes at r1 (+ 4-byte aux in r2 if r2 != 0xFFFFFFFF).
 * Returns tag in r0 (remapping 0xffffffff -> 0xfffffffe).
 * Clobbers r1-r3, r12.
 */
calc_tag:
    push {{r4, r5, r6, lr}}
    mov r6, r2
    mvn r4, #0
    cmp r6, r4
    beq tag_seed_v1
    ldr r2, =0x{FNV_SEED_V2:08x}
    b tag_seed_ok
tag_seed_v1:
    ldr r2, =0x{FNV_SEED:08x}
tag_seed_ok:
    ldr r3, =0x01000193
    movs r4, #80
fnv_native:
    ldrb r5, [r0], #1
    eor r2, r2, r5
    mul r2, r2, r3
    subs r4, r4, #1
    bne fnv_native
    movs r4, #12
fnv_comp:
    ldrb r5, [r1], #1
    eor r2, r2, r5
    mul r2, r2, r3
    subs r4, r4, #1
    bne fnv_comp
    mvn r4, #0
    cmp r6, r4
    beq fnv_chk_ff
    movs r4, #4
fnv_aux:
    and r5, r6, #0xff
    eor r2, r2, r5
    mul r2, r2, r3
    lsrs r6, r6, #8
    subs r4, r4, #1
    bne fnv_aux
    mvn r4, #0
fnv_chk_ff:
    cmp r2, r4
    bne fnv_done
    sub r2, r2, #1
fnv_done:
    mov r0, r2
    pop {{r4, r5, r6, pc}}

/* Helper: validate sidecar record idx (r0) against native_80 (r1).
 * Returns r0 = 0 (missing/invalid), 1 (valid v1), or 2 (valid v2).
 * Returns r1 = comp_12 ptr, r2 = aux_word.
 */
validate_record:
    push {{r4-r8, lr}}
    mov r4, r0
    mov r5, r1
    movs r0, #16
    mul r0, r4, r0
    ldr r1, =0x{COMP_JOURNAL:08x}
    add r6, r1, r0

    ldr r0, [r6, #12]
    mvn r1, #0
    cmp r0, r1
    beq val_fail

    ldr r1, =0x{AUX_JOURNAL:08x}
    ldr r7, [r1, r4, lsl #2]
    mvn r1, #0
    cmp r7, r1
    beq val_v1

    lsrs r0, r7, #12
    ldr r1, =0x{AUX_MAGIC >> 12:05x}
    cmp r0, r1
    bne val_fail

    mov r0, r6
    movs r1, #12
val_v2_chk:
    ldrb r2, [r0], #1
    cmp r2, #130
    bhi val_fail
    subs r1, r1, #1
    bne val_v2_chk

    mov r0, r5
    mov r1, r6
    mov r2, r7
    bl calc_tag
    ldr r1, [r6, #12]
    cmp r0, r1
    bne val_fail
    movs r0, #2
    mov r1, r6
    mov r2, r7
    pop {{r4-r8, pc}}

val_v1:
    mov r0, r6
    movs r1, #12
val_v1_chk:
    ldrb r2, [r0], #1
    and r2, r2, #0x7f
    cmp r2, #100
    bhi val_fail
    subs r1, r1, #1
    bne val_v1_chk

    mov r0, r5
    mov r1, r6
    mvn r2, #0
    bl calc_tag
    ldr r1, [r6, #12]
    cmp r0, r1
    bne val_fail
    movs r0, #1
    mov r1, r6
    mvn r2, #0
    pop {{r4-r8, pc}}

val_fail:
    movs r0, #0
    pop {{r4-r8, pc}}

/* Helper: set all 12 RAM pairs at 0x{RAM_PAIRS:08x} to OFF/70 (0x4602).
 * Clobbers r0-r2.
 */
default_ram_pairs:
    ldr r0, =0x{RAM_PAIRS:08x}
    ldr r1, =0x46024602
    movs r2, #6
def_loop:
    str r1, [r0], #4
    subs r2, r2, #1
    bne def_loop
    bx lr

/* 1. Periodic comparison hook at 0x{HOOK_CMP:08x} */
hook_cmp:
    cmp r3, #1
    bne cmp_check_sidecar
    b.w 0x{HOOK_CMP_DIFF:08x}

cmp_check_sidecar:
    push {{r4-r8, lr}}
    sub sp, sp, #24
    mov r0, sp
    bl pack_ram
    mov r5, r0
    mov r8, r1

    ldrb r6, [r4, #2]
    cmp r6, #25
    bhs cmp_missing

    movs r0, #80
    mul r0, r6, r0
    ldr r1, =0x{NATIVE_JOURNAL:08x}
    add r1, r1, r0
    mov r0, r6
    bl validate_record
    cmp r0, #0
    beq cmp_missing
    mov r7, r1
    cmp r0, #1
    beq cmp_v1

    ldr r0, [sp, #0]
    ldr r1, [r7, #0]
    cmp r0, r1
    bne cmp_trigger_write
    ldr r0, [sp, #4]
    ldr r1, [r7, #4]
    cmp r0, r1
    bne cmp_trigger_write
    ldr r0, [sp, #8]
    ldr r1, [r7, #8]
    cmp r0, r1
    bne cmp_trigger_write
    cmp r8, r2
    bne cmp_trigger_write
    b cmp_no_write

cmp_v1:
    mov r0, sp
    mov r1, r7
    movs r2, #0
cmp_v1_loop:
    ldrb r3, [r0], #1
    cmp r3, #100
    bhi cmp_trigger_write
    movs r4, #1
    lsl r4, r4, r2
    tst r8, r4
    beq cmp_v1_off
    orr r3, r3, #0x80
cmp_v1_off:
    ldrb r4, [r1], #1
    cmp r3, r4
    bne cmp_trigger_write
    adds r2, r2, #1
    cmp r2, #12
    bne cmp_v1_loop

cmp_no_write:
    add sp, sp, #24
    pop {{r4-r8, lr}}
    b.w 0x{HOOK_CMP_SAME:08x}

cmp_missing:
    cmp r5, #1
    beq cmp_no_write

cmp_trigger_write:
    add sp, sp, #24
    pop {{r4-r8, lr}}
    b.w 0x{HOOK_CMP_DIFF:08x}

/* 2. Flash writer hook at 0x{HOOK_WRITE:08x} */
hook_write:
    push {{r0-r4, r9, r10, lr}}
    sub sp, sp, #24

    ldr r0, [r5, #8]
    sub r0, r0, #80
    ldr r1, =0x{NATIVE_JOURNAL:08x}
    cmp r0, r1
    blo write_skip
    sub r2, r0, r1
    movs r3, #80
    udiv r4, r2, r3
    mul r3, r4, r3
    cmp r2, r3
    bne write_skip
    cmp r4, #25
    bhs write_skip

    mov r9, r0
    mov r10, r4

    mov r1, r7
    movs r2, #20
write_chk_native:
    ldr r3, [r0], #4
    ldr r4, [r1], #4
    cmp r3, r4
    bne write_skip
    subs r2, r2, #1
    bne write_chk_native

    movs r0, #16
    mul r0, r10, r0
    ldr r1, =0x{COMP_JOURNAL:08x}
    add r10, r1, r0

    mov r0, r10
    mvn r1, #0
    movs r2, #4
write_chk_erased:
    ldr r3, [r0], #4
    cmp r3, r1
    bne write_skip
    subs r2, r2, #1
    bne write_chk_erased

    ldr r0, =0x{AUX_JOURNAL:08x}
    ldr r3, =0x{COMP_JOURNAL:08x}
    sub r2, r10, r3
    lsrs r2, r2, #4
    add r0, r0, r2, lsl #2
    ldr r3, [r0]
    cmp r3, r1
    bne write_skip
    str r0, [sp, #16]

    mov r0, sp
    bl pack_ram
    mov r4, r1

    mov r0, r9
    mov r1, sp
    mov r2, r4
    bl calc_tag
    str r0, [sp, #12]

    str r8, [r6]
    movs r0, #2
    ldr r1, [sp, #16]
    mov r2, r4
    movs r3, #0
    bl 0x{FN_FLASH_PROG:08x}
    cbnz r0, write_skip

    movs r4, #0
write_prog_loop:
    str r8, [r6]
    movs r0, #2
    add r1, r10, r4
    ldr r2, [sp, r4]
    movs r3, #0
    bl 0x{FN_FLASH_PROG:08x}
    cbnz r0, write_skip
    adds r4, r4, #4
    cmp r4, #16
    bne write_prog_loop

write_skip:
    bl 0x{FN_FLASH_LOCK:08x}
    add sp, sp, #24
    pop {{r0-r4, r9, r10, lr}}
    b.w 0x{HOOK_WRITE_RET:08x}

/* 3. Stock restore hook at 0x{HOOK_RESTORE:08x} */
hook_restore:
    push {{r4-r8, lr}}
    bl 0x{FN_STOCK_RESTORE:08x}
    bl default_ram_pairs

    ldr r0, =0x{NATIVE_IDX_ADDR:08x}
    ldrb r4, [r0]
    cmp r4, #25
    bhs restore_done

    mov r0, r4
    ldr r1, =0x{NATIVE_SHADOW:08x}
    bl validate_record
    cmp r0, #0
    beq restore_done
    mov r5, r1
    cmp r0, #1
    beq restore_v1

    ldr r0, =0x{RAM_PAIRS:08x}
    mov r1, r5
    movs r6, #0
restore_v2_loop:
    ldrb r3, [r1], #1
    movs r4, #1
    lsl r4, r4, r6
    tst r2, r4
    beq restore_v2_off
    movs r4, #1
    b restore_v2_store
restore_v2_off:
    movs r4, #2
restore_v2_store:{restore_clamp}
    strb r4, [r0], #1
    strb r3, [r0], #1
    adds r6, r6, #1
    cmp r6, #12
    bne restore_v2_loop
    b restore_done

restore_v1:
    ldr r0, =0x{RAM_PAIRS:08x}
    mov r1, r5
    movs r2, #12
restore_apply:
    ldrb r3, [r1], #1
    tst r3, #0x80
    beq restore_off
    movs r4, #1
    b restore_store
restore_off:
    movs r4, #2
restore_store:
    and r3, r3, #0x7f{restore_clamp}
    strb r4, [r0], #1
    strb r3, [r0], #1
    subs r2, r2, #1
    bne restore_apply

restore_done:
    pop.w {{r4-r8, lr}}
    b.w 0x{HOOK_RESTORE_RET:08x}

/* 4. Factory reset hook at 0x{HOOK_RESET:08x} */
hook_reset:
    push {{r3, lr}}
    bl default_ram_pairs
    pop.w {{r3, lr}}
    push.w {{r4-r11, lr}}
    b.w 0x{HOOK_RESET_CONT:08x}

/* The native startup code can turn its active wireless group off. On
 * non-Canon mounts only, restore the added D's M/OFF from the stock record. */
restore_added_d:
    push {{r1, r2}}
    ldr r0, =0x200000bc
    ldrb r0, [r0]
    cmp r0, #2
    blo finish_restore_d
    cmp r0, #7
    bhi finish_restore_d
    cmp r0, #6
    beq finish_restore_d
    ldr r0, =0x{NATIVE_SHADOW:08x}
    ldrb r1, [r0]
    cmp r1, #0x5a
    bne finish_restore_d
    ldrb r1, [r0,#0x23]
    cmp r1, #1
    it ne
    movne r1, #2
    ldr r2, =0x20000afe
    strb r1, [r2]
finish_restore_d:
    ldr r0, =0x2000010a
    strb r5, [r0]
    pop {{r1, r2}}
    b.w 0x{HOOK_RESTORE_D_CONT:08x}
"""


ASM_SOURCE = build_asm_source(130)


def patch_sender_memory(img):
    hooks = (
        (HOOK_CMP, "cmp", "r3, #1", "Compare the saved settings and expanded sender groups"),
        (HOOK_WRITE, "bl", f"#{FN_FLASH_LOCK:#x}", "Save the expanded sender groups before locking flash"),
        (HOOK_RESTORE, "bl", f"#{FN_STOCK_RESTORE:#x}", "Restore the saved expanded sender groups on boot"),
        (HOOK_RESET, "push.w", "{r4, r5, r6, r7, r8, sb, sl, fp, lr}", "Reset the expanded sender groups with factory settings"),
        (HOOK_RESTORE_D, "ldr", "r0, [pc, #0x84]", "Restore the added D after native group initialization"),
    )
    assert img.base == BASE
    branch = img.instruction(HOOK_CMP + 2 - BASE)
    assert (branch.mnemonic, branch.op_str) == ("bne", f"#{HOOK_CMP_SAME:#x}")
    reset_d_tail = img.instruction(HOOK_RESTORE_D + 2 - BASE)
    assert (reset_d_tail.mnemonic, reset_d_tail.op_str) == ("strb", "r5, [r0]")
    for address, mnemonic, operands, _ in hooks:
        ins = img.instruction(address - BASE)
        assert (ins.mnemonic, ins.op_str) == (mnemonic, operands), ins

    asm_source = build_asm_source(getattr(img, "max_manual_power", 130))
    start = img.inject(asm_source, "iT32 sender settings journal extension")
    for index, (address, _, _, description) in enumerate(hooks):
        img.jump(address - BASE, start + index * 4, description)
