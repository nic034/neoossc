/* Conditional internal LUT4 model. No FF, output mux or timing semantics.
 * State 2 means unknown. A mapping_valid value of 1 is a caller assertion,
 * never evidence of a hardware mapping. Real VIDEOREF LUT mapping remains unknown.
 */
#include <stdint.h>
#include <stddef.h>
int rea_routed_lut(uint16_t mask, const uint8_t source[4],
                   const uint8_t parity[4], uint8_t mapping_valid, uint8_t *out)
{
    unsigned j, address, possible = 0;
    if (!source || !parity || !out || mapping_valid > 1) return -1;
    for (j = 0; j < 4; ++j)
        if (source[j] > 2 || parity[j] > 2) return -1;
    *out = 2;
    if (!mapping_valid) return 0;
    for (address = 0; address < 16; ++address) {
        int allowed = 1;
        for (j = 0; j < 4; ++j) {
            if (source[j] < 2 && parity[j] < 2 &&
                ((address >> j) & 1u) != (unsigned)(source[j] ^ parity[j])) {
                allowed = 0; break;
            }
        }
        if (allowed) possible |= 1u << ((mask >> address) & 1u);
    }
    if (possible == 1) *out = 0;
    if (possible == 2) *out = 1;
    return 0;
}
