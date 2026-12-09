ENTRY(preset_fields)
SECTIONS {
 .allshoot_boot 0x080239bc : { *(.site.allshoot_boot) }
 .bind 0x0808b31c : { *(.site.bind) }
 .restore 0x0808b348 : { *(.site.restore) }
 .storage 0x08094000 : { *(.entry) *(.text*) *(.rodata*) }
 .full 0x0809feae : { *(.site.full) }
 .allshoot_keep 0x080a0734 : { *(.site.allshoot_keep) }
 .allshoot_click 0x080a0908 : { *(.site.allshoot_click) }
 .preserve 0x080a85e4 : { *(.site.preserve) }
 /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.note*) }
}
ASSERT(SIZEOF(.storage) <= 0x3000, "storage exceeds 0x08097000")
ASSERT(preset_fields == 0x08094001 && preset_save == 0x08094005 && preset_apply == 0x08094009 && preset_delete == 0x0809400d && preset_clear == 0x08094011, "page ABI drift")
journal_load = 0x080a8333;
journal_program = 0x0809fd09;
journal_append = 0x0809ff49;
journal_fnv = 0x080a84dd;
zero_bytes = 0x080a84b5;
copy_bytes = 0x080a84c3;
native_erase = 0x08017d69;
native_write = 0x0802a205;
native_rewrite = 0x080a85f5;
sr_pending = 0x0809ed95;
resident_bind = 0x0808de63;
restore_preferences = 0x0808f0dd;
model_boundary = 0x0808b115;
all_groups = 0x0808b059;
tick_get = 0x080533fd;
power_sync = 0x0809f5fd;
power_ready = 0x0809f601;
checked_a9 = 0x0808d327;
delay_us = 0x08036c29;
zoom_refresh_view = 0x080a429b;
invalidate_obj = 0x0804e399;
ASSERT(preset_allshoot_read == 0x08094015 && preset_allshoot_save == 0x08094019, "All-Shoot ABI drift")
allshoot_click_on = 0x080a090f;
allshoot_click_off = 0x080a0919;
allshoot_click_done = 0x080a093b;
