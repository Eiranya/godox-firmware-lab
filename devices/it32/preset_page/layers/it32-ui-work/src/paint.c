#include "ui.h"

/* Both views use the same release draw descriptor. The model accepts a
 * missing renderer, while the Multi popup requires its installed renderer. */
__attribute__((noinline)) void fill_rect(void *ctx, const Area *area, unsigned color, unsigned radius,
               unsigned opacity, bool callback_required) {
    union { uint32_t words[14]; uint16_t halves[28]; uint8_t bytes[56]; } style;
    zero_bytes(&style, sizeof style);
    style.halves[0] = radius;
    style.bytes[3] = opacity;
    style.halves[2] = color;
    typedef void (*Fill)(void *, void *, const Area *);
    Fill fill = *(Fill *)((uint8_t *)ctx + 16);
    if (callback_required || fill) {
        fill(ctx, &style, area);
    }
}

__attribute__((noinline)) void inset_area(Area *area, int n) {
    area->x1 += n;
    area->y1 += n;
    area->x2 -= n;
    area->y2 -= n;
}

/* The old tile has this register ABI and address in the scene ELF. */
void tile(void *ctx, Area area, int key) {
    if (key == U8(0x1000fceb)) {
        fill_rect(ctx, &area, 0xffff, 6, 255, false);
        inset_area(&area, 2);
    }
    fill_rect(ctx, &area, 0x18c3, 5, 255, false);
}
