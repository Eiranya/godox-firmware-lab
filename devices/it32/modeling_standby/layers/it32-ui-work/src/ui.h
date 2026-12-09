#ifndef IT32_UI_H
#define IT32_UI_H

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

typedef uintptr_t Obj;
typedef struct { int16_t x1, y1, x2, y2; } Area;
typedef struct { int16_t x, y; } Point;
#define U8(addr) (*(volatile uint8_t *)(uintptr_t)(addr))
#define U32(addr) (*(volatile uint32_t *)(uintptr_t)(addr))

/* Linked to the release's Thumb entries by ui.ld. */
void zero_bytes(void *buf, unsigned size);
void label_init(void *style);
void label_draw(void *ctx, void *style, const Area *area, const char *s, void *hint);
void center_white(void *ctx, Area area, const char *s, uintptr_t font);
Area link_cell(unsigned id);
extern const char group_names[][2];

void open_native(void);
Obj register_event(Obj obj, void (*callback)(uint8_t *), unsigned filter, Obj arg);
Obj screen_active(Obj display);
Obj display_default(Obj unused);
void invalidate_obj(Obj obj);
void get_point(Obj device, Point *point);
unsigned child_count(Obj obj);
Obj child_at(Obj obj, int index);
void flag_add(Obj obj, unsigned bits);
void flag_clear(Obj obj, unsigned bits);
Obj group_focused(Obj group);
void group_clear(Obj group);
void group_add(Obj group, Obj obj);
void native_prev(Obj group);
void native_next(Obj group);
int event_send(Obj obj, unsigned code, Obj arg);
uint32_t ext_get_mask(void);
void ext_set_mask(uint32_t mask);

void fill_rect(void *ctx, const Area *area, unsigned color, unsigned radius,
               unsigned opacity, bool callback_required);
void inset_area(Area *area, int n);
void tile(void *ctx, Area area, int key);

#endif
