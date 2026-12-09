.syntax unified
.section .preset_entry_font,"a",%progbits
.balign 4
.global card_font
card_font:
.word 0x08047a95,0x08047999
.short 30,2
.word 0x1fe00,face_info,0,0
face_info:
.word pixels,metrics,cmap,0
.short 0,0x201
.word 0
cmap:
.word 35774
.short 3271,1
.word offsets,0
.short 2
.byte 3,0
offsets:
.short 0,3270
.balign 4
metrics:
.space 16
.word 0,432
.short 26,26,0,0
.word 85,432
.short 26,26,0,0
pixels:
.byte 0,0,0,0,0,0,1,129,254,0,16,96,128,4,24,32
.byte 1,6,8,0,1,130,0,0,96,128,0,32,31,0,8,7
.byte 207,204,0,0,16,255,224,4,63,248,1,6,6,0,65,129
.byte 128,16,96,128,4,6,32,1,1,136,0,76,108,0,28,4
.byte 0,7,1,0,1,1,176,0,64,108,0,0,224,224,3,192
.byte 7,0,240,1,192,0,0,0,0,0,0,15,241,255,240,12
.byte 3,0,3,0,192,9,0,64,1,129,255,224,96,127,248,4
.byte 24,6,1,6,1,143,253,140,96,99,99,24,24,216,198,6
.byte 198,49,129,177,140,96,96,99,24,24,24,198,6,6,49,129
.byte 129,144,96,96,4,128,24,1,32,6,1,134,1,128,97,131
.byte 96,96,24,32,32,1,8,8,0,64
