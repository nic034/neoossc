// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vossc122_cosim.h"
#include "ossc122_memory.h"

#include <algorithm>
#include <chrono>
#include <fstream>
#include <iterator>
#include <string>
#include <thread>

// Picosecond clock periods rounded to the nearest integer. CAP samples are
// already digital. The output PLL and clock switch are nominal timing models.
constexpr uint64_t cpu_period = 37037;
constexpr uint64_t aes_pixel_period = 165509;
constexpr unsigned aes_width = 384, aes_height = 264;
constexpr uint64_t aes_frame_period = aes_pixel_period * aes_width * aes_height;

struct Clock {
    uint64_t period, next;
    bool high = false;
    void advance() {
        high = !high;
        next += high ? period / 2 : period - period / 2;
    }
};

struct TimestampTimer {
    uint64_t period = 0xffffffff, counter = period, snapshot = counter, start = 0;
    bool running = false;

    uint64_t at(uint64_t cycle) const {
        if (!running) return counter;
        const auto elapsed = cycle - start;
        if (elapsed <= counter || period == UINT64_MAX) return counter - elapsed;
        return period - (elapsed - counter - 1) % (period + 1);
    }
    uint32_t access(uint32_t offset, bool write, uint32_t value, uint64_t cycle) {
        unsigned index = offset / 4;
        if (!write) {
            if (index == 0) return running ? 2 : 0;
            if (index == 1) return 0;
            if (index < 6) return (period >> (16 * (index - 2))) & 0xffff;
            return (snapshot >> (16 * (index - 6))) & 0xffff;
        }
        if (index == 1) {
            if (value == 8) {
                counter = at(cycle);
                running = false;
            } else if (value == 4) {
                start = cycle;
                counter = period;
                running = true;
            } else {
                throw std::runtime_error("Unsupported timer control");
            }
        } else if (index >= 2 && index < 6) {
            const auto shift = 16 * (index - 2);
            period = (period & ~(uint64_t(0xffff) << shift)) | (uint64_t(value & 0xffff) << shift);
            counter = period;
            start = cycle;
        } else if (index >= 6) {
            snapshot = at(cycle);
        }
        return 0;
    }
};

struct Traces {
    std::ofstream edges, transactions, symbols, tvp;
    std::array<int, 5> previous{{-1, -1, -1, -1, -1}};
    unsigned sc_writes = 0, fe_reads = 0, linebuf_writes = 0;
    uint32_t last_ir_read = 0;
    uint64_t active_pixels = 0, av1_pixels = 0, av1_nonzero_pixels = 0;
    uint32_t rgb_hash = 2166136261u;
    uint64_t last_sc_write = 0;
    bool capture_symbols = false, captured_line = false, prior_de = false;
    bool capture_tvp = false, captured_tvp = false;

    Traces(const std::string& folder)
        : edges(folder + "/edges.csv", std::ios::binary), transactions(folder + "/video_avalon.csv", std::ios::binary),
          symbols(folder + "/tmds_reference_line.csv", std::ios::binary),
          tvp(folder + "/tvp_reference_line.csv", std::ios::binary) {
        if (!edges || !transactions || !symbols || !tvp) throw std::runtime_error("Unable to open trace files");
        edges << "time_ps,signal,level\n";
        transactions << "time_ps,cpu_cycle,operation,address,byte_enable,value\n";
        symbols << "x,y,rgb,d0,d1,d2\n";
        tvp << "x,r,g,b\n";
    }
    void edge(unsigned index, bool value, uint64_t time) {
        static constexpr const char* names[] = {
            "tvp_hs", "tvp_vs", "parallel_hs", "parallel_vs", "parallel_de"
        };
        if (previous[index] == value) return;
        edges << time << ',' << names[index] << ',' << unsigned(value) << '\n';
        previous[index] = value;
    }
    void bus(const Vossc122_cosim& dut, uint64_t time, uint64_t cycle) {
        const bool is_pio_write = dut.ext_write && dut.data_addr == 0x210e0;
        if (!dut.sc_read && !dut.sc_write && !is_pio_write) return;
        if (dut.sc_write) {
            ++sc_writes;
            if (0x2200c <= dut.data_addr && dut.data_addr < 0x2203c)
                last_sc_write = time;
        }
        if (dut.sc_read && dut.data_addr < 0x2200c && fe_reads++ > 4000) return;
        transactions << time << ',' << cycle << ',' << (dut.sc_read ? "read" : "write")
                     << ",0x" << std::hex << dut.data_addr << ",0x" << unsigned(dut.data_be)
                     << ",0x" << (dut.sc_read ? dut.sc_rdata : dut.data_wdata) << std::dec << '\n';
    }
    bool arm_reference(const Vossc122_cosim& dut, uint64_t time) const {
        return capture_symbols || (!captured_line && !prior_de && (dut.sys_ctrl & 2) &&
                                   dut.hv_in && time >= last_sc_write + 2 * aes_frame_period);
    }
    void reference_line(const Vossc122_cosim& dut) {
        if (!prior_de && dut.parallel_de && dut.tmds_armed) {
            capture_symbols = true;
        }
        if (capture_symbols && !dut.parallel_de) {
            capture_symbols = false;
            captured_line = true;
        }
        if (capture_symbols) {
            symbols << dut.out_x << ',' << dut.out_y << ',' << dut.parallel_rgb << ','
                    << (dut.tmds_ref & 1023) << ',' << ((dut.tmds_ref >> 10) & 1023) << ','
                    << (dut.tmds_ref >> 20) << '\n';
        }
        prior_de = dut.parallel_de;
    }
    void tvp_line(const Vossc122_cosim& dut, uint64_t time, unsigned x, unsigned y, unsigned width) {
        if (!captured_tvp && x == 0 && y == 120 && (dut.sys_ctrl & 2) &&
            time >= last_sc_write + 2 * aes_frame_period)
            capture_tvp = true;
        if (!capture_tvp) return;
        tvp << x << ',' << (dut.tvp_rgb >> 16) << ',' << ((dut.tvp_rgb >> 8) & 255) << ','
            << (dut.tvp_rgb & 255) << '\n';
        if (x + 1 == width) {
            captured_tvp = true;
            capture_tvp = false;
        }
    }
};

struct Preview {
    std::string path;
    std::vector<char> pixels;
    unsigned width = 0, height = 0, captured = 0, osd_pixels = 0;
    bool previous_vs = true;

    void sample(const Vossc122_cosim& dut) {
        if (previous_vs && !dut.parallel_vs) {
            if (captured && captured == width * height) {
                std::ofstream frame(path, std::ios::binary);
                frame << "P6\n" << width << ' ' << height << "\n255\n";
                frame.write(pixels.data(), pixels.size());
                frame.close();
                if (!frame) throw std::runtime_error("Unable to write video preview");
                std::cout << "FRAME " << width << ' ' << height << ' ' << osd_pixels << std::endl;
                unsigned reply;
                if (!(std::cin >> reply) || reply) throw std::runtime_error("Video preview disconnected");
            }
            width = (dut.hv_out >> 12) & 4095;
            height = (dut.hv_out2 >> 20) & 2047;
            captured = osd_pixels = 0;
            pixels.assign(width * height * 3, 0);
        }
        previous_vs = dut.parallel_vs;
        if (dut.parallel_de && dut.out_x < width && dut.out_y < height) {
            const unsigned offset = 3 * (dut.out_y * width + dut.out_x);
            pixels[offset] = char(dut.preview_rgb >> 16);
            pixels[offset + 1] = char(dut.preview_rgb >> 8);
            pixels[offset + 2] = char(dut.preview_rgb);
            ++captured;
            osd_pixels += dut.preview_osd;
        }
    }
};

uint32_t host_access(const Vossc122_cosim& dut, uint64_t cycle, unsigned& divider) {
    std::cout << "MMIO " << cycle << ' ' << dut.data_addr << ' ' << unsigned(dut.data_be)
              << ' ' << (dut.ext_write ? 'W' : 'R') << ' ' << dut.data_wdata << std::endl;
    uint32_t answer;
    if (!(std::cin >> answer >> divider)) throw std::runtime_error("External MMIO model rejected the request");
    return answer;
}

int main(int argc, char** argv) {
    if (argc != 8) return 2;
    try {
        Verilated::commandArgs(argc, argv);
        const uint64_t cycle_budget = std::stoull(argv[3]);
        const std::string mode = argv[4];
        const bool no_sync = mode == "no-sync", auto_av1 = mode != "pattern";
        const std::string execution = argv[6];
        const bool live = execution != "batch", pace = execution == "live";
        std::ifstream source(argv[5], std::ios::binary);
        std::vector<uint32_t> raster(aes_width * aes_height);
        for (auto& pixel : raster) {
            unsigned char bytes[4];
            if (!source.read(reinterpret_cast<char*>(bytes), sizeof(bytes)))
                throw std::runtime_error("Invalid RGBS raster");
            pixel = (uint32_t(bytes[3]) << 24) | (uint32_t(bytes[0]) << 16) |
                    (uint32_t(bytes[1]) << 8) | bytes[2];
        }
        if (source.peek() != EOF) throw std::runtime_error("Invalid RGBS raster length");
        std::ifstream image(argv[1], std::ios::binary);
        Memory memory{{std::istreambuf_iterator<char>(image), {}}};
        if (memory.flash.size() != flash_size) throw std::runtime_error("Invalid flash size");
        Traces trace(argv[2]);
        Preview preview{std::string(argv[2]) + "/preview.ppm"};
        Vossc122_cosim dut;
        dut.clk27 = dut.pclk_cap = dut.pclk_out = dut.reset_n = 0;
        dut.instr_valid = dut.ext_rvalid = dut.ext_wvalid = 0;
        dut.instr_rdata = dut.ext_rdata = 0;
        dut.tvp_hs = dut.tvp_vs = 1;
        dut.tvp_rgb = 0;
        dut.preview_enable = live;
        dut.tmds_armed = 0;
        dut.eval();
        Clock cpu{cpu_period, 0}, cap{aes_pixel_period, 850}, out{cpu_period, 1450};
        uint64_t cycle = 0;
        unsigned x = 0, y = 0, samples = aes_width, programmed_divider = 0;
        std::array<unsigned, 4096> source_x{};
        for (unsigned i = 0; i < samples; ++i) source_x[i] = i;
        uint32_t previous_width = 0, previous_height = 0;
        bool previous_video_mux = false;
        bool evaluated_cap = false, evaluated_out = false;
        uint32_t first_fetch = 0;
        TimestampTimer timer;
        uint32_t remote = 0;
        uint32_t requested_color = 0, signal_color = 0;
        auto injection = raster;
        const auto* source_pixels = &raster;
        uint64_t remote_end = 0, remote_next = 0, live_poll_at = 0;
        bool release_sampled = true;
        using SteadyClock = std::chrono::steady_clock;
        const auto wall_start = SteadyClock::now();
        while (!cycle_budget || cycle < cycle_budget) {
            if (live && cycle == live_poll_at) {
                if (remote_end && cycle >= remote_end) {
                    remote = 0;
                    remote_end = 0;
                    release_sampled = false;
                }
                if (pace)
                    std::this_thread::sleep_until(wall_start + std::chrono::nanoseconds(cycle * cpu_period / 1000));
                std::cout << "LIVE " << cycle << ' '
                          << (!remote && release_sampled && cycle >= remote_next) << std::endl;
                int code;
                if (!(std::cin >> code >> requested_color)) throw std::runtime_error("Live controls disconnected");
                if (code < 0) break;
                if (code) {
                    remote = 0x01000000 | uint32_t(code);
                }
                live_poll_at += 135'000;
            }
            const uint64_t t = std::min({cpu.next, cap.next, out.next});
            const bool cpu_edge = t == cpu.next, cap_edge = t == cap.next, out_edge = t == out.next;
            const bool cap_rise = cap_edge && !cap.high, out_rise = out_edge && !out.high;
            // The video RTL samples on rising edges. Coalesce independent falling
            // edges with the next evaluation, except when doing so would hide a rise.
            if ((cap_rise && evaluated_cap) || (out_rise && evaluated_out)) {
                dut.eval();
                evaluated_cap = cap.high;
                evaluated_out = out.high;
            }
            if (cap_edge && !cap_rise) {
                if (x == 0 && programmed_divider && programmed_divider != samples && (dut.sys_ctrl & 2)) {
                    samples = programmed_divider;
                    cap.period = (aes_pixel_period * aes_width + samples / 2) / samples;
                    for (unsigned i = 0; i < samples; ++i) source_x[i] = i * aes_width / samples;
                }
                const auto pixel = (*source_pixels)[y * aes_width + source_x[x]];
                dut.tvp_rgb = pixel & 0xffffff;
                dut.tvp_hs = (pixel >> 25) & 1;
                dut.tvp_vs = pixel >> 26;
                if (no_sync) {
                    dut.tvp_hs = 1;
                    dut.tvp_vs = 1;
                    dut.tvp_rgb = 0;
                }
                if (!live) {
                    trace.edge(0, dut.tvp_hs, t);
                    trace.edge(1, dut.tvp_vs, t);
                    trace.tvp_line(dut, t, x, y, samples);
                }
                if (++x == samples) {
                    x = 0;
                    if (++y == aes_height) {
                        y = 0;
                        if (requested_color != signal_color) {
                            signal_color = requested_color;
                            source_pixels = signal_color ? &injection : &raster;
                            if (signal_color) {
                                for (unsigned line = 24; line < 248; ++line)
                                    for (unsigned col = 56; col < 376; ++col) {
                                        auto& point = injection[line * aes_width + col];
                                        point = (point & 0xff000000) | signal_color;
                                    }
                            }
                        }
                    }
                }
            }

            // Sample Avalon requests just before their accepting clock edge.
            bool fetch = false, read = false, write = false;
            uint32_t instruction = 0, data = 0;
            if (cpu_edge && !cpu.high) {
                // The preceding CPU falling edge already settled the bus.
                // Reset release is the one input change before a CPU rise.
                if (cycle == 8) {
                    dut.reset_n = 1;
                    dut.eval();
                }
                if (dut.reset_n) {
                    fetch = dut.instr_read;
                    read = dut.ext_read;
                    write = dut.ext_write;
                    trace.bus(dut, t, cycle);
                    if (fetch) {
                        if (!first_fetch) first_fetch = dut.instr_addr;
                        instruction = memory.read(dut.instr_addr);
                    }
                    if (read || write) {
                        const uint32_t address = dut.data_addr;
                        const unsigned mask = dut.data_be;
                        if (address >= 0x20000 && address < 0x20028) {
                            if (mask != 15) throw std::runtime_error("Non-word timer access");
                            data = timer.access(address - 0x20000, write, dut.data_wdata, cycle);
                        } else if (read && address == 0x210d0) {
                            // Active-low buttons released. Reference clock
                            // selection follows the nominal mux model.
                            data = 0x70000u | ((dut.sys_ctrl & 2) << 18) |
                                   (uint32_t(!dut.parallel_vs) << 20);
                            if (live) {
                                // Keep the host press pending while the guest is busy in mode setup.
                                if (remote && !remote_end) remote_end = cycle + 1'620'000;
                                if (!remote && !release_sampled) {
                                    // Firmware filters consecutive repeat counts of 1.
                                    release_sampled = true;
                                    remote_next = cycle + 1'080'000;
                                }
                                data |= remote;
                            } else if (auto_av1 && 24'300'000 <= cycle && cycle < 25'920'000)
                                data |= 0x01003e29u;  // Stock AV1 remote key
                            const auto ir_bits = data & 0xff00ffffu;
                            if (live && ir_bits != trace.last_ir_read) {
                                trace.transactions << t << ',' << cycle << ",read,0x210d0,0x"
                                                   << std::hex << mask << ",0x" << data << std::dec << '\n';
                                trace.last_ir_read = ir_bits;
                            }
                        } else if ((address >= ram_base && address < ram_base + ram_size) ||
                                   (read && address >= flash_base && address < flash_base + flash_size)) {
                            if (write) memory.write(address, dut.data_wdata, mask);
                            else data = memory.read(address, mask);
                        } else {
                            data = host_access(dut, cycle, programmed_divider);
                        }
                    }
                }
                ++cycle;
            }
            if (cpu_edge) { cpu.advance(); dut.clk27 = cpu.high; }
            if (cap_edge) { cap.advance(); dut.pclk_cap = cap.high; }
            if (out_edge) {
                if (out_rise) {
                    dut.tmds_armed = trace.arm_reference(dut, t);
                    const uint32_t width = dut.hv_out & 4095u;
                    const uint32_t height = (dut.hv_out2 >> 9) & 2047u;
                    const bool video_mux = dut.sys_ctrl & 2;
                    if (width != previous_width || height != previous_height || video_mux != previous_video_mux) {
                        out.period = video_mux && width && height ? aes_frame_period / (uint64_t(width) * height) : cpu_period;
                        previous_width = width;
                        previous_height = height;
                        previous_video_mux = video_mux;
                    }
                }
                out.advance();
                dut.pclk_out = out.high;
            }
            if (cap_rise && dut.lb_write) ++trace.linebuf_writes;
            if (cpu_edge || cap_rise || out_rise) {
                dut.eval();
                evaluated_cap = cap.high;
                evaluated_out = out.high;
            }
            if (cpu_edge && cpu.high) {
                dut.instr_valid = fetch;
                dut.ext_rvalid = read;
                dut.ext_wvalid = write;
                dut.instr_rdata = instruction;
                dut.ext_rdata = data;
            }
            if (out_rise) {
                if (live) preview.sample(dut);
                if (!live) {
                    trace.edge(2, dut.parallel_hs, t);
                    trace.edge(3, dut.parallel_vs, t);
                    trace.edge(4, dut.parallel_de, t);
                }
                trace.reference_line(dut);
                if (dut.parallel_de) {
                    ++trace.active_pixels;
                    trace.rgb_hash = (trace.rgb_hash ^ dut.parallel_rgb) * 16777619u;
                    if ((dut.sys_ctrl & 2) && dut.hv_in) {
                        ++trace.av1_pixels;
                        trace.av1_nonzero_pixels += dut.parallel_rgb != 0;
                    }
                }
            }
        }
        const auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(
            SteadyClock::now() - wall_start).count();
        std::cout << "RESULT " << first_fetch << ' ' << cycle << ' ' << trace.sc_writes << ' '
                  << trace.fe_reads << ' ' << trace.linebuf_writes << ' ' << trace.active_pixels << ' '
                  << trace.rgb_hash << ' ' << dut.fe_status << ' ' << dut.fe_status2 << ' '
                  << dut.hv_in << ' ' << dut.hv_out << ' ' << dut.hv_out2 << ' ' << dut.sys_ctrl << ' '
                  << out.period << ' ' << cap.period << ' ' << samples << ' '
                  << trace.av1_pixels << ' ' << trace.av1_nonzero_pixels << ' ' << elapsed << '\n';
        return first_fetch == boot_address + 0x80 && trace.sc_writes && trace.active_pixels ? 0 : 3;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 4;
    }
}
