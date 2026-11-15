/* Bounded Cyclone V nibble decoder. Mapping: Mistral cv-files.cc;
 * see ../reference/MISTRAL_LICENSE. This is analysis tooling, not VIDEOREF firmware. */
#include <stdint.h>
#include <stddef.h>
static int nib(const uint8_t *s,size_t len,size_t *n,unsigned *v) {
 if (*n/2>=len) return -1;
 *v=(s[*n/2]>>(4*(*n%2)))&15; ++*n; return 0;
}
int cv_decode(const uint8_t *s,size_t len,uint8_t *d,size_t size,size_t *consumed) {
 size_t n=0;
 if(size%2) return -2;
 for(size_t i=0;i<size;i+=2) {
  unsigned k,v[4]={0,0,0,0};
  if(nib(s,len,&n,&k)) return -1;
  for(unsigned j=0;j<4;j++) if((k>>j)&1) if(nib(s,len,&n,&v[j])) return -1;
  d[i]=(uint8_t)(v[0]|v[1]<<4); d[i+1]=(uint8_t)(v[2]|v[3]<<4);
 }
 *consumed=n;return 0;
}
