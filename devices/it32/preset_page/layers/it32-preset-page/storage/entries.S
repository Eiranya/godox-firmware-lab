.syntax unified
.thumb
.cpu cortex-m4
.section .entry,"ax",%progbits
.macro entry name, target
.global \name
.thumb_func
\name: b.w \target
.endm
entry preset_fields, storage_fields
entry preset_save, storage_save
entry preset_apply, storage_apply
entry preset_delete, storage_delete
entry preset_clear, storage_clear
entry preset_allshoot_read, allshoot_read
entry preset_allshoot_save, allshoot_save

.section .site.full,"ax",%progbits
    b.w full_bridge
.section .site.preserve,"ax",%progbits
    b.w preserve_bridge
.section .site.bind,"ax",%progbits
    bl bind_bridge
.section .site.restore,"ax",%progbits
    b.w restore_bridge

.section .text.bridge,"ax",%progbits
.thumb_func
full_bridge:
    mov r0,r6
    mov r1,r5
    mov r2,r4
    pop.w {r4-r8,lr}
    b.w full_commit
.thumb_func
preserve_bridge:
    mov r0,r4
    pop.w {r4,lr}
    b.w preserve_compact
.thumb_func
bind_bridge:
    // r4 = &active at +88. Expire the one-byte override on cold/new context.
    ldrb r2,[r4,#16]
    cbz r2,1f
    ldr r2,[r4,#-88]
    cmp r2,r0
    beq 2f
1:  movs r2,#0
    strb r2,[r4,#17]
2:  b.w resident_bind
.thumb_func
restore_bridge:
    // The complete recalled vector includes intentional unconfigured zeros.
    ldr r0,=0x1000fcf9
    ldrb r0,[r0]
    cbnz r0,1f
    b.w restore_preferences
1:  b.w model_boundary
.ltorg

// At the start of the OEM settings scan, before its valid/default paths split.
.section .site.allshoot_boot,"ax",%progbits
    bl allshoot_boot_bridge
.section .site.allshoot_keep,"ax",%progbits
    nop                         // already restored; retain the tile pointer reset
    .hword 0x4803               // original ldr r0, [pc, #12] at 0x080a0736
.section .site.allshoot_click,"ax",%progbits
    b.w allshoot_click_bridge

.section .text.bridge,"ax",%progbits
.thumb_func
allshoot_boot_bridge:
    push {r0-r2,lr}
    bl preset_allshoot_read
    ldr r1,=0x1000ff84
    strb r0,[r1]
    mov.w r12,#0                // displaced instruction
    pop {r0-r2,pc}
.thumb_func
allshoot_click_bridge:
    // Native callback has verified the target, drawer, mount, mode and role.
    // r4 = event, r5 = live byte. Callback already saved r6 and lr.
    ldrb r0,[r5]
    cmp r0,#0xa5
    ite eq
    moveq r6,#0
    movne r6,#0xa5
    mov r0,r6
    bl preset_allshoot_save
    cbz r0,1f
    b.w allshoot_click_done
1:  cmp r6,#0
    beq.w allshoot_click_off
    b.w allshoot_click_on
.ltorg
