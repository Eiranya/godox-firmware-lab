#include "ui.h"
#include "../storage/preset.h"
#include "../entry/entry.h"

extern Obj new_tile(Obj parent, unsigned align, int x, int y, int w, int h, int style);
extern void del_obj(Obj obj), old_touch(void *p), old_encoder(void *driver, void *data);
extern void raw_encoder(void *driver, void *data), scroll_y(Obj o, int y, int anim);
extern const char page_font, action_font;
#define FACE ((uintptr_t)&page_font)
#define SMALL 0x080651acu
#define BIG 0x0806ffd0u
#define SLOT U8(0x1000fdc0)
#define DRAWER U32(0x20001854)
enum { WHITE=0xffff, GOLD=0xfea0, DIM=0x6b8e, BG=0x1082, TILE=0x2125, EDGE=0x4a69 };
enum { BASE, SAVE, OVERWRITE, DELETE, CLEAR };
typedef struct {
    Obj obj; int16_t x, y;
    uint8_t down, start_slot, dialog, mask, fields, bookmark, wait, result;
} Page;
_Static_assert(sizeof(Page)==16,"page allocation");
#define S ((Page*)0x1000fa78u)
#define A(x,y,r,b) ((Area){x,y,r,b})
static void rect(void *ctx, Area a, unsigned color, int radius) {
    fill_rect(ctx,&a,color,radius,255,false);
}
static void frame(void *ctx, Area a, unsigned edge, unsigned bg, int radius) {
    rect(ctx,a,edge,radius); inset_area(&a,1); rect(ctx,a,bg,radius-1);
}
static void label(void *ctx, Area a,const char *s, uintptr_t face, unsigned color) {
    union {uint32_t w[8]; uint16_t h[16]; uint8_t b[32];} style;
    a.y1+=(a.y2-a.y1+1-*(const int16_t*)(face+8))/2;
    label_init(&style); style.w[0]=face; style.h[6]=color; style.b[28]=2;
    label_draw(ctx,&style,&a,s,0);
}
static const char *const ops[]={"应用","储存","删除","清空当前参数"};
static const char *const fields[]={"功率","焦距","造型灯"};
static const char *const prompts[]={"","储存","覆盖","删除","清空当前参数"};
static Area action_box(int i){return A(182,35+34*i,310,64+34*i);}
static void button(void *ctx,Area a,const char *s,int selected,int enabled) {
    frame(ctx,a,selected?GOLD:EDGE,selected?0x31a2:TILE,4);
    label(ctx,a,s,S->dialog?FACE:(uintptr_t)&action_font,selected?GOLD:enabled?WHITE:DIM);
}
/* The native preset strip edits live group banks only in these roles. */
static int supports_live_groups(void){
    unsigned brand=U8(0x200000bc);
    return brand>=1 && brand<=7 && brand!=6 && U8(0x20000be3)==1 && (U8(0x20000af9)&3)!=2;
}
static int action_enabled(int action){
    if(action==2)return S->fields!=0;
    return supports_live_groups() && (action!=0 || S->fields);
}
static void paint(void *ctx) {
    rect(ctx,A(0,0,319,171),BG,0);
    if(S->dialog){
        int d=S->dialog;
        if(d!=CLEAR){
            char slot[]={'P',(char)('1'+(SLOT&7)),0};
            label(ctx,A(55,13,145,48),slot,BIG,GOLD);
        }
        label(ctx,A(d==CLEAR?15:122,13,d==CLEAR?304:254,48),prompts[d],FACE,GOLD);
        if(d==SAVE) for(int i=0;i<3;i++)button(ctx,A(8+i*103,60,106+i*103,98),fields[i],S->mask&(1<<i),1);
        button(ctx,A(20,117,148,154),"取消",0,1);
        button(ctx,A(171,117,299,154),"确认",0,d!=SAVE||S->mask);
        return;
    }
    const int phase=S->result>=32 ? (int)S->result-64 : 0;
    const int center=100+phase;
    for(int k=-2;k<=2;k++){
        int dist=k<0?-k:k,half=dist==0?67:dist==1?50:34;
        int cy=center+k*(dist==2?34:37),height=dist==0?17:dist==1?12:8;
        Area a=A(86-half,cy-height,86+half,cy+height);
        frame(ctx,a,dist==0?GOLD:dist==1?EDGE:TILE,dist==0?0x3183:TILE,5);
        char p[]={'P',(char)('1'+((SLOT+k)&7)),0};
        label(ctx,a,p,dist==0?BIG:SMALL,dist==0?GOLD:dist==1?WHITE:DIM);
    }
    rect(ctx,A(0,0,319,28),BG,0);
    label(ctx,A(4,1,49,26),S->result==2?"失败":S->result==1?"成功":S->fields?"已存":"空槽",FACE,S->result==2?0xfa88:WHITE);
    label(ctx,A(55,1,75,26),"\ue001",FACE,S->fields&1?GOLD:DIM);
    label(ctx,A(80,1,112,26),"mm",SMALL,S->fields&2?GOLD:DIM);
    label(ctx,A(118,1,138,26),"\ue002",FACE,S->fields&4?GOLD:DIM);
    label(ctx,A(269,0,314,27),"\ue003",FACE,WHITE);
    rect(ctx,A(7,28,312,28),EDGE,0);
    for(int i=0;i<4;i++)button(ctx,action_box(i),ops[i],0,action_enabled(i));
}
static void event(uint8_t *e){
    if(*(Obj*)e!=S->obj || *(Obj*)(e+4)!=S->obj)return;
    unsigned code=e[8]&127;
    if(code==22 && *(void**)(e+16))paint(*(void**)(e+16));
    if(code==33){S->obj=0; S->down=0; S->bookmark=0;}
}
static void select_slot(unsigned n){
    SLOT=n&7; S->fields=preset_fields(SLOT); S->result=0;
}
void page_open(void){
    if(S->obj)return;
    Obj parent=screen_active(0); if(!parent)return;
    Obj obj=new_tile(parent,0,0,0,320,172,1); if(!obj)return;
    if(!register_event(obj,event,0,0)){del_obj(obj);return;}
    S->obj=obj; S->dialog=BASE; S->down=0; S->bookmark=0; S->wait=0;
    flag_clear(obj,0x414); select_slot(SLOT); invalidate_obj(obj);
}
static void close_page(int master){
    Obj obj=S->obj; del_obj(obj); S->obj=0; S->down=0; S->bookmark=master;
    if(DRAWER)scroll_y(DRAWER,master?172:0,0);
    if(!master){
        Obj shortcut=U32(0x20001854+0x54);
        if(shortcut){Obj grid=U32(shortcut+4);if(grid)scroll_y(grid,162,0);}
    }
}
static void finish(int rc){
    S->fields=preset_fields(SLOT); S->dialog=BASE; S->result=rc?2:1;
}
static int inside(int x,int y,Area a){return x>=a.x1&&x<=a.x2&&y>=a.y1&&y<=a.y2;}
static void tap(int x,int y){
    if(S->dialog){
        if(S->dialog==SAVE && y>=60 && y<=98 && x>=8 && x<=312){int n=(x-8)/103;if(n<3 && (x-8)%103<=98)S->mask^=1u<<n;}
        else if(inside(x,y,A(20,117,148,154)))S->dialog=BASE;
        else if(inside(x,y,A(171,117,299,154))){
            if(S->dialog!=DELETE && !supports_live_groups()){finish(1);return;}
            switch(S->dialog){
            case SAVE: if(!S->mask)break; if(S->fields){S->dialog=OVERWRITE;break;} /* fall through */
            case OVERWRITE: finish(preset_save(SLOT,S->mask));break;
            case DELETE: finish(preset_delete(SLOT));break;
            case CLEAR: finish(preset_clear());break;
            }
        }
        return;
    }
    S->result=0;
    if(x>=260 && y<29){close_page(0);return;}
    if(y<29)return;
    if(x<172){int dy=y-100;int k=dy< -49?-2:dy< -19?-1:dy>49?2:dy>19?1:0;select_slot(SLOT+k);return;}
    for(int i=0;i<4;i++)if(inside(x,y,action_box(i))){
        if(!action_enabled(i))return;
        if(i==0)finish(preset_apply(SLOT));
        if(i==1){S->dialog=SAVE;S->mask=S->fields?S->fields:3;}
        if(i==2)S->dialog=DELETE;
        if(i==3)S->dialog=CLEAR;
        break;
    }
}
static int mag(int n){return n<0?-n:n;}
static int blocked(void){return (U8(0x2000009d)&16)||U8(0x20000b70)||U8(0x20000ab7)||U8(0x20000b86);}
void page_touch(void *data){
    uint8_t *pd=(uint8_t*)data+14; int down=*pd;
    int x=((int16_t*)data)[0],y=((int16_t*)data)[1];
    if(S->wait){S->wait=down; *pd=0;return;}
    if(!S->obj&&!S->bookmark){old_touch(data);return;}
    if(!S->obj && U8(0x20000be3)!=1){S->bookmark=S->down=0;old_touch(data);return;}
    if(blocked()){S->down=0;if(!S->obj)old_touch(data);else {*pd=0;S->wait=down;}return;}
    if(down&&!S->down){S->x=x;S->y=y;S->start_slot=SLOT;S->down=1;}
    if(!S->down){if(!S->obj)old_touch(data);else *pd=0;return;}
    int dx=x-S->x,dy=y-S->y;
    if(mag(dx)>8 || mag(dy)>8)S->down=2;
    if(!S->obj){
        if(dy>=30 && dy>mag(dx)+6){if(DRAWER)scroll_y(DRAWER,0,0);page_open();S->wait=down;*pd=0;return;}
        if(!down)S->down=0;
        old_touch(data);return;
    }
    *pd=0;
    if(!S->dialog&&S->x>=172&&dy<=-30&&-dy>mag(dx)+6){close_page(1);S->wait=down;return;}
    if(!S->dialog&&S->x<172&&S->y>=29&&mag(dy)>12&&mag(dy)>mag(dx)){
        int travel=dy*7/10,steps=(mag(travel)+15)/30;
        if(dy>0)steps=-steps;
        unsigned n=(S->start_slot+steps)&7;
        unsigned phase=down ? 64+(travel+steps*30) : 0;
        if(n!=SLOT || S->result!=phase){
            if(n!=SLOT)select_slot(n);
            S->result=phase;invalidate_obj(S->obj);
        }
    }else if(!down && S->down==1){tap(x,y);if(S->obj)invalidate_obj(S->obj);}
    if(!down){
        S->down=0;
        if(S->obj && S->result>=32){S->result=0;invalidate_obj(S->obj);}
    }
}
void page_encoder(void *driver,void *data){
    if(!S->obj || preset_entry_owns_encoder()){
        old_encoder(driver,data);return;
    }
    int delta=(int32_t)U32(0x20000094); U32(0x20000094)=0;
    raw_encoder(driver,data);((int16_t*)data)[6]=0;((uint8_t*)data)[14]=0;
    if(delta && !S->dialog && !S->down && !blocked()){select_slot(SLOT+(unsigned)delta);invalidate_obj(S->obj);}
}
