/* Scene 11 draw logic from the R2 model-light overlay. The resident model
 * still owns all state, geometry, font resources and input processing. */
#include "ui.h"

enum { TEXT_17=0x080651ac, TEXT_24=0x0806ffd0, PAGE_ICON=0x080877a0 };
enum { WHITE=0xffff, YELLOW=0xfd20, GRAY=0x8410, SHADE=0x18c3, TRACK=0x4208 };
enum { HOME=0, ON=2, ALL=17, INTER_KEY, SYNC_KEY, LEVEL_KEY, BACK_KEY, PAGE_KEY };
enum { TRACK_L=25, TRACK_R=116, VALUE_RIGHT=155, LINE_TOP=6 };
extern const signed char name_origin[], value_trailing[];
extern const char native_font_footer_zh;
#define NATIVE_FONT_FOOTER_ZH ((uintptr_t)&native_font_footer_zh)
#define NATIVE_FONT_24 TEXT_24
#define INTER U8(0x20000af1)

/* Byte offsets in the release model.h, starting at Model.active. */
typedef struct {
    uint8_t active, page, half, focus, editing, key_down, touch_down;
    uint8_t wait_set, wait_touch, pointer, preview, dragged, last_local, seen;
    uint8_t sending, tx_opcode, context_valid, pad;
    int16_t start_x, start_y;
    uint8_t press_level, transition_frame;
} View;
extern const View model_view;
#define S (&model_view)
_Static_assert(offsetof(View, transition_frame)==23, "model UI ABI");

Area bounds(int id);
uint32_t all_groups(void);
uint32_t targets(int id);
int strength(uint32_t mask);
int visible(int id);
int switch_state(uint32_t mask);
void model_footer_label(void *ctx, int key, uintptr_t font, uint16_t color);
static uint32_t bit(int id) { return 1u << id; }
static int local_capable(void) { return U8(0x200000c9)==1; }
static int english(void) { return U8(0x2000152c + U8(0x200000d8))==1; }
static int clamp(int x, int lo, int hi) { return x < lo ? lo : x > hi ? hi : x; }

static const Area *scene_clip(void *ctx) {
    /* Values installed by the pinned SW context constructor at 08045c1c.
     * Compare the callback vector, including the final blend operation.
     * Unrecognized backends receive the original complete command stream. */
    static const uint32_t native[] = {
        0x080466f1, 0x08044c0d, 0x080456b9, 0,          0x08045e83,
        0x08045fb5, 0x0804645d, 0x080468d9, 0x08044f83, 0x080470bd,
        0x08045649, 0x08045d81, 0x08045ca9, 0x08045cf9, 0x08045e7d
    };
    const uint32_t *words = ctx;
    if (!ctx) return NULL;
    for (unsigned i=0; i<sizeof native/sizeof native[0]; i++)
        if (words[4+i] != native[i]) return NULL;
    if (words[0x54/4] != 0x08044fd9) return NULL;
    uint32_t p = words[2];
    if ((p & 1) || (p - 0x20000000u > 0x20000u - sizeof(Area) &&
                    p - 0x10000000u > 0x10000u - sizeof(Area))) return NULL;
    const Area *clip = (const Area *)(uintptr_t)p;
    return clip->x1 <= clip->x2 && clip->y1 <= clip->y2 ? clip : NULL;
}

static __attribute__((noinline)) void rect(void *ctx, const Area *area, unsigned color, int radius) {
    fill_rect(ctx, area, color, radius, 255, false);
}
static __attribute__((noinline)) void raw_label(void *ctx, const Area *area, const char *str,
                                               int color, uint32_t font, int align) {
    union { uint32_t words[8]; uint16_t half[16]; uint8_t bytes[32]; } style;
    label_init(&style);
    style.words[0] = font;
    style.half[6] = color;
    style.bytes[28] = align;
    label_draw(ctx, &style, area, str, NULL);
}
typedef struct Font Font;
typedef struct {
    const Font *resolved;
    uint16_t advance,width,height;
    int16_t left,bottom;
    uint8_t flags,pad;
} Glyph;
struct Font {
    int (*metrics)(const Font *,Glyph *,uint32_t,uint32_t);
    const uint8_t *(*bitmap)(const Font *,uint32_t);
    int16_t height,baseline;
    uint32_t flags;
    void *data;
    const Font *fallback;
    void *user;
};
_Static_assert(sizeof(Font)==28 && sizeof(Glyph)==16,"OEM font ABI");
/* Place each ASCII run by its actual OEM glyph extents and a common cap
 * baseline. The advance of '1', for example, includes unequal side bearings.
 * The reference cap '0' is shared by every label in the row, including '-'. */
static __attribute__((noinline)) void group_caption(void *ctx,Area a,const char *str,int color) {
    const uint32_t handle=TEXT_24;
    const Font *face=(const Font *)handle;
    Glyph glyph;
    if (!face->metrics(face,&glyph,'0',0)) return;
    int baseline=a.y1+(a.y2-a.y1+1-glyph.height)/2+glyph.height+glyph.bottom;
    int left=0x7fff,end=0,pen=0;
    for (const char *p=str;*p;p++) {
        if (!face->metrics(face,&glyph,(unsigned char)*p,(unsigned char)p[1])) return;
        int start=pen+glyph.left;
        if (start<left) left=start;
        if (start+glyph.width>end) end=start+glyph.width;
        pen+=glyph.advance;
    }
    int width=end-left;
    int x=a.x1+(a.x2-a.x1+1-width)/2;
    a.x1=x-left;
    /* Retain advance padding so the native label does not reflow the last glyph. */
    a.x2=a.x1+pen;
    a.y1=baseline-(face->height-face->baseline);
    raw_label(ctx,&a,str,color,handle,1);
}
static void number(char *dst,unsigned value,int percent) {
    if (value>=100) *dst++='1';
    if (value>=10) *dst++='0'+value/10%10;
    *dst++='0'+value%10;
    if (percent) *dst++='%';
    *dst=0;
}
#include "caption_layout.inc"
static void home(void *ctx, const Area *clip) {
    uint32_t mask=all_groups();
    for (int i=0;i<=BACK_KEY;i++) {
        Area a=bounds(i);
        /* All HOME label input rectangles fit these vertical edges. The
         * native back label reaches x=326, so keep the footer's full width. */
        if (clip && (a.y2 < clip->y1 || clip->y2 < a.y1 ||
                     (i <= ALL && (a.x2 < clip->x1 || clip->x2 < a.x1)))) continue;
        if (i<=ALL) {
            int available=i==ALL || (mask & bit(i));
            int selected=available && switch_state(i==ALL?mask:bit(i))==ON;
            if (i==S->focus || selected) {
                int width=selected && i==S->focus?3:1;
                rect(ctx,&a,selected?YELLOW:WHITE,8);
                Area inner=a;
                inset_area(&inner,width);
                rect(ctx,&inner,SHADE,8-width);
            } else rect(ctx,&a,SHADE,8);
            if (available && i!=ALL) rect(ctx,&(Area){a.x2-8,a.y1+5,a.x2-4,a.y1+9},selected?YELLOW:WHITE,2);
            const char *name = i==ALL ? "ALL" : group_names[i];
            unsigned color = !available ? GRAY : selected ? YELLOW : WHITE;
            if (clip) {
                a.x1 += caption_layout[i][0];
                a.x2 = a.x1 + caption_layout[i][1];
                a.y1 += CAPTION_TOP;
                raw_label(ctx,&a,name,color,TEXT_24,1);
            } else {
                group_caption(ctx,a,name,color);
            }
            continue;
        }
        tile(ctx,a,i);
        unsigned color=WHITE;
        if (i==INTER_KEY) color=!local_capable()?GRAY:(INTER?YELLOW:WHITE);
        model_footer_label(ctx,i,english()?NATIVE_FONT_24:NATIVE_FONT_FOOTER_ZH,color);
    }
}
/* targets(id) computes the membership mask for all 17 ids before taking
 * one bit. This is the same predicate for a visible slider's single id.
 * Sample the live slot after tile() on every row, just like targets(). */
static __attribute__((noinline)) uint32_t slider_mask(int id) {
    unsigned mount = U8(0x200000c9);
    if (!id) return mount == 1 && U8(0x20000afa) < 2;
    unsigned i = (unsigned)id - 1;
    unsigned mode = i < 4 ? U8(0x20000afa + i + mount)
                          : U8(0x1000ffa0 + 2*(i-4));
    bool enabled = mode == 1 || (mode == 0 && (i < 3 || (!mount && i == 3)));
    return enabled ? bit(id) : 0;
}
static __attribute__((noinline)) void slider_row(void *ctx, int id, const Area *clip) {
    Area a=bounds(id);
    if (clip && (a.y2 < clip->y1 || clip->y2 < a.y1)) return;
    Area cell=a;
    inset_area(&cell,1);
    tile(ctx,cell,id);
    uint32_t mask=clip ? slider_mask(id) : targets(id);
    int val=strength(mask);
    if (S->focus==id && (S->editing || (S->dragged && S->pointer==id))) val=S->preview;
    int color=!mask?GRAY:(switch_state(mask)==ON?YELLOW:WHITE);
    int l=a.x1+TRACK_L,r=a.x1+TRACK_R,y=(a.y1+a.y2)/2;
    Area text=a;
    text.y1+=LINE_TOP;
    text.x1=a.x1+name_origin[id];
    text.x2=l-1;
    raw_label(ctx,&text,group_names[id],color,TEXT_17,1);
    rect(ctx,&(Area){l,y-1,r,y+1},TRACK,1);
    if (val) {
        int p=l+(r-l)*(val-10)/90;
        rect(ctx,&(Area){l,y-1,p,y+1},color,1);
        /* Keep the full thumb inside its track at either limit. */
        int thumb=clamp(p,l+2,r-2);
        rect(ctx,&(Area){thumb-2,y-4,thumb+2,y+4},color,2);
    }
    char buf[6];
    unsigned value=id==0?(val+9)/10:val;
    if (val) number(buf,value,id!=0);
    unsigned ending=!val?11:id?10:value%10;
    text.x1=r+1;
    text.x2=a.x1+VALUE_RIGHT+value_trailing[ending];
    raw_label(ctx,&text,val?buf:"-",color,TEXT_17,3);
}
static void levels(void *ctx, const Area *clip) {
    Area back=bounds(BACK_KEY), page=bounds(PAGE_KEY);
    if (!clip || (clip->y1 <= back.y2 && clip->y2 >= back.y1)) {
        back.x2--; page.x1++; /* Visual seam between contiguous hit areas. */
        tile(ctx,back,BACK_KEY);
        center_white(ctx,back,"\xee\x9a\xbe",U32(0x0805ad20));
        tile(ctx,page,PAGE_KEY);
        center_white(ctx,page,S->half?"\xee\x9a\x95":"\xee\x9a\x94",PAGE_ICON);
    }
    for (int id=0;id<17;id++) if (visible(id)) slider_row(ctx,id,clip);
}
void draw_model(void *ctx) {
    Area screen={0,0,319,171};
    rect(ctx,&screen,0,0);
    const Area *clip=scene_clip(ctx);
    if (S->page==HOME) home(ctx,clip);
    else levels(ctx,clip);
    static const uint8_t opacity[]={0,106,60,29};
    if (S->transition_frame) fill_rect(ctx, &screen, 0, 0, opacity[S->transition_frame], false);
}
