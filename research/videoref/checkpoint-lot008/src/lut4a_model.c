/* RAW MASK reader according to pinned Mistral bit ordering.
 * Input/output polarity and hardware port semantics are NOT established.
 * A,B,C,TA are values at LUT input pins. No routing, output mux, FF or timing.
 * This is reconstructed analysis code, not recovered original firmware. */
#include <stdint.h>
uint8_t rea_lut4a(uint16_t mask, uint8_t a,uint8_t b,uint8_t c,uint8_t ta) {
 unsigned addr=(a&1u)|((b&1u)<<1)|((c&1u)<<2)|((ta&1u)<<3);
 return (uint8_t)((mask>>addr)&1u);
}
