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
    std::map<std::pair<int,int>,uint64_t> deltas;
    std::set<uint32_t> unique_source;
    uint32_t first_invalid_rgb=0;
    // Each source coordinate is encoded into a unique 24-bit RGB value.
    // Output scanconverter x/y are pipeline-matched to RGB and DE.
    void observe(uint32_t rgb, unsigned ox, unsigned oy) {
        ++samples;
        Position src;
        if (ox>=320 || oy>=224 || !decode_position(rgb,src)) {
            if (!invalid) first_invalid_rgb=rgb;
            ++invalid;
            return;
        }
        unique_source.insert(uint32_t(src.y)*384u+uint32_t(src.x));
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
    bool pass(uint64_t expected_active, uint64_t min_unique=50000) const {
        if (samples!=expected_active || invalid || interior<30000 ||
            unique_source.size()<min_unique) return false;
        const auto xy=dominant_offset();
        // A single unknown global phase is acceptable for this TEST ONLY;
        // pixel / line swaps, repeats and image shearing are not.
        if (xy.first<32 || xy.first>80 || xy.second<18 || xy.second>30)
            return false;
        // 99.5% of interior pixels must agree on ONE observed x/y phase.
        return dominant_count()*1000 >= interior*995;
    }
};
} // namespace neoossc
