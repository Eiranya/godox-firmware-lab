ENTRY(encoder)
SECTIONS {
    .encoder 0x08014384 : { *(.encoder) }
    /DISCARD/ : { *(.ARM.exidx*) *(.comment*) *(.note*) }
}
ASSERT(SIZEOF(.encoder) == 38, "must fall through to original phase decoder")
encoder_state = 0x08014430;
same_phase = 0x080143f4;
