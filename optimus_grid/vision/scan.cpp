// Optional CPU kernel. One pass over interleaved BGR pixels, no heap allocations.
#include <algorithm>
#include <cstdint>
#include <cstdlib>

extern "C" void scan_tiles(const std::uint8_t* frame, const std::uint8_t* memory,
                           int height, int width, int tile, int threshold,
                           std::uint8_t* flags) {
    for (int y = 0; y < height; y += tile) {
        const int rows = std::min(tile, height - y);
        for (int x = 0; x < width; x += tile) {
            const int cols = std::min(tile, width - x);
            int changed = 0, strong = 0, modified = 0;
            for (int j = 0; j < rows; ++j) {
                const auto offset = (static_cast<std::size_t>(y + j) * width + x) * 3;
                const auto* a = frame + offset;
                const auto* b = memory + offset;
                for (int i = 0; i < 3 * cols; i += 3) {
                    const int peak = std::max({std::abs(a[i] - b[i]),
                                               std::abs(a[i + 1] - b[i + 1]),
                                               std::abs(a[i + 2] - b[i + 2])});
                    changed += peak >= threshold;
                    strong += peak >= 128;
                    modified |= peak;
                }
            }
            *flags++ = (changed >= std::min(4, rows * cols) || strong > 0) |
                       ((strong >= 4) << 1) | ((modified != 0) << 2);
        }
    }
}
