"""Seeded worlds that evolve independently of every perception strategy."""

from __future__ import annotations

import random

from .core import Config, EventTruth, Observation, WorldFrame, translate_grid

SCENARIOS = (
    {"id": "quiet", "name": "Rustige wereld", "description": "Een vaste achtergrond met sensorruis. Er zijn geen doelobjecten."},
    {"id": "blind_spot", "name": "Blinde vlek", "description": "Een blijvend object van één cel. Vaste meetpunten kunnen het volledig missen."},
    {"id": "transient", "name": "Kort in beeld", "description": "Een object verschijnt slechts twee frames. Volledige dekking over tijd garandeert geen tijdige detectie."},
    {"id": "crossing", "name": "Overstekend object", "description": "Een klein object beweegt door het beeld; vergelijk eerste detectie met verse bevestigingen."},
    {"id": "lighting", "name": "Lichtverandering", "description": "De belichting verandert zonder doelobjecten. Test onnodige escalaties."},
    {"id": "ego_motion", "name": "Eigen beweging", "description": "Bekende beeldverschuiving door de camera, zonder doelobjecten. Beeldranden lopen rond."},
    {"id": "mixed", "name": "Gemengde proef", "description": "Een blijvend object, een voorbijganger en een korte verschijning, met belichting en eigen beweging."},
)


def scenario_info(scenario_id: str) -> dict:
    for entry in SCENARIOS:
        if entry["id"] == scenario_id:
            return dict(entry)
    raise ValueError(f"unknown scenario: {scenario_id!r}")


def generate_scenario(config: Config) -> tuple[WorldFrame, ...]:
    """Materialize one immutable sequence before strategies run.

    Changing thresholds, sampling, refresh periods or strategy order cannot
    change this sequence. The camera provides its exact integer image shift as
    idealized odometry; it never exposes object identities to the strategies.
    """
    scenario_info(config.scenario)
    rng = random.Random(config.seed)
    width, height, count = config.width, config.height, config.frames
    # Background texture has sufficient contrast to make uncorrected ego
    # motion noticeable. Even under normal illumination it is below the toy
    # analyzer's 0.72 foreground threshold.
    background = tuple(tuple(
        0.46 if ((x // 3 + y // 4) % 4 == 0) else
        0.08 + 0.015 * ((x * 7 + y * 11) % 7)
        for x in range(width)) for y in range(height))
    frames = []
    pose_x = pose_y = 0
    # Seed-dependent positions are chosen once, separately from sensor noise.
    # The single-cell default is usually between a step-3 raster's points, but
    # positions never depend on the sampling configuration.
    spot_x = (width // 2 + 1 + rng.randrange(min(2, width))) % width
    spot_y = (height // 2 + 1 + rng.randrange(min(2, height))) % height
    flash_x = (width // 4 + 1 + rng.randrange(min(2, width))) % width
    flash_y = (height // 3 + 1 + rng.randrange(min(2, height))) % height
    persistent_start = max(1, count // 6 + 1)
    transient_start = max(1, count // 3 + 1)
    crossing_start, crossing_end = max(1, count // 4), max(2, 3 * count // 4)

    for index in range(count):
        shift = (0, 0)
        if config.scenario == "ego_motion" and index >= 3 and index % 3 == 0:
            shift = (1, 1 if index % 9 == 0 else 0)
        elif config.scenario == "mixed" and index > count // 4 and index % 7 == 0:
            shift = (1, 0)
        pose_x += shift[0]
        pose_y += shift[1]

        illumination = 0.0
        if config.scenario in ("lighting", "mixed"):
            if max(1, count // 2) <= index < max(2, 4 * count // 5):
                illumination = 0.22

        world = [list(row) for row in background]
        events = []

        def place(event_id: str, label: str, cells: list[tuple[int, int]]) -> None:
            # Each label represents a physical simulated event across frames,
            # even if it wraps around an image edge.
            unique = tuple(sorted({(x % width, y % height) for x, y in cells}, key=lambda p: (p[1], p[0])))
            for x, y in unique:
                world[y][x] = 0.92
            screen = tuple(((x + pose_x) % width, (y + pose_y) % height) for x, y in unique)
            events.append(EventTruth(event_id, label, screen))

        if config.scenario in ("blind_spot", "mixed") and index >= persistent_start:
            place("stationary", "Blijvend object", [(spot_x, spot_y)])
        if config.scenario in ("transient", "mixed") and transient_start <= index < transient_start + 2:
            place("transient", "Korte verschijning", [(flash_x, flash_y)])
        if config.scenario in ("crossing", "mixed") and crossing_start <= index < crossing_end:
            progress = index - crossing_start
            duration = max(1, crossing_end - crossing_start)
            x = progress * width // duration
            y = max(0, height // 2 - 2)
            place("crossing", "Overstekend object", [(x + dx, y + dy) for dy in range(min(2, height)) for dx in range(min(2, width))])

        shifted = translate_grid(tuple(tuple(row) for row in world), pose_x, pose_y)
        observed = tuple(tuple(round(max(0.0, min(1.0, value + illumination + rng.uniform(-config.noise, config.noise))), 5)
                               for value in row) for row in shifted)
        observation = Observation(index, index * config.dt_ms, observed, shift)
        frames.append(WorldFrame(observation, tuple(events)))
    return tuple(frames)
