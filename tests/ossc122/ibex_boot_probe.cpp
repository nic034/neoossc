// SPDX-License-Identifier: GPL-3.0-or-later
#include "Vibex_integration.h"

#include <array>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <vector>

constexpr uint32_t flash_base = 0x02000000;
constexpr uint32_t flash_size = 0x200000;
constexpr uint32_t ram_base = 0x10000;
constexpr uint32_t ram_size = 0x4000;
constexpr uint32_t boot_address = 0x02050000;

struct Memory {
    std::vector<uint8_t> flash;
    std::array<uint8_t, ram_size> ram{};
    std::array<uint8_t, ram_size> known{};
    size_t stores = 0;

    uint32_t read(uint32_t address, unsigned mask = 15) const {
        uint32_t value = 0;
        if (address >= flash_base && address <= flash_base + flash_size - 4) {
            for (unsigned byte = 0; byte < 4; ++byte)
                value |= uint32_t(flash[address - flash_base + byte]) << (8 * byte);
        } else if (address >= ram_base && address <= ram_base + ram_size - 4) {
            for (unsigned byte = 0; byte < 4; ++byte) {
                const auto offset = address - ram_base + byte;
                if ((mask & (1u << byte)) && !known[offset])
                    throw std::runtime_error("Uninitialized BRAM read");
                value |= uint32_t(ram[offset]) << (8 * byte);
            }
        } else {
            std::cerr << "Unmodeled read address 0x" << std::hex << address << std::dec << '\n';
            throw std::runtime_error("Unmodeled address");
        }
        return value;
    }

    void write(uint32_t address, uint32_t value, unsigned mask) {
        if (address < ram_base || address > ram_base + ram_size - 4)
            throw std::runtime_error("Unmodeled write");
        for (unsigned byte = 0; byte < 4; ++byte) {
            if (mask & (1u << byte)) {
                const auto offset = address - ram_base + byte;
                ram[offset] = (value >> (8 * byte)) & 255;
                known[offset] = 1;
            }
        }
        ++stores;
    }
};

int main(int argc, char** argv) {
    if (argc != 3) return 2;
    std::ifstream flash_file(argv[1], std::ios::binary);
    Memory mem{{std::istreambuf_iterator<char>(flash_file), {}}};
    if (mem.flash.size() != flash_size) return 2;

    Vibex_integration dut;
    dut.boot_addr_i = boot_address;
    dut.rst_ni = dut.po_rst_ni = dut.ndmreset_ack_i = 0;
    dut.irq_software_i = dut.irq_timer_i = dut.irq_external_i = dut.irq_fast_i = dut.irq_nm_i = 0;
    dut.dm_avalon_s_write = dut.dm_avalon_s_read = 0;
    dut.dbgreg_avalon_s_write = dut.dbgreg_avalon_s_read = dut.dbgreg_avalon_s_chipselect = 0;
    dut.bus_instr_busy = dut.bus_instr_rvalid = dut.bus_instr_rdata = 0;
    dut.bus_data_busy = dut.bus_data_rvalid = dut.bus_data_wrespvalid = dut.bus_data_resp = dut.bus_data_rdata = 0;
    for (int i = 0; i < 8; ++i) {
        dut.clk_i = 0; dut.eval();
        dut.clk_i = 1; dut.eval();
    }
    dut.rst_ni = dut.po_rst_ni = 1;

    uint32_t first_fetch = 0;
    const std::array<std::pair<uint32_t, uint32_t>, 6> timer_setup{{
        {0x20004, 8}, {0x20008, 65535}, {0x2000c, 65535},
        {0x20010, 65535}, {0x20014, 65535}, {0x20004, 4}
    }};
    size_t timer_writes = 0;
    for (unsigned cycle = 0; cycle < 300000; ++cycle) {
        dut.clk_i = 0;
        dut.eval();
        const bool fetch = dut.bus_instr_read;
        const bool read = dut.bus_data_read;
        const bool write = dut.bus_data_write;
        const uint32_t address = dut.bus_data_addr;
        const uint32_t data = dut.bus_data_wdata;
        const unsigned mask = dut.bus_data_be;
        try {
            if (fetch && !first_fetch) first_fetch = dut.bus_instr_addr;
            const auto instruction = fetch ? mem.read(dut.bus_instr_addr) : 0;
            const auto response = read ? mem.read(address, mask) : 0;
            if (write && timer_writes < timer_setup.size() && mask == 15 &&
                timer_setup[timer_writes] == std::make_pair(address, data)) {
                ++timer_writes;
            } else if (write && address == 0x2011c && data == 6 && mask == 15 &&
                       timer_writes == timer_setup.size()) {
                std::ofstream ram_file(argv[2], std::ios::binary);
                ram_file.write(reinterpret_cast<const char*>(mem.ram.data()), mem.ram.size());
                ram_file.write(reinterpret_cast<const char*>(mem.known.data()), mem.known.size());
                std::cout << "IBEX_RTL reached GSFI command 0x0002011c=6 after timer start"
                          << " cycles=" << cycle << " ram_stores=" << mem.stores << " first_fetch=0x"
                          << std::hex << first_fetch << '\n';
                return ram_file && first_fetch == boot_address + 0x80 ? 0 : 3;
            } else if (write) {
                mem.write(address, data, mask);
            }
            dut.clk_i = 1;
            dut.eval();
            dut.bus_instr_rvalid = fetch;
            dut.bus_instr_rdata = instruction;
            dut.bus_data_rvalid = read;
            dut.bus_data_wrespvalid = write;
            dut.bus_data_rdata = response;
        } catch (const std::runtime_error& error) {
            std::cerr << error.what() << " cycle=" << cycle << " fetch=0x" << std::hex << dut.bus_instr_addr
                      << " data_address=0x" << address << " write_data=0x" << data
                      << " byte_enable=0x" << mask << '\n';
            return 4;
        }
    }
    std::cerr << "IBEX_RTL stopped at clock budget before GSFI checkpoint\n";
    return 5;
}
