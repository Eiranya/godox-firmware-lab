/* Scene 11 brightness preferences for the pinned ordinary iT32 V1.18. */
#include <stddef.h>
#include <stdint.h>

enum { GROUPS = 16, SLOTS = 31, QUIET_MS = 400, RETRY_MS = 8192 };
#define JOURNAL_MAGIC 0x49545031u
#define PREF_V1       0x53540240u
#define MODEL         0x1000fc90u
#define U8(a)         (*(volatile uint8_t *)(a))
#define U16(a)        (*(volatile uint16_t *)(a))
#define U32(a)        (*(volatile uint32_t *)(a))
#define PCT           ((volatile uint8_t *)(MODEL + 56))
#define JOURNAL_STATE U8(0x1000fdc3u)
#define CURSOR        U8(0x1000fdc4u)
#define CLOCK         U32(0x20001104u)

typedef struct {
    uint32_t context; /* channel, wireless ID, camera type, slot offset */
    uint8_t level[GROUPS];
} Preference;

typedef struct {
    uint32_t type;
    Preference pref;
    uint32_t reserved[4];
    uint32_t checksum; /* programmed last by the existing 11-word writer */
    uint32_t unused;
} Record;

typedef struct {
    Preference saved, wanted;
    volatile uint32_t quiet_since; /* also written by the hotshoe ingress hook */
    uint32_t last_failure;
    uint8_t loaded, have_saved, dirty, repair, retrying, blocked, waiting_sr, saw_busy;
} Cache;

/* The OEM scatter table clears all CCM before early settings repair. The
 * heap-size hook reserves these bytes even before LVGL creates its pool. */
#define CACHE ((Cache *)0x1000fa88u)
_Static_assert(sizeof(Cache) == 56 && offsetof(Cache, dirty) == 50 &&
               offsetof(Cache, quiet_since) == 40, "heap and ingress ABI");
_Static_assert(sizeof(Record) == 48 && offsetof(Record, checksum) == 40, "journal ABI");

extern void original_load(void), journal_load(void), original_boundary(void);
extern int original_rewrite(unsigned step), native_erase(void), sr_pending(void);
extern int journal_program(const Record *, unsigned words, uint32_t *address);
extern uint32_t journal_fnv(const void *, unsigned bytes);
extern void zero_bytes(void *, unsigned bytes);
extern void copy_bytes(void *, const void *, unsigned bytes);

static uint32_t checksum(const Record *record) {
    uint32_t hash = journal_fnv(record, offsetof(Record, checksum));
    return hash == UINT32_MAX ? UINT32_MAX - 1 : hash;
}

static int valid_context(uint32_t key) {
    return (uint8_t)key < 32 && (uint8_t)(key >> 8) < 100 && (key >> 24) <= 1;
}

static int valid_record(const Record *record) {
    if (record->type != PREF_V1 || record->unused != UINT32_MAX ||
        !valid_context(record->pref.context) || record->checksum != checksum(record))
        return 0;
    unsigned any = 0;
    for (unsigned i = 0; i < GROUPS; ++i) {
        unsigned value = record->pref.level[i];
        if (value && (value < 10 || value > 100)) return 0;
        any |= value;
    }
    return any && !(record->reserved[0] | record->reserved[1] |
                    record->reserved[2] | record->reserved[3]);
}

static int known_slot(const Record *r) {
    uint32_t type = r->type;
    if (type == UINT32_MAX) {
        /* The allocator programs type first. A stray non-erased tail is foreign. */
        const uint8_t *bytes = (const uint8_t *)r;
        for (unsigned i = 4; i < sizeof *r; ++i)
            if (bytes[i] != 0xff) return 0;
        return 1;
    }
    return type == PREF_V1 || type == 0x53540210u || /* selective-radio recovery */
           (type & ~7u) == 0x53540220u ||             /* step */
           (type & ~15u) == 0x53540100u || (type & ~7u) == 0x53540200u;
}

/* This is also the resident loader's entry, including early OEM repair and
 * a first allocation by a preset, STEP or the selective-radio transaction. */
void load_preferences(void) {
    original_load();
    if (CACHE->loaded) return;
    CACHE->loaded = 1;
    CACHE->blocked = JOURNAL_STATE != 1;
    if (CACHE->blocked || U32(0x0800b000u) != JOURNAL_MAGIC) return;
    const Record *records = (const Record *)0x0800b010u;
    for (unsigned i = SLOTS; i > 0; --i) {
        const Record *r = &records[i - 1];
        if (!known_slot(r)) CACHE->blocked = 1;
        if (!CACHE->have_saved && valid_record(r)) {
            copy_bytes(&CACHE->saved, &records[i - 1].pref, sizeof(Preference));
            CACHE->wanted = CACHE->saved;
            CACHE->have_saved = 1;
        }
    }
}

static const Preference *for_context(uint32_t key) {
    if (CACHE->wanted.context == key) return &CACHE->wanted;
    if (CACHE->have_saved && CACHE->saved.context == key) return &CACHE->saved;
    return NULL;
}

/* The constructor calls this after its checks for role, TEST, mode and root.
 * The native power state, FIFO observations and work masks remain volatile. */
void restore_levels(void) {
    if (!CACHE->loaded) journal_load();
    const Preference *pref = for_context(U32(MODEL));
    if (pref)
        for (unsigned i = 0; i < GROUPS; ++i)
            if (!PCT[i]) PCT[i] = pref->level[i];
    original_boundary();
}

static void encode(Record *record, const Preference *pref) {
    record->type = PREF_V1;
    record->pref = *pref;
    zero_bytes(record->reserved, sizeof record->reserved);
    record->unused = UINT32_MAX;
    record->checksum = checksum(record);
}

/* Both OEM rollover/repair and the full preset/STEP/SR compactor converge
 * here. Save the previous confirmed preference before admitting a newer one. */
int rewrite_preferences(unsigned step) {
    int rc = original_rewrite(step);
    CACHE->blocked = rc != 0;
    CACHE->saw_busy = 1;
    if (!rc && CACHE->have_saved) {
        Record record;
        encode(&record, &CACHE->saved);
        if (journal_program(&record, 11, NULL)) {
            /* A preference fault must not fail the required transaction or
             * manufacture a full cursor and cause another sector erase. */
            CACHE->repair = CACHE->dirty = 1;
            CACHE->last_failure = CLOCK;
            CACHE->retrying = 1;
        } else {
            CACHE->repair = 0;
        }
    }
    return rc;
}

int factory_erase(void) {
    int rc = native_erase();
    if (!rc) {
        /* The OEM wrapper returns the lock result. Verify actual settings
         * erasure before allowing its caller to discard the RAM caches. */
        for (uint32_t addr = 0x0800b000u; addr < 0x0800c000u; addr += 4)
            if (U32(addr) != UINT32_MAX) return 1;
        zero_bytes(CACHE, sizeof *CACHE);
        /* Discard the old context and any queued lamp commands in this boot. */
        zero_bytes((void *)(MODEL + 4), 12);
        zero_bytes((void *)(MODEL + 24), 64);
        U8(MODEL + 104) = 0;
        U8(MODEL + 88) = 0;
    }
    return rc;
}

static int same_preference(void) {
    if (!CACHE->have_saved || CACHE->saved.context != CACHE->wanted.context) return 0;
    for (unsigned i = 0; i < GROUPS; ++i)
        if (CACHE->saved.level[i] != CACHE->wanted.level[i]) return 0;
    return 1;
}

static uint32_t mask_irqs(void) {
    uint32_t mask;
    __asm__ volatile("mrs %0, primask\n\tcpsid i" : "=r"(mask) :: "memory");
    return mask;
}

static void restore_irqs(uint32_t mask) {
    __asm__ volatile("msr primask, %0" :: "r"(mask) : "memory");
}

/* Called only at the end of a drag or at the second SET after actual wheel
 * movement. M uses the existing OEM settings record (+0x3e). */
void confirm_group(unsigned id) {
    if (id < 1 || id > GROUPS) return;
    uint32_t key = U32(MODEL);
    unsigned value = PCT[id - 1];
    if (!valid_context(key) || value < 10 || value > 100) return;
    if (CACHE->wanted.context == key && CACHE->wanted.level[id - 1] == value) return;
    if (CACHE->wanted.context != key) {
        const Preference *previous = for_context(key);
        if (previous) CACHE->wanted = *previous;
        else zero_bytes(CACHE->wanted.level, GROUPS);
        CACHE->wanted.context = key;
    }
    CACHE->wanted.level[id - 1] = value;
    uint32_t mask = mask_irqs();
    CACHE->quiet_since = CLOCK;
    CACHE->dirty = CACHE->repair || !same_preference();
    restore_irqs(mask);
}

static int busy(void) {
    /* Model D3/D1/sync masks, a held edit and the selective-radio owner. */
    if (U32(MODEL + 4) || U32(MODEL + 8) || U32(MODEL + 12) ||
        U8(MODEL + 102) || U8(MODEL + 94) || U8(MODEL + 93) || U8(MODEL + 92) ||
        U32(0x1000fd14u) || U8(0x1000fd19u) || U8(0x1000fda3u) == 4) return 1;
    /* GR / Multi restoration, native TX busy, RF task and recovery timers. */
    if (U16(0x1000ff90u) || U8(0x1000fc62u) || U8(0x1000fc5eu) == 2 ||
        (U8(0x200000a5u) & 128) || (U8(0x2000009cu) & 1) ||
        U16(0x20000840u)) return 1;
    /* Debounced/physically held TEST, camera latch, partial shoe frame,
     * SPI2 RXNE/BSY and STOP. PA8 is active low. */
    if (!(U32(0x40020010u) & (1u << 8)) ||
        (U8(0x20000078u) && (U16(0x20000086u) & 1))) return 1;
    return U8(0x20000ae3u) || U8(0x20000a05u) || U8(0x20000112u) ||
           (U32(0x40003808u) & 0x81) || U8(0x20000b70u);
}

/* Called with PRIMASK set. Keep the time sample and ingress stamp ordered
 * across both IRQ delivery and uint32_t rollover. */
static int quiet_locked(void) {
    uint32_t now = CLOCK;
    if (busy()) {
        CACHE->saw_busy = 1;
        return 0;
    }
    if (CACHE->saw_busy) {
        CACHE->saw_busy = 0;
        CACHE->quiet_since = now;
    }
    return now - CACHE->quiet_since >= QUIET_MS && now - U32(MODEL + 16) >= QUIET_MS &&
           (!CACHE->retrying || now - CACHE->last_failure >= RETRY_MS);
}

/* Foreground only. journal_program is the bounded append allocator, never
 * the erase-capable snapshot/STEP/preset compactor. Full includes its native
 * high-cursor retry encodings. Leave scarce recovery state to its owner. */
void service_save(void) {
    if (CACHE->blocked || JOURNAL_STATE != 1 || CURSOR >= SLOTS) {
        CACHE->saw_busy = 1;
        return;
    }
    uint32_t mask = mask_irqs();
    int ready = quiet_locked();
    restore_irqs(mask);
    if (!ready) return;
    /* Only foreground storage/radio workers change SR journal ownership. */
    int pending = sr_pending();
    if (pending || CACHE->waiting_sr) {
        CACHE->waiting_sr = pending;
        CACHE->saw_busy = 1;
        return;
    }
    Record record;
    encode(&record, &CACHE->wanted);
    /* Hashing and the SR scan ran with interrupts enabled. Recheck at
     * admission, then retain PRIMASK through the native verified append.
     * The IRQ-off section includes the native 12-word erased-slot check. */
    mask = mask_irqs();
    if (!quiet_locked()) {
        restore_irqs(mask);
        return;
    }
    int rc = journal_program(&record, 11, NULL);
    restore_irqs(mask);
    if (rc) {
        CACHE->retrying = 1;
        CACHE->last_failure = CLOCK;
        return;
    }
    CACHE->saved = CACHE->wanted;
    CACHE->have_saved = 1;
    CACHE->repair = CACHE->dirty = CACHE->retrying = 0;
}
