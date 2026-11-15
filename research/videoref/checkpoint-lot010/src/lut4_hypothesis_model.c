/* Portable LUT4 hypothesis engine for REA VIDEOREF.
 *
 * This is reconstructed analysis code, not recovered Videoref source.
 * It deliberately does not select Cyclone V hardware polarity or pin order.
 *
 * Convention:
 *   - logical_inputs packs logical x0..x3 in bits 0..3;
 *   - raw_bit_from_logical[k] names the logical input feeding raw address bit k;
 *   - input_xor bit k is XORed into raw address bit k;
 *   - output_xor is XORed with the selected raw mask bit.
 */
#include <stdint.h>

static int valid_permutation(const uint8_t p[4])
{
    unsigned seen = 0;
    unsigned k;
    if (p == 0)
        return 0;
    for (k = 0; k < 4; ++k) {
        if (p[k] > 3 || (seen & (1u << p[k])) != 0)
            return 0;
        seen |= 1u << p[k];
    }
    return seen == 0x0fu;
}

int rea_lut4_eval_hypothesis(uint16_t raw_mask, uint8_t logical_inputs,
                             const uint8_t raw_bit_from_logical[4],
                             uint8_t input_xor, uint8_t output_xor,
                             uint8_t *result)
{
    unsigned raw_index = 0;
    unsigned k;
    if (result == 0 || logical_inputs > 0x0f || input_xor > 0x0f ||
        output_xor > 1 || !valid_permutation(raw_bit_from_logical))
        return -1;
    for (k = 0; k < 4; ++k) {
        unsigned bit = ((logical_inputs >> raw_bit_from_logical[k]) & 1u) ^
                       ((input_xor >> k) & 1u);
        raw_index |= bit << k;
    }
    *result = (uint8_t)(((raw_mask >> raw_index) & 1u) ^ output_xor);
    return 0;
}

int rea_lut4_decode_mask(uint16_t raw_mask,
                         const uint8_t raw_bit_from_logical[4],
                         uint8_t input_xor, uint8_t output_xor,
                         uint16_t *truth_mask)
{
    uint16_t decoded = 0;
    uint8_t value;
    unsigned logical_index;
    if (truth_mask == 0 || input_xor > 0x0f || output_xor > 1 ||
        !valid_permutation(raw_bit_from_logical))
        return -1;
    for (logical_index = 0; logical_index < 16; ++logical_index) {
        if (rea_lut4_eval_hypothesis(raw_mask, (uint8_t)logical_index,
                                     raw_bit_from_logical, input_xor,
                                     output_xor, &value) != 0)
            return -1;
        decoded |= (uint16_t)value << logical_index;
    }
    *truth_mask = decoded;
    return 0;
}

int rea_lut4_encode_mask(uint16_t truth_mask,
                         const uint8_t raw_bit_from_logical[4],
                         uint8_t input_xor, uint8_t output_xor,
                         uint16_t *raw_mask)
{
    uint16_t encoded = 0;
    unsigned logical_index;
    if (raw_mask == 0 || input_xor > 0x0f || output_xor > 1 ||
        !valid_permutation(raw_bit_from_logical))
        return -1;
    for (logical_index = 0; logical_index < 16; ++logical_index) {
        unsigned raw_index = 0;
        unsigned k;
        unsigned value = ((truth_mask >> logical_index) & 1u) ^ output_xor;
        for (k = 0; k < 4; ++k) {
            unsigned bit = ((logical_index >> raw_bit_from_logical[k]) & 1u) ^
                           ((input_xor >> k) & 1u);
            raw_index |= bit << k;
        }
        encoded |= (uint16_t)value << raw_index;
    }
    *raw_mask = encoded;
    return 0;
}
