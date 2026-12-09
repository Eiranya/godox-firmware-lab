#ifndef IT32_PRESET_ENTRY_H
#define IT32_PRESET_ENTRY_H
#include <stdint.h>

/* Provided by the preset page. Called from native short-click dispatch. */
void page_open(void);

/* Page-specific encoder readers must yield to the chained model/OEM reader
 * for a physical chord, either release tail, a posted toggle, or a lock. */
static inline int preset_entry_owns_encoder(void)
{
    const volatile uint16_t *chord = (const volatile uint16_t *)0x1000fdd8;
    const volatile uint8_t *locked = (const volatile uint8_t *)0x20000b86;
    const volatile uint32_t *gpio_a = (const volatile uint32_t *)0x40020010;
    const volatile uint32_t *gpio_c = (const volatile uint32_t *)0x40020810;
    return *chord || *locked || (!(*gpio_a & (1u << 9)) && !(*gpio_c & (1u << 12)));
}
#endif
