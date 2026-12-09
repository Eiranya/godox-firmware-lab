.syntax unified
.thumb
.cpu cortex-m4
.section .activity,"ax"
 bl ph0_activity
.section .timeout,"ax"
 b.w standby_timeout
.section .guard,"ax"
.thumb_func
ph0_activity:
 // r7 points at 200000a0 in the PH0 sampling service.
 ldrb r0,[r7,#-3]
 tst r0,#0x10
 beq full_reset
 ldrb r0,[r7,#0x34] // OEM's index into the settings table
 ldr r1,=0x2000152c
 ldrb r0,[r1,r0]
 cbnz r0,full_reset
 ldr r1,=0x200009ec
 ldrb r0,[r1]
 cmp r0,#2
 bhs full_reset
 ldr r0,=0x20000b73
 ldrb r0,[r0]
 cbnz r0,full_reset
 ldrb r0,[r7,#6]
 tst r0,#0x80
 bne full_reset
 // Run the rest of the original reset including auto-off accounting.
 movs r0,#0
 b.w reset_auto_off
full_reset:
 b.w oem_reset
.thumb_func
standby_timeout:
 cmp r0,#250
 blo keep_waiting
 // OEM expedited 50-tick requests branch directly to commit. For normal
 // standby, keep servicing the board until the debounced level is released.
 ldr r3,=0x200000a1
 ldrb r3,[r3]
 tst r3,#8
 beq commit
 ldrb.w r3,[r12]
 cmp r3,#1
 bne commit
 movs r0,#249
 strh r0,[r4,#10]
keep_waiting:
 b.w oem_next
commit:
 b.w oem_commit
.ltorg
