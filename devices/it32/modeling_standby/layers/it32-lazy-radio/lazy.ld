ENTRY(park)
queue_level = 0x0808B539;
inspect_live = 0x0808D179;
zero_bytes = 0x080A84B5;
SECTIONS {
    .admit_hook   0x0808B31C : { *(.admit_hook) }
    .power_hook   0x0808B41C : { *(.power_hook) }
    .level_hook   0x0808B514 : { *(.level_hook) }
    .classified   0x0808B658 : { *(.classified) }
    .after_native 0x0808DE54 : { *(.after_native) }
    /DISCARD/ : { *(.ARM.exidx* .ARM.extab* .comment* .note*) }
}
ASSERT(SIZEOF(.admit_hook) == 4 && SIZEOF(.power_hook) == 4 && SIZEOF(.level_hook) == 4, "hook size")
ASSERT(ADDR(.classified) + SIZEOF(.classified) <= 0x0808B67C, "classification slot")
ASSERT(ADDR(.after_native) + SIZEOF(.after_native) <= 0x0808DEBC, "poll slot")
