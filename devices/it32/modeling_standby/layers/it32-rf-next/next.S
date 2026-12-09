.syntax unified
.cpu cortex-m4
.thumb

// Both public UI entries take a 32-bit group mask. Group zero is local.
// r1 points at remote group A, r2 holds the first nonzero value seen.
.section .switch_state,"ax",%progbits
.global switch_state
.thumb_func
switch_state:
    ubfx r0, r0, #0, #17
    lsrs r0, #1
    mov.w r2, #0
    bcc switch_remote
    ldr r1, =0x20000ae8
    ldrb r2, [r1]
    cmp r2, #0
    ite eq
    moveq r2, #1
    movne r2, #2
switch_remote:
    ldr r1, =0x1000fcb8
remote_values:
    cbz r0, result
next_group:
    rbit r3, r0
    clz r3, r3
    ldrb r3, [r1, r3]
    cbz r3, mixed
    cbz r2, accept
    cmp r2, r3
    bne mixed
accept:
    mov r2, r3
    subs r3, r0, #1
    ands r0, r3                 // discard exactly the group just sampled
    bne next_group
result:
    mov r0, r2
    bx lr
mixed:
    movs r0, #0
    bx lr
    .ltorg

.section .strength,"ax",%progbits
.global strength
.thumb_func
strength:
    ubfx r0, r0, #0, #17
    lsrs r0, #1
    mov.w r2, #0
    bcc strength_remote
    ldr r1, =0x20000ae9
    ldrb r2, [r1]
    cmp r2, #9
    it hi
    movhi r2, #9
    adds r2, #1
    movs r3, #10
    muls r2, r3
strength_remote:
    ldr r1, =0x1000fcc8
    b.w remote_values
    .ltorg

// The native poll runs at its original BL and original stack depth.
.section .poll,"ax",%progbits
.global model_poll
.thumb_func
model_poll:
    push.w {r4-r10, lr}
    ldr.n r6, [pc, #0x7c]        // existing RF literal at 0808decc
    bl native_poll
    ldrb r0, [r6, #100]
    cbz r0, done
    cmp r0, #2
    beq done
    blo.w inspect_live
.global retained
retained:
    // Preserve every data-read boundary, even when a check fails. Sample
    // role/channel/ID together and use the same word for both comparisons.
    ldr.n r0, [pc, #0x70]        // existing 200000bc literal (see link check)
    ldr.w r1, [r0, #0x76c]
    uxtb r2, r1
    cmp r2, #3
    bne work
    ldrb.w r2, [r0, #0xa3d]
    and r2, r2, #3
    cmp r2, #2
    beq work
    ldr r3, [r6, #-4]
    uxtb16 r1, r1, ror #8
    orr r1, r1, r1, lsr #8
    eors r1, r3
    lsls r1, #16
    bne work
    ldrb r1, [r0]
    eor r1, r1, r3, lsr #16
    lsls r1, #24
    bne work
    ldrb r1, [r0, #13]
    cmp r1, r3, lsr #24
    bne work
    ldr r0, [r6, #128]
    ldrb r1, [r6, #133]
    orrs r0, r1
    bne work
    ldrb r0, [r6, #271]
    cmp r0, #4
    beq work
done:
    pop.w {r4-r10, pc}
work:
    b.w live_work

.section .active,"ax",%progbits
inspect_live:
    ldrb r0, [r6, #84]
    cbnz r0, live_work
    ldm r6, {r0-r2}
    orrs r0, r1
    orrs r0, r2
    bne live_work
    ldrb r0, [r6, #107]
    cbnz r0, live_work
    b.w classify_history
live_work:
    bl tick_get
    mov r4, r0
    b.w work_after_tick

.section .classified,"ax",%progbits
    b.w retained

// Use the former tail of strength(). All slot reads still happen in
// offset, live mode, then current count order, including asynchronous edits.
.section .power,"ax",%progbits
.global power_slot
power_slot:
    ldrb r0, [r5]
    add r0, r4
    ldrb.w r1, [r9, r0]
    cbnz r1, non_ttl
advance:
    adds r4, #1
    ldrb.w r0, [r8]
    cmp r4, r0
    blo power_slot
    b.w extension_tail
non_ttl:
    cmp r1, #2
    blo.w manual_power
    beq.w off_power
    b advance

.section .power_entry,"ax",%progbits
    b.w power_slot
.section .power_back,"ax",%progbits
    blo.w power_slot
    b.w extension_tail
