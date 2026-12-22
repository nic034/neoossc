// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef NEOOSSC_MASK_READER_H
#define NEOOSSC_MASK_READER_H
#include <stdint.h>
#include <stdbool.h>

// Read one exact CSV record. Dimensions are decimal, pixels hexadecimal.
// Checking the value after each digit also bounds long malicious fields.
static inline bool mask_record(const char *s, uint16_t *out, unsigned count, unsigned radix)
{
    if (!count || count > 16 || (radix != 10 && radix != 16)) return false;
    for (unsigned i = 0; i < count; ++i) {
        while (*s == ' ' || *s == '\t') ++s;
        if (radix == 16 && s[0] == '0' && (s[1] | 32) == 'x') s += 2;
        const char *start = s;
        unsigned value = 0;
        for (;;) {
            unsigned c = (unsigned char)*s;
            if (c >= '0' && c <= '9') c -= '0';
            else if ((c | 32) >= 'a' && (c | 32) <= 'f') c = (c | 32) - 'a' + 10;
            else break;
            if (c >= radix) return false;
            value = value * radix + c;
            if (value > UINT16_MAX) return false;
            ++s;
        }
        if (start == s || (radix == 10 && (!value || value > 16))) return false;
        out[i] = value;
        while (*s == ' ' || *s == '\t') ++s;
        if (i + 1 < count && *s++ != ',') return false;
    }
    return *s == 0;
}
#endif
