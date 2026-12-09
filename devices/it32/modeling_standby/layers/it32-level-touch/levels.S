.syntax unified
.thumb
.cpu cortex-m4
#ifdef EXPANDED_GESTURE
// pane() changes the active hit map synchronously. A held contact still waits
// for lift at bb60, but a fresh contact can use the new map during its fade.
.section .fresh,"ax"
 nop.w
.section .both_edges,"ax"
 nop
#endif
.section .move,"ax"
 b.w route_row
.section .availability,"ax"
 bl group_mask
.section .blocked,"ax"
 beq.w idle_touch
.section .up,"ax"
 b.w quick_up
.section .down,"ax"
 b.w page_down
.section .frame,"ax"
 bl enabled
.section .dim,"ax"
 movw r6,#0x8410
.section .arrow,"a"
 .byte 0xbf // final UTF-8 byte in the standalone U+E6BF down triangle

.section .text.levels,"ax"
.thumb_func
quick_up:
 ldrb r0,[r7]
#ifdef EXPANDED_GESTURE
 cbz r0,from_quick
 ldrb r0,[r7,#1]
 cbz r0,idle
 movs r0,#22
 b.w dispatch_key
from_quick:
#else
 cbnz r0,idle
#endif
 movs r0,#20
 b.w dispatch_key
.thumb_func
page_down:
 ldrb r0,[r7]
 cbnz r0,quick
 b.w return_master
quick:
 movs r0,#21
 b.w dispatch_key
idle:
 movs r0,#0
 b.w idle_touch

// Called by enabled() with the group's id in r4. Keep quick-select's
// membership rules. In LEVELS, also require the same ON state drawn on HOME.
.thumb_func
group_mask:
 ldr r0,=0x1000fce9
 ldrb r0,[r0]
 cbz r0,home
 push {r5,lr}
 mov r0,r4
 bl slider_mask
 movs r5,r0
 beq done
 bl switch_state
 cmp r0,#2
 it ne
 movne r5,#0
done:
 mov r0,r5
 pop {r5,pc}
home:
 b.w all_groups

// Route interior slider drags to the existing horizontal level editor. Mark
// vertical ownership as dragged=2 after its first accepted movement. The OEM
// pointer lifecycle clears dragged on lift, page change and the next press.
.thumb_func
route_row:
 ldr r2,=0x1000fce9
 ldrb r3,[r2]
 cmp r3,#1
 bne original
#ifdef PAGE_SWIPE
 // Use touchdown X for the whole contact. Visible tracks are [25,116]
 // and [185,276], so only the two outer gutters can claim horizontal paging.
 ldrb r3,[r2,#8]
 cmp r3,#23
 blo check_x
 cmp r3,#255
 bne original // an already claimed page gesture
check_x:
 ldrsh.w r12,[r2,#17]
#ifdef EXPANDED_GESTURE
 // Test the track span in each 160 px column. The header and empty cells
 // are navigation surfaces, including where their X overlaps a track.
 cmp r3,#16
 bhi gutter
 cmp r12,#160
 it hs
 subhs.w r12,r12,#160
 subs.w r12,r12,#25
 cmp.w r12,#91
 bhi gutter
 b interior
#else
 cmp r12,#25
 blo gutter
 cmp.w r12,#276
 bhi gutter
 cmp r3,#16
 bls interior
 movs r0,#0 // interior header/gap: allow vertical navigation only
 b original
#endif
gutter:
 cmp r0,#0
 ite lt
 rsblt r3,r0,#0
 movge r3,r0
 cmp r1,#0
 ite lt
 rsblt r12,r1,#0
 movge r12,r1
 cmp r3,#12
 blo maybe_down
 cmp r3,r12
 blo maybe_down
 cmp r0,#0
 ite lt
 movlt r3,#25
 movge r3,#26
 strb r3,[r2,#8]
 b original
maybe_down:
 cmp r12,#16
 blo wait_move
 cmp.w r12,r3,lsl #1
 blo wait_move
 movs r0,#0
 b original
wait_move:
 movs r0,#0
 bx lr
interior:
#else
 ldrb r3,[r2,#8]
 cmp r3,#16
 bhi original
 ldrsh.w r3,[r2,#17]
 subs r3,#8
 cmp.w r3,#304
 bhs original
#endif
 ldrb r3,[r2,#10]
 cmp r3,#2
 beq vertical
 cbnz r3,horizontal
 cmp r1,#0
 ite lt
 rsblt r3,r1,#0
 movge r3,r1
 cmp r3,#6
 blo original
 cmp r0,#0
 ite lt
 rsblt r12,r0,#0
 movge r12,r0
 add.w r12,r12,r12,lsl #1
 cmp.w r12,r3,lsl #1
 bhi original
vertical:
 push {r4,lr}
 mov r4,r2
 rsbs r0,r1,#0
 movs r1,#0
 bl original
 ldrb r1,[r4,#10]
 cbz r1,finish
 movs r1,#2
 strb r1,[r4,#10]
finish:
 pop {r4,pc}
horizontal:
 movs r1,#0
original:
 push {r4,r5,r6,r7,lr}
 sub sp,#4
 b.w move_continue
.ltorg
