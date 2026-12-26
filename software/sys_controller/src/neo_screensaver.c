#include "neo_screensaver.h"
#include <string.h>

#define SAVER_DELAY_SECONDS 60u
#define SAVER_MARGIN 4u
#define SAVER_ICON 16u

void neo_screensaver_reset(neo_screensaver_t *state)
{
    memset(state, 0, sizeof(*state));
}

static void bounce(uint16_t *position, uint16_t limit, uint8_t *forward,
                   unsigned step)
{
    if (*forward) {
        if (*position + step >= limit) {
            *position = limit;
            *forward = 0;
        } else {
            *position += step;
        }
    } else if (*position <= SAVER_MARGIN + step) {
        *position = SAVER_MARGIN;
        *forward = 1;
    } else {
        *position -= step;
    }
}

uint32_t neo_screensaver_step(neo_screensaver_t *state, uint32_t now,
    uint32_t ticks_per_second, uint16_t width, uint16_t height,
    int eligible, int activity)
{
    if (!eligible || activity || !ticks_per_second) {
        neo_screensaver_reset(state);
        return 0;
    }
    if (!state->armed) {
        state->armed = 1;
        state->idle_since = now;
        return 0;
    }
    if ((uint64_t)(uint32_t)(now - state->idle_since) <
        (uint64_t)ticks_per_second * SAVER_DELAY_SECONDS)
        return 0;

    const unsigned scale = height >= 720 ? 2 : 1;
    const unsigned scaled_width = width >> scale;
    const unsigned scaled_height = height >> scale;
    if (scaled_width <= SAVER_ICON + 2*SAVER_MARGIN ||
        scaled_height <= SAVER_ICON + 2*SAVER_MARGIN)
        return 0;
    const uint16_t max_x = scaled_width - SAVER_ICON - SAVER_MARGIN;
    const uint16_t max_y = scaled_height - SAVER_ICON - SAVER_MARGIN;
    if (!state->active || state->scale != scale ||
        state->max_x != max_x || state->max_y != max_y) {
        state->x = state->y = SAVER_MARGIN;
        state->max_x = max_x;
        state->max_y = max_y;
        state->scale = scale;
        state->right = state->down = 1;
        state->moved_at = now;
        state->active = 1;
    } else if ((uint32_t)(now - state->moved_at) >= ticks_per_second / 20) {
        // About 80 physical pixels/second at both 480p and 1080p.
        const unsigned step = scale == 2 ? 1 : 2;
        bounce(&state->x, max_x, &state->right, step);
        bounce(&state->y, max_y, &state->down, step);
        state->moved_at = now;
    }
    return 0x80000000u | ((uint32_t)scale << 23) |
           ((uint32_t)state->y << 12) | state->x;
}
