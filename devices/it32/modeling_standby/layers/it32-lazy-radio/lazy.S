.syntax unified
.cpu cortex-m4
.thumb

// Three calls in the model, downstream of the gesture and encoder decoders.
.section .admit_hook,"ax",%progbits
    bl admit
.section .power_hook,"ax",%progbits
    bl power_edit
.section .level_hook,"ax",%progbits
    bl level_edit

.section .classified,"ax",%progbits
// The existing live dispatcher reaches this entry only with the page closed,
// all three masks zero and the transition finished. Keep a valid identity
// for the constructor and for the existing RF activity/Flash quiet timer.
.global park
.thumb_func
park:
    movs r0, #2
    strb.w r0, [r6, #100]
    pop.w {r4-r10, pc}

.thumb_func
level_edit:
    // set_strength supplies r4 = &last_edit and r0 = selected remote index.
    // An encoder edit on an OFF/unknown lamp only stages its local level.
    adds r2, r4, r0
    ldrb r2, [r2, #20]              // desired[index]
    cmp r2, #2                      // ON
    bne.w queue_level
    b.w power_edit

drop_old_work:
    movs r0, #0
    strd r0, r0, [r3]
    str r0, [r3, #8]
    b.w wipe_banks

.section .after_native,"ax",%progbits
// The original prologue, native RF poll and its SP stay ahead of this code.
.thumb_func
after_native:
    ldrb.w r0, [r6, #100]
    cmp r0, #1
    beq.w inspect_live
    pop.w {r4-r10, pc}

.thumb_func
admit:
    // Constructor already called check_context and checked sender, TEST,
    // mount and root. r4 = &active. Cover immediate leave/re-entry even if
    // the closed dispatcher has not run yet.
    ldr r1, [r4, #-88]              // previously bound identity
    str r0, [r4, #-88]              // exact new key sampled by the constructor
    sub.w r3, r4, #84               // &pending_power
    cmp r0, r1
    bne.w drop_old_work             // includes a key change since check_context
    ldmia r3!, {r0-r2}              // power, level, explicit Sync
    orrs r0, r1
    orrs r0, r2
    bne activate                    // preserve an uninterrupted transaction
    adds r3, #8                     // &sent[0]
    movs r2, #16
    movs r1, #255                   // outside the native sent_pct range
mark_sent:
    ldrb r0, [r3]
    cbz r0, next_group              // cold/never submitted for this identity
    strb.w r1, [r3, #48]           // expires level evidence, not user intent
next_group:
    adds r3, #1
    subs r2, #1
    bne mark_sent
activate:
    bx lr                           // native continuation sets tag=active=1

wipe_banks:
    add.w r0, r3, #20               // 64 B sent/desired/pct/sent_pct
    movs r1, #64
    b.w zero_bytes                  // OEM helper returns to native constructor

.thumb_func
power_edit:
    // request_power and an ON level edit each supply one filtered group.
    // Keep the evidence marker until the native observer accepts D3. A busy
    // radio, repeated drag or reversal can then coalesce to the final intent.
    ldr r1, =0x1000fc94             // &pending_power
    adds r2, r1, r0
    ldrb.w r3, [r2, #68]           // sent_pct[index]
    cmp r3, #255
    bne ordinary_level
    movs r2, #1
    lsls r2, r0
    ldr r3, [r1]
    orrs r3, r2
    str r3, [r1]
ordinary_level:
    b.w queue_level
.ltorg
