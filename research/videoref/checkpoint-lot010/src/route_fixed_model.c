/* Fixed route transfer under Mistral driver flags, NOT hardware validation.
 * stages exclude the SOURCE driver; they include intermediate and DESTINATION drivers.
 * -1 = unknown/programmed polarity not resolved. On error, *out is unchanged. */
#include <stddef.h>
#include <stdint.h>
int rea_route_fixed(uint8_t input,const int8_t *stages,size_t count,uint8_t *out) {
 if(!out || (count && !stages)) return 2;
 unsigned parity=0,unknown=0;
 for(size_t i=0;i<count;i++) {
  if(stages[i]==-1) unknown=1;
  else if(stages[i]==0 || stages[i]==1) parity^=(unsigned)stages[i];
  else return 2;
 }
 if(unknown) return 1;
 *out=(uint8_t)((input&1u)^parity);return 0;
}
