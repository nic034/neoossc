// SPDX-License-Identifier: GPL-3.0-or-later
// TEST-ONLY observer: delimit COMPLETE output frames from stock scanconverter
// RGB/DE/X/Y. No assumption about input-frame or PLL phase.
#pragma once
#include "coordinate_oracle.h"
#include <cstdint>

namespace neoossc {
class OutputFrameCapture {
public:
    static constexpr unsigned W=320, H=224;
    static constexpr unsigned PIXELS=W*H;
    explicit OutputFrameCapture(unsigned wanted=3) : target_frames(wanted) {}

    SpatialOracle oracle;
    unsigned target_frames=3, complete_frames=0;
    uint64_t ignored_prefix=0, unexpected_active=0, out_of_order=0;
    uint64_t vs_falling_edges=0;

    void observe(bool de, unsigned x, unsigned y, uint32_t rgb, bool vs=true) {
        if (vs_prev && !vs) ++vs_falling_edges;
        vs_prev=vs;
        if (!de || complete_frames>=target_frames) return;
        if (!recording) {
            if (x!=0 || y!=0) {
                // Ignore the partial output frame before the FIRST complete
                // active image; after that, stray active pixels are errors.
                if (complete_frames==0) ++ignored_prefix;
                else ++unexpected_active;
                return;
            }
            recording=true;
            pixel_index=0;
        }
        const unsigned expected_x=pixel_index%W;
        const unsigned expected_y=pixel_index/W;
        if (x!=expected_x || y!=expected_y) ++out_of_order;
        oracle.observe(rgb,x,y,complete_frames);
        ++pixel_index;
        if (pixel_index==PIXELS) {
            recording=false;
            ++complete_frames;
        }
    }

    bool pass() const {
        if (recording || target_frames==0 || complete_frames!=target_frames ||
            unexpected_active!=0 || out_of_order!=0) return false;
        return oracle.pass(uint64_t(target_frames)*PIXELS,50000,target_frames);
    }
private:
    bool recording=false, vs_prev=true;
    unsigned pixel_index=0;
};
}  // namespace neoossc
