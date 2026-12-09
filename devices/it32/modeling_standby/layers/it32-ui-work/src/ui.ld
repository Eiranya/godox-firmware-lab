ENTRY(draw_model)
/* These are Thumb targets (bit zero set) or aligned data addresses in ce337. */
zero_bytes         = 0x0804b619;
label_init         = 0x08043b65;
label_draw         = 0x0804359d;
center_white       = 0x0808c8fb;
link_cell          = 0x080a70ad;
group_names        = 0x080abb60;
open_native        = 0x08058fed;
register_event     = 0x0804b6f1;
screen_active      = 0x08042fbf;
display_default    = 0x08042fe5;
invalidate_obj     = 0x0804e399;
get_point          = 0x08049501;
child_count        = 0x0804cbe7;
child_at           = 0x0804cbc1;
flag_add           = 0x0804b793;
flag_clear         = 0x0804c0bf;
group_focused      = 0x0804854d;
group_clear        = 0x080485bd;
group_add          = 0x08048331;
native_prev        = 0x080a05dd;
native_next        = 0x080a05d9;
event_send         = 0x080478e1;
ext_get_mask       = 0x0808e001;
ext_set_mask       = 0x0808e005;

all_groups         = 0x0808b059;
switch_state       = 0x0808b34d;
strength           = 0x0808b575;
targets            = 0x0808b825;
visible            = 0x0808b845;
bounds             = 0x0808b88d;
model_footer_label = 0x0808c9a1;
name_origin        = 0x0808cbe2;
value_trailing     = 0x0808cbf3;
native_font_footer_zh = 0x0808cc18;
model_view         = 0x1000fce8;

SECTIONS {
  .model 0x0808c038 : {
    *(.text.draw_model)
    *model_draw.o(.text.rect .text.raw_label .text.slider_row .rodata*)
    *(.text.fill_rect .text.inset_area)
    *grid.o(.text.grid_bounds .text.box .text.first_id)
  }
  .tile 0x0808c86a : SUBALIGN(2) {
    SHORT(0xbf00)
    *(.text.tile)
    . = ALIGN(4);
    *grid.o(.text.native_children)
  }
  .grid 0x0808e800 : {
    *(.text.install)
    *grid.o(.text* .rodata*)
    *(.text* .rodata*)
    . = ALIGN(4);
  }
  /DISCARD/ : { *(.ARM.exidx* .ARM.extab* .comment .note*) }
}
ASSERT(draw_model == 0x0808c039 && install == 0x0808e801, "release entry moved")
ASSERT(tile == 0x0808c86d, "tile veneer fall-through")
ASSERT(ADDR(.model) + SIZEOF(.model) <= 0x0808c826, "overlap with draw_post")
ASSERT(ADDR(.tile) + SIZEOF(.tile) <= 0x0808c8fa, "overlap with center_white")
ASSERT(ADDR(.grid) + SIZEOF(.grid) <= 0x0808efa0, "overlap with the original free tail")
