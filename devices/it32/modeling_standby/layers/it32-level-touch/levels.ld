SECTIONS {
 .fresh 0x0808bb68 : { *(.fresh) }
 .both_edges 0x0808bf78 : { *(.both_edges) }
 .availability 0x0808bb0a : { *(.availability) }
 .move 0x0808bebc : { *(.move) }
 .up 0x0808bf50 : { *(.up) }
 .down 0x0808bf58 : { *(.down) }
 .blocked 0x0808bff8 : { *(.blocked) }
 .dim 0x0808c502 : { *(.dim) }
 .arrow 0x0808c73e : { *(.arrow) }
 .frame 0x0808f6f0 : { *(.frame) }
 .code 0x0808fa38 : { *(.text*) }
 /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.note*) }
}
all_groups = 0x0808b059;
enabled = 0x0808bad5;
slider_mask = 0x0808ee6d;
switch_state = 0x0808b34d;
return_master = 0x0808d091;
dispatch_key = 0x0808bf81;
idle_touch = 0x0808bfeb;
move_continue = 0x0808bec1;
