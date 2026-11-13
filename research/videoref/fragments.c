/* RAW TABLE references only: input/output polarity unestablished. Not original VIDEOREF source. */
#include <stdint.h>
uint8_t rea_ce_lut4a(uint8_t a,uint8_t b,uint8_t c,uint8_t ta) {
 a&=1; b&=1; c&=1; ta&=1;
 return (uint8_t)(c || (b && (!a)) || (ta && (!a)));
}
uint8_t rea_pro_lut4a(uint8_t a,uint8_t b,uint8_t c,uint8_t ta) {
 a&=1; b&=1; c&=1; ta&=1;
 return (uint8_t)(ta || (a && (!b)) || (a && (!c)) || (b && c && (!a)));
}
