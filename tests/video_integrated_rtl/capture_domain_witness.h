// SPDX-License-Identifier: GPL-3.0-or-later
// TEST-ONLY event accounting for two distinct OSSC pixel-clock domains.
// This does not prove CDC, metastability, vendor RAM timing or hardware PLLs.
#pragma once
#include <cstdint>

namespace neoossc {
class CaptureDomainWitness {
public:
    explicit CaptureDomainWitness(uint64_t warmup_cap_edges)
        : warmup_capture_edges(warmup_cap_edges) {}

    uint64_t capture_edges=0;
    uint64_t output_edges=0;
    uint64_t frontend_de=0;
    uint64_t linebuf_writes=0;
    uint64_t output_de=0;

    // Call ONLY on PCLK_CAP rising edges, AFTER the production RTL eval.
    // Never sample frontend DE or the RAM write strobe on PCLK_OUT.
    void capture_rising(bool frontend_active, bool ram_write) {
        if (capture_edges >= warmup_capture_edges) {
            if (frontend_active) ++frontend_de;
            if (ram_write) ++linebuf_writes;
        }
        ++capture_edges;
    }

    // The output domain may run at a different frequency and/or phase.
    void output_rising(bool output_active) {
        ++output_edges;
        if (output_window_open() && output_active) ++output_de;
    }

    bool output_window_open() const {
        return capture_edges > warmup_capture_edges;
    }

    bool sufficient_capture_traffic(uint64_t min_frontend_de,
                                    uint64_t min_linebuf_writes) const {
        return capture_edges > warmup_capture_edges &&
               frontend_de >= min_frontend_de &&
               linebuf_writes >= min_linebuf_writes;
    }
private:
    uint64_t warmup_capture_edges;
};
}  // namespace neoossc
