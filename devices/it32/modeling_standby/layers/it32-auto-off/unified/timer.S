.syntax unified
.thumb
.cpu cortex-m4
// The native alarm ISR has already fed the watchdog and set AB0 at this point.
// Preserve all registers used by its acknowledgement and tail-call sequence.
.section .alarm,"ax"
 b.w mark_alarm

// Reuse the retired 8-hour comparison block as a small code island.
.section .old_timer,"ax"
 b.n after_timer
.thumb_func
mark_alarm:
 strh r1,[r2,#16]           // COUNT = 1 for an actual Alarm A
 ldr r0,[r0]
 ldr r1,[r0,#12]
 b.w alarm_continue
after_timer:
 b.w maintenance

.section .before_rearm,"ax"
 bl account_then_suspend
.section .on_restore,"ax"
 bl reset_on_wake

.section .text.timer,"ax"
.thumb_func
reset_on_wake:
 strh r5,[r6,#16]           // original reset + a fresh idle interval on wake
 strh r5,[r6,#14]
 strb r5,[r6,#1]
 ldrb r1,[r0]               // displaced display flags load
 bx lr

// Called with interrupts masked, after native wake discrimination decided
// to remain asleep. Ignore EXTI-only visits and give a user wake priority.
.thumb_func
account_then_suspend:
 ldrh r0,[r6,#16]
 cbz r0,suspend
 strh r5,[r6,#16]
 ldrb.w r0,[r9]             // already in the OEM powered-off state
 cbnz r0,suspend
 ldr r0,=0x200000d5         // same configuration index as foreground timer
 ldrb r0,[r0]
 ldr r1,=0x2000152c
 ldrb r0,[r1,r0]
 cbz r0,suspend             // OFF
 ldr r1,=0x20000112
 ldrb r1,[r1]
 cbnz r1,suspend            // foreground auto-off inhibit
 ldrh r1,[r6,#14]          // 20 ms units, 3000 per minute
 adds r1,#50
 movw r2,#3000
 cmp r1,r2
 blo store_ticks
 subs r1,r1,r2
 ldrb r2,[r6,#1]
 adds r2,#1
 strb r2,[r6,#1]
 rsb r0,r0,r0,lsl #4       // OEM selector -> byte-sized minutes (30 * selector)
 lsls r0,#1
 uxtb r0,r0
 cmp r2,r0
 blo store_ticks
 strh r5,[r6,#14]          // start fresh if board interlock declines power-off
 strb r5,[r6,#1]
 push {r4,lr}
 bl power_off
 pop.w {r4,lr}
 b suspend
store_ticks:
 strh r1,[r6,#14]
suspend:
 b.w native_suspend
.ltorg
