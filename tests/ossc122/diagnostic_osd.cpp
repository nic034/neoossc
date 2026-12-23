// Exercise the real OSSC OSD graphic generator with tiles captured from the running controller.
#include "Vosd_generator_top.h"
#include "verilated.h"
#include <cstdint>
#include <fstream>
#include <stdexcept>

namespace {
void cpu_edge(Vosd_generator_top& d) {
    d.clk_i = 0; d.eval();
    d.clk_i = 1; d.eval();
}

void write(Vosd_generator_top& d, uint32_t addr, uint32_t data) {
    d.avalon_s_address = addr; d.avalon_s_writedata = data;
    d.avalon_s_byteenable = 15;
    d.avalon_s_chipselect = d.avalon_s_write = 1;
    cpu_edge(d);
    d.avalon_s_chipselect = d.avalon_s_write = 0;
    cpu_edge(d);
}
}
int main(int argc, char** argv) {
    if (argc < 8 || argc > 11) return 2;
    const bool split = argc >= 9;
    Verilated::commandArgs(argc, argv);
    std::ifstream tiles(argv[1]);
    std::ofstream out(argv[2], std::ios::binary);
    Vosd_generator_top d;
    d.rst_i = 1; cpu_edge(d); d.rst_i = 0;
    for (unsigned row = 0; row < std::stoul(argv[6]); ++row) {
        for (unsigned col = 0; col < (split ? 32u : 16u); col += 4) {
            uint32_t word = 0;
            for (unsigned lane = 0; lane < 4; ++lane) {
                unsigned glyph = 0;
                if (!(tiles >> glyph))
                    throw std::runtime_error("Missing tile");
                word |= glyph << (8 * lane);
            }
            write(d, row * 8 + col / 4, word);
        }
    }
    const uint32_t mask = split ? std::stoul(argv[8]) : (1u << std::stoul(argv[6])) - 1;
    write(d, 0xf1, mask);
    write(d, 0xf2, split ? mask : 0);
    unsigned colors = 0;
    if (argc>=10 && mask) tiles >> colors;
    write(d, 0xf3, colors);
    write(d, 0xf0, std::stoul(argv[3]));
    if (argc >= 10) write(d, 0xf4, std::stoul(argv[9]));
    if (argc == 11) write(d, 0xf5, std::stoul(argv[10]));
    const unsigned width = std::stoul(argv[4]);
    const unsigned height = std::stoul(argv[5]);
    out << "P5\n" << width << " " << height << "\n255\n";
    for (unsigned y = 0; y < height; ++y) {
        for (unsigned x = 0; x < width; ++x) {
            d.xpos = x; d.ypos = y;
            d.vclk = 0; d.eval();
            d.vclk = 1; d.eval();
            if (argc>=10) out.put(d.osd_enable ? d.osd_color : 26);
            else out.put(d.osd_enable ? (d.osd_color == 7 ? 255 : 0) : 26);
        }
    }
    return !out;
}
