#include "internal.h"

#define JOURNAL 0x0800b000u
#define NATIVE  0x0800b800u
#define CACHE   0x1000fde0u
#define STATE   U8(0x1000fdc3)
#define CURSOR  U8(0x1000fdc4)
#define V2_BITS U8(0x1000fdc6)
#define SAVED_STEP ((U32(0x1000fd3c)>>21)&7u)
enum { COUNT=31, V1=0x53540100u, V2=0x53540200u, TAGGED=0xd0, AUX_MARK=0x5c };
typedef struct { uint32_t type; uint8_t bytes[40]; uint32_t hash; } Record;
_Static_assert(sizeof(Record)==48, "resident journal ABI");
static const Record *const log_records=(const Record *)(JOURNAL+16u);

extern void journal_load(void), native_write(unsigned);
extern int journal_program(const void *, unsigned, void *);
extern int journal_append(unsigned, const uint8_t *, int);
extern int native_erase(void), native_rewrite(unsigned), sr_pending(void);
extern unsigned journal_fnv(const void *, unsigned);

static uint8_t *cached(unsigned slot) { return (uint8_t *)(CACHE+40*slot); }
static int equal(const void *a, const void *b, unsigned n) {
    const uint8_t *x=a, *y=b;
    while (n--) if (*x++!=*y++) return 0;
    return 1;
}
static int filled(const uint8_t *p, unsigned n, unsigned value) {
    while (n--) if (*p++!=value) return 0;
    return 1;
}
static uint32_t checksum(const Record *r) {
    uint32_t h=journal_fnv(r,44);
    return h==UINT32_MAX ? h-1 : h;
}
static uint32_t root_hash(const uint8_t *p) {
    return p[35] | ((uint32_t)p[36]<<8) | ((uint32_t)p[37]<<16) | ((uint32_t)p[38]<<24);
}
static unsigned tag(const uint8_t *p) { return p[33]&7u; }
static int paired(unsigned mask) { return (mask&(PRESET_POWER|PRESET_MODEL))==(PRESET_POWER|PRESET_MODEL); }
static int has_pair(unsigned slot, const uint8_t *p) {
    return ((V2_BITS>>slot)&1u) && p[39]==VALID && (p[33]&~7u)==TAGGED && paired(tag(p));
}

static int read_aux(unsigned slot, const uint8_t *p, Lamp *lamp) {
    if (!p[34] || p[34]>COUNT) return 0;
    const Record *aux=&log_records[p[34]-1];
    if (aux->type!=(V2|slot) || aux->bytes[39]!=AUX_MARK ||
        !filled(aux->bytes+sizeof(Lamp),39-sizeof(Lamp),0) ||
        aux->hash!=root_hash(p) || aux->hash!=checksum(aux)) return 0;
    copy_bytes(lamp,aux->bytes,sizeof *lamp);
    return valid_lamp(lamp);
}

static int power_ok(const uint8_t *power) {
    unsigned modes=power_modes(power);
    if (modes>>22) return 0;
    for (unsigned i=0; i<4; ++i) if (((modes>>(2*i))&3)==3) return 0;
    for (unsigned i=0; i<5; ++i) if (power[i]>130) return 0;
    for (unsigned i=10; i<22; ++i) if (power[i]>130) return 0;
    return 1;
}
static int decode_v1(const uint8_t *r, uint8_t *p) {
    unsigned modes=0;
    for (unsigned i=0; i<5; ++i) {
        unsigned mode=r[3*i];
        if (mode>2 && !(i==4 && mode==255)) return 0;
        modes |= (mode&3u)<<(2*i);
        p[i]=r[3*i+1]; p[5+i]=r[3*i+2];
    }
    for (unsigned i=0; i<12; ++i) {
        unsigned mode=r[15+2*i];
        if (mode!=1 && mode!=2) return 0;
        modes |= (mode-1)<<(10+i);
        p[10+i]=r[16+2*i];
    }
    set_modes(p,modes);
    return power_ok(p);
}
static unsigned decode(unsigned slot, Snapshot *s) {
    const uint8_t *p=cached(slot);
    if (p[39]!=VALID) return 0;
    zero_bytes(s,sizeof *s);
    if (!(V2_BITS&(1u<<slot)))
        return decode_v1(p,s->power) ? PRESET_POWER : 0;
    unsigned mask;
    if (filled(p+33,6,0)) {
        mask=PRESET_POWER|PRESET_ZOOM;
    } else {
        mask=tag(p);
        if ((p[33]&~7u)!=TAGGED || !(mask&(PRESET_ZOOM|PRESET_MODEL))) return 0;
        if (paired(mask)) {
            if (!read_aux(slot,p,&s->lamp)) return 0;
        } else {
            if (!filled(p+34,5,0)) return 0;
            if (mask&PRESET_MODEL) {
                copy_bytes(&s->lamp,p,sizeof s->lamp);
                if (!valid_lamp(&s->lamp)) return 0;
            }
        }
        unsigned used=(mask&PRESET_POWER) ? 25 : (mask&PRESET_MODEL) ? sizeof(Lamp) : 0;
        if (!filled(p+used,25-used,0) || (!(mask&PRESET_ZOOM) && !filled(p+25,8,0))) return 0;
    }
    if (mask&PRESET_POWER) {
        if (!power_ok(p)) return 0;
        copy_bytes(s->power,p,25);
    }
    if (mask&PRESET_ZOOM) {
        for (unsigned i=0; i<16; ++i) {
            unsigned n=nibble(p+25,i);
            if (n>9 && n!=15) return 0;
        }
        copy_bytes(s->zoom,p+25,8);
    }
    return mask;
}
static int loaded(void) {
    if (!STATE) journal_load();
    return STATE==1;
}

/* Same family whitelist as the resident brightness writer. V3 uses V2
   envelopes, so all existing users of the shared cursor recognize them. */
static int layout_ok(void) {
    if (!loaded()) return 0;
    for (unsigned i=0; i<COUNT; ++i) {
        const Record *r=&log_records[i];
        unsigned t=r->type;
        if (t==UINT32_MAX) {
            if (!filled(r->bytes,40,255) || r->hash!=UINT32_MAX) return 0;
        } else if ((t&~15u)!=V1 && (t&~7u)!=V2 && t!=0x53540210u &&
                   (t&~7u)!=0x53540220u && t!=0x53540240u) return 0;
    }
    return 1;
}

/* One shared 48-byte slot, with only three programmed words. A V2 envelope
   keeps old writers' type whitelists valid. Its erased preset marker and
   erased final word make old loaders skip it even when slot 0 is in use. */
enum { JOURNAL_MAGIC=0x49545031u, ALLSHOOT_V1=0x41530100u, ALLSHOOT_ON=0xa5u };
typedef struct { uint32_t type, setting, hash; } AllshootRecord;
_Static_assert(sizeof(AllshootRecord)==12, "All-Shoot journal ABI");

/* The boot hook can call this before the journal or the RAM caches load. */
unsigned allshoot_read(void) {
    if (U32(JOURNAL)!=JOURNAL_MAGIC ||
        !filled((const uint8_t *)(JOURNAL+4),12,255) ||
        !filled((const uint8_t *)(log_records+COUNT),32,255)) return 0;
    for (unsigned i=COUNT; i; --i) {
        const Record *entry=&log_records[i-1];
        const AllshootRecord *r=(const AllshootRecord *)(const void *)entry;
        if (r->type!=V2 || (r->setting!=ALLSHOOT_V1 &&
                            r->setting!=(ALLSHOOT_V1|ALLSHOOT_ON))) continue;
        if (r->hash==journal_fnv(r,8) &&
            filled((const uint8_t *)entry+sizeof *r,sizeof *entry-sizeof *r,255))
            return r->setting & 255u;
    }
    return 0;
}

static int append_allshoot(unsigned value) {
    AllshootRecord r={V2,ALLSHOOT_V1|value,0};
    r.hash=journal_fnv(&r,8);
    return journal_program(&r,sizeof r/sizeof(uint32_t),0);
}

static int append_pair(unsigned slot, uint8_t *root, const Lamp *lamp) {
    Record aux;
    zero_bytes(&aux,sizeof aux);
    aux.type=V2|slot;
    copy_bytes(aux.bytes,lamp,sizeof *lamp);
    aux.bytes[39]=AUX_MARK; /* native load skips this until the A5 root commits */
    aux.hash=checksum(&aux);
    unsigned index=CURSOR;
    if (journal_program(&aux,12,0)) return 1;
    root[34]=index+1;
    for (unsigned i=0; i<4; ++i) root[35+i]=aux.hash>>(8*i);
    return journal_append(slot,root,1);
}

/* The only sector erases that preserve settings are the shared full writer
   and OEM rollover/boot repair. Keep the 8 optional continuation bodies on
   their call stack. The original rewrite preserves all single records,
   STEP, and brightness preferences. Each pair is then re-indexed and its
   checked root is committed last. Factory erase keeps its resident path. */
static int compact(unsigned step, int write_native) {
    Lamp lamps[PRESET_SLOTS];
    unsigned pairs=0;
    if (!layout_ok() || sr_pending()) return 1;
    unsigned allshoot=allshoot_read();
    for (unsigned i=0; i<PRESET_SLOTS; ++i) {
        uint8_t *p=cached(i);
        if (!has_pair(i,p)) continue;
        if (!read_aux(i,p,&lamps[i])) return 1;
        pairs |= 1u<<i;
    }
    if (native_erase() || !filled((const uint8_t *)JOURNAL,0x1000,255)) return 1;
    int bad_native=0;
    if (write_native) {
        U8(0x2000081e)=0;
        native_write(0);
        bad_native=!equal((const void *)NATIVE,(const void *)0x200011a8,80);
    }
    for (unsigned i=0; i<PRESET_SLOTS; ++i) if (pairs&(1u<<i)) cached(i)[39]=0;
    int rc=native_rewrite(step);
    for (unsigned i=0; i<PRESET_SLOTS; ++i) if (pairs&(1u<<i)) cached(i)[39]=VALID;
    for (unsigned i=0; i<PRESET_SLOTS && !rc; ++i) {
        if (!(pairs&(1u<<i))) continue;
        uint8_t root[40];
        copy_bytes(root,cached(i),40);
        unsigned before=CURSOR;
        rc=append_pair(i,root,&lamps[i]);
        /* The native allocator skips a failed program slot. A healthy next
           slot can still preserve this pre-existing record in this erase. */
        if (rc && CURSOR>before && CURSOR+2u<=COUNT) rc=append_pair(i,root,&lamps[i]);
    }
    /* Erasure represents the default OFF. Restore a committed ON, even if a
       different settings record failed during this rewrite. A bad program
       word consumes its slot, allowing one retry in the next erased slot. */
    if (allshoot) {
        unsigned before=CURSOR;
        int err=append_allshoot(allshoot);
        if (err && CURSOR>before && CURSOR<COUNT) err=append_allshoot(allshoot);
        rc=rc || err;
    }
    if (rc) {
        /* Publish only records a reboot could read after a partial rewrite. */
        zero_bytes((void *)CACHE,40*PRESET_SLOTS);
        STATE=0;
        journal_load();
    }
    return !!(rc || bad_native);
}

int allshoot_save(unsigned value) {
    if ((value!=0 && value!=ALLSHOOT_ON) || !layout_ok()) return 1;
    if (allshoot_read()==value) return 0;
    if (sr_pending()) return 1;
    if (CURSOR>=COUNT && compact(SAVED_STEP,1)) return 1;
    return append_allshoot(value);
}

/* Reached from the original full storage_commit with its caller's arguments. */
int full_commit(unsigned slot, const uint8_t *rec, int version) {
    return compact(SAVED_STEP,1) || journal_append(slot,rec,version);
}
int preserve_compact(unsigned step) {
    return compact(step,0);
}

static void encode_v1(uint8_t *r, const uint8_t *p) {
    unsigned modes=power_modes(p);
    for (unsigned i=0; i<5; ++i) {
        unsigned mode=(modes>>(2*i))&3;
        r[3*i]=mode==3 ? 255 : mode;
        r[3*i+1]=p[i]; r[3*i+2]=p[5+i];
    }
    for (unsigned i=0; i<12; ++i) {
        r[15+2*i]=1+((modes>>(10+i))&1u);
        r[16+2*i]=p[10+i];
    }
}

unsigned storage_fields(unsigned slot) {
    Snapshot s;
    return slot<PRESET_SLOTS && loaded() ? decode(slot,&s) : 0;
}
int storage_save(unsigned slot, unsigned mask) {
    if (slot>=PRESET_SLOTS || !mask || (mask&~PRESET_ALL) || !layout_ok()) return 1;
    Snapshot s, previous;
    if (capture_snapshot(&s,mask)) return 1;
    if (decode(slot,&previous)==mask && equal(&s,&previous,sizeof s)) return 0;
    if (CURSOR+1u+paired(mask)>COUNT && compact(SAVED_STEP,1)) return 1;
    uint8_t r[40];
    zero_bytes(r,sizeof r);
    r[39]=VALID;
    if (mask==PRESET_POWER) {
        encode_v1(r,s.power);
        return journal_append(slot,r,0);
    }
    if (mask&PRESET_POWER) copy_bytes(r,s.power,25);
    else if (mask&PRESET_MODEL) copy_bytes(r,&s.lamp,sizeof s.lamp);
    if (mask&PRESET_ZOOM) copy_bytes(r+25,s.zoom,8);
    if (mask!=(PRESET_POWER|PRESET_ZOOM)) r[33]=TAGGED|mask;
    if (paired(mask)) return append_pair(slot,r,&s.lamp);
    return journal_append(slot,r,1);
}
int storage_apply(unsigned slot) {
    Snapshot s;
    if (slot>=PRESET_SLOTS || !loaded()) return 1;
    unsigned mask=decode(slot,&s);
    return mask ? recall_snapshot(&s,mask) : 1;
}
int storage_delete(unsigned slot) {
    if (slot>=PRESET_SLOTS || !layout_ok()) return 1;
    if (cached(slot)[39]!=VALID) return 0;
    if (CURSOR>=COUNT && compact(SAVED_STEP,1)) return 1;
    return journal_append(slot,0,0);
}
