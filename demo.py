#!/usr/bin/env python3
"""
Simple demonstrator: Grid sampling + surprise detection for robot vision.
Simulates a scene with an expected background and occasional surprises.
"""

import random
import time

def generate_expected_scene(width=10, height=10):
    """Create a simple expected grid (e.g. mostly empty or known pattern)."""
    return [[0 for _ in range(width)] for _ in range(height)]

def sample_grid(scene, grid_step=2):
    """Sample a structured grid of points from the scene."""
    samples = []
    for y in range(0, len(scene), grid_step):
        for x in range(0, len(scene[0]), grid_step):
            samples.append((x, y, scene[y][x]))
    return samples

def detect_surprises(expected_samples, actual_samples, threshold=0.5):
    """Compare samples; return list of surprise locations."""
    surprises = []
    for (ex, ey, ev), (ax, ay, av) in zip(expected_samples, actual_samples):
        if abs(ev - av) > threshold:
            surprises.append((ax, ay, av))
    return surprises

def simulate_frame(expected, surprise_prob=0.1):
    """Generate an actual frame, occasionally injecting a surprise."""
    actual = [row[:] for row in expected]
    if random.random() < surprise_prob:
        # Inject a surprise (e.g. an obstacle or change)
        x, y = random.randint(0, 9), random.randint(0, 9)
        actual[y][x] = random.choice([1, 2, 3])  # non-zero value
        print(f"  [Injected surprise at ({x}, {y})]")
    return actual

def main():
    print("=== Grid Sampling + Surprise Detection Demo ===\n")
    print("Simulating ~50ms control loops with sparse grid checks.\n")

    expected = generate_expected_scene()
    grid_step = 3  # Sample every 3 cells

    for frame in range(10):
        print(f"Frame {frame + 1}:")
        actual = simulate_frame(expected)

        expected_samples = sample_grid(expected, grid_step)
        actual_samples = sample_grid(actual, grid_step)

        surprises = detect_surprises(expected_samples, actual_samples)

        if surprises:
            print(f"  SURPRISE DETECTED: {len(surprises)} mismatches on grid.")
            print("  -> Escalate to full analysis / reactive control.")
        else:
            print("  No surprises on grid. Confirmation only — continue low-latency plan.")

        # Update expectation occasionally (simple learning)
        if random.random() < 0.2:
            expected = actual
            print("  [Updated internal prediction]")

        print()
        time.sleep(0.5)  # Simulate timing

    print("Demo complete. In a real system this would feed into motor commands.")

if __name__ == "__main__":
    main()
