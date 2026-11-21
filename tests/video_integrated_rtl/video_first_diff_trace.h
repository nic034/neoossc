// SPDX-License-Identifier: GPL-3.0-or-later
// Bounded digital diagnostic for the exact stock OSSC 1.12 RTL driver.
// This observer does NOT simulate RTL and does NOT qualify PLL/ADC/HDMI.
#pragma once
#include "coordinate_oracle.h"
#include <cstddef>
#include <cstdint>
#include <iomanip>
#include <ostream>

namespace neoossc {
class VideoFirstDiffTrace {
public:
    explicit VideoFirstDiffTrace(std::ostream& sink, unsigned per_kind=12)
        : os_(sink), limit_(per_kind) {
        os_ << "kind,tick,x,y,rgb24,hs,vs,de,ram_write,detail\n";
    }
    void capture(uint64_t tick,unsigned x,unsigned y,uint32_t rgb,
                 bool hs,bool vs,bool frontend_de,bool ram_write) {
        ++cap_edges;
        if(cap_examples_ < limit_) {
            row("CAP_SAMPLE",tick,x,y,rgb,hs,vs,frontend_de,ram_write,0);
            ++cap_examples_;
        }
        if(have_cap_ && hs!=cap_hs_) {
            ++cap_hs_changes;
            if(cap_sync_logs_ < limit_) {
                row("CAP_HS_EDGE",tick,x,y,rgb,hs,vs,frontend_de,ram_write,0);
                ++cap_sync_logs_;
            }
        }
        if(have_cap_ && vs!=cap_vs_) {
            ++cap_vs_changes;
            if(cap_sync_logs_ < limit_) {
                row("CAP_VS_EDGE",tick,x,y,rgb,hs,vs,frontend_de,ram_write,0);
                ++cap_sync_logs_;
            }
        }
        cap_hs_=hs;cap_vs_=vs;have_cap_=true;
        if(frontend_de)++frontend_de_count;
        if(ram_write) {
            ++ram_writes;
            if(ram_logs_ < limit_) {
                row("RAM_WRITE_CAP",tick,x,y,rgb,hs,vs,frontend_de,true,0);
                ++ram_logs_;
            }
        }
    }
    void output(uint64_t tick,unsigned x,unsigned y,uint32_t rgb,
                bool hs,bool vs,bool de) {
        ++out_edges;
        if(have_out_ && hs!=out_hs_) {
            ++out_hs_changes;
            if(out_sync_logs_ < limit_) {
                row("OUT_HS_EDGE",tick,x,y,rgb,hs,vs,de,false,0);
                ++out_sync_logs_;
            }
        }
        if(have_out_ && vs!=out_vs_) {
            ++out_vs_changes;
            if(out_sync_logs_ < limit_) {
                row("OUT_VS_EDGE",tick,x,y,rgb,hs,vs,de,false,0);
                ++out_sync_logs_;
            }
        }
        out_hs_=hs;out_vs_=vs;have_out_=true;
        if(!de)return;
        ++active_pixels;
        if(out_examples_<limit_) {
            row("OUT_ACTIVE",tick,x,y,rgb,hs,vs,de,false,0);
            ++out_examples_;
        }
        if(x>=320 || y>=224) {
            ++out_xy_bounds;
            anomaly("OUT_XY_BOUNDS",tick,x,y,rgb,hs,vs,de,0);
        }
        Position p;
        if(!decode_position(rgb,p)) {
            ++rgb_undecodable;
            // Candidate mismatch: OSSC transformations may legitimately alter RGB.
            anomaly("RGB_UNDECODABLE_CANDIDATE",tick,x,y,rgb,hs,vs,de,0);
        } else if(x>=16 && x<304 && y>=4 && y<220) {
            const int dx=p.x-static_cast<int>(x);
            const int dy=p.y-static_cast<int>(y);
            if(!have_phase_) {phase_dx=dx;phase_dy=dy;have_phase_=true;}
            else if(dx!=phase_dx || dy!=phase_dy) {
                ++rgb_phase_changes;
                anomaly("RGB_PHASE_CHANGE_CANDIDATE",tick,x,y,rgb,hs,vs,de,
                        (dx-phase_dx)*4096+(dy-phase_dy));
            }
        }
        if(x==0 && y==0)raster_started_=true;
        if(raster_started_) {
            if(have_prev_xy_) {
                const unsigned nx=prev_x_==319?0:prev_x_+1;
                const unsigned ny=prev_x_==319?prev_y_+1:prev_y_;
                const unsigned next_y=ny==224?0:ny;
                if(x!=nx || y!=next_y) {
                    ++xy_order_errors;
                    anomaly("OUT_XY_JUMP",tick,x,y,rgb,hs,vs,de,0);
                }
            }
            prev_x_=x;prev_y_=y;have_prev_xy_=true;
        }
    }
    void finish(bool rtl_test_pass) {
        os_ << "# summary,rtl_test_pass=" << (rtl_test_pass?1:0)
            << ",cap_edges="<<cap_edges << ",out_edges="<<out_edges
            << ",frontend_de="<<frontend_de_count << ",ram_writes="<<ram_writes
            << ",active_pixels="<<active_pixels
            << ",cap_hs_edges="<<cap_hs_changes << ",cap_vs_edges="<<cap_vs_changes
            << ",out_hs_edges="<<out_hs_changes << ",out_vs_edges="<<out_vs_changes
            << ",xy_bounds="<<out_xy_bounds << ",xy_jumps="<<xy_order_errors
            << ",rgb_undecodable_candidates="<<rgb_undecodable
            << ",rgb_phase_change_candidates="<<rgb_phase_changes
            << ",phase_learned="<<(have_phase_?1:0)
            << ",phase_dx="<<phase_dx << ",phase_dy="<<phase_dy
            << ",vendor_ram_qualified=0,real_tmds_qualified=0\n";
    }
    uint64_t cap_edges=0,out_edges=0,frontend_de_count=0,ram_writes=0,active_pixels=0;
    uint64_t cap_hs_changes=0,cap_vs_changes=0,out_hs_changes=0,out_vs_changes=0;
    uint64_t out_xy_bounds=0,xy_order_errors=0,rgb_undecodable=0,rgb_phase_changes=0;
    int phase_dx=0,phase_dy=0;
private:
    void row(const char* kind,uint64_t tick,unsigned x,unsigned y,uint32_t rgb,
             bool hs,bool vs,bool de,bool ram,int detail) {
        os_ << kind << ',' << tick << ',' << x << ',' << y
            << ",0x" << std::hex << std::setfill('0') << std::setw(6)
            << (rgb&0xffffffu) << std::dec << std::setfill(' ')
            << ',' << (hs?1:0) << ',' << (vs?1:0)
            << ',' << (de?1:0) << ',' << (ram?1:0) << ',' << detail << '\n';
    }
    void anomaly(const char* kind,uint64_t tick,unsigned x,unsigned y,uint32_t rgb,
                 bool hs,bool vs,bool de,int detail) {
        if(anomaly_logs_<limit_) {
            row(kind,tick,x,y,rgb,hs,vs,de,false,detail);
            ++anomaly_logs_;
        }
    }
    std::ostream& os_;
    unsigned limit_=0,cap_examples_=0,out_examples_=0,cap_sync_logs_=0,out_sync_logs_=0;
    unsigned ram_logs_=0,anomaly_logs_=0;
    bool have_cap_=false,cap_hs_=false,cap_vs_=false;
    bool have_out_=false,out_hs_=false,out_vs_=false;
    bool raster_started_=false,have_prev_xy_=false,have_phase_=false;
    unsigned prev_x_=0,prev_y_=0;
};
} // namespace neoossc
