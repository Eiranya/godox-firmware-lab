#ifndef IT32_PRESET_INTERNAL_H
#define IT32_PRESET_INTERNAL_H
#include <stdint.h>
#include "preset.h"

#define U8(a)  (*(volatile uint8_t *)(uintptr_t)(a))
#define U16(a) (*(volatile uint16_t *)(uintptr_t)(a))
#define U32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define MODEL 0x1000fc90u
#define MOUNT U8(0x200000c9u)
#define VALID 0xa5u
enum { PWR_BYTES=25, ZOOM_BYTES=8, RECORD_BYTES=40 };
typedef struct {
    uint8_t states[4];  /* little-endian pairs: unknown=0, OFF=1, ON=2 */
    uint8_t level[16];  /* 0 unconfigured, otherwise 10..100 */
    uint8_t local;      /* bit 4 = ON, low nibble = OEM 0..9, 0xff = no M */
} Lamp;
typedef struct { uint8_t power[PWR_BYTES], zoom[ZOOM_BYTES]; Lamp lamp; } Snapshot;
_Static_assert(sizeof(Lamp)==21 && sizeof(Snapshot)==54, "slot encoding");

extern void zero_bytes(void *, unsigned), copy_bytes(void *, const void *, unsigned);
int capture_snapshot(Snapshot *, unsigned);
int recall_snapshot(const Snapshot *, unsigned);
int valid_lamp(const Lamp *);
static inline unsigned two_bits(const uint8_t *p, unsigned i) {
    return (p[i/4] >> (2*(i%4))) & 3u;
}
static inline unsigned nibble(const uint8_t *p, unsigned i) {
    return (p[i/2] >> (4*(i%2))) & 15u;
}
static inline unsigned power_modes(const uint8_t *p) {
    return p[22] | ((unsigned)p[23]<<8) | ((unsigned)p[24]<<16);
}
static inline void set_modes(uint8_t *p, unsigned modes) {
    p[22]=modes; p[23]=modes>>8; p[24]=modes>>16;
}
#endif
