.syntax unified
.thumb
.cpu cortex-m4
.macro site name
.section .site.\name,"ax",%progbits
.endm
site zero
 cmp r2,#128
site boundary
 b.w boundary_wrap
site press
 bl touch_begin
site move
 bl move_wrap
site touchgate
 b.w touch_gate
site keygate
 b.w key_gate
site key
 b.w key_sample_wrap
.section .text.hooks,"ax",%progbits
.thumb_func
boundary_wrap:
 push {r4,lr}
 bl finish
 pop.w {r4,lr}
 movw r0,#0xfcec
 b.w boundary_next
.thumb_func
move_wrap:
 mov r2,r5
 b.w touch_move
.thumb_func
touch_gate:
 bl cancel_touch
 strb r5,[r7,#7]
 movs r5,#0
 b.w touchgate_next
.thumb_func
key_gate:
 bl cancel_set
 strb.w r6,[r9,#2]
 b.w keygate_next
.thumb_func
key_sample_wrap:
 ldrb.w r1,[r9]
 orrs.w r0,r1,r6
 beq.w key_release
 mov r0,r6
 bl set_sample
 cbnz r0,key_store
 cmp r6,#0
 beq.w key_release
key_store:
 b.w key_state_store
