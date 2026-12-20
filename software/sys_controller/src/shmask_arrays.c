// RGB Shadow mask presets from ShadowMasks_MiSTer and NeoOSSC.

typedef struct {
    uint8_t iv_x;
    uint8_t iv_y;
    const uint16_t *values;
} shmask_preset_t;

#define MASK(width, height, ...) \
    { (width)-1, (height)-1, (const uint16_t[(width)*(height)]){ __VA_ARGS__ } }

/* Indices match saved profiles. ID 9 is reserved for the SD-loaded mask. */
static const shmask_preset_t shmask_presets[] = {
    [SHMASK_APERTURE_GRILLE] = MASK(4, 1, 0x44c, 0x24c, 0x14c, 0x04c),
    [2] = MASK(4, 2,
        0x708, 0x44c, 0x24c, 0x14c,
        0x44c, 0x24c, 0x14c, 0x708),
    [3] = MASK(3, 4,
        0x42a, 0x72a, 0x72a,
        0x42a, 0x22a, 0x72a,
        0x72a, 0x22a, 0x12a,
        0x42a, 0x72a, 0x12a),
    [4] = MASK(3, 4,
        0x44c, 0x00e, 0x00e,
        0x42a, 0x20c, 0x00e,
        0x44c, 0x22a, 0x10c,
        0x00e, 0x20c, 0x12a),
    [5] = MASK(6, 4,
        0x428, 0x228, 0x12a, 0x72a, 0x72a, 0x72a,
        0x72a, 0x72a, 0x72a, 0x428, 0x228, 0x12a,
        0x42a, 0x22a, 0x128, 0x72a, 0x72a, 0x72a,
        0x72a, 0x72a, 0x72a, 0x42a, 0x22a, 0x128),
    [6] = MASK(6, 3,
        0x44c, 0x24c, 0x14c, 0x41f, 0x21f, 0x11f,
        0x41f, 0x21f, 0x11f, 0x44c, 0x24c, 0x14c,
        0x44c, 0x24c, 0x14c, 0x44c, 0x24c, 0x14c),
    [7] = MASK(6, 6,
        0x43d, 0x23d, 0x13d, 0x03d, 0x03d, 0x03d,
        0x43d, 0x23d, 0x13d, 0x03d, 0x03d, 0x03d,
        0x43d, 0x23d, 0x13d, 0x43d, 0x23d, 0x13d,
        0x43d, 0x23d, 0x13d, 0x43d, 0x23d, 0x13d,
        0x03d, 0x03d, 0x03d, 0x43d, 0x23d, 0x13d,
        0x03d, 0x03d, 0x03d, 0x43d, 0x23d, 0x13d),
    [8] = MASK(6, 4,
        0x42a, 0x42a, 0x22a, 0x22a, 0x12a, 0x12a,
        0x42a, 0x42a, 0x22a, 0x22a, 0x12a, 0x12a,
        0x22a, 0x12a, 0x12a, 0x42a, 0x42a, 0x22a,
        0x22a, 0x12a, 0x12a, 0x42a, 0x42a, 0x22a),
    [SHMASK_NG_RGB] = MASK(3, 1, 0x408, 0x208, 0x108),
    [SHMASK_NG_SLOT] = MASK(3, 4,
        0x408, 0x208, 0x108,
        0x408, 0x208, 0x108,
        0x008, 0x208, 0x008,
        0x408, 0x008, 0x108),
    [SHMASK_NG_SHADOW] = MASK(6, 4,
        0x408, 0x008, 0x208, 0x008, 0x108, 0x008,
        0x008, 0x008, 0x008, 0x008, 0x008, 0x008,
        0x008, 0x108, 0x008, 0x408, 0x008, 0x208,
        0x008, 0x008, 0x008, 0x008, 0x008, 0x008),
    [SHMASK_BALANCED_RGB] = MASK(3, 1, 0x400, 0x200, 0x100),
    [SHMASK_NG_BGR] = MASK(3, 1, 0x108, 0x208, 0x408),
};
#undef MASK

#define SHMASKS_SIZE (sizeof(shmask_presets) / sizeof(shmask_presets[0]))

static shmask_preset_t shmask_lookup(unsigned mode, const shmask_data_arr *custom)
{
    if (mode == SHMASK_CUSTOM)
        return (shmask_preset_t){custom->iv_x, custom->iv_y, NULL};
    return shmask_presets[mode ? mode : SHMASK_APERTURE_GRILLE];
}

static void shmask_upload(volatile shmask_array *target, shmask_preset_t mask,
                          const shmask_data_arr *custom, unsigned mode, unsigned strength)
{
    for (unsigned y = 0; y <= mask.iv_y; ++y) {
        const uint16_t *row = mask.values ? mask.values + y*(mask.iv_x+1) : custom->v[y];
        for (unsigned x = 0; x <= mask.iv_x; ++x) {
            const unsigned word = row[x];
            unsigned result = word;
            if (mode == SHMASK_BALANCED_RGB) {
                /* One primary gain 16+2d and two gains 16-d per RGB triplet.
                 * Preserve the average gain before 8-bit quantization/clipping.
                 */
                const unsigned delta = 1 + (strength >> 2);
                result = (word & 0x700) | ((2*delta) << 4) | (16-delta);
            } else if (strength != 15) {
                result = (word & 0x700) |
                         ((((strength+1)*((word & 0x0f0) >> 4))/16) << 4) |
                         (15 - ((strength+1)*(15 - (word & 0x00f)))/16);
            }
            target->data[y][x] = result;
        }
    }
}
