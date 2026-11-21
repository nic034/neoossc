// SPDX-License-Identifier: GPL-3.0-or-later
// Experimental test of TWO INDEPENDENT digital input clocks, not analog PLL.
// Original OSSC 1.12 tvp7002_frontend / scanconverter / linebuf_top / linebuf
// remain intact. Only altsyncram implementation is TEST-ONLY behavior.
// CAP and OUT rising/falling edges occur at explicit simulated times.
// Opposite-edge coincidences are ordered; coincident rising edges fail. --slip uses unequal frequency for diagnostics.
#include "Vneoossc_rtl_video_link.h"
#include "verilated.h"
#include "output_frame_capture.h"
#include "dual_clock_waveform.h"
#include "capture_domain_witness.h"
#include "capture_input_setup.h"
#include "video_first_diff_trace.h"
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <cerrno>
#include <iostream>
#include <memory>

int main(int argc,char** argv) {
    VerilatedContext context;
    context.commandArgs(argc,argv);
    bool slip=false;
    bool diagnostic=false;
    unsigned phase=100;
    for(int i=1;i<argc;++i) {
        if(std::strcmp(argv[i],"--slip")==0) {
            slip=true;
        } else if(std::strcmp(argv[i],"--diagnostic")==0) {
            diagnostic=true;
        } else if(std::strncmp(argv[i],"--phase-units=",14)==0) {
            errno=0;
            char* end=nullptr;
            const unsigned long value=std::strtoul(argv[i]+14,&end,10);
            if(errno!=0 || end==argv[i]+14 || *end!='\0' ||
               value==0 || value>=neoossc::DualClockWaveform::CAP_PERIOD) {
                std::cerr<<"Invalid output-clock phase; required 1..399\n";
                return 3;
            }
            phase=static_cast<unsigned>(value);
        }
    }
    Vneoossc_rtl_video_link d{&context};
    d.reset_n=1;
    d.clk=0;d.clk_out=0;d.clk_measure=0;d.frame_start=0;
    d.tvp_r=0;d.tvp_g=0;d.tvp_b=0;d.tvp_hs=1;d.tvp_vs=1;
    constexpr uint64_t H=384,V=264,FRAME=H*V;
    constexpr uint64_t WARMUP=4,OUTPUT_WINDOW=5;
    // Independent edges follow the EXACT same scheduler as the native
    // g++ regression; VerilatedContext is advanced at every event.
    constexpr uint64_t cap_limit=(WARMUP+OUTPUT_WINDOW)*FRAME;
    neoossc::CaptureInputSetup input_setup(cap_limit);
    const auto first=input_setup.prime(0);
    d.tvp_r=first.r;d.tvp_g=first.g;d.tvp_b=first.b;
    d.tvp_hs=first.hs;d.tvp_vs=first.vs;
    d.eval();
    neoossc::DualClockWaveform schedule(cap_limit,slip?401:400,phase);
    constexpr uint64_t CAP_PERIOD=neoossc::DualClockWaveform::CAP_PERIOD;
    uint64_t cap_cycles=0,out_cycles=0,cap_falls=0,out_falls=0;
    // Capture-domain DE and write strobes must NEVER be counted on OUT PCLK.
    neoossc::CaptureDomainWitness witness(WARMUP*FRAME);
    neoossc::OutputFrameCapture capture(3);
    if(diagnostic) std::cout << std::unitbuf;
    std::unique_ptr<neoossc::VideoFirstDiffTrace> trace;
    if(diagnostic) trace=std::make_unique<neoossc::VideoFirstDiffTrace>(std::cout,12);
    uint64_t cap_last=0,out_last=0,event_time=0;
    uint64_t coincident_edges=0;
    bool was_cap=false,was_out=false;
    // All pixel stimulus changes occur ONLY at capture edges; all output
    // sampling occurs ONLY at read/output edges. No implicit shared PCLK.
    neoossc::ClockTransition edge;
    while(schedule.next(edge)) {
        if(edge.time_units<event_time) {std::cerr<<"Clock scheduler reversal\n";return 3;}
        context.timeInc(edge.time_units-event_time);
        event_time=edge.time_units;
        if(edge.capture && edge.rising && edge.coincident_rises) ++coincident_edges;
        if(edge.capture) {
            if(edge.rising) {
                // Inputs must have been driven on the PREVIOUS CAP falling
                // edge, not changed coincident with the capture posedge.
                input_setup.capture_rise(cap_cycles,edge.time_units);
                d.clk=1;d.clk_measure=1;d.eval();
                // Only PCLK_CAP rising edges sample input and RAM writes.
                witness.capture_rising(d.fe_de,d.lb_write_event);
                if(trace && cap_cycles>=WARMUP*FRAME) {
                    const uint32_t source_rgb=(uint32_t(d.tvp_r)<<16)|
                                              (uint32_t(d.tvp_g)<<8)|uint32_t(d.tvp_b);
                    trace->capture(edge.time_units,
                                   unsigned(cap_cycles%H),
                                   unsigned((cap_cycles/H)%V),
                                   source_rgb,d.tvp_hs,d.tvp_vs,
                                   d.fe_de,d.lb_write_event);
                }
                if(was_cap && edge.time_units-cap_last!=CAP_PERIOD) {
                    std::cerr<<"Unexpected capture clock period\n";return 3;
                }
                was_cap=true;cap_last=edge.time_units;
                ++cap_cycles;
            } else {
                d.clk=0;d.clk_measure=0;d.eval();
                ++cap_falls;
                if(cap_cycles<cap_limit) {
                    // Drive NEXT pixel / HS / VS 200 simulated ticks before
                    // the next rising edge: real setup time in the digital TB.
                    const auto next=input_setup.prepare_on_fall(cap_cycles,edge.time_units);
                    d.tvp_r=next.r;d.tvp_g=next.g;d.tvp_b=next.b;
                    d.tvp_hs=next.hs;d.tvp_vs=next.vs;
                    d.eval();
                }
            }
        } else {
            if(edge.rising) {
                d.clk_out=1;d.eval();
                witness.output_rising(d.it_de);
                if(witness.output_window_open()) {
                    const uint32_t rgb=(uint32_t(d.it_r)<<16)|
                                       (uint32_t(d.it_g)<<8)|uint32_t(d.it_b);
                    capture.observe(d.it_de,unsigned(d.it_x),unsigned(d.it_y),
                                    rgb,d.it_vs);
                    if(trace) {
                        trace->output(edge.time_units,unsigned(d.it_x),unsigned(d.it_y),
                                      rgb,d.it_hs,d.it_vs,d.it_de);
                    }
                }
                if(was_out && edge.time_units-out_last!=schedule.output_period()) {
                    std::cerr<<"Unexpected output clock period\n";return 3;
                }
                was_out=true;out_last=edge.time_units;
                ++out_cycles;
            } else {
                d.clk_out=0;d.eval();
                ++out_falls;
            }
        }
    }
    const bool pass=coincident_edges==0 && cap_falls==cap_cycles && out_falls==out_cycles &&
        input_setup.sampled()==cap_cycles &&
        input_setup.prepared_updates()+1==cap_cycles &&
        witness.sufficient_capture_traffic(3u*320u*200u,3u*320u*200u) &&
        capture.pass();
    if(trace) trace->finish(pass);
    const auto offset=capture.oracle.dominant_offset();
#ifdef NEOOSSC_STOCK122
    std::cout<<(pass?"STOCK122_TWO_CLOCKS_TEST_PASS":"STOCK122_TWO_CLOCKS_TEST_FAIL")
#else
    std::cout<<(pass?"STOCK112_TWO_CLOCKS_TEST_PASS":"STOCK112_TWO_CLOCKS_TEST_FAIL")
#endif
             <<" capture_cycles="<<cap_cycles
             <<" output_cycles="<<out_cycles
             <<" capture_falling_edges="<<cap_falls
             <<" output_falling_edges="<<out_falls
             <<" input_prepared_at_falling_edges="<<input_setup.prepared_updates()
             <<" input_setup_ticks="<<neoossc::CaptureInputSetup::SETUP_TICKS
             <<" cold_start_unqualified_edges=1"
             <<" high_width_cap_units="<<neoossc::DualClockWaveform::CAP_HIGH
             <<" high_width_out_units="<<schedule.output_high()
             <<" counted_capture_edges="<<witness.capture_edges
             <<" counted_output_edges="<<witness.output_edges
             <<" cap_period_units="<<CAP_PERIOD
             <<" output_period_units="<<schedule.output_period()
             <<" start_phase_units="<<phase
             <<" coincident_edges="<<coincident_edges
             <<" frequency_skew_requested="<<(slip?"yes":"no")
             <<" frontend_de_cap_clock="<<witness.frontend_de
             <<" linebuf_writes_cap_clock="<<witness.linebuf_writes
             <<" output_de_out_clock="<<witness.output_de
             <<" complete_output_frames="<<capture.complete_frames
             <<" valid_pixels="<<capture.oracle.samples
             <<" source_duplicates="<<capture.oracle.repeated_source
             <<" output_duplicates="<<capture.oracle.repeated_output
             <<" frame_order_errors="<<capture.out_of_order
             <<" unexpected_active="<<capture.unexpected_active
             <<" dx="<<offset.first<<" dy="<<offset.second
#ifdef NEOOSSC_STOCK122
             <<" stock_rtl_blobs_verified=true hdl_declarations_normalized=true"
#else
             <<" stock_rtl_files_unchanged=true"
#endif
             <<" intel_ram_vendor=false"
             <<" timing_closure_proven=false"
#ifdef NEOOSSC_STOCK122
             <<" cpu_executed_in_this_test=false NOT_QUALIFIED"<<std::endl;
#else
             <<" fw112_booted=false NOT_QUALIFIED"<<std::endl;
#endif
    return pass?0:2;
}
