#include <stddef.h>
#include <stdint.h>

/*
 * Portable model of Mistral's configured programmable inverter.
 * selector_active is the current inv_setting_t.value (0 or 1).
 * This models the pinned software semantics, not an electrical measurement.
 */
int rea_selector_transfer(uint8_t input, uint8_t selector_active, uint8_t *output)
{
    if (output == NULL || input > 1 || selector_active > 1)
        return -1;
    *output = (uint8_t)(input ^ selector_active);
    return 0;
}
