/* Equivalence helper for the reconstructed LUT4 hypothesis model.
 * This enumerates a declared ambiguity group; it does not identify hardware
 * pin order, polarity, original RTL, or application function. */
#include <stdint.h>

int rea_lut4_decode_mask(uint16_t raw_mask,
                         const uint8_t raw_bit_from_logical[4],
                         uint8_t input_xor, uint8_t output_xor,
                         uint16_t *truth_mask);

int rea_lut4_mapping_count(uint16_t source_mask, uint16_t target_mask,
                           uint16_t *mapping_count)
{
    static const uint8_t permutations[24][4] = {
        {0,1,2,3},{0,1,3,2},{0,2,1,3},{0,2,3,1},{0,3,1,2},{0,3,2,1},
        {1,0,2,3},{1,0,3,2},{1,2,0,3},{1,2,3,0},{1,3,0,2},{1,3,2,0},
        {2,0,1,3},{2,0,3,1},{2,1,0,3},{2,1,3,0},{2,3,0,1},{2,3,1,0},
        {3,0,1,2},{3,0,2,1},{3,1,0,2},{3,1,2,0},{3,2,0,1},{3,2,1,0}
    };
    unsigned p, input_xor, output_xor;
    uint16_t count = 0;
    uint16_t decoded;
    if (mapping_count == 0)
        return -1;
    for (p = 0; p < 24; ++p) {
        for (input_xor = 0; input_xor < 16; ++input_xor) {
            for (output_xor = 0; output_xor < 2; ++output_xor) {
                if (rea_lut4_decode_mask(source_mask, permutations[p],
                                         (uint8_t)input_xor,
                                         (uint8_t)output_xor,
                                         &decoded) != 0)
                    return -1;
                if (decoded == target_mask)
                    ++count;
            }
        }
    }
    *mapping_count = count;
    return 0;
}
