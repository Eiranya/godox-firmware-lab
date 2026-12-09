.syntax unified
.thumb
.cpu cortex-m4
.section .gesture,"ax",%progbits
.global gesture_table
gesture_table:                       // TBB base and first byte of its table
    .byte (up-gesture_table)/2, (down-gesture_table)/2
    .byte (left-gesture_table)/2, (right-gesture_table)/2
up:
    cmn.w r6,#28
    bgt idle                         // r0 is zero on entry for all directions
    b.w return_master
down:
    cmp r6,#28
    blt idle
    ldrb r0,[r7]
    cbz r0,idle                      // already in quick selection
back:
    movs r0,#21                      // BACK_KEY
    b.n .Ldispatch
left:
    cmn.w r5,#28
    bgt idle
    movs r1,#0
    b horizontal
right:
    cmp r5,#28
    blt idle
    movs r1,#1
horizontal:
    ldrb r0,[r7]
    cbz r0,idle
    ldrb r0,[r7,#1]
    cmp r0,r1
    bne idle
    movs r0,#22                      // PAGE_KEY
    b.n .Ldispatch
idle:
    b.n .Lrefuse

// Original action call and rejected-contact return in the same function.
.set .Ldispatch, gesture_table + 0x3a
.set .Lrefuse,   gesture_table + 0xa4

.section .master,"ax",%progbits
.thumb_func
return_master:
    bl leave_scene
    movs r0,#0x7e                    // OEM role-selected shooting screen
    bl select_scene
    ldr r1,=0x20000be3
    ldrb r0,[r1]
    cmp r0,#1
    bne consumed
    ldr r0,=0x20001854
    ldr r4,[r0]                      // new master screen's drawer
    cbz r4,consumed
    mov r0,r4
    bl valid_object
    cbz r0,consumed
    mov r0,r4
    movs r1,#172                    // LVGL closed position, in screen pixels
    movs r2,#0
    bl scroll_to_y
consumed:
    movs r0,#1
    b.w finish_touch
    .ltorg
