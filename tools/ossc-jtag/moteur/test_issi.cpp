// Exercise the patched openFPGALoader SPI writer without an attached FPGA.
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <vector>

#include "flashInterface.hpp"

namespace {
constexpr uint32_t capacity = 2 * 1024 * 1024;
constexpr uint32_t sector_size = 64 * 1024;

class IssiFlash : public FlashInterface {
public:
    IssiFlash() : FlashInterface("", 0, 256, true), bytes(capacity, 0x5a) {}

    int spi_put(uint8_t command, const uint8_t *tx, uint8_t *rx, uint32_t length) override {
        switch (command) {
        case 0xff: case 0x66: case 0x99: case 0xab:
            return 0;
        case 0x9f:
            assert(length == 4);
            rx[0] = 0x9d; rx[1] = 0x60; rx[2] = 0x15; rx[3] = 0xff;
            return 0;
        case 0x05: case 0x48:
            assert(length == 1);
            *rx = command == 0x05 ? status : 0x01;
            return 0;
        case 0x06: status = 0x02; return 0;
        case 0x04: status = 0x00; return 0;
        default: break;
        }

        assert(tx && length >= 3);
        const uint32_t address = (tx[0] << 16) | (tx[1] << 8) | tx[2];
        if (command == 0x03) {
            assert(rx && address + length - 3 <= capacity);
            std::copy_n(bytes.begin() + address, length - 3, rx + 3);
            return 0;
        }
        assert(status == 0x02);
        if (command == 0xd8 || command == 0x20) {
            const uint32_t erase_size = command == 0xd8 ? sector_size : 4096;
            assert(address % erase_size == 0 && address + erase_size <= capacity);
            std::fill_n(bytes.begin() + address, erase_size, 0xff);
        } else {
            assert(command == 0x02 && length > 3 && length <= 259);
            assert((address % 256) + length - 3 <= 256 && address + length - 3 <= capacity);
            for (uint32_t i = 0; i < length - 3; ++i)
                bytes[address + i] &= tx[3 + i];
        }
        status = 0x00;
        return 0;
    }

    int spi_put(const uint8_t *tx, uint8_t *rx, uint32_t length) override {
        assert(length > 0);
        return spi_put(tx[0], tx + 1, rx, length - 1);
    }

    int spi_wait(uint8_t command, uint8_t mask, uint8_t value, uint32_t, bool) override {
        assert(command == 0x05 && (status & mask) == value);
        return 0;
    }

    std::vector<uint8_t> bytes;

protected:
    bool prepare_flash_access() override { return true; }
    bool post_flash_access() override { return true; }

private:
    uint8_t status = 0;
};
}

int main() {
    IssiFlash flash;
    std::vector<uint8_t> firmware(5 * sector_size, 0xa5);
    assert(flash.write(0, firmware.data(), firmware.size(), false));
    assert(std::equal(firmware.begin(), firmware.end(), flash.bytes.begin()));
    assert(std::all_of(flash.bytes.begin() + firmware.size(), flash.bytes.end(),
                       [](uint8_t byte) { return byte == 0x5a; }));

    std::vector<uint8_t> full_dump(capacity, 0x39);
    assert(flash.write(0, full_dump.data(), full_dump.size(), false));
    assert(flash.bytes == full_dump);
    full_dump.push_back(0xff);
    assert(!flash.write(0, full_dump.data(), full_dump.size(), false));
    return 0;
}
