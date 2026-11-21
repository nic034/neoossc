// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <array>
#include <cstdint>
#include <iostream>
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
