SECTIONS {
 .text 0x080a8c58 : { *(.text*) }
 /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) }
}
ASSERT(SIZEOF(.text) <= 0x86, "screen multiplier exceeds its allocation")
