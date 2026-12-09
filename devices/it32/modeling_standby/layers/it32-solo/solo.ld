ENTRY(touch_begin)
SECTIONS {
 .zero 0x0808b0de : { *(.site.zero) }
 .boundary 0x0808b114 : { *(.site.boundary) }
 .press 0x0808bc42 : { *(.site.press) }
 .move 0x0808bc5e : { *(.site.move) }
 .touchgate 0x0808bc6a : { *(.site.touchgate) }
 .keygate 0x0808bdd2 : { *(.site.keygate) }
 .key 0x0808bdf6 : { *(.site.key) }
 .solo 0x0808f73c : { *(.text*) *(.rodata*) }
 /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.note*) }
}
all_groups = 0x0808b059;
request_power = 0x0808b3c5;
invalidate = 0x0808b0ef;
original_move = 0x0808bebd;
boundary_next = 0x0808b119;
touchgate_next = 0x0808bc6f;
keygate_next = 0x0808bdd7;
key_release = 0x0808bdfb;
key_state_store = 0x0808bdd9;
ASSERT(SIZEOF(.solo) <= 1024, "solo overlay exceeds slot")
