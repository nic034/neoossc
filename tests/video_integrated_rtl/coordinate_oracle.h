// SPDX-License-Identifier: GPL-3.0-or-later
// TEST-ONLY spatial checker for stock OSSC 1.12 linebuffer video samples.
// Does not emulate hardware: it only validates emitted coordinates/RGB.
#pragma once
#include <algorithm>
#include <cstdint>
#include <map>
#include <set>
#include <utility>

namespace neoossc {
struct Position { int x=0, y=0; };
inline uint32_t encode_position(unsigned x, unsigned y) {
    return ((x & 255u)<<16) | ((y & 255u)<<8) |
           (((x >> 8)&3u)<<6) | (((y >> 8)&3u)<<4) | ((x ^ y)&15u);
}
inline bool decode_position(uint32_t rgb, Position& p) {
    const unsigned r=(rgb>>16)&255u, g=(rgb>>8)&255u, b=rgb&255u;
    p.x=static_cast<int>(r|(((b>>6)&3u)<<8));
    p.y=static_cast<int>(g|(((b>>4)&3u)<<8));
    return p.x<384 && p.y<264 && ((unsigned(p.x)^unsigned(p.y))&15u)==(b&15u);
}
class SpatialOracle {
public:
    uint64_t samples=0, invalid=0, interior=0;
    uint64_t repeated_source=0, repeated_output=0;
    std::map<unsigned,std::set<uint32_t>> frame_source;
    std::map<unsigned,std::set<uint32_t>> frame_output;
    std::map<unsigned,uint64_t> frame_samples;
    std::map<std::pair<int,int>,uint64_t> deltas;
    std::set<uint32_t> unique_source;
    uint32_t first_invalid_rgb=0;
    // Each source coordinate is encoded into a unique 24-bit RGB value.
    // Output scanconverter x/y are pipeline-matched to RGB and DE.
    void observe(uint32_t rgb, unsigned ox, unsigned oy, unsigned frame=0) {
        ++samples;
        ++frame_samples[frame];
        Position src;
        if (ox>=320 || oy>=224 || !decode_position(rgb,src)) {
            if (!invalid) first_invalid_rgb=rgb;
            ++invalid;
            return;
        }
        const uint32_t src_idx=uint32_t(src.y)*384u+uint32_t(src.x);
        const uint32_t out_idx=oy*320u+ox;
        unique_source.insert(src_idx);
        if (!frame_source[frame].insert(src_idx).second) ++repeated_source;
        if (!frame_output[frame].insert(out_idx).second) ++repeated_output;
        // Exclude edges; pipeline FIFOs and frame wrapping still need vendor
        // timing validation. The remaining pixels must have one translation.
        if (ox>=16 && ox<304 && oy>=4 && oy<220) {
            ++interior;
            ++deltas[{src.x-static_cast<int>(ox),src.y-static_cast<int>(oy)}];
        }
    }
    uint64_t dominant_count() const {
        uint64_t best=0;
        for(const auto& kv:deltas)best=std::max(best,kv.second);
        return best;
    }
    std::pair<int,int> dominant_offset() const {
        auto best=std::pair<int,int>{0,0};
        uint64_t count=0;
        for(const auto& kv:deltas)if(kv.second>count) {count=kv.second;best=kv.first;}
        return best;
    }
    bool pass(uint64_t expected_active, uint64_t min_unique=50000,
              unsigned expected_frames=1) const {
        if (expected_frames==0 || expected_active%expected_frames ||
            samples!=expected_active || invalid || interior<30000 ||
            unique_source.size()<min_unique || repeated_source || repeated_output ||
            frame_samples.size()!=expected_frames) return false;
        for (unsigned frame=0;frame<expected_frames;++frame) {
            const auto n=frame_samples.find(frame);
            const auto positions=frame_output.find(frame);
            if (n==frame_samples.end() || positions==frame_output.end() ||
                n->second!=expected_active/expected_frames ||
                positions->second.size()!=n->second) return false;
        }
        // Do not preselect a made-up RGB-to-output phase (e.g. 56/24).
        // The true original RTL must establish its own stable phase; it is
        // reported as observed evidence, not claimed as stock timing truth.
        // EXACT x/y agreement on every interior pixel; never forgive one
        // broken pixel with a 0.5% tolerance.
        return dominant_count()==interior;
    }
};
} // namespace neoossc
