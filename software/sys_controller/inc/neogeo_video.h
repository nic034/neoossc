/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEOGEO_VIDEO_H_
#define NEOGEO_VIDEO_H_
#include "video_modes.h"
/* Mask only; never alter sampling, sync timings or the line multiplier. */
int neogeo_frame_apply(mode_data_t *mode, unsigned width);
#endif
