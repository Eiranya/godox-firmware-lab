#include "internal.h"

#define MODES   0x20000afau
#define POWERS  0x1000ff20u
#define FECS    0x20000b26u
#define MIRRORS 0x1000ffc0u
#define EXTRA   0x1000ffa0u
#define ZOOM    0x1000fd80u
#define PREF    0x1000fa88u /* f4eb6127 brightness preference cache */
#define LOCAL_ON U8(0x20000ae8u)
#define LOCAL_LEVEL U8(0x20000ae9u)
#define TAG U8(MODEL+104)
#define RECALL_FLAG U8(MODEL+105) /* alignment byte preceding signed start_x */
extern unsigned all_groups(void), tick_get(void);
extern int power_sync(void);
extern void zoom_refresh_view(void), invalidate_obj(void *);

static unsigned identity(void) {
    return U8(0x20000829) | ((unsigned)U8(0x2000082b)<<8) |
           ((unsigned)U8(0x200000bc)<<16) | ((unsigned)MOUNT<<24);
}

static int lamp_available(void) {
    return U8(0x20000828)==3 && (U8(0x20000af9)&3)!=2 && MOUNT<=1 &&
           !U32(0x1000fd14) && !U8(0x1000fd19) && U8(0x1000fda3)!=4;
}

static uint8_t saved_power(unsigned p) {
    if (p>130) return 70;
    return p>100 ? 100 : p;
}

static void capture_power(uint8_t *p, unsigned mount) {
    unsigned modes=0;
    for (unsigned i=0; i<5; ++i) {
        if (i==4 && !mount) { modes |= 3u<<8; break; }
        unsigned j=i==4 ? 0 : mount+i;
        unsigned mode=U8(MODES+j);
        modes |= (mode>2 ? 2 : mode)<<(2*i);
        p[i]=saved_power(U8(POWERS+j));
        p[5+i]=U8(FECS+j);
    }
    for (unsigned i=0; i<12; ++i) {
        modes |= (unsigned)(U8(EXTRA+2*i)!=1)<<(10+i);
        p[10+i]=saved_power(U8(EXTRA+2*i+1));
    }
    set_modes(p,modes);
}

static void capture_zoom(uint8_t *z) {
    unsigned managed=U16(ZOOM+32);
    for (unsigned i=0; i<16; ++i) {
        unsigned n=U8(ZOOM+i)&15;
        if (!(managed&(1u<<i)) || n>9) n=15;
        z[i/2] |= n<<(4*(i%2));
    }
}

int valid_lamp(const Lamp *l) {
    if (l->local!=255 && ((l->local & ~0x1fu) || (l->local & 15)>9)) return 0;
    for (unsigned i=0; i<16; ++i) {
        unsigned level=l->level[i];
        if (two_bits(l->states,i)>2 || (level && (level<10 || level>100))) return 0;
    }
    return 1;
}

static int capture_lamp(Lamp *l) {
    if (!lamp_available()) return 1;
    unsigned key=identity();
    int live=TAG && U32(MODEL)==key;
    /* Before the first lamp page, take the same keyed levels its constructor
       would hydrate. A parked session of another identity contributes nothing. */
    unsigned pref=0;
    if (!live) {
        if (U32(PREF+20)==key) pref=PREF+24;
        else if (U8(PREF+49) && U32(PREF)==key) pref=PREF+4;
    }
    for (unsigned i=0; i<16; ++i) {
        unsigned state=live ? U8(MODEL+40+i) : 0;
        if (state>2) return 1;
        l->states[i/4] |= state<<(2*(i%4));
        l->level[i]=live ? U8(MODEL+56+i) : (pref ? U8(pref+i) : 0);
    }
    if (MOUNT && LOCAL_LEVEL>9) return 1;
    l->local=MOUNT ? ((!!LOCAL_ON<<4)|LOCAL_LEVEL) : 255;
    return !valid_lamp(l);
}

int capture_snapshot(Snapshot *s, unsigned mask) {
    unsigned mount=MOUNT;
    if (mount>1) return 1;
    zero_bytes(s,sizeof *s);
    if (mask&PRESET_POWER) capture_power(s->power,mount);
    if (mask&PRESET_ZOOM) capture_zoom(s->zoom);
    return (mask&PRESET_MODEL) ? capture_lamp(&s->lamp) : 0;
}

static void recall_power(const uint8_t *p, unsigned mount) {
    unsigned modes=power_modes(p), cap=U8(ZOOM+34);
    if (cap<70 || cap>100) cap=100;
    for (unsigned i=0; i<5; ++i) {
        if (i==4 && !mount) break;
        unsigned j=i==4 ? 0 : mount+i;
        unsigned mode=(modes>>(2*i))&3u;
        if (mode==3 || (i==3 && mount && !mode)) mode=2;
        U8(MODES+j)=mode;
        U8(MIRRORS+6*j)=mode;
        U8(POWERS+j)=p[i]>cap ? cap : p[i];
        U8(FECS+j)=p[5+i];
    }
    for (unsigned i=0; i<12; ++i) {
        U8(EXTRA+2*i)=1+((modes>>(10+i))&1u);
        U8(EXTRA+2*i+1)=p[10+i]>cap ? cap : p[10+i];
    }
}

static void recall_zoom(const uint8_t *z) {
    unsigned managed=0;
    for (unsigned i=0; i<16; ++i) {
        unsigned n=nibble(z,i);
        if (n!=15) managed |= 1u<<i;
        U8(ZOOM+i)=n==15 ? 0 : n;
        U8(ZOOM+16+i)=0;
    }
    U16(ZOOM+32)=managed;
    if (U8(ZOOM+35)==1) zoom_refresh_view();
    else if (U32(ZOOM+48)) invalidate_obj((void *)(uintptr_t)U32(ZOOM+48));
}

static void recall_lamp(const Lamp *l) {
    unsigned key=identity();
    if (!TAG || U32(MODEL)!=key) {
        zero_bytes((void *)(MODEL+24),64);
        U32(MODEL)=key;
    }
    unsigned enabled=all_groups()>>1;
    unsigned power=0, level=0;
    for (unsigned i=0; i<16; ++i) {
        unsigned state=two_bits(l->states,i), pct=l->level[i], bit=1u<<i;
        unsigned sent=U8(MODEL+24+i), sent_pct=U8(MODEL+72+i);
        U8(MODEL+40+i)=state;
        U8(MODEL+56+i)=pct;
        if (!state) continue;  /* unknown intent never commands a lamp */
        if (!(enabled&bit)) {
            if (state==1 && sent==2) power |= bit;
            continue;
        }
        if (sent!=state || sent_pct==255) power |= bit;
        if (state==2 && pct && sent_pct!=pct) level |= bit;
    }
    if (MOUNT && l->local!=255) {
        LOCAL_ON=(l->local>>4)&1;
        U8(0x2000153d)=LOCAL_ON;
        LOCAL_LEVEL=l->local&15;
    }
    /* Explicit recall replaces pending lamp edits. The existing gated
       foreground worker owns D3 before D1 and confirms its own submissions. */
    U32(MODEL+4)=power;
    U32(MODEL+8)=level;
    U32(MODEL+12)=0;
    if (power|level) U32(MODEL+20)=tick_get();
    TAG=(power || level || U8(MODEL+88) || U8(MODEL+111)) ? 1 : 2;
    RECALL_FLAG=1;
}

int recall_snapshot(const Snapshot *s, unsigned mask) {
    unsigned mount=MOUNT;
    if (mount>1 || ((mask&PRESET_MODEL) && !lamp_available())) return 1;
    if (mask&PRESET_POWER) recall_power(s->power,mount);
    if (mask&PRESET_ZOOM) recall_zoom(s->zoom);
    if (mask&PRESET_MODEL) recall_lamp(&s->lamp);
    if (mask&PRESET_POWER) U8(0x1000fdc2)=power_sync() ? 0 : 1;
    return 0;
}

extern int power_ready(void);
extern unsigned checked_a9(int slot, unsigned command, unsigned value, unsigned wire);
extern void delay_us(unsigned us);

static void clear_lamp_groups(unsigned affected, unsigned enabled) {
    if (!affected || !TAG || U32(MODEL)!=identity()) return;
    unsigned old_power=U32(MODEL+4), pending=old_power & ~affected;
    for (unsigned i=0; i<16; ++i) {
        unsigned bit=1u<<i;
        if (!(affected&bit)) continue;
        unsigned state=U8(MODEL+40+i), sent=U8(MODEL+24+i);
        if (sent==2 && ((enabled&bit) || (state==1 && (old_power&bit)))) pending|=bit;
        if (state || sent==2) U8(MODEL+40+i)=1;
    }
    U32(MODEL+4)=pending;
    U32(MODEL+8)&=~affected;
    U32(MODEL+12)&=~affected;
    if (pending) {
        if (old_power!=pending) U32(MODEL+20)=tick_get();
        TAG=1;
    }
}

static void clear_native_slot(unsigned i) {
    U8(MODES+i)=2; U8(MIRRORS+6*i)=2; U8(POWERS+i)=70; U8(FECS+i)=0x12;
}
static void clear_extra_slot(unsigned i) {
    U8(EXTRA+2*i)=2; U8(EXTRA+2*i+1)=70;
}

/* Op7 live defaults and its OFF frame pair, directed to formerly enabled
   groups. Only a verified FIFO pair commits a group's OFF. A retry therefore
   starts with the first unfinished group, including an interrupted B1/BC pair. */
int storage_clear(void) {
    if (!lamp_available()) return 1;
    unsigned mount=MOUNT, changed=all_groups()>>1, done=0;
    if (changed && !power_ready()) return 1;
    for (unsigned i=0; i<16; ++i) {
        if (!(changed&(1u<<i))) continue;
        int target=(int)(i+mount)-(i>=6 ? 16 : 0);
        unsigned wire=(i+10u)&15u;
        if (!checked_a9(target,0xb1,1,wire)) goto interrupted;
        delay_us(200);
        if (!checked_a9(target,0xbc,255,wire)) goto interrupted;
        delay_us(200);
        if (i<4) clear_native_slot(i+mount);
        else clear_extra_slot(i-4);
        done |= 1u<<i;
    }
    clear_lamp_groups(0xffffu,changed);
    if (mount) { LOCAL_ON=0; U8(0x2000153d)=0; }
    U8(0x1000fdc1)=0;
    uint8_t unconfigured[8];
    for (unsigned i=0; i<8; ++i) unconfigured[i]=255;
    recall_zoom(unconfigured);
    for (unsigned i=0; i<4+mount; ++i) clear_native_slot(i);
    for (unsigned i=0; i<12; ++i) clear_extra_slot(i);
    U8(0x1000fdc2)=0;
    return 0;

interrupted:
    clear_lamp_groups(done,done);
    return 1;
}
