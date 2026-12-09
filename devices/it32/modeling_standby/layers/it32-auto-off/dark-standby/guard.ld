SECTIONS {
 .timeout 0x0802f3c0 : { *(.timeout) }
 .activity 0x08035acc : { *(.activity) }
 .guard 0x0808fb40 : { *(.guard) }
 /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.note*) *(.comment*) }
}
reset_auto_off = 0x08061af9;
oem_reset = 0x08061ae1;
oem_next = 0x0802f3cf;
oem_commit = 0x0802f3c5;
