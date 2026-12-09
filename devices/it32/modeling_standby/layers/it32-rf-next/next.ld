ENTRY(model_poll)
native_poll = 0x080273d1;
tick_get = 0x080533fd;
work_after_tick = 0x0808b67d;
classify_history = 0x0808b659;
manual_power = 0x080276d3;
off_power = 0x080276f5;
extension_tail = 0x0808de21;
SECTIONS {
    .power_entry 0x0802750e : { *(.power_entry) }
    .power_back  0x0802771e : { *(.power_back) }
    .switch_state 0x0808b34c : { *(.switch_state) }
    .strength     0x0808b574 : { *(.strength) }
    .power        0x0808b5a0 : { *(.power) }
    .classified   0x0808b678 : { *(.classified) }
    .active       0x0808d178 : { *(.active) }
    .poll         0x0808de4a : { *(.poll) }
    /DISCARD/ : { *(.ARM.exidx* .comment .note*) }
}
ASSERT(SIZEOF(.switch_state) <= 0x5a, "switch_state overflow")
ASSERT(SIZEOF(.strength) <= 0x2c, "strength overflow")
ASSERT(SIZEOF(.power) <= 0x32, "power slot overflow")
ASSERT(SIZEOF(.power_entry) == 4 && SIZEOF(.power_back) == 8, "native Gr hooks")
ASSERT(SIZEOF(.classified) == 4, "classification exit overflow")
ASSERT(SIZEOF(.active) <= 0x34, "dispatcher overlap")
ASSERT(SIZEOF(.poll) <= 0x72, "RF slot overflow")
