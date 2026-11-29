/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEOGEO_VIDEO_H_
#define NEOGEO_VIDEO_H_
#include "video_modes.h"
/* Mask only; never alter sampling, sync timings or the line multiplier. */
int neogeo_frame_apply(mode_data_t *mode, unsigned width);
uint8_t neogeo_effect_config(const avconfig_t *config, unsigned enabled);
/* Pack six strength nibbles and their overlay bits as in the scanline register. */
uint32_t neogeo_beam_lines(int repeats, unsigned strength, unsigned bottom);
/* Explicit reconstructed 264-line Neo Geo timing profile. The reference
 * establishes active/total geometry, not the exact original porches. */
int neogeo_display_apply(mode_data_t *mode, unsigned width);
#endif
