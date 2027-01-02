"""Dependency-free console runner, exports and local web entry point."""

from __future__ import annotations

import argparse
import csv
from dataclasses import fields
import json
from pathlib import Path
import sys
import tempfile

from . import __version__
from .core import Config
from .experiment import run_benchmark, run_experiment
from .scenarios import SCENARIOS


def _common(parser: argparse.ArgumentParser, include_selection: bool = True) -> None:
    default = Config()
    if include_selection:
        parser.add_argument("--scenario", choices=[entry["id"] for entry in SCENARIOS], default=default.scenario)
    for name in ("width", "height", "frames", "step", "refresh_frames", "seed", "tile_size"):
        if name == "seed" and not include_selection:
            continue
        parser.add_argument("--" + name.replace("_", "-"), type=int, default=getattr(default, name))
    for name in ("threshold", "dt_ms", "noise", "heavy_cost_ms", "comparison_cost_us", "urgent_threshold"):
        parser.add_argument("--" + name.replace("_", "-"), type=float, default=getattr(default, name))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Optimus Grid · reproduceerbaar laboratorium voor voorspellende waarneming.",
        epilog="Zonder argumenten: korte consolevergelijking. Start de browserweergave met: python demo.py serve",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")
    compare = commands.add_parser("compare", help="Vergelijk zes strategieën op één scenario.")
    _common(compare)
    compare.add_argument("--json", type=Path, help="Bewaar resultaten zonder volledige replay.")
    compare.add_argument("--csv", type=Path, help="Bewaar metriekrijen voor spreadsheets.")
    replay = commands.add_parser("replay", help="Exporteer alle frames, meetpunten en voorspellingen.")
    _common(replay)
    replay.add_argument("--json", type=Path, default=Path("results/replay.json"))
    benchmark = commands.add_parser("benchmark", help="Draai meerdere scenario's en seeds met dezelfde instellingen.")
    _common(benchmark, include_selection=False)
    benchmark.add_argument("--seeds", "--seed", type=int, nargs="+", default=[1, 2, 3])
    benchmark.add_argument("--scenarios", "--scenario", choices=[entry["id"] for entry in SCENARIOS], nargs="+",
                           default=[entry["id"] for entry in SCENARIOS])
    benchmark.add_argument("--json", type=Path)
    benchmark.add_argument("--csv", type=Path)
    serve = commands.add_parser("serve", help="Open het lokale, offline browserlaboratorium.")
    _common(serve)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--open", action="store_true", help="Open de standaardbrowser op deze computer.")
    video = commands.add_parser("video-tests", help="Maak stille testvideo's, decodeer ze en test dezelfde modelketen (FFmpeg nodig).")
    video.add_argument("--output", type=Path, default=Path("results/video-tests"))
    video.add_argument("--seed", type=int, default=7)
    video.add_argument("--frames", type=int, default=120)
    from .vision.commands import register
    register(commands)
    return parser


def _atomic_text(path: Path, text: str) -> None:
    """Replace completed output atomically, never leave half a JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False, newline="") as handle:
            temp_path = Path(handle.name)
            handle.write(text)
        temp_path.replace(path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def write_json(path: Path, result: dict) -> None:
    compact = bool(result.get("frames"))
    _atomic_text(path, json.dumps(result, ensure_ascii=False, allow_nan=False,
                                 indent=None if compact else 2, separators=(",", ":") if compact else None) + "\n")


def write_csv(path: Path, result: dict) -> None:
    import io

    runs = result["runs"] if result["kind"] == "benchmark" else [result]
    rows = []
    for run in runs:
        config = run["config"]
        for summary in run["summary"]:
            rows.append({**config, **summary})
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    _atomic_text(path, output.getvalue())


def print_summary(result: dict) -> None:
    rows = result.get("aggregate", result.get("summary", []))
    print(f"\nOPTIMUS GRID / PREDICTIVE VISION LAB {__version__}")
    if result["kind"] == "benchmark":
        print(f"{len(result['runs'])} proeven · {len(result['scenarios'])} scenario's · seeds {result['seeds']}")
    else:
        config = result["config"]
        print(f"{result['scenario']['name']} · seed {config['seed']} · {config['frames']} frames · {config['width']}×{config['height']}")
    print()
    print(f"{'Strategie':<30} {'Events':>8} {'Gemist':>7} {'Analyses':>9} {'Delay* ms':>10} {'Model ms':>11}")
    print("-" * 81)
    for row in rows:
        delay = row["first_detection_median_ms"]
        delay_text = "—" if delay is None else f"{delay:.1f}"
        count_text = f"{row['detected_events']}/{row['event_count']}"
        print(f"{row['name']:<30} {count_text:>8} {row['missed_events']:>7} {row['escalations']:>9} {delay_text:>10} {row['modeled_cost_ms']:>11.2f}")
    print("\n* Mediaan gesimuleerde eerste-detectievertraging van gevonden events; gemiste events apart.")
    print("Model ms = aangenomen vergelijkings-/detector-kosten, geen gemeten AI-latency of energie.")
    print("Gemeten Python-rekentijd en overige metriek staan in de JSON/CSV-export.")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    arguments = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(arguments if arguments else ["compare"])
    try:
        if args.command in ("watch", "vision-setup", "stress", "vision-bench", "motion-lab", "forecast-bench"):
            from .vision.commands import execute
            execute(args)
            return 0
        if args.command == "video-tests":
            from .video_tests import run_video_tests

            report = run_video_tests(args.output, seed=args.seed, frames=args.frames)
            print(f"\nOPTIMUS GRID / VIDEO VALIDATION {__version__}")
            for clip in report["clips"]:
                sentinel = next(row for row in clip["decoded_summary"] if row["strategy"] == "sentinel")
                print(f"{clip['file']}: {clip['decoded_frame_count']} gedecodeerde frames; "
                      f"beeldmodel herkent {sentinel['detected_events']}/{sentinel['event_count']} gebeurtenissen; "
                      f"{sentinel['escalations']} analyses")
            print(f"Rapport: {args.output / 'report.json'}")
            print("Eigen synthetische, stille MP4's; geen validatie op echte camerabeelden.")
            return 0
        defaults = Config()
        config = Config(**{field.name: getattr(args, field.name, getattr(defaults, field.name)) for field in fields(Config)})
        if args.command == "serve":
            from .server import serve

            serve(config, host=args.host, port=args.port, open_browser=args.open)
            return 0
        if args.command == "benchmark":
            if len(args.seeds) * len(args.scenarios) * config.width * config.height * config.frames > 100_000_000:
                raise ValueError("benchmark exceeds the 100,000,000 cell-frame limit")
            result = run_benchmark(config, args.seeds, args.scenarios)
        else:
            result = run_experiment(config, include_trace=args.command == "replay")
        print_summary(result)
        if getattr(args, "json", None):
            write_json(args.json, result)
            print(f"JSON: {args.json}")
        if getattr(args, "csv", None):
            write_csv(args.csv, result)
            print(f"CSV:  {args.csv}")
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        return 130
    return 2
