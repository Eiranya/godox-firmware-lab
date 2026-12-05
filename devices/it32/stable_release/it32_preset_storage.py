"""Store the eight iT32 presets inside the native settings erase sector.

The journal uses the previously unclaimed 0x0800B000–0x0800B5FF window.
The full window must be erased at first use. The native 25 settings snapshots
at 0x0800B800 and 25 extended snapshots at 0x0800B600 keep their original
addresses and formats. Journal compaction uses the native erase/save sequence.
"""

from dataclasses import dataclass

from it32_presets import PRESET_BASE
from it32_sender_memory import NATIVE_JOURNAL, NATIVE_IDX_ADDR, NATIVE_SHADOW

JOURNAL_START = 0x0800B000
JOURNAL_SIZE = 0x600
JOURNAL_RECORD_SIZE = 48
JOURNAL_CAPACITY = 31

OEM_ERASE = 0x08017D68
OEM_WRITE = 0x0802A204
OEM_ERASE_ROLLOVER = 0x0801FF36
OEM_ERASE_REPAIR = 0x08023A9E
OEM_ERASE_FACTORY = 0x0800D338

_JOURNAL_ASM = """
    .cpu cortex-m4
.syntax unified
.thumb

journal_entry_table:
    b.w load
    b.w append
    b.w rewrite_after_erase
    b.w clear_cache_after_factory

load:
    push {r4-r10, lr}
    ldr r4, =@PRESET_BASE@
    ldrb r0, [r4, #3]
    cmp r0, #0
    bne load_done

    ldr r5, =0x0800B000
    ldr r0, [r5]
    ldr r1, =0xFFFFFFFF
    cmp r0, r1
    bne load_check_magic

    mov r0, r5
    movw r1, #0x600
    bl is_erased_range
    cmp r0, #0
    beq load_set_blocked
    movs r0, #1
    strb r0, [r4, #3]
    movs r0, #0
    strb r0, [r4, #4]
    b load_done

load_check_magic:
    ldr r1, =0x49545031
    cmp r0, r1
    bne load_set_blocked

    adds r0, r5, #4
    movs r1, #12
    bl is_erased_range
    cmp r0, #0
    beq load_set_blocked

    add r0, r5, #0x5e0
    movs r1, #32
    bl is_erased_range
    cmp r0, #0
    beq load_set_blocked

    add r0, r4, #0x20
    movw r1, #320
    bl zero_mem

    movs r6, #0                 /* cursor = 0 */
    movs r7, #0                 /* idx = 0 */
    adds r8, r5, #0x10          /* entry_addr */

load_scan_loop:
    cmp r7, #31
    bhs load_scan_done

    mov r0, r8
    movs r1, #48
    bl is_erased_range
    cmp r0, #0
    bne load_next_entry

    adds r6, r7, #1             /* cursor = idx + 1 */

    ldr r9, [r8]
    bic r0, r9, #0xf
    ldr r1, =0x53540100
    cmp r0, r1
    beq load_validate
    and r0, r9, r1
    cmp r0, r1
    beq load_next_entry        /* a partially programmed type word */
    b load_set_blocked

load_validate:

    mov r0, r8
    movs r1, #44
    bl fnv1a_44
    ldr r1, [r8, #44]
    cmp r0, r1
    bne load_next_entry

    and r10, r9, #7             /* slot */
    movs r1, #40
    mul r10, r10, r1
    add r10, r4, r10
    add r10, r10, #0x20         /* ram_dst */

    tst r9, #8
    bne load_check_delete
    ldrb r0, [r8, #43]          /* byte 39 of payload */
    cmp r0, #0xA5
    bne load_next_entry

    mov r0, r10
    adds r1, r8, #4
    movs r2, #40
    bl copy_mem
    b load_next_entry

load_check_delete:
    adds r0, r8, #4
    movs r1, #40
    bl is_zero_range
    cmp r0, #0
    beq load_next_entry

    mov r0, r10
    movs r1, #40
    bl zero_mem

load_next_entry:
    adds r8, r8, #48
    adds r7, r7, #1
    b load_scan_loop

load_scan_done:
    movs r0, #1
    strb r0, [r4, #3]
    strb r6, [r4, #4]
    b load_done

load_set_blocked:
    movs r0, #2
    strb r0, [r4, #3]

load_done:
    pop {r4-r10, pc}

append:
    push {r4-r11, lr}
    sub sp, sp, #52
    mov r5, r0                  /* slot */
    mov r6, r1                  /* record ptr or 0 */

    cmp r5, #8
    bhs append_fail

    ldr r4, =@PRESET_BASE@
    ldrb r0, [r4, #3]
    cmp r0, #0
    bne append_check_state
    bl load
    ldrb r0, [r4, #3]

append_check_state:
    cmp r0, #1
    bne append_fail

    ldrb r7, [r4, #4]           /* cursor */
    cmp r7, #31
    bhs append_full

    movs r0, #48
    mul r8, r7, r0
    ldr r0, =0x0800B010
    add r8, r8, r0              /* entry_addr */

    mov r0, r8
    movs r1, #48
    bl is_erased_range
    cmp r0, #0
    beq append_fail

    /* Build 48B stack buffer */
    ldr r0, =0x53540100
    orr r0, r0, r5
    cmp r6, #0
    bne append_build_save
    orr r0, r0, #8
    str r0, [sp]
    add r0, sp, #4
    movs r1, #40
    bl zero_mem
    b append_hash

append_build_save:
    ldrb r1, [r6, #39]
    cmp r1, #0xA5
    bne append_fail
    str r0, [sp]
    add r0, sp, #4
    mov r1, r6
    movs r2, #40
    bl copy_mem

append_hash:
    mov r0, sp
    movs r1, #44
    bl fnv1a_44
    str r0, [sp, #44]

    /* Flash programming */
    mrs r9, primask
    cpsid i
    bl 0x08019e80               /* unlock */
    cmp r0, #0
    bne append_unlock_fail

    ldr r10, =0x0800B000
    ldr r0, [r10]
    ldr r1, =0x49545031
    cmp r0, r1
    beq append_prog_body

    ldr r2, =0xFFFFFFFF
    cmp r0, r2
    bne append_lock_fail

    mov r0, r10
    bl flash_prog_word
    cmp r0, #0
    bne append_lock_fail

append_prog_body:
    movs r11, #0                /* word offset 0..40 */
append_body_loop:
    cmp r11, #44
    bhs append_prog_fnv
    add r0, r8, r11
    ldr r1, [sp, r11]
    bl flash_prog_word
    cmp r0, #0
    bne append_prog_fail_advance
    adds r11, r11, #4
    b append_body_loop

append_prog_fnv:
    adds r0, r8, #44
    ldr r1, [sp, #44]
    bl flash_prog_word
    cmp r0, #0
    bne append_prog_fail_advance

    bl 0x08019da8               /* lock */
    msr primask, r9

    adds r7, r7, #1
    strb r7, [r4, #4]

    movs r0, #40
    mul r0, r5, r0
    add r0, r4, r0
    add r0, r0, #0x20           /* ram_dst */
    cmp r6, #0
    bne append_ram_copy
    movs r1, #40
    bl zero_mem
    b append_ok

append_ram_copy:
    add r1, sp, #4
    movs r2, #40
    bl copy_mem

append_ok:
    movs r0, #0
    b append_ret

append_prog_fail_advance:
    adds r7, r7, #1
    strb r7, [r4, #4]

append_lock_fail:
    bl 0x08019da8               /* lock */

append_unlock_fail:
    msr primask, r9

append_fail:
    movs r0, #1
    b append_ret

append_full:
    movs r0, #2

append_ret:
    add sp, sp, #52
    pop {r4-r11, pc}

rewrite_after_erase:
    push {r4-r6, lr}
    ldr r4, =@PRESET_BASE@
    ldrb r0, [r4, #3]
    cmp r0, #2
    beq rewrite_fail

    ldr r0, =0x0800B000
    movw r1, #0x600
    bl is_erased_range
    cmp r0, #0
    beq rewrite_fail

    movs r0, #1
    strb r0, [r4, #3]
    movs r0, #0
    strb r0, [r4, #4]

    movs r5, #0                 /* slot */
    add r6, r4, #0x20           /* ram_src */

rewrite_loop:
    cmp r5, #8
    bhs rewrite_ok
    ldrb r0, [r6, #39]
    cmp r0, #0xA5
    bne rewrite_next

    mov r0, r5
    mov r1, r6
    bl append
    cmp r0, #0
    bne rewrite_fail

rewrite_next:
    adds r6, r6, #40
    adds r5, r5, #1
    b rewrite_loop

rewrite_ok:
    movs r0, #0
    pop {r4-r6, pc}

rewrite_fail:
    movs r0, #1
    pop {r4-r6, pc}

clear_cache_after_factory:
    push {r4, lr}
    ldr r4, =@PRESET_BASE@
    add r0, r4, #0x20
    movw r1, #320
    bl zero_mem
    movs r0, #0
    strb r0, [r4, #3]
    strb r0, [r4, #4]
    strb r0, [r4, #5]
    strb r0, [r4, #1]
    pop {r4, pc}

/* Helpers */
flash_prog_word:
    /* r0 = dest, r1 = word; returns 0 on success */
    push {r4-r6, lr}
    mov r4, r0
    mov r5, r1
    ldr r2, =0x40023c0c
    movs r3, #0xf3
    str r3, [r2]
    movs r0, #2
    mov r1, r4
    mov r2, r5
    movs r3, #0
    bl 0x08019dbc
    cmp r0, #0
    bne flash_prog_err
    ldr r0, [r4]
    cmp r0, r5
    bne flash_prog_err
    movs r0, #0
    pop {r4-r6, pc}
flash_prog_err:
    movs r0, #1
    pop {r4-r6, pc}

fnv1a_44:
    /* r0 = ptr, r1 = len (44); returns hash */
    ldr r2, =0x811c9dc5
    ldr r3, =0x01000193
    adds r1, r0, r1
fnv_loop:
    cmp r0, r1
    bhs fnv_done
    ldrb r12, [r0], #1
    eor r2, r2, r12
    mul r2, r2, r3
    b fnv_loop
fnv_done:
    ldr r3, =0xFFFFFFFF
    cmp r2, r3
    bne fnv_ret
    subs r2, r2, #1
fnv_ret:
    mov r0, r2
    bx lr

is_erased_range:
    /* r0 = ptr, r1 = byte_len; returns 1 if all 0xFF, 0 else */
    adds r1, r0, r1
    ldr r2, =0xFFFFFFFF
erased_loop:
    cmp r0, r1
    bhs erased_yes
    ldr r3, [r0], #4
    cmp r3, r2
    bne erased_no
    b erased_loop
erased_yes:
    movs r0, #1
    bx lr
erased_no:
    movs r0, #0
    bx lr

is_zero_range:
    /* r0 = ptr, r1 = byte_len; returns 1 if all 0, 0 else */
    adds r1, r0, r1
zero_chk_loop:
    cmp r0, r1
    bhs zero_chk_yes
    ldr r2, [r0], #4
    cmp r2, #0
    bne zero_chk_no
    b zero_chk_loop
zero_chk_yes:
    movs r0, #1
    bx lr
zero_chk_no:
    movs r0, #0
    bx lr

zero_mem:
    /* r0 = dst, r1 = byte_len */
    adds r1, r0, r1
    movs r2, #0
zero_mem_loop:
    cmp r0, r1
    bhs zero_mem_done
    str r2, [r0], #4
    b zero_mem_loop
zero_mem_done:
    bx lr

copy_mem:
    /* r0 = dst, r1 = src, r2 = byte_len */
    adds r2, r1, r2
copy_mem_loop:
    cmp r1, r2
    bhs copy_mem_done
    ldr r3, [r1], #4
    str r3, [r0], #4
    b copy_mem_loop
copy_mem_done:
    bx lr
"""


@dataclass(frozen=True)
class PresetStorage:
    load: int
    commit: int


def install_preset_storage(img):
    """Install the journal and preserve it across the OEM erase call sites."""
    journal = img.inject(
        _JOURNAL_ASM.replace("@PRESET_BASE@", f"{PRESET_BASE:#x}"),
        "iT32 reusable preset journal",
    )
    load, append, rewrite, clear = (img.addr(journal + 4 * index) for index in range(4))

    hooks = img.inject(
        f"""
        b.w commit
        b.w preserve_sector
        b.w factory_erase

        commit:
            push {{r4-r6, lr}}
            mov r4, r0
            mov r5, r1
            cmp r5, #0
            beq try_append
            ldr r6, ={PRESET_BASE + 0x20:#x}
            movs r2, #40
            mla r6, r4, r2, r6
            mov r1, r5
        same_record:
            ldr r0, [r1], #4
            ldr r3, [r6], #4
            cmp r0, r3
            bne try_append
            subs r2, r2, #4
            bne same_record
            movs r0, #0
            b commit_done

        try_append:
            mov r0, r4
            mov r1, r5
            bl {append}
            cmp r0, #2
            bne commit_done

            @ Keep the OEM erase and setting writer together on forced rollover.
            bl {OEM_ERASE:#x}
            ldr r0, ={JOURNAL_START:#x}
            ldr r0, [r0]
            adds r0, r0, #1
            bne commit_failed
            ldr r0, ={NATIVE_JOURNAL:#x}
            ldr r0, [r0]
            adds r0, r0, #1
            bne commit_failed

            ldr r1, ={NATIVE_IDX_ADDR:#x}
            movs r0, #0
            strb r0, [r1]
            bl {OEM_WRITE:#x}
            ldr r0, ={NATIVE_JOURNAL:#x}
            ldr r1, ={NATIVE_SHADOW:#x}
            movs r2, #20
        check_oem_write:
            ldr r3, [r0], #4
            ldr r6, [r1], #4
            cmp r3, r6
            bne restore_after_oem_failure
            subs r2, r2, #1
            bne check_oem_write

            bl {rewrite}
            cmp r0, #0
            bne commit_done
            mov r0, r4
            mov r1, r5
            bl {append}
            b commit_done

        restore_after_oem_failure:
            bl {rewrite}
        commit_failed:
            movs r0, #1
        commit_done:
            pop {{r4-r6, pc}}

        preserve_sector:
            push {{r4, lr}}
            bl {load}
            bl {OEM_ERASE:#x}
            mov r4, r0
            bl {rewrite}
            mov r0, r4
            pop {{r4, pc}}

        factory_erase:
            push {{r4, lr}}
            bl {OEM_ERASE:#x}
            mov r4, r0
            bl {clear}
            mov r0, r4
            pop {{r4, pc}}

        .ltorg
        """,
        "Keep iT32 presets across native settings rollover",
    )
    for address, target, purpose in (
        (OEM_ERASE_ROLLOVER, hooks + 4, "Preserve presets during native settings rollover"),
        (OEM_ERASE_REPAIR, hooks + 4, "Preserve presets during native settings recovery"),
        (OEM_ERASE_FACTORY, hooks + 8, "Clear the preset cache on factory reset"),
    ):
        offset = address - img.base
        old = img.instruction(offset)
        assert (old.mnemonic, old.op_str) == ("bl", f"#{OEM_ERASE:#x}"), old
        img.change(offset, img.assemble(offset, f"bl {img.addr(target)}"), purpose)
        new = img.instruction(offset)
        assert (new.mnemonic, new.op_str) == ("bl", f"#{img.addr(target)}"), new
    return PresetStorage(load=journal, commit=hooks)
