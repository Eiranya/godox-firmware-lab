#ifndef IT32_PRESET_FIELDS_H
#define IT32_PRESET_FIELDS_H

/* Page ABI for f4eb6127. Link with preset_api.ld. Slots are zero based. */
enum {
    PRESET_POWER = 1u,   /* group mode, manual power and native TTL compensation */
    PRESET_ZOOM  = 2u,   /* sixteen independent zoom choices, including Auto */
    PRESET_MODEL = 4u,   /* group lamp intent and level, including local M */
    PRESET_ALL   = PRESET_POWER | PRESET_ZOOM | PRESET_MODEL,
    PRESET_SLOTS = 8u
};

#ifdef __cplusplus
extern "C" {
#endif
unsigned preset_fields(unsigned slot);              /* 0 = empty or unavailable */
int preset_save(unsigned slot, unsigned mask);      /* replace entire slot */
int preset_apply(unsigned slot);                    /* explicit recall */
int preset_delete(unsigned slot);                   /* empty is already deleted */
int preset_clear(void);                             /* clear live settings only */
#ifdef __cplusplus
}
#endif
#endif
