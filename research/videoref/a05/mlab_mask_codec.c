/* SPDX-License-Identifier: ISC
 * MLAB permutation derived from nextpnr, Copyright 2021 gatecat.
 * Exact inverse of the pinned software writer only; hardware polarity and
 * functional mode are not validated by these routines.
 */
#include <stdint.h>
static const unsigned char perm[64] = {0,1,4,5,8,9,12,13,29,28,25,24,21,20,17,16,2,3,6,7,10,11,14,15,31,30,27,26,23,22,19,18,32,33,36,37,40,41,44,45,61,60,57,56,53,52,49,48,34,35,38,39,42,43,46,47,63,62,59,58,55,54,51,50};
uint64_t rea_mlab_encode_writer_mask(uint64_t mask) {
 uint64_t value=~mask,result=0;
 for (unsigned i=0;i<64;i++) result|=((value>>i)&UINT64_C(1))<<perm[i];
 return result;
}
uint64_t rea_mlab_decode_writer_mask(uint64_t raw) {
 uint64_t result=0;
 for (unsigned i=0;i<64;i++) result|=((raw>>perm[i])&UINT64_C(1))<<i;
 return ~result;
}
