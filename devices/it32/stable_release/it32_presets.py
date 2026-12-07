"""Apply and edit the eight iT32 group presets (Keystone Thumb2)."""

# Base control bytes:
#   +0x00: active slot (0..7)
#   +0x01: overwrite confirmation pending (0/1)
#   +0x02: radio sync pending (0/1)
#   +0x03..+0x04: Flash journal state and next entry
#   +0x05: write error
#   +0x10..+0x1F: UI scratch
#   +0x20..+0x15F: 8 preset records, 40 bytes each (320 bytes total)
OFF_SLOT = 0x00
OFF_CONFIRM = 0x01
OFF_RADIO_PEND = 0x02
OFF_STORE_STATE = 0x03
OFF_STORE_ERROR = 0x05
OFF_RECORDS = 0x20

RECORD_STRIDE = 40
NUM_SLOTS = 8
VALID_MAGIC = 0xA5
PRESET_SIZE = OFF_RECORDS + RECORD_STRIDE * NUM_SLOTS
PRESET_BASE = 0x1000FF20 - PRESET_SIZE

# Record layout (40 bytes):
#   0..14 : A, B, C, D, M triples (mode, manual_power, fec_raw)
#   15..38: 12 extra groups (E, F, 0..9) pairs (mode, manual_power)
#   39    : valid marker (0xA5, committed last)
REC_OFF_VALID = 39
NUM_EXTRA = 12

# Stock / patched RAM addresses
RAM_MODE_BASE = 0x20000AFA
RAM_POWER_BASE = 0x1000FF20
RAM_FEC_BASE = 0x20000B26
RAM_MOUNT_IDX = 0x200000C9
RAM_EXTRA_BASE = 0x1000FFA0
RAM_MODE_MIRROR = 0x1000FFC0
MIRROR_STRIDE = 6

MODE_TTL = 0
MODE_M = 1
MODE_OFF = 2
MODE_SENTINEL = 0xFF
MAX_POWER = 130

ACT_CYCLE = 0
ACT_APPLY = 1
ACT_SAVE = 2
ACT_STATUS = 3
ACT_CANCEL = 4
ACT_RETRY = 5
ACT_DELETE = 6
ACT_CLEAR_GROUPS = 7


def install_presets(img, radio_sync, store):
    """Inject the preset handler and return its file offset.

    ABI:
      r0 = action (0=cycle, 1=apply, 2=save, 3=status, 4=cancel, 5=retry, 6=delete, 7=clear live groups)
    Returns:
      r0 = bits 0..2: slot (0..7)
           bit 3    : occupied (1 if valid == 0xA5)
           bit 4    : confirm pending (1 if overwrite pending != 0)
           bit 5    : journal unavailable or write failed
    """
    max_manual_power = getattr(img, "max_manual_power", MAX_POWER)
    clamp_power_asm = (
        f"""
        cmp r5, #{max_manual_power}
        it hi
        movhi r5, #{max_manual_power}"""
        if max_manual_power < MAX_POWER
        else ""
    )
    save_clamp_asm = (
        f"""
        cmp r5, #{MAX_POWER}
        it hi
        movhi r5, #70
        cmp r5, #{max_manual_power}
        it hi
        movhi r5, #{max_manual_power}"""
        if max_manual_power < MAX_POWER
        else f"""
        cmp r5, #{MAX_POWER}
        it hi
        movhi r5, #70"""
    )
    def normalize_extra(label):
        return f"""
        cmp r5, #{MODE_M}
        beq {label}_power
        cmp r5, #{MODE_OFF}
        bne {label}_off
    {label}_power:
        cmp r2, #{MAX_POWER}
        bhi {label}_off
        cmp r2, #{max_manual_power}
        it hi
        movhi r2, #{max_manual_power}
        b {label}_write
    {label}_off:
        movs r5, #{MODE_OFF}
        movs r2, #70
    {label}_write:"""

    save_extra_body = (
        f"""
        ldrb r5, [r1, r10]
        add r10, r10, #1
        ldrb r2, [r1, r10]{normalize_extra("save_extra")}
        strb r5, [r7], #1
        strb r2, [r7], #1
        add r10, r10, #1
        cmp r10, #{NUM_EXTRA * 2}
        blt save_extra_loop"""
        if max_manual_power < MAX_POWER
        else f"""
        ldrb r5, [r1, r10]
        strb r5, [r7], #1
        add r10, r10, #1
        cmp r10, #{NUM_EXTRA * 2}
        blt save_extra_loop"""
    )
    apply_extra_body = (
        f"""
        ldrb r5, [r0], #1
        ldrb r2, [r0], #1{normalize_extra("apply_extra")}
        strb r5, [r1, r10]
        add r10, r10, #1
        strb r2, [r1, r10]
        add r10, r10, #1
        cmp r10, #{NUM_EXTRA * 2}
        blt apply_extra_loop"""
        if max_manual_power < MAX_POWER
        else f"""
        ldrb r5, [r0], #1
        strb r5, [r1, r10]
        add r10, r10, #1
        cmp r10, #{NUM_EXTRA * 2}
        blt apply_extra_loop"""
    )
    validate_extra = """
        @ Validate 12 extra pairs (mode 1..2, power 0..100)
        movs r10, #0
    val_extra_loop:
        ldrb r1, [r0], #1
        cmp r1, #{MODE_M}
        blt build_status
        cmp r1, #{MODE_OFF}
        bgt build_status
        ldrb r1, [r0], #1
        cmp r1, #{MAX_POWER}
        bgt build_status
        add r10, r10, #1
        cmp r10, #{NUM_EXTRA}
        blt val_extra_loop
    """ if max_manual_power == MAX_POWER else ""
    return img.inject(
        f"""
        @ r4 = PRESET_BASE, r5 = action, r6 = current slot, r7 = record ptr
        @ r9 = mount index (0=Canon, 1=other)
        push {{r4-r10, lr}}
        mov r5, r0
        ldr r4, ={PRESET_BASE:#x}
        bl {img.addr(store.load)}

        ldrb r6, [r4, #{OFF_SLOT}]
        and r6, r6, #7
        movs r0, #{RECORD_STRIDE}
        mul r7, r6, r0
        add r7, r4, r7
        add r7, r7, #{OFF_RECORDS}

        cmp r5, #{ACT_CYCLE}
        beq do_cycle
        cmp r5, #{ACT_APPLY}
        beq do_apply
        cmp r5, #{ACT_SAVE}
        beq do_save
        cmp r5, #{ACT_STATUS}
        beq build_status
        cmp r5, #{ACT_CANCEL}
        beq do_cancel
        cmp r5, #{ACT_RETRY}
        beq do_retry
        cmp r5, #{ACT_DELETE}
        beq do_delete
        cmp r5, #{ACT_CLEAR_GROUPS}
        beq do_clear_groups
        b build_status

    do_cycle:
        movs r0, #0
        strb r0, [r4, #{OFF_CONFIRM}]
        add r6, r6, #1
        and r6, r6, #7
        strb r6, [r4, #{OFF_SLOT}]
        movs r0, #{RECORD_STRIDE}
        mul r7, r6, r0
        add r7, r4, r7
        add r7, r7, #{OFF_RECORDS}
        b build_status

    do_cancel:
        movs r0, #0
        strb r0, [r4, #{OFF_CONFIRM}]
        b build_status

    do_delete:
        movs r0, #0
        strb r0, [r4, #{OFF_CONFIRM}]
        strb r0, [r4, #{OFF_STORE_ERROR}]
        ldrb r1, [r7, #{REC_OFF_VALID}]
        cmp r1, #{VALID_MAGIC}
        bne build_status
        mov r1, r0
        mov r0, r6
        bl {img.addr(store.commit)}
        strb r0, [r4, #{OFF_STORE_ERROR}]
        b build_status

    do_clear_groups:
        movs r0, #0
        strb r0, [r4, #{OFF_CONFIRM}]

        ldr r0, ={RAM_MOUNT_IDX}
        ldrb r9, [r0]
        movs r8, #4
        cmp r9, #0
        it ne
        movne r8, #5

        ldr r1, ={RAM_MODE_BASE}
        ldr r2, ={RAM_POWER_BASE}
        ldr r3, ={RAM_FEC_BASE}
        ldr r12, ={RAM_MODE_MIRROR}
        movs r10, #0
    clear_native_loop:
        movs r0, #{MODE_OFF}
        strb r0, [r1, r10]
        movs r5, #{MIRROR_STRIDE}
        mul r5, r10, r5
        strb r0, [r12, r5]
        movs r0, #70
        strb r0, [r2, r10]
        movs r0, #0x12
        strb r0, [r3, r10]
        add r10, r10, #1
        cmp r10, r8
        blt clear_native_loop

        ldr r1, ={RAM_EXTRA_BASE}
        movs r10, #0
        movs r0, #{MODE_OFF}
        movs r5, #70
    clear_extra_loop:
        strb r0, [r1, r10]
        add r2, r10, #1
        strb r5, [r1, r2]
        add r10, r10, #2
        cmp r10, #{NUM_EXTRA * 2}
        blt clear_extra_loop
        b apply_radio

    do_retry:
        ldrb r0, [r4, #{OFF_RADIO_PEND}]
        cmp r0, #0
        beq build_status
        bl {img.addr(radio_sync)}
        cmp r0, #0
        beq build_status
        movs r0, #0
        strb r0, [r4, #{OFF_RADIO_PEND}]
        b build_status

    do_save:
        movs r0, #0
        strb r0, [r4, #{OFF_STORE_ERROR}]
        ldrb r0, [r4, #{OFF_STORE_STATE}]
        cmp r0, #1
        bne build_status
        ldrb r0, [r7, #{REC_OFF_VALID}]
        cmp r0, #{VALID_MAGIC}
        bne save_commit
        ldrb r0, [r4, #{OFF_CONFIRM}]
        cmp r0, #0
        bne save_commit
        movs r0, #1
        strb r0, [r4, #{OFF_CONFIRM}]
        b build_status

    save_commit:
        movs r0, #0
        strb r0, [r4, #{OFF_CONFIRM}]
        sub sp, sp, #{RECORD_STRIDE}
        mov r7, sp

        ldr r0, ={RAM_MOUNT_IDX}
        ldrb r9, [r0]

        @ Save A..D (indices 0..3 -> native slot i + mount_idx)
        ldr r1, ={RAM_MODE_BASE}
        ldr r2, ={RAM_POWER_BASE}
        ldr r3, ={RAM_FEC_BASE}
        movs r10, #0
    save_ad_loop:
        add r0, r10, r9
        ldrb r5, [r1, r0]
        cmp r5, #{MODE_OFF}
        it hi
        movhi r5, #{MODE_OFF}
        strb r5, [r7], #1
        ldrb r5, [r2, r0]{save_clamp_asm}
        strb r5, [r7], #1
        ldrb r5, [r3, r0]
        strb r5, [r7], #1
        add r10, r10, #1
        cmp r10, #4
        blt save_ad_loop

        @ Save M (index 4): Canon stores sentinel 0xFF, 0, 0; non-Canon reads slot 0
        cmp r9, #0
        bne save_m_noncanon
        movs r5, #{MODE_SENTINEL}
        strb r5, [r7], #1
        movs r5, #0
        strb r5, [r7], #1
        strb r5, [r7], #1
        b save_extra

    save_m_noncanon:
        ldrb r5, [r1, #0]
        cmp r5, #{MODE_OFF}
        it hi
        movhi r5, #{MODE_OFF}
        strb r5, [r7], #1
        ldrb r5, [r2, #0]{save_clamp_asm}
        strb r5, [r7], #1
        ldrb r5, [r3, #0]
        strb r5, [r7], #1

    save_extra:
        ldr r1, ={RAM_EXTRA_BASE}
        movs r10, #0
    save_extra_loop:{save_extra_body}

        @ Stage the whole record until the Flash writer verifies the commit.
        mov r1, sp
        movs r0, #{VALID_MAGIC}
        strb r0, [r1, #{REC_OFF_VALID}]
        mov r0, r6
        bl {img.addr(store.commit)}
        add sp, sp, #{RECORD_STRIDE}
        strb r0, [r4, #{OFF_STORE_ERROR}]

        movs r0, #{RECORD_STRIDE}
        mul r7, r6, r0
        add r7, r4, r7
        add r7, r7, #{OFF_RECORDS}
        b build_status

    do_apply:
        movs r0, #0
        strb r0, [r4, #{OFF_CONFIRM}]
        ldrb r0, [r7, #{REC_OFF_VALID}]
        cmp r0, #{VALID_MAGIC}
        bne build_status

        @ Validate A..D (4 triples)
        mov r0, r7
        movs r10, #0
    val_ad_loop:
        ldrb r1, [r0], #1
        cmp r1, #{MODE_OFF}
        bgt build_status
        ldrb r1, [r0], #1
        cmp r1, #{MAX_POWER}
        bgt build_status
        add r0, r0, #1
        add r10, r10, #1
        cmp r10, #4
        blt val_ad_loop

        @ Validate M triple (mode 0..2 or 0xFF sentinel)
        ldrb r1, [r0], #1
        cmp r1, #{MODE_SENTINEL}
        beq val_m_power
        cmp r1, #{MODE_OFF}
        bgt build_status
    val_m_power:
        ldrb r1, [r0], #1
        cmp r1, #{MAX_POWER}
        bgt build_status
        add r0, r0, #1

        {validate_extra}

        @ Validation passed: commit native A..D
        ldr r0, ={RAM_MOUNT_IDX}
        ldrb r9, [r0]
        ldr r1, ={RAM_MODE_BASE}
        ldr r2, ={RAM_POWER_BASE}
        ldr r3, ={RAM_FEC_BASE}
        ldr r12, ={RAM_MODE_MIRROR}
        mov r0, r7
        movs r10, #0
    apply_ad_loop:
        ldrb r5, [r0], #1
        @ Cross-mount: if D (index 3) is TTL on non-Canon, force OFF
        cmp r10, #3
        bne apply_ad_store
        cmp r9, #0
        beq apply_ad_store
        cmp r5, #{MODE_TTL}
        bne apply_ad_store
        movs r5, #{MODE_OFF}
    apply_ad_store:
        push {{r0}}
        add r0, r10, r9
        strb r5, [r1, r0]
        @ Update 6-byte mode mirror at 0x1000ffc0 + slot * 6
        push {{r1}}
        movs r1, #{MIRROR_STRIDE}
        mul r1, r0, r1
        strb r5, [r12, r1]
        pop {{r1}}
        pop {{r0}}

        ldrb r5, [r0], #1{clamp_power_asm}
        push {{r0}}
        add r0, r10, r9
        strb r5, [r2, r0]
        pop {{r0}}

        ldrb r5, [r0], #1
        push {{r0}}
        add r0, r10, r9
        strb r5, [r3, r0]
        pop {{r0}}

        add r10, r10, #1
        cmp r10, #4
        blt apply_ad_loop

        @ Apply M: Canon ignores stored M; non-Canon maps sentinel 0xFF -> OFF
        cmp r9, #0
        beq apply_skip_m
        ldrb r5, [r0], #1
        cmp r5, #{MODE_SENTINEL}
        bne apply_m_store
        movs r5, #{MODE_OFF}
    apply_m_store:
        strb r5, [r1, #0]
        strb r5, [r12, #0]
        ldrb r5, [r0], #1{clamp_power_asm}
        strb r5, [r2, #0]
        ldrb r5, [r0], #1
        strb r5, [r3, #0]
        b apply_extra

    apply_skip_m:
        add r0, r0, #3

    apply_extra:
        ldr r1, ={RAM_EXTRA_BASE}
        movs r10, #0
    apply_extra_loop:{apply_extra_body}

    apply_radio:
        bl {img.addr(radio_sync)}
        cmp r0, #0
        beq apply_radio_deferred
        movs r0, #0
        strb r0, [r4, #{OFF_RADIO_PEND}]
        b build_status

    apply_radio_deferred:
        movs r0, #1
        strb r0, [r4, #{OFF_RADIO_PEND}]

    build_status:
        mov r0, r6
        ldrb r1, [r7, #{REC_OFF_VALID}]
        cmp r1, #{VALID_MAGIC}
        bne status_check_confirm
        orr r0, r0, #8
    status_check_confirm:
        ldrb r1, [r4, #{OFF_CONFIRM}]
        cmp r1, #0
        it ne
        orrne r0, r0, #16
        ldrb r1, [r4, #{OFF_STORE_ERROR}]
        ldrb r2, [r4, #{OFF_STORE_STATE}]
        cmp r2, #2
        it eq
        moveq r1, #1
        cmp r1, #0
        it ne
        orrne r0, r0, #32
        pop {{r4-r10, pc}}
        """,
        "iT32 eight Flash presets with native TTL compensation",
    )
