.syntax unified
.cpu cortex-m4
.thumb

// Keep the caller's frame and always run the native radio service first.
.section .model,"ax",%progbits
.space 2
.global model_idle
model_idle:
    push.w {r4-r10,lr}
    ldr r6,=0x1000fc94
    bl native_poll
    ldrb r0,[r6,#100]
    cbz r0,done
    cmp r0,#2                   // Closed, no remote settings to retain.
    beq done
    bhi watch_context           // Closed, retained settings, queue already drained.
    ldrb r0,[r6,#84]
    cbnz r0,work
    ldm r6,{r0-r2}
    orrs r0,r1
    orrs r0,r2
    bne work
    ldrb r0,[r6,#107]
    cbnz r0,work
    b.w classify_history
done:
    pop.w {r4-r10,pc}
watch_context:
    // Retain A->B->A invalidation and TEST ownership even between UI events.
    ldr r0,=0x20000828
    ldr r1,[r0]                 // aligned role, channel, unrelated byte, ID
    uxtb r2,r1
    cmp r2,#3
    bne work
    ldrb r0,[r0,#0x2d1]
    and r0,r0,#3
    cmp r0,#2
    beq work
    ldr r3,[r6,#-4]            // channel, ID, offset, mount
    uxtb16 r1,r1,ror #8         // channel in lane 0, ID in lane 1
    orr r1,r1,r1,lsr #8
    eors r1,r3
    lsls r1,#16
    bne work
    b.w watch_mount
work:
    bl tick_get
    mov r4,r0
    b.w work_after_tick
    .ltorg


.section .guard,"ax",%progbits
watch_mount:
    ldr r0,=0x200000bc
    ldrb r1,[r0]
    eor r1,r1,r3,lsr #16
    lsls r1,#24
    bne work
    ldrb r1,[r0,#13]
    cmp r1,r3,lsr #24         // cached mount was 0 or 1 at construction
    bne work
    ldr r0,[r6,#128]
    ldrb r1,[r6,#133]
    orrs r0,r1
    bne work
    ldrb r0,[r6,#271]
    cmp r0,#4
    bne done
    b.w work
.section .classify,"ax",%progbits
classify_history:
    add r1,r6,#20              // 16 aligned words across four remote setting arrays
    add r2,r1,#64
scan:
    ldm r1!,{r0}
    cbnz r0,keep
    cmp r1,r2
    bne scan
    movs r0,#2
    strb r0,[r6,#100]
    pop.w {r4-r10,pc}
keep:
    movs r0,#3
    strb r0,[r6,#100]
    b.w watch_context

.section .hook,"ax",%progbits
    ldrb r0,[r4]
    lsls r0,#28                // bit 3 selects the original housekeeping path
    bpl.w guard

.section .guard,"ax",%progbits
guard:
    ldr r0,=0x20000828
    ldrb r0,[r0]
    cmp r0,#3
    bne wait_for_task
    mrs r0,PRIMASK
    cbnz r0,redispatch
    mrs r0,BASEPRI
    cbnz r0,redispatch
    mrs r0,FAULTMASK
    cbnz r0,redispatch
    ldr r0,=0xe000ed10         // leave STOP and sleep-on-exit to the OEM
    ldr r0,[r0]
    tst r0,#6
    bne redispatch
    // Before allowing shallow sleep, require the live GPIO/DMA and APB
    // peripherals to keep their clocks. TIM4 IRQ30 drives the dispatcher.
    ldr r0,=0x40023830
    .macro check_sleep_clock offset
    ldr r1,[r0,#\offset]
    ldr r2,[r0,#(\offset+32)]
    bics r1,r2
    bne wait_for_task
    .endm
    check_sleep_clock 0       // AHB1
    check_sleep_clock 16      // APB1
    check_sleep_clock 20      // APB2
    ldr r1,[r0,#16]
    tst r1,#4                 // TIM4 clock
    beq wait_for_task
    ldr r0,=0x40000800
    ldr r1,[r0]               // TIM4_CR1.CEN
    ldr r2,[r0,#12]           // TIM4_DIER.UIE
    ands r1,r2
    lsls r1,#31
    beq wait_for_task
    ldr r0,=0xe000e100        // NVIC_ISER0.TIM4
    ldr r0,[r0]
    tst r0,#(1<<30)
    beq wait_for_task
    cpsid i
    ldrb r0,[r4]               // close the check-to-sleep race
    tst r0,#9
    bne restore
    dsb sy
    wfi
restore:
    cpsie i
    isb sy
redispatch:
    b.w dispatcher
wait_for_task:
    ldrb r0,[r4]
    tst r0,#9
    beq wait_for_task
    b redispatch
    .ltorg
