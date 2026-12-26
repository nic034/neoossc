// SPDX-License-Identifier: GPL-3.0-or-later
// Drive the synthesized-source RTL from the actual controller polling logic.
// The ADC, time and the PIO/SC bus are models. No writes to any hardware.
#include "Vneo_tune.h"
#include "../../software/sys_controller/inc/neo_tune.h"
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <algorithm>
#include <fstream>
#include <string>
#include <iterator>
using std::vector;
#define CHECK(v) do { if(!(v)) {fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#v);exit(1);} } while(0)
static Vneo_tune d;
static unsigned ticks, cycles, tune_adc, frames, rng=4321;
static uint32_t sys_ctrl=2;
static bool adc_error;
static unsigned phase_writes;
static uint8_t tune_report;
const int num_video_modes_plm=2;
enum {AV1_RGBs, AV3_RGBs, VIDGEN_OFF=2, TVP_HPLLPHASE=4};
struct { unsigned sync_active, progressive; int id; unsigned avinput,pcnt_field,totlines; } cm;
struct { struct { unsigned h_active,v_active,h_total; } timings; unsigned sampler_phase; } vmode_in,video_modes_plm[2];
struct { unsigned h_skip; } vm_conf;
struct fe_status_reg {
    uint32_t data;
    unsigned sync_active=(data>>12)&1, interlace_flag=(data>>11)&1,vtotal=data&2047;
};
static void gap(int count);
struct Device {
    struct { uint32_t data; } fe_status;
    struct { unsigned pcnt_field; } fe_status2;
    struct Read { operator uint32_t() const { gap(3);return d.result; } } rgb_meter;
} dev,*sc=&dev;
static unsigned alt_timestamp_freq(){return 1000;}
static unsigned alt_timestamp(){return ticks;}
static unsigned tvp_readreg(int){return (tune_adc^adc_error)<<3;}
static void set_sampler_phase(unsigned p,int){++phase_writes;tune_adc=p;vmode_in.sampler_phase=p;}
static void pio(uint32_t v){d.tap=(v>>25)&3;d.index=(v>>27)&7; d.request=(v>>30)&1; d.enable=v>>31; d.eval();}
#define IOWR_ALTERA_AVALON_PIO_DATA(base,v) pio(v)
#include "../../software/sys_controller/inc/neo_tune_io.h"

static unsigned width,height,lines_in;
static vector<unsigned char> img; // RGB24, including expanded monochrome fixtures
static constexpr unsigned frame_bytes=320*224*3;
static int pixel(int frame,unsigned y,int x,int c) {
    return img[frame*frame_bytes+((y%224)*320+(x+320)%320)*3+c];
}
// Independent reference. The RTL uses pipelined 9-bit signed differences.
static void reference(uint32_t *ref,unsigned x,int prev[3]){
    int rgb[]={d.red,d.green,d.blue};
    unsigned contrast=0;
    for(int c=0;c<3;c++){contrast+=abs(rgb[c]-prev[c]);prev[c]=rgb[c];}
    unsigned q=contrast/64;
    if(x)ref[(x>=width/2?4:0)+x%4]+=q*q;
}
static uint32_t observed[8];
static unsigned rnd(){rng=rng*1664525u+1013904223u;return rng>>8;}
static void clock_pixel() {
    d.cap_clk=0; d.eval();
    if (++cycles%3) d.cpu_clk=!d.cpu_clk;
    d.cap_clk=1; d.eval();
}
static void gap(int count) {d.valid=0; while(count--) clock_pixel();}
enum Fault { NORMAL, FLAT, MOTION, LOSS, HOLE, TIMEOUT, CANCEL, ADC, CHANGE, CONST, LIVE, SOURCE, JITTER, FLICKER, DRIFT };

static bool precise;
static unsigned distance32(int a,int b) {return std::min((a-b)&31,(b-a)&31);}
static void measure(unsigned optimum, unsigned noise, Fault f, unsigned step) {
    ++frames;
    uint32_t ref[8]={};
    int phase=vmode_in.sampler_phase;
    int offset=((phase-(int)optimum+16)&31)-16;
    int base=f==LIVE ? (step*3)%(img.size()/frame_bytes) : 0;
    if (precise) gap((lines_in-height)*(width==384?512:384)*4);
    for (unsigned y=0;y<height;y++) {
        int prev[3]={};
        int shift=(f==MOTION && step>=8)? 11:0;
        int jitter=f==JITTER ? (int)(rnd()%3)-1:0;
        int a=f==CONST?0:std::clamp(abs(offset+jitter),0,16);
        for(unsigned x=0;x<width;x++) {
            if(f==HOLE && x==10 && y==40) continue;
            int off=f==DRIFT ? ((offset+int(x)*32/int(width)+48)&31)-16 : offset;
            int blur=f==DRIFT ? abs(off) : a;
            auto channel=[&](int c) {
                int pix=((32-blur)*pixel(base,y,x+shift,c)+blur*pixel(base,y,int(x)+shift+(off<0?-1:1),c)+16)/32;
                if(f==FLICKER && (step&1)) pix/=2;
                if(f==FLAT) pix=128;
                if(noise) pix+=int(rnd()%(2*noise+1))-int(noise);
                return std::clamp(pix,0,255);
            };
            d.red=channel(0);d.green=channel(1);d.blue=channel(2);
            reference(ref,x,prev);
            if(f==SOURCE && y==20 && x==5) d.source_ok=0;
            d.valid=1;d.x=x;d.y=y;clock_pixel();
            if(precise) gap(3);
            else if(step==0 && x%4==0) gap(2);
        }
        gap(precise ? ((width==384?512:384)-width)*4 : 5);
    }
    gap(16);
    if(f==HOLE || f==SOURCE){CHECK(d.result&NT_ERROR);return;}
    CHECK((d.result&0x70000000)==(NT_ARM|NT_READY));
    for(unsigned i=0;i<8;i++){
        d.index=i;gap(16); observed[i]=d.result&0x3fffff; CHECK(observed[i]==ref[i]);
    }
    d.index=0;gap(16);
}
static int trial(unsigned start,unsigned target,unsigned noise,Fault f,
                 unsigned w=320,unsigned h=224,unsigned lines=264) {
    width=w;height=h;lines_in=lines;
    d.reset_n=0;d.meter=0x81726435;pio(2);gap(6);d.reset_n=1;
    d.source_ok=1; d.width=w;d.height=h;gap(16);
    CHECK(d.result==d.meter);
    unsigned field=lines*1728;
    cm={1,1,0,AV1_RGBs,field,lines};dev.fe_status.data=4096+lines;
    dev.fe_status2.pcnt_field=field;
    vmode_in.timings={w,h,w==384?512u:384u};
    video_modes_plm[0].sampler_phase=start;
    set_sampler_phase(start,1); adc_error=false;
    ticks=0xffffff80; // Exercise timestamp wrap during every scan.
    unsigned writes=phase_writes;
    int result=neo_tune_begin();
    if(result!=NT_MORE) return result;
    CHECK(!tune_timer_restart(0x80000010u));
    for(unsigned i=0; i<200 && !result; ++i) {
        gap(16); ticks+=10;
        bool fault=search.step==2;
        if(fault && f==LOSS) dev.fe_status.data=0;
        if(fault && f==CHANGE) dev.fe_status2.pcnt_field+=field/10;
        adc_error=fault && f==ADC;
        unsigned p=0,phase=0;
        result=neo_tune_poll(fault && f==CANCEL,&p,&phase);
        if (d.request && !result && !(fault && f==TIMEOUT)) {
            gap(12); measure(target,noise,f,search.step);ticks+=lines>300?20:17;
        }
    }
    gap(20);
    CHECK(result && sys_ctrl==2 && d.result==d.meter);
    CHECK(tune_timer_restart(0x80000010u) && !tune_timer_restart(0x7fffffffu));
    if (f==FLAT) CHECK(phase_writes==writes);
    if (f==TIMEOUT) CHECK(phase_writes-writes==3); // Two steps, then restore.
    if (result==NT_APPLY || result==NT_KEEP) CHECK(phase_writes-writes<=23);
    CHECK(video_modes_plm[0].sampler_phase==vmode_in.sampler_phase);
    if(result!=NT_APPLY) CHECK(vmode_in.sampler_phase==start);
    return result;
}
// Feed four raw ADC clocks per pixel. The video sample stays fixed. At each
// clock the synthetic edge is a linear mixture of the nearest source pixels.
static void passive_frame(int offset, Fault f, unsigned step) {
    unsigned base=f==LIVE ? (step*3)%(img.size()/frame_bytes) : 0;
    uint32_t ref[8]={};
    for (unsigned y=0;y<height;y++) {
        int prev[3]={};
        for(unsigned x=0;x<width;x++) {
            int first=(vm_conf.h_skip==1 && d.tap==2)?0:-1;
            for(int t=first;t<first+int(vm_conf.h_skip)+1;t++) {
                int pos=offset+t*(32/int(vm_conf.h_skip+1));
                int left=(pos+64)/32-2, frac=(pos+64)%32;
                auto channel=[&](int c){
                    int v=((32-frac)*pixel(base,y,int(x)+left,c)+frac*pixel(base,y,int(x)+left+1,c)+16)/32;
                    if(f==FLAT) v=75;
                    if(f==FLICKER && (step&1)) v/=2;
                    if(f==CONST) v=pixel(base,y,x,c);
                    return v;
                };
                d.red=channel(0);d.green=channel(1);d.blue=channel(2);
                if(t==(d.tap==1?-1:d.tap==2?1:0)) reference(ref,x,prev);
                d.valid=t==0;d.x=x;d.y=y;clock_pixel();
            }
        }
        gap(9);
    }
    gap(16);
    CHECK((d.result&0x70000000)==(NT_ARM|NT_READY));
    for(unsigned i=0;i<8;i++){
        d.index=i;gap(16);CHECK((d.result&0x3fffff)==ref[i]);
    }
    d.index=0;gap(16);
}

static unsigned passive(int offset, Fault f, unsigned w=320, unsigned lines=264, unsigned skip=3) {
    width=w; height=lines==312?288:224;
    d.reset_n=0;d.meter=0x81726435;pio(2);gap(6);d.reset_n=1;
    d.source_ok=1;d.width=width;d.height=height;gap(16);
    cm={1,1,0,AV1_RGBs,lines*1728,lines};dev.fe_status.data=4096+lines;
    dev.fe_status2.pcnt_field=cm.pcnt_field;
    vmode_in.timings={width,height,384};vm_conf.h_skip=skip;
    video_modes_plm[0].sampler_phase=19;
    set_sampler_phase(19,1);adc_error=false;
    unsigned writes=phase_writes;
    ticks=0xffffff80;
    phase_begin();
    CHECK(tune_timer_restart(0x80000010u)==(phase_state!=PC_BUSY));
    for(unsigned i=0;i<90 && phase_state==PC_BUSY;++i){
        gap(16); ticks+=10;
        if(i==11 && f==LOSS) dev.fe_status.data=0;
        if(i==11 && f==CHANGE) dev.fe_status2.pcnt_field/=2;
        if(f==ADC) adc_error=true;
        phase_poll(i==11 && f==CANCEL);
        if(d.request && f!=TIMEOUT) {
            CHECK(d.tap==phase_taps[phase_step]);
            gap(12); passive_frame(offset,f,phase_step);ticks+=20;
        }
    }
    gap(16);
    CHECK(phase_state!=PC_BUSY && phase_writes==writes && sys_ctrl==2 && d.result==d.meter);
    CHECK(vmode_in.sampler_phase==19 && video_modes_plm[0].sampler_phase==19);
    return phase_state;
}

// Feed two halves of a static scene in the physical capture order.
// Keep these independent of the waveform fixture below.
static unsigned confidence(unsigned skip, unsigned early, unsigned late,
                           unsigned mid=4000, unsigned end=4000, unsigned right=4000) {
    phase_step=0;
    tune_skip=skip;
    unsigned left[]={4000,early,late,mid,late,early,end};
    unsigned result=PC_BUSY;
    for (unsigned i=0; i<7 && result==PC_BUSY; ++i) {
        uint32_t bins[8]={left[i],0,0,0,phase_taps[i]?left[i]:right,0,0,0};
        result=phase_sample(bins);
    }
    return result;
}

static void test_confidence() {
    CHECK(confidence(1,3000,3000)==PC_LIMITED);
    CHECK(confidence(1,4600,4600)==PC_TRY);
    CHECK(confidence(1,4600,4300)==PC_UNSURE); // Inconsistent duplicate phase
    CHECK(confidence(1,4600,4000)==PC_UNSURE);
    CHECK(confidence(3,3000,3000)==PC_OK);
    CHECK(confidence(3,3000,3400)==PC_UNSURE); // Asymmetric shoulders
    CHECK(confidence(3,3000,3250)==PC_OK);     // Exactly 1/16 apart
    CHECK(confidence(3,4250,4250)==PC_UNSURE); // Strict 1/16 advantage
    CHECK(confidence(3,4260,4260,4030)==PC_UNSURE); // Midpoint veto
    CHECK(confidence(3,3000,3000,4050)==PC_MOVING); // One half changes
    CHECK(confidence(3,3000,3000,4030,3970)==PC_MOVING);
    CHECK(confidence(3,3000,3000,4000,4000,1000)==PC_WEAK);
    CHECK(confidence(3,4600,4600,4000,4000,6000)==PC_RATE);
    puts("PASS passive half-frame agreement, 2x ambiguity and threshold boundaries");
}

static void test_passive() {
    test_confidence();
    unsigned counts[PC_LIMITED+1]={};
    for (int i=-16;i<16;++i) {
        unsigned result=passive(i,NORMAL);
        printf("phase offset=%d status=%u\n",i,result);
        CHECK(result!=PC_OK || abs(i)<=1);
        CHECK(result!=PC_TRY || abs(i)>3);
        ++counts[result];
    }
    CHECK(counts[PC_OK] && counts[PC_TRY]);
    printf("passive ok=%u try=%u unsure=%u\n",counts[PC_OK],counts[PC_TRY],counts[PC_UNSURE]);
    CHECK(passive(0,NORMAL,384,262)==PC_OK);
    CHECK(passive(0,NORMAL,320,312)==PC_OK);
    for (int i=-16;i<16;++i) {
        unsigned result=passive(i,NORMAL,320,264,1);
        CHECK(result!=PC_OK && (result!=PC_TRY || abs(i)>7));
        if (!i) CHECK(result==PC_LIMITED);
    }
    CHECK(passive(15,NORMAL,320,264,1)==PC_TRY);
    CHECK(passive(0,NORMAL,320,264,0)==PC_NA);
    CHECK(passive(0,FLAT)==PC_WEAK);
    CHECK(passive(0,CONST)==PC_UNSURE);
    CHECK(passive(0,FLICKER)==PC_MOVING);
    CHECK(passive(0,LOSS)==PC_IDLE);
    CHECK(passive(0,CHANGE)==PC_IDLE);
    CHECK(passive(0,CANCEL)==PC_IDLE);
    CHECK(passive(0,TIMEOUT)==PC_NA);
    CHECK(passive(0,ADC)==PC_NA);
    CHECK(passive(0,NORMAL,640)==PC_NA);
    vm_conf.h_skip=0;
}

int main(int argc,char**argv){
    CHECK(argc>=2);
    std::ifstream input(argv[1],std::ios::binary);
    img.assign(std::istreambuf_iterator<char>(input),{});
    if (std::string(argv[1]).find(".rgb")==std::string::npos) {
        vector<unsigned char> mono;mono.swap(img);
        for(auto c:mono)img.insert(img.end(),3,c);
    }
    CHECK(!img.empty() && img.size()%frame_bytes==0);
    printf("input=%s frames=%zu\n",argv[1],img.size()/frame_bytes);
    bool moving=argc>3 && std::string(argv[2])=="--live";
    if(argc>3 && (std::string(argv[2])=="--replay" || moving)) {
        std::ofstream out(argv[3]);
        d.reset_n=0;gap(16);d.reset_n=1;d.source_ok=1;
        d.width=width=320;d.height=height=224;
        for(unsigned step=0;step<(moving?26u:1u);++step)
        for(unsigned p=0;p<32;p++){
            pio(NT_ENABLE);gap(16);pio(NT_ENABLE|NT_ARM);gap(16);
            set_sampler_phase(p,1);measure(11,0,moving?LIVE:NORMAL,step);
            for(unsigned j=0;j<8;j++) out<<observed[j]<<' ';
            out<<'\n';
        }
        CHECK(out.good());return 0;
    }
    if(argc>2 && std::string(argv[2])=="--colour") {
        auto original=img;
        for(int channel=0;channel<3;channel++) {
            img=original;
            for(size_t i=0;i<img.size();++i) if(i%3!=channel) img[i]=0;
            int r=trial(0,11,0,NORMAL);
            printf("channel=%d result=%d phase=%u\n",channel,r,vmode_in.sampler_phase);
            CHECK(r==NT_APPLY && distance32(vmode_in.sampler_phase,11)<=1);
        }
        img=original;
        for(auto &x:img)x/=32;
        CHECK(trial(6,11,0,NORMAL)==NT_WEAK);
        img=original;
        CHECK(trial(0,11,1,DRIFT)==NT_RATE);
        puts("PASS isolated RGB, dim and drift");
        return 0;
    }
    if(argc>2 && std::string(argv[2])!="--passive" && std::string(argv[2])!="--motion"){
        // A saved phase can be anywhere. Exercise both wrap-around and
        // the uncalibrated 1.22 factory setting used on a fresh board.
        unsigned start=std::string(argv[2])=="--factory"?16:0;
        printf("start=%u\n",start);
        unsigned set=0,keep=0,decline=0,maxerr=0,worse=0;
        for (unsigned k=0;k<32;k++){
            int r=trial(start,k,1,NORMAL);
            unsigned err=distance32(k,vmode_in.sampler_phase);
            if(r==NT_APPLY) ++set;
            else if(r==NT_KEEP) ++keep;
            else ++decline;
            maxerr=std::max(maxerr,err);
            worse+=err>distance32(k,start);
            printf("still target=%02u result=%d phase=%02u error=%u\n",k,r,vmode_in.sampler_phase,err);
        }
        CHECK(worse==0 && maxerr<=2 && decline==0);
        printf("freeze apply=%u keep=%u declined=%u max_error=%u worsened=%u\n",set,keep,decline,maxerr,worse);
        if(img.size()>frame_bytes){
            unsigned count[NT_UNSURE+1]={}, worst=0,unsafe=0;
            for(unsigned k=0;k<32;k++){
                int r=trial(start,k,1,LIVE);
                CHECK(r==NT_APPLY || vmode_in.sampler_phase==start);
                ++count[r];
                unsigned error=distance32(k,vmode_in.sampler_phase);
                if(r==NT_APPLY){
                    worst=std::max(worst,error);
                    unsafe+=error>distance32(k,start);
                }
                printf("live target=%02u result=%d phase=%02u error=%u\n",k,r,vmode_in.sampler_phase,error);
            }
            CHECK(!unsafe && !count[NT_APPLY]);
            printf("motion apply=%u keep=%u weak=%u unstable=%u max_applied_error=%u worsened=%u\n",
                   count[1],count[2],count[3],count[4],worst,unsafe);
        }
        printf("external frames checked=%u\n",frames);return 0;
    }
    if(argc>2 && std::string(argv[2])=="--motion") {
        unsigned counts[PC_LIMITED+1]={};
        for(int i=-16;i<16;++i) {
            unsigned status=passive(i,LIVE);
            ++counts[status];
            CHECK(status!=PC_OK || abs(i)<=3);
            CHECK(status!=PC_TRY || abs(i)>3);
        }
        printf("motion ok=%u try=%u unsure=%u moving=%u weak=%u\n",
               counts[PC_OK],counts[PC_TRY],counts[PC_UNSURE],counts[PC_MOVING],counts[PC_WEAK]);
        return 0;
    }
    if(argc>2 && std::string(argv[2])=="--passive") {
        test_passive();
        printf("motion status=%u\n",passive(0,LIVE));
        return 0;
    }
    test_passive();
    unsigned maxerr=0,applied=0;
    for(unsigned k=0;k<32;k++){
        int r=trial(0,k,1,NORMAL);
        auto err=distance32(k,vmode_in.sampler_phase);
        printf("target=%02u result=%d actual=%02u error=%u\n",k,r,vmode_in.sampler_phase,err);
        maxerr=std::max(maxerr,err);applied+=r==NT_APPLY;
    }
    printf("32 offsets: applied=%u max_error=%u\n",applied,maxerr);
    CHECK(maxerr<=2);
    for(unsigned i=0;i<10;i++){
        int r=trial(0,11,2,JITTER);
        CHECK(r==NT_APPLY && distance32(vmode_in.sampler_phase,11)<=1);
        CHECK(trial(vmode_in.sampler_phase,11,2,JITTER)==NT_KEEP);
    }
    precise=true;
    CHECK(trial(0,13,1,NORMAL,320,224,264)==NT_APPLY);
    CHECK(trial(0,13,1,NORMAL,320,240,312)==NT_APPLY);
    CHECK(trial(0,13,1,NORMAL,384,240,262)==NT_APPLY);
    CHECK(trial(0,13,1,NORMAL,384,288,312)==NT_APPLY);
    precise=false;
    CHECK(trial(0,13,1,NORMAL,640,240,262)==NT_SIGNAL);
    CHECK(trial(0,13,1,NORMAL,320,480,525)==NT_SIGNAL);
    for(auto c:vector<std::pair<Fault,int>>{{FLAT,NT_WEAK},{CONST,NT_UNSURE},{MOTION,NT_MOVING},
        {TIMEOUT,NT_TIMEOUT},{LOSS,NT_SIGNAL},{SOURCE,NT_SIGNAL},{HOLE,NT_SIGNAL},
        {CANCEL,NT_CANCEL},{ADC,NT_ADC},{CHANGE,NT_SIGNAL},{FLICKER,NT_MOVING}}){
        int r=trial(7,15,0,c.first);
        printf("fault=%d expected=%d result=%d\n",int(c.first),c.second,r);
        CHECK(r==c.second);
    }
    int drift=trial(0,11,1,DRIFT);
    CHECK(drift==NT_RATE);
    printf("one pixel/line mismatch result=%d phase=%u\n",drift,vmode_in.sampler_phase);
    printf("PASS %u frame attempts, %u capture cycles, all completed bins compared\n",frames,cycles);
}
