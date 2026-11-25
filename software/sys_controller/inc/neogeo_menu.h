/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEOGEO_MENU_H_
#define NEOGEO_MENU_H_

#include "avconfig.h"

struct menustruct;
extern const struct menustruct menu_neogeo_crt;

avinput_t neogeo_take_input_request(void);

#endif
