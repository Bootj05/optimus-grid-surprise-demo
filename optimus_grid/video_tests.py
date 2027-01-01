"""Optional, reproducible H.264 round-trip validation using generated footage.

FFmpeg and FFprobe are external tools needed only for this module's video
commands. The browser server and ordinary experiments do not depend on them.
Source event masks belong to the evaluator; strategies receive only decoded
pixels and the explicitly idealized camera-motion input.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from . import __version__
from .core import Config, Grid, Observation, WorldFrame, positive_integer
from .scenarios import generate_scenario, scenario_info


VIDEO_SCENARIOS = ("transient", "crossing", "mixed")
VIDEO_FPS = 20
VIDEO_SCALE = 12
VIDEO_CRF = 18


def _tool(name: str) -> str:
    executable = shutil.which(name)
    if executable is None:
        raise RuntimeError(
            "Optional video validation requires ffmpeg and ffprobe on PATH "
            "(FFmpeg with the libx264 encoder). The regular lab needs neither."
        )
    return executable


def _run(arguments: list[str], input_data: bytes | None = None) -> bytes:
    try:
        result = subprocess.run(arguments, input=input_data, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"video tool failed: {exc}") from exc
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()[-2000:]
        raise RuntimeError(f"video tool exited with status {result.returncode}: {detail}")
    return result.stdout


def probe_clip(path: Path) -> dict:
    """Read actual codec, dimensions, rate and audio presence from an MP4."""
    payload = json.loads(_run([
        _tool("ffprobe"), "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,width,height,avg_frame_rate,nb_frames:format=duration",
        "-of", "json", str(path),
    ]))
    videos = [stream for stream in payload.get("streams", []) if stream.get("codec_type") == "video"]
    if len(videos) != 1:
        raise ValueError("video validation requires exactly one video stream")
    stream = videos[0]
    rate = Fraction(stream["avg_frame_rate"])
    if rate <= 0:
        raise ValueError("video has no valid frame rate")
    raw_count = stream.get("nb_frames")
    return {
        "codec": stream["codec_name"],
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": float(rate),
        "fps_fraction": str(rate),
        "declared_frame_count": int(raw_count) if raw_count not in (None, "N/A") else None,
        "duration_seconds": float(payload["format"]["duration"]) if "duration" in payload.get("format", {}) else None,
        "audio_streams": sum(stream.get("codec_type") == "audio" for stream in payload.get("streams", [])),
        "size_bytes": path.stat().st_size,
    }


def encode_clip(frames: Sequence[WorldFrame], path: Path, *, fps: int = VIDEO_FPS,
                scale: int = VIDEO_SCALE) -> dict:
    """Encode camera intensities as a silent, nearest-neighbor enlarged MP4.

    No event labels or masks enter the encoding. Source values are quantized
    to 8-bit grayscale; the report measures loss after the actual decode.
    """
    positive_integer(fps, "fps")
    positive_integer(scale, "scale")
    if not frames:
        raise ValueError("cannot encode an empty sequence")
    width, height = len(frames[0].observation.values[0]), len(frames[0].observation.values)
    if (width * scale) % 2 or (height * scale) % 2:
        raise ValueError("H.264 yuv420p output dimensions must be even")
    raw = bytearray()
    for frame in frames:
        grid = frame.observation.values
        if len(grid) != height or any(len(row) != width for row in grid):
            raise ValueError("all encoded frames must have identical dimensions")
        raw.extend(round(max(0.0, min(1.0, value)) * 255) for row in grid for value in row)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
        _run([
            _tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-f", "rawvideo", "-pix_fmt", "gray", "-video_size", f"{width}x{height}",
            "-framerate", str(fps), "-i", "pipe:0",
            "-vf", f"scale={width * scale}:{height * scale}:flags=neighbor",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(VIDEO_CRF),
            "-pix_fmt", "yuv420p", "-threads", "1", "-map_metadata", "-1",
            "-movflags", "+faststart", str(temporary),
        ], bytes(raw))
        metadata = probe_clip(temporary)
        if metadata["codec"] != "h264" or metadata["audio_streams"]:
            raise RuntimeError("encoder did not produce the requested silent H.264 clip")
        temporary.replace(path)
        return metadata
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def decode_clip(path: Path, grid_width: int, grid_height: int, *,
                expected_frames: int) -> tuple[tuple[Grid, ...], dict]:
    """Decode the MP4 bytes, then average every pixel in each source-cell block.

    This is suitable for the generated nearest-neighbor clips only. It is not
    a general video-to-world-model adapter or a calibration method for cameras.
    FFmpeg emits presentation-order frames; an extra frame is requested so a
    mismatched count cannot silently be truncated to the expected sequence.
    """
    positive_integer(grid_width, "grid_width")
    positive_integer(grid_height, "grid_height")
    positive_integer(expected_frames, "expected_frames")
    path = Path(path)
    metadata = probe_clip(path)
    width, height = metadata["width"], metadata["height"]
    if width % grid_width or height % grid_height:
        raise ValueError("video dimensions must be exact multiples of the source grid")
    declared = metadata["declared_frame_count"]
    if declared is not None and declared != expected_frames:
        raise ValueError(f"video declares {declared} frames, expected {expected_frames}")
    raw = _run([
        _tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin",
        "-i", str(path), "-map", "0:v:0", "-an", "-sn", "-dn", "-vsync", "0",
        "-frames:v", str(expected_frames + 1), "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
    ])
    frame_bytes = width * height
    count, remainder = divmod(len(raw), frame_bytes)
    if remainder or count != expected_frames:
        raise ValueError(f"decoded {count} complete frames (+{remainder} bytes), expected {expected_frames}")
    buffer = memoryview(raw)
    grids = tuple(area_average_frame(buffer[index * frame_bytes:(index + 1) * frame_bytes],
                                    width, height, grid_width, grid_height) for index in range(count))
    metadata["decoded_frame_count"] = count
    return grids, metadata


def area_average_frame(data: bytes | memoryview, width: int, height: int,
                       grid_width: int, grid_height: int) -> Grid:
    """Use all decoded pixels to reconstruct the authored logical grid.

    Area averaging is valid for these enlarged block animations. It can dilute
    sub-cell objects in arbitrary footage; it is not a full-resolution tiny-
    object guarantee, and must not be presented as one.
    """
    for value, name in ((width, "width"), (height, "height"),
                        (grid_width, "grid_width"), (grid_height, "grid_height")):
        positive_integer(value, name)
    if len(data) != width * height or width % grid_width or height % grid_height:
        raise ValueError("grayscale buffer and exact source-cell dimensions must match")
    scale_x, scale_y = width // grid_width, height // grid_height
    denominator = 255.0 * scale_x * scale_y
    rows = []
    for gy in range(grid_height):
        row = []
        for gx in range(grid_width):
            total = sum(sum(data[y * width + gx * scale_x:y * width + (gx + 1) * scale_x])
                        for y in range(gy * scale_y, (gy + 1) * scale_y))
            row.append(total / denominator)
        rows.append(tuple(row))
    return tuple(rows)


def decoded_world_frames(source: Sequence[WorldFrame], grids: Sequence[Grid]) -> tuple[WorldFrame, ...]:
    """Attach evaluator-only labels and idealized odometry to decoded images."""
    if len(source) != len(grids):
        raise ValueError("source masks and decoded video must have equal frame counts")
    return tuple(WorldFrame(
        Observation(original.observation.index, original.observation.time_ms, grid,
                    original.observation.shift),
        original.events,
    ) for original, grid in zip(source, grids))


def pixel_roundtrip_error(source: Sequence[WorldFrame], decoded: Sequence[WorldFrame]) -> dict:
    if len(source) != len(decoded) or not source:
        raise ValueError("round-trip comparison needs equal non-empty sequences")
    errors = []
    for original, restored in zip(source, decoded):
        left, right = original.observation.values, restored.observation.values
        if len(left) != len(right) or any(len(a) != len(b) for a, b in zip(left, right)):
            raise ValueError("round-trip frame dimensions do not match")
        errors.extend(abs(a - b) for row_a, row_b in zip(left, right) for a, b in zip(row_a, row_b))
    return {"mean_absolute_error": sum(errors) / len(errors),
            "max_absolute_error": max(errors), "compared_cells": len(errors),
            "value_range": [0, 1]}


def run_video_tests(output: Path, seed: int = 7, frames: int = 120) -> dict:
    """Create, decode and evaluate three synthetic animations; save a report."""
    from .experiment import run_frames

    config = Config(width=30, height=20, frames=frames, seed=seed, dt_ms=1000 / VIDEO_FPS)
    if not 12 <= frames <= 600:
        raise ValueError("video tests require 12 through 600 frames per clip")
    ffmpeg, ffprobe = _tool("ffmpeg"), _tool("ffprobe")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 1, "version": __version__, "kind": "video_validation",
        "base_config": config.to_dict(),
        "video_pipeline": {"origin": "generated synthetic grayscale animations",
                           "codec": "h264", "encoder": "libx264", "crf": VIDEO_CRF,
                           "fps": VIDEO_FPS, "scale": VIDEO_SCALE, "audio": False,
                           "encoded_width": config.width * VIDEO_SCALE,
                           "encoded_height": config.height * VIDEO_SCALE,
                           "decode_pooling": "area mean of all decoded pixels in each authored source-cell block",
                           "motion_input": "idealized source camera shift; not estimated from video"},
        "tools": {"ffmpeg": _run([ffmpeg, "-version"]).decode("utf-8").splitlines()[0],
                  "ffprobe": _run([ffprobe, "-version"]).decode("utf-8").splitlines()[0]},
        "clips": [],
        "notes": [
            "These clips are generated synthetic animations, not real-world camera validation.",
            "Metrics under decoded_summary use pixels decoded from the written H.264 MP4, not the source arrays.",
            "Source masks are evaluator-only. Strategies receive decoded observations and idealized odometry.",
            "The sentinel recognizer uses the maintained visual model through the same run_frames pipeline as the lab.",
            "Attention and detector recall remain separate; an attention flag does not itself count as recognition.",
            "Pixel errors include source quantization, H.264 compression and grayscale conversion.",
            "All decoded pixels contribute to block averages. This reconstructs the authored logical grid; it does not preserve arbitrary sub-cell objects in real footage.",
            "Reported Python timings are measured on the host. Modeled inference costs are assumptions; no energy claim is made.",
            "Frames and source pixels reproduce from config and seed; encoded bytes and timings can differ across FFmpeg versions and hosts.",
        ],
    }
    for scenario_id in VIDEO_SCENARIOS:
        selected = replace(config, scenario=scenario_id)
        source = generate_scenario(selected)
        path = output / f"{scenario_id}.mp4"
        encode_clip(source, path)
        grids, metadata = decode_clip(path, selected.width, selected.height, expected_frames=len(source))
        if metadata["fps"] != VIDEO_FPS:
            raise ValueError(f"decoded clip rate {metadata['fps']} does not match the simulated rate {VIDEO_FPS}")
        decoded = decoded_world_frames(source, grids)
        source_run = run_frames(selected, source, include_trace=False, scenario_metadata=scenario_info(scenario_id))
        decoded_run = run_frames(selected, decoded, include_trace=False, scenario_metadata=scenario_info(scenario_id))
        report["clips"].append({
            "scenario": scenario_id, "file": path.name,
            "source_frame_count": len(source), "decoded_frame_count": len(decoded),
            "video_metadata": metadata, "pixel_roundtrip": pixel_roundtrip_error(source, decoded),
            "source_summary": source_run["summary"], "decoded_summary": decoded_run["summary"],
            "decoded_events": decoded_run["events"],
        })
    # Export only summaries and event timings, never every frame's full grids.
    from .cli import write_json

    write_json(output / "report.json", report)
    return report
