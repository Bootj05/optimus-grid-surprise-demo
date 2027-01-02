// Verilator pipe driver. Only the RTL computes the tile flags and wake pulses.
#include "Vgrid_frontend.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

using Bytes = std::vector<std::uint8_t>;

static void tick(Vgrid_frontend& dut) {
    dut.clk = 0;
    dut.eval();
    dut.clk = 1;
    dut.eval();
}

static unsigned bgr(const Bytes& data, int index) {
    const auto* p = &data[3 * index];
    return p[0] | (p[1] << 8) | (p[2] << 16);
}

static bool read_bytes(Bytes& target) {
    return std::fread(target.data(), 1, target.size(), stdin) == target.size();
}

int main(int argc, char** argv) {
    if (argc != 4) return 1;
    const int w = std::atoi(argv[1]), h = std::atoi(argv[2]), tile = std::atoi(argv[3]);
    const int cols = (w + tile - 1) / tile, rows = (h + tile - 1) / tile;
    Bytes camera(3 * w * h), model(camera.size()), armed(cols * rows), flags(armed.size());
    Vgrid_frontend dut;
    dut.rst = 1;
    dut.valid = dut.irq_ack = dut.watch_set = dut.watch_commit = 0;
    dut.watch_address = 0;
    tick(dut);
    dut.rst = 0;
    for (int control; (control = std::getchar()) != EOF;) {
        if (!read_bytes(armed) || !read_bytes(camera) || !read_bytes(model)) return 2;
        dut.valid = dut.irq_ack = 0;
        int setup = 0;
        for (int j = 0; j < cols * rows; ++j) {
            if (!armed[j]) continue;
            dut.watch_set = 1;
            dut.watch_address = j;
            tick(dut);
            ++setup;
            if (!dut.watch_ready || dut.wake || dut.tile_valid) return 9;
        }
        dut.watch_set = 0;
        if (setup && !(control & 2)) {
            dut.watch_commit = 1;
            tick(dut);
            ++setup;
            if (dut.watch_ready) return 10;
            dut.watch_commit = 0;
        }
        int n = 0, first = -1, index = -1, early = 0, pulses = 0, cycles = 0;
        for (int i = 0; i < w * h; ++i) {
            const int key = ((i / w) / tile) * cols + (i % w) / tile;
            dut.camera_bgr = bgr(camera, i);
            dut.expected_bgr = bgr(model, i);
            if ((control & 1) && i % 7 == 2) {
                dut.valid = 0;
                tick(dut);
                ++cycles;
                if (dut.tile_valid || dut.wake || dut.frame_done || dut.irq != (first >= 0)) return 3;
            }
            dut.valid = 1;
            // Accept and clear the previous frame's notification on beat zero.
            dut.irq_ack = i == 0;
            tick(dut);
            ++cycles;
            if (dut.wake) {
                ++pulses;
                if (first < 0) {
                    first = cycles;
                    index = key;
                    early = dut.irq_watched;
                }
            }
            if (dut.irq != (first >= 0)) return 4;
            if (dut.irq && (dut.irq_row * cols + dut.irq_col != index || dut.irq_watched != early)) return 5;
            if (dut.tile_valid) {
                if (n >= cols * rows || dut.tile_row * cols + dut.tile_col != n) return 6;
                flags[n++] = dut.flags;
            }
            if (dut.frame_done != (i == w * h - 1)) return 7;
        }
        if (n != cols * rows) return 8;
        std::fwrite(flags.data(), 1, flags.size(), stdout);
        std::printf("%d %d %d %d %d %d\n", first, index, early, pulses, cycles, setup);
        std::fflush(stdout);
    }
    dut.final();
    return 0;
}
