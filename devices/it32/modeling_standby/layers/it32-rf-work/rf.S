.syntax unified
.cpu cortex-m4
.thumb

// Each section replaces exactly as many bytes as it occupies in ce337.
// The PC literal and the expiry body stay at their native addresses.
.macro countdown name, field, role, literal_offset
.section .rf.\name,"ax",%progbits
start_\name:
    ldr  r1, [pc, #\literal_offset]
    ldrb r0, [r1, #\field]
    cbnz r0, 2f
1:  movs r0, #0                   // preserve incoming C/V on an empty counter
    strb r0, [r1, #\field]        // native write even when already zero
    bx   lr
2:  ldrb r2, [r1]
    cmp  r2, #\role
    bne  1b
    subs r0, #1                   // input 1..255, output 0..254
    strb r0, [r1, #\field]
    beq  3f
    bx   lr
    .org start_\name + 30, 0      // skipped on all paths
3:  push {r4-r6, lr}              // original frame for native calls and tail
.endm

countdown tx_timer, 0x18, 3, 0xa8
countdown rx_timer, 0x19, 4, 0x90

// r4 starts at 0. Continuation requires r4 < the latest byte count,
// so the largest entering index is 254 even if that count changes.
.section .rf.advance_r4,"ax",%progbits
    adds.w r4, r4, #1            // r0 is reloaded from [r8] immediately next
.section .rf.advance_r0,"ax",%progbits
    adds.w r0, r0, #1            // Multi's first pass uses r0 against r4

.section .rf.power_dispatch,"ax",%progbits
power_dispatch:                  // 0x08027516, r1 = freshly read mode byte
    cbz   r1, next_slot
    cmp   r1, #1
    beq.w manual_power
    cmp   r1, #2
    beq.w off_power
next_slot:
    b.n   advance_slot
// Address markers for the native continuations. Only the first 16 bytes
// of the dispatch section are installed.
    .org 0x080276d2 - 0x08027516
manual_power:
    .org 0x080276f4 - 0x08027516
off_power:
    .org 0x08027714 - 0x08027516
advance_slot:
