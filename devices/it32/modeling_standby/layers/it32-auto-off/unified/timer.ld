SECTIONS {
 .alarm 0x08023854 : { *(.alarm) }
 .before_rearm 0x0802eeea : { *(.before_rearm) }
 .old_timer 0x0802ef74 : { *(.old_timer) }
 .on_restore 0x0802f03a : { *(.on_restore) }
 .timer 0x0808f9d0 : { *(.text*) }
 /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.note*) }
}
ASSERT(SIZEOF(.old_timer) <= 20, "timer island overflow")
alarm_continue = 0x08023859;
maintenance = 0x0802ef89;
power_off = 0x0802295d;
native_suspend = 0x08057a61;
