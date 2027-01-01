#!/usr/bin/env python3
"""Run the lab; retain the original sampling helpers for small experiments."""

import random

from optimus_grid.cli import main
from optimus_grid.core import (detect_surprises, finite_number, positive_integer,
                               sample_grid, validate_grid)


def generate_expected_scene(width=10, height=10):
    positive_integer(width, "width")
    positive_integer(height, "height")
    return [[0 for _ in range(width)] for _ in range(height)]


def simulate_frame(expected, surprise_prob=0.1, rng=None):
    """Legacy helper only. The lab uses an independent world, not this function."""
    grid = validate_grid(expected)
    finite_number(surprise_prob, "surprise_prob")
    if surprise_prob > 1:
        raise ValueError("surprise_prob must be <= 1")
    generator = rng if rng is not None else random.Random()
    actual = [list(row) for row in grid]
    if generator.random() < surprise_prob:
        x, y = generator.randrange(len(grid[0])), generator.randrange(len(grid))
        actual[y][x] = generator.choice([1, 2, 3])
    return actual


if __name__ == "__main__":
    raise SystemExit(main())

