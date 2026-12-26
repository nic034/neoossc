#ifndef NEO_SCREENSAVER_H
#define NEO_SCREENSAVER_H

#include <stdint.h>

typedef struct {
    uint32_t idle_since;
    uint32_t moved_at;
    uint16_t x, y, max_x, max_y;
    uint8_t armed, active, scale, right, down;
} neo_screensaver_t;

// Returns the OSD saver register. The caller writes it only when it changes.
uint32_t neo_screensaver_step(neo_screensaver_t *state, uint32_t now,
    uint32_t ticks_per_second, uint16_t width, uint16_t height,
    int eligible, int activity);
void neo_screensaver_reset(neo_screensaver_t *state);

#endif
