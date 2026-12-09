.syntax unified
.thumb
.cpu cortex-m4
// AB7 is the OEM delayed display job: 0=none, 1=scheduled. Reserve A7
// exclusively for decoded local input while dark. Every new blank cancels it.
.macro site section, function
.section .\section,"ax"
b.w \function
.endm
site blank_site, blank
site key_site, key
site dial_site, dial
site touch_site, touch
site touch_filter_site, touch_filter
site consumer_site, consumer
site lcd_site, lcd
site pwm_site, pwm
.section .guard,"ax"
.thumb_func
blank:
 movs r1,#0
 strb r1,[r0,#7]
 strb r1,[r0,#4]
 b.w blank_resume
.macro grant
 push {r2,r3}
 ldr r3,=0x20000ab7
 mov.w r2,#0xa7
 strb r2,[r3]
 pop {r2,r3}
.endm
.thumb_func
key:
 grant
 orr r1,r1,#32
 b.w key_resume
.thumb_func
dial:
 grant
 orr r2,r2,#32
 b.w dial_resume
.thumb_func
touch:
 grant
 orr r1,r1,#32
 b.w touch_resume
.thumb_func
touch_filter:
 ldr r0,=0x2000009d
 ldrb r0,[r0]
 tst r0,#16
 beq touch_activity
 ldr r0,=0x20001338
 ldrb r1,[r0,#0x74] // actual contact count from this successful I2C acquisition
 subs r1,#1
 cmp r1,#1
 bhi touch_drop
 ldrb r1,[r0,#0x79] // parsed first contact is down/contact, not up
 cbz r1,touch_drop
 ldrh r1,[r0,#0x7a]
 cmp r1,#171
 bhi touch_drop
 ldrh r1,[r0,#0x7c]
 cmp.w r1,#320
 bhs touch_drop
touch_activity:
 bl oem_activity
 b.w touch_filter_resume
touch_drop:
 b.w touch_ack
.thumb_func
consumer:
 // NE from the native test of the dark bit. Bit 5 and queued bit 6
 // alone never grant permission. The native continuation consumes A7 -> 1.
 beq idle
 ldrb r1,[r5,#7]
 cmp r1,#0xa7
 beq allow
idle:
 b.w display_tick
allow:
 b.w display_accept
.thumb_func
lcd:
 ldr r1,=0x2000009d
 ldrb r1,[r1]
 ubfx r1,r1,#4,#1
 cbnz r1,lcd_ret
 push {r4,lr}
 movs r0,#0x29
 b.w lcd_resume
lcd_ret:
 bx lr
.thumb_func
pwm:
 push {r0}
 ldr r1,=0x2000009d
 ldrb r1,[r1]
 ubfx r1,r1,#4,#1
 cbz r1,pwm_write
 mov.w r0,#0
pwm_write:
 ldr r1,=0x40014000
 str r0,[r1,#0x34]
 pop {r0}
 bx lr
.ltorg
