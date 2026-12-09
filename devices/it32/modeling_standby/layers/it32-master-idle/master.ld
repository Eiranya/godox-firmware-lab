ENTRY(model_idle)
SECTIONS {
 .hook 0x08055d7a : { *(.hook) }
 .classify 0x0808b658 : { *(.classify) }
 .guard 0x0808d178 : { *(.guard) }
 .model 0x0808de48 : { *(.model) }
}
ASSERT(SIZEOF(.hook) == 8, "dispatcher hook size")
ASSERT(SIZEOF(.classify) <= 36, "displaced prologue overflow")
ASSERT(ADDR(.model)+SIZEOF(.model) <= 0x0808dec8, "preserve adjacent fast path literal")
native_poll = 0x080273d1;
work_after_tick = 0x0808b67d;
tick_get = 0x080533fd;
dispatcher = 0x08055d3e;
ASSERT(ADDR(.guard) + SIZEOF(.guard) <= 0x0808d300, "overlap native RF extension")
