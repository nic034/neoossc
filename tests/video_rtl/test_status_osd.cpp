// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vosd_generator_top.h"
#include "verilated.h"
#include <array>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace {
constexpr uint32_t enabled = 1u | (3u << 5) | (3u << 8);
constexpr uint32_t black_status = 1u << 24;

void pulse_cpu(Vosd_generator_top& osd)
{
    osd.clk_i = 0;
    osd.eval();
    osd.clk_i = 1;
    osd.eval();
}

void write(Vosd_generator_top& osd, uint32_t address, uint32_t word)
{
    osd.avalon_s_address = address;
    osd.avalon_s_writedata = word;
    osd.avalon_s_byteenable = 15;
    osd.avalon_s_chipselect = osd.avalon_s_write = 1;
    pulse_cpu(osd);
    osd.avalon_s_chipselect = osd.avalon_s_write = 0;
    pulse_cpu(osd);
}

std::array<unsigned, 8> render(Vosd_generator_top& osd, bool opaque)
{
    std::array<unsigned, 8> colors{};
    for (unsigned y = 0; y < 80; ++y) {
        for (unsigned x = 0; x < 200; ++x) {
            osd.xpos = x;
            osd.ypos = y;
            osd.vclk = 0;
            osd.eval();
            osd.vclk = 1;
            osd.eval();
            if (osd.osd_enable)
                ++colors[osd.osd_color];
            // Sample inside the panel, away from pipeline and border edges.
            else if (opaque && x >= 45 && x < 145 && y >= 24 && y < 48)
                throw std::runtime_error("hole inside opaque status panel at " +
                                         std::to_string(x) + "," + std::to_string(y));
        }
    }
    return colors;
}

void check_diagnostic_tiles(Vosd_generator_top& osd)
{
    for (unsigned tile = 0; tile < 16; tile += 4) {
        uint32_t word = 0;
        for (unsigned lane = 0; lane < 4; ++lane)
            word |= (tile + lane) << (lane * 8);
        write(osd, tile / 4, word);
    }
    write(osd, 0xf1, 1);
    write(osd, 0xf2, 0);
    // Tiles override the highlighted row, like the production QR view.
    write(osd, 0xf3, 1);
    write(osd, 0xf0, enabled | (1u << 25) | (1u << 11) | (1u << 13) | 4u);

    constexpr unsigned scale = 2, origin = 24 * scale, latency = 6;
    for (unsigned y = 0; y < 72; ++y) {
        for (unsigned x = 0; x < 320; ++x) {
            osd.xpos = x;
            osd.ypos = y;
            osd.vclk = 0;
            osd.eval();
            osd.vclk = 1;
            osd.eval();
            if (x < origin + latency || x >= origin + latency + 128*scale ||
                y < origin || y >= origin + 8*scale)
                continue;

            const unsigned px = (x - origin - latency) / scale;
            const unsigned py = (y - origin) / scale;
            const unsigned bit = 2 * (py / 4) + (px % 8) / 4;
            const unsigned expected_color = ((px / 8) & (1u << bit)) ? 7 : 0;
            if (!osd.osd_enable || osd.osd_color != expected_color)
                throw std::runtime_error("diagnostic tile mismatch at " +
                                         std::to_string(px) + "," + std::to_string(py));
        }
    }
}
}

int main(int argc, char** argv)
{
    Verilated::commandArgs(argc, argv);
    Vosd_generator_top osd;
    osd.rst_i = 1;
    pulse_cpu(osd);
    osd.rst_i = 0;
    constexpr std::array<std::string_view, 3> labels{
        "AV1 RGBS 264-p  ", "15.72kHz 59.59Hz", "AES WIDE SYNC*  "
    };
    for (unsigned row = 0; row < labels.size(); ++row) {
        for (unsigned column = 0; column < 16; column += 4) {
            uint32_t word = 0;
            for (unsigned lane = 0; lane < 4; ++lane)
                word |= uint32_t(labels[row][column + lane]) << (8 * lane);
            write(osd, row * 8 + column / 4, word);
        }
    }
    write(osd, 0xf1, 7);
    write(osd, 0xf2, 0);
    write(osd, 0xf3, 7);
    write(osd, 0xf0, enabled | black_status | (2u << 18) | (1u << 15) | 2u);
    auto colors = render(osd, true);
    if (colors[0] < 2000 || colors[7] < 200 || colors[1] || colors[2])
        throw std::runtime_error("status OSD is not black with white glyphs");

    write(osd, 0xf0, enabled | black_status | (2u << 18) | (1u << 15) | 4u);
    colors = render(osd, false);
    if (colors[0] || colors[1] < 2000 || colors[2] < 200)
        throw std::runtime_error("menu lost its palette");
    std::cout << "PASS OSD status block is opaque black with white text, menu palette preserved\n";

    check_diagnostic_tiles(osd);
    std::cout << "PASS diagnostic tile masks and black-and-white palette\n";

    write(osd, 0xf0, 0);
    write(osd, 0xf6, 0x80000000u | (1u << 23) | (10u << 12) | 10u);
    render(osd, false);  // commit the icon position on a frame boundary
    colors = render(osd, false);
    if (colors[0] < 20 || colors[7] < 20 || colors[3] < 10)
        throw std::runtime_error("Delta Island saver icon missing or wrong colors");
    write(osd, 0xf6, 0);
    render(osd, false);
    colors = render(osd, false);
    for (unsigned count : colors)
        if (count) throw std::runtime_error("Delta Island saver icon did not stop");
    std::cout << "PASS Delta Island saver icon and immediate removal\n";
}
