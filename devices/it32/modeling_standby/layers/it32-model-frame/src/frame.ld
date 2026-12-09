ENTRY(draw_site)
slider_mask        = 0x0808ee6d;
invalidate         = 0x0808b0ef;
tile_continue      = 0x0808c891;
direction_continue = 0x0808bf3d;

SECTIONS {
    .direction_site 0x0808bf38 : { *(.direction_site) }
    .draw_site      0x0808c88c : { *(.draw_site) }
    .frame          0x0808f6d4 : { *(.frame) }
    /DISCARD/ : { *(.ARM.exidx* .ARM.extab* .comment .note*) }
}
ASSERT(SIZEOF(.direction_site) == 4 && SIZEOF(.draw_site) == 4, "hook width")
ASSERT(SIZEOF(.frame) <= 128, "frame code exceeds its slot")
