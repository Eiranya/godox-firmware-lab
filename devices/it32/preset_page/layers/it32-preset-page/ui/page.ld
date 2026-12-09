ENTRY(page_open)
SECTIONS {
 .page 0x08090000 : { *(.text.page_open) *(.text*) *(.rodata*) }
 /DISCARD/ : { *(.ARM.exidx* .ARM.extab* .comment* .note*) }
}
ASSERT(SIZEOF(.page)<=0x4000,"preset page bounds")
new_tile = 0x0805712d;
register_event = 0x0804b6f1;
screen_active = 0x08042fbf;
del_obj = 0x0804c1f9;
flag_clear = 0x0804c0bf;
invalidate_obj = 0x0804e399;
label_init = 0x08043b65;
label_draw = 0x0804359d;
zero_bytes = 0x0804b619;
old_touch = 0x0808c961;
old_encoder = 0x0808bd3b;
raw_encoder = 0x080ab125;
scroll_y = 0x0804f845;
