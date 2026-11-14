#include "cyclonev.h"
#include <cstdio>
int main() {
 auto m=mistral::CycloneV::get_model("5CEBA7F23C7");
 if(!m) return 2;
 auto ri=m->rc2ri(m->ri2rc(0));
 auto p=m->rnode_to_pnode(ri);
 printf("ri=%u rnode=%s pnode=%s reverse_ri=%u\n",ri,m->ri2rc(ri).to_string().c_str(),p.to_string().c_str(),m->pnode_to_rnode(p));
 delete m;
}
