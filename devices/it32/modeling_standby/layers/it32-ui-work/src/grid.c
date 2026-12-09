#include "ui.h"

/* Multi popup's existing four LVGL user_data bytes. */
typedef struct { uint8_t focus, armed, owner, tag; } Grid;
enum { BACK = 17, NONE = 255, TAG = 0x75, POINTER = 1, KEY = 2 };
#define UI(offset) U32(0x200019e8u + (offset))
#define POPUP UI(0x188)
#define GROUP U32(0x20001058)
#define TOUCH U32(0x2000104c)
#define ENCODER U32(0x20001050)
#define MODEL_FONT_24 0x0806ffd0u

static Grid *state(Obj obj) { return (Grid *)(obj + 16); }
static __attribute__((noinline)) int first_id(void) { return U8(0x200000bc) == 1; }
static bool tagged(Obj obj) { return (unsigned)(state(obj)->tag - TAG) <= 1; }
static bool context(void) {
    return U8(0x20000828) == 3 && U8(0x20000be3) == 1 &&
           U8(0x200000c9) <= 1 && U8(0x200000c9) == (U8(0x200000bc) != 1) &&
           (U8(0x20000af9) & 3) == 2 && !U8(0x20000db4);
}
static bool owns(Obj obj) {
    return obj && obj == POPUP && state(obj)->tag == TAG + first_id() && context() &&
           screen_active(0) == U32(obj + 4) && display_default(0) == U32(0x20000c54);
}
static bool input_blocked(void) { return U8(0x20000bde) || U8(0x20000bdd); }
static uint32_t mask_get(void) { return ext_get_mask() & 0x1fff; }
static unsigned native_d(void) { return U8(0x20000b3f) == 1; }

static __attribute__((noinline)) Area grid_bounds(int id) {
    if (id == BACK) return (Area){2, 132, 309, 168};
    return link_cell(id);
}
static __attribute__((noinline)) void box(void *ctx, const Area *area, unsigned color) {
    fill_rect(ctx, area, color, 0, 255, true);
}
static void paint(Obj obj, void *ctx) {
    uint32_t mask = (mask_get() << 4) | ((U8(0x200009fa) << first_id()) & 15);
    if (first_id()) mask = (mask & ~(1u << 4)) | (native_d() << 4);
    const Area screen = {0, 0, 319, 171};
    box(ctx, &screen, 0);
    for (int id = first_id(); id <= BACK; id++) {
        Area cell = grid_bounds(id);
        if (state(obj)->focus == id) {
            box(ctx, &cell, 0xffff);
            inset_area(&cell, 2);
        }
        box(ctx, &cell, (mask & (1u << id)) ? 0x7b80 : 0x2104);
        center_white(ctx, cell, id == BACK ? "<" : group_names[id], MODEL_FONT_24);
    }
}
static int hit(Obj device) {
    Point p;
    get_point(device, &p);
    for (int id = first_id(); id <= BACK; id++) {
        Area a = grid_bounds(id);
        if (p.x >= a.x1 && p.x <= a.x2 && p.y >= a.y1 && p.y <= a.y2) return id;
    }
    return NONE;
}
static void activate(Obj obj, int id, Obj device) {
    if (id == BACK) {
        event_send(UI(0x1bc), 4, device);
        return;
    }
    if (id < 4) {
        event_send(UI(0x18c + 4 * (id - first_id())), 4, device);
    } else {
        uint32_t mask;
        if (first_id() && id == 4) {
            event_send(UI(0x198), 4, device);
            mask = (mask_get() & ~1u) | native_d();
        } else {
            mask = mask_get() ^ (1u << (id - 4));
        }
        ext_set_mask(mask);
    }
    invalidate_obj(obj);
}
static void native_children(Obj obj, bool hide) {
    unsigned n = child_count(obj);
    for (unsigned i = 0; i < n; i++) {
        Obj child = child_at(obj, i);
        if (hide) flag_add(child, 1);
        else flag_clear(child, 1);
    }
}
static void fallback(Obj obj) {
    U32(obj + 16) = 0; /* Nested native events must see the disarmed owner. */
    native_children(obj, false);
    flag_add(obj, 0x10);
    if (group_focused(GROUP) == obj) {
        group_clear(GROUP);
        group_add(GROUP, UI(0x1bc));
        for (int i = 0; i < 4; i++) group_add(GROUP, UI(0x18c + 4*i));
    }
    invalidate_obj(obj);
}
static void event(uint8_t *e) {
    Obj obj = *(Obj *)e;
    if (obj != *(Obj *)(e + 4) || !obj || obj != POPUP || !tagged(obj)) return;
    unsigned code = e[8] & 127;
    Grid *s = state(obj);
    if (!owns(obj)) {
        s->armed = NONE;
        if (code == 1 || code == 2 || code == 4 || code == 22) fallback(obj);
        return;
    }
    Obj arg = *(Obj *)(e + 16);
    if (code == 22) {
        if (arg) paint(obj, (void *)arg);
        return;
    }
    if (input_blocked() || code == 15 || code == 3) {
        s->armed = NONE;
        return;
    }
    if (!arg || (arg != TOUCH && arg != ENCODER)) return;
    int owner = arg == TOUCH ? POINTER : KEY;
    if (code == 1) {
        if (owner == KEY && s->owner == POINTER && s->armed != NONE) return;
        s->owner = owner;
        s->armed = owner == KEY ? s->focus : hit(arg);
        if (s->armed != NONE) {
            s->focus = s->armed;
            invalidate_obj(obj);
        }
    } else if (code == 2 && owner == POINTER && s->owner == owner && hit(arg) != s->armed) {
        s->armed = NONE;
    } else if (code == 4 && s->owner == owner) {
        int id = s->armed;
        s->armed = NONE;
        if (id != NONE && id == s->focus && (owner == KEY || id == hit(arg))) {
            activate(obj, id, arg);
        }
    }
}
void install(void) {
    open_native();
    Obj obj = POPUP;
    if (!context() || !obj || U32(obj + 16) ||
        U32(0x0808e000) == UINT32_MAX || U32(0x0808e004) == UINT32_MAX) return;
    if (!register_event(obj, event, 0, 0)) return;
    *state(obj) = (Grid){first_id(), NONE, 0, TAG + first_id()};
    native_children(obj, true);
    flag_clear(obj, 0x10);
    flag_add(obj, 2);
    group_clear(GROUP);
    group_add(GROUP, obj);
    invalidate_obj(obj);
}
static void rotate(Obj group, int dir) {
    Obj obj = group_focused(group);
    if (obj && group == GROUP && obj == POPUP && tagged(obj) && !owns(obj)) {
        fallback(obj);
        return;
    }
    if (group == GROUP && owns(obj)) {
        if (input_blocked()) return;
        Grid *s = state(obj);
        int id = s->focus + dir;
        s->focus = id < first_id() ? BACK : id > BACK ? first_id() : id;
        s->armed = NONE;
        invalidate_obj(obj);
    } else if (dir < 0) native_prev(group);
    else native_next(group);
}
void prev(Obj group) { rotate(group, -1); }
void next(Obj group) { rotate(group, 1); }
