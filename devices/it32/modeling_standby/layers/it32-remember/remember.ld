ENTRY(load_preferences)
SECTIONS {
  .test      0x0801e19c : { *(.site.test) }
  .shoe      0x08028378 : { *(.site.shoe) }
  .pool      0x0804b366 : { *(.site.pool) }
  .house     0x08055db2 : { *(.site.housekeeping) }
  .construct 0x0808b348 : { *(.site.construct) }
  .wheel     0x0808ba94 : { *(.site.wheel) }
  .touch     0x0808bcdc : { *(.site.touch) }
  .remember  0x0808eed4 : { *(.text*) *(.rodata*) }
  .load      0x080a8332 : { *(.site.load) }
  .rewrite   0x080a85f4 : { *(.site.rewrite) }
  .factory   0x080a867a : { *(.site.factory) }
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.note*) }
}
ASSERT(ADDR(.remember) + SIZEOF(.remember) <= 0x0808f6d4, "remember payload exceeds allocation")
touch_continue = 0x0808bce1;
wheel_continue = 0x0808bab9;
native_housekeeping = 0x0802ee39;
native_shoe = 0x080289b9;
native_test = 0x08030401;
load_continue = 0x080a8337;
rewrite_continue = 0x080a85f9;
original_boundary = 0x0808b115;
native_erase = 0x080ab051;
journal_load = 0x080a8333;
journal_fnv = 0x080a84dd;
journal_program = 0x0809fd09;
sr_pending = 0x0809ed95;
zero_bytes = 0x080a84b5;
copy_bytes = 0x080a84c3;
