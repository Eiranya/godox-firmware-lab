#include <stdint.h>
#define U8(a) (*(volatile uint8_t *)(a))
#define NOW (*(volatile uint32_t *)0x20001104u)
#define LOCAL U8(0x20000ae8u)
#define PAGE U8(0x1000fce9u)
#define POINTER U8(0x1000fcf1u)
#define FOCUS U8(0x1000fcebu)
#define OWNER_TOUCH 1
#define OWNER_SET 2
#define HOLD_MS 500u
extern unsigned all_groups(void);
extern void request_power(unsigned mask, unsigned on);
extern void invalidate(void);
extern int original_move(int dx,int dy);
/* Last 12 bytes of the existing 128-byte model reservation. Boot zeroes it. */
struct Hold { uint32_t start, muted; uint8_t owner, id, latched, lit; };
#define H ((struct Hold *)0x1000fd04u)
_Static_assert(sizeof(struct Hold)==12,"hold allocation");
static void power(uint32_t mask, unsigned on) {
    if(mask & 1u) LOCAL=on; /* Preview the live LED, preserve its settings shadow. */
    if(mask >> 1) request_power(mask & ~1u,on);
}
void finish(void) {
    if(H->latched) {
        if(H->lit) power(1u<<H->id,0);
        power(H->muted,1);
        invalidate();
    }
    H->owner=H->latched=H->lit=0;
    H->muted=0;
}
static void begin(unsigned owner, unsigned id) {
    if(H->owner) finish();
    if(PAGE || id>16) return;
    H->owner=owner;
    H->id=id;
    H->start=NOW;
}
void touch_begin(void) { begin(OWNER_TOUCH,POINTER); invalidate(); }
static unsigned state(unsigned id) {
    return id ? U8(0x1000fcb8u+id-1) : (LOCAL ? 2 : 1);
}
static void latch(void) {
    uint32_t groups=all_groups(), target=1u<<H->id;
    H->latched=1; /* A recognized long press consumes the release even if unknown. */
    if(!(groups & target) || !state(H->id)) return;
    for(unsigned i=0;i<17;i++) {
        uint32_t bit=1u<<i;
        if((groups & ~target & bit) && state(i)==2) H->muted |= bit;
    }
    H->lit=state(H->id)==1;
    power(H->muted,0);
    if(H->lit) power(target,1);
    invalidate();
}
/* Return true if the long press owns the sample, including its release. */
static int sample(int down) {
    int elapsed=(uint32_t)(NOW-H->start)>=HOLD_MS;
    if(down) {
        if(!H->latched && elapsed) latch();
        return H->latched;
    }
    int consume=H->latched || elapsed;
    finish();
    return consume;
}
int touch_move(int dx,int dy,int down) {
    if(H->owner==OWNER_TOUCH) {
        if(!H->latched && (dx<=-6 || dx>=6 || dy<=-6 || dy>=6)) finish();
        else if(sample(down)) return !down; /* keep polling until lift */
    }
    return original_move(dx,dy);
}
int set_sample(int down, int was_down) {
    if(down && !was_down) begin(OWNER_SET,FOCUS);
    return H->owner==OWNER_SET && sample(down);
}
void cancel_touch(void) { if(H->owner==OWNER_TOUCH) finish(); }
void cancel_set(void) { if(H->owner==OWNER_SET) finish(); }
