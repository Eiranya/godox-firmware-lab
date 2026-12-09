.syntax unified
.thumb
.cpu cortex-m4
.macro site name
    .section .site.\name,"ax",%progbits
.endm

site pool
    movw r1, #0xfcd8            // b9e1 pool argument 0xfd10 minus 56 bytes
site construct
    b.w restore_levels
site touch
    b.w touch_release
site wheel
    b.w wheel_confirm
site housekeeping
    bl housekeeping
site shoe
    b.w shoe_activity
site test
    bl test_activity            // original call is under IT LO
site load
    b.w load_preferences
site rewrite
    b.w rewrite_preferences
site factory
    bl factory_erase

.section .text.bridge,"ax",%progbits
.thumb_func
touch_release:
    ldrb r0, [r7,#10]          // dragged; the last release sample has run
    cbz r0, 1f
    ldrb r0, [r7,#8]           // original pointer group
    bl confirm_group
1:  movs r5, #0
    movs r0, #255
    b.w touch_continue

.thumb_func
wheel_confirm:
    mov r0, r4                 // selected row after the native set_strength
    bl confirm_group
    ldrb r0, [r5,#3]
    b.w wheel_continue

.thumb_func
housekeeping:
    push {r4,lr}
    bl native_housekeeping
    ldr r1, =0x1000faba        // Cache.dirty
    ldrb r1, [r1]
    cbnz r1, 2f
    pop {r4,pc}
2:
    pop.w {r4,lr}
    b.w service_save

.macro activity name, continuation
.thumb_func
\name:
    ldr r2, =0x1000fab0        // Cache.quiet_since
    ldrb r3, [r2,#10]
    cbz r3, 1f
    push {r1,r3}
    mrs r1, primask
    cpsid i
    ldr r3, =0x20001104        // raw OEM tick, no spin or tick latch in IRQ
    ldr r3, [r3]
    str r3, [r2]
    msr primask, r1
    pop {r1,r3}
1:  b.w \continuation
.endm
activity shoe_activity, native_shoe
activity test_activity, native_test

.global original_load
.thumb_func
original_load:
    push.w {r4-r11,lr}
    b.w load_continue

.global original_rewrite
.thumb_func
original_rewrite:
    push {r4-r7,lr}
    sub sp,#4
    b.w rewrite_continue
