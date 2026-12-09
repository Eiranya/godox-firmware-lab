.syntax unified
.cpu cortex-m4
.thumb

.macro site name, dest
.section .\name,"ax"
 b.w \dest
.endm
site shortcut_site, shortcut
site caption_site, caption
site key_sample_site, key_sample
site encoder_site, encoder

.section .preset_entry,"ax"
.thumb_func
shortcut:
 bl page_open
 b.w click_return

.thumb_func
caption:
 push {r4,lr}
 mov r4,r0
 ldr r1,=card_font
 movs r2,#0
 bl set_font
 mov r0,r4
 adr r1,slot_caption
 bl set_label
 pop {r4,lr}
 b.w caption_return

/* The retired strip's status word, distinct from its object and focus fields.
 * Byte 0 = saturating consecutive samples or 0xff (consumed until release).
 * Byte 1 = one pending toggle, consumed by the GUI encoder poll. */
.equ chord,0x1000fdd8
.thumb_func
key_sample:
 ldr r7,=0x20000078
 ldr r5,=0x200000a4
 ldr r1,=chord
 ldrb r2,[r1]
 cmp r4,#6                         /* active-low PA9 MENU + PC12 SET */
 beq both
 cbz r2,stock_sample
 tst r4,#6
 beq reset_chord
 bic r4,r4,#6                      /* retain power/test bit even on roll-off */
 b stock_sample
reset_chord:
 movs r2,#0
 strb r2,[r1]
stock_sample:
 b.w key_resume
both:
 cmp r2,#0xff
 beq consumed
 adds r2,#1
 cmp r2,#4
 blo store_count
 movs r2,#0xff
 strb r2,[r1]
 ldr r0,=0x2000009d
 ldrb r0,[r0]
 tst r0,#16
 bne wake_chord
 movs r2,#1
 strb r2,[r1,#1]
 bl activity
 b consumed
wake_chord:
 /* Dispatch the stable chord to OEM's accepted-input path to wake once. */
 movs r2,#6
 strh r2,[r7,#0xe]
 movs r2,#3
 strb r2,[r7,#2]
 movs r2,#0
 strb r2,[r7]
 b stock_sample
store_count:
 strb r2,[r1]
consumed:
 movs r4,#0
 b stock_sample

/* GUI context, upstream of model-light and OEM input consumers. */
.thumb_func
encoder:
 ldr r2,=chord
 ldrh r3,[r2]
 cbnz r3,consume_encoder
 ldr r2,=0x40020010
 ldr r2,[r2]
 tst r2,#0x200
 bne original_encoder
 ldr r2,=0x40020810
 ldr r2,[r2]
 tst r2,#0x1000
 beq suppress_encoder
original_encoder:
 push.w {r4-r9,lr}                  /* displaced model-light reader prologue */
 b.w encoder_resume
consume_encoder:
 tst r3,#0x100
 beq suppress_encoder
 movs r3,#0
 strb r3,[r2,#1]
 push {r1,lr}
 bl toggle_lock
 pop {r1,lr}
suppress_encoder:
 movs r2,#0
 strh r2,[r1,#12]
 strb r2,[r1,#14]
 ldr r3,=0x20000094
 str r2,[r3]
 bx lr

.thumb_func
toggle_lock:
 push {r4,lr}
 ldr r0,=0x20000b86
 ldrb r1,[r0]
 eor r1,r1,#1
 strb r1,[r0]
 ldr r0,=0x2000153e
 strb r1,[r0]
 cbz r1,unlock
 bl show_lock
 pop {r4,pc}
unlock:
 ldr r4,=0x20000c84                 /* OEM overlay pointer */
 ldr r0,[r4]
 cbz r0,done
 bl obj_valid
 cbz r0,forget
 ldr r0,[r4]
 bl obj_del
forget:
 movs r0,#0
 str r0,[r4]
done:
 pop {r4,pc}
.ltorg
.balign 4
slot_caption: .asciz "预设"
