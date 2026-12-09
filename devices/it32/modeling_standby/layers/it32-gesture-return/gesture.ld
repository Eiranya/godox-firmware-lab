ENTRY(gesture_table)
leave_scene = 0x0808b15f;
select_scene = 0x0803cdfd;
valid_object = 0x0804e4b5;
scroll_to_y = 0x0804f845;
finish_touch = 0x0808bfed;
SECTIONS {
  .gesture 0x0808bf46 : { *(.gesture) }
  .master  0x0808d090 : { *(.master) }
  /DISCARD/ : { *(.ARM.exidx* .comment .note*) }
}
