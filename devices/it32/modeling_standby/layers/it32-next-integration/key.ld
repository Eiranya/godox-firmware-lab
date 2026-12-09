ENTRY(key_at)
link_cell = 0x080a70ad;
SECTIONS {
 .geometry 0x0808b88c : { *(.text.geometry) }
 .key 0x0808b93c : { *(.text.key) }
 /DISCARD/ : { *(.ARM.exidx*) *(.comment*) }
}
ASSERT(SIZEOF(.geometry) <= 176, "bounds overflow")
ASSERT(SIZEOF(.key) <= 124, "key overflow")
