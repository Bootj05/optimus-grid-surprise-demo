"""CLI surface. Keep optional binary dependencies out of the simulator."""

from __future__ import annotations

from pathlib import Path

from .assets import SAMPLE, WEIGHTS, prepare


def register(commands):
    setup = commands.add_parser("vision-setup", help="Download en controleer de NanoDet-gewichten.")
    setup.add_argument("--sample", action="store_true", help="Haal ook de opnamen met voetgangers en fietsers op.")
    rig = commands.add_parser("motion-lab", help="Draai de 3D-proeven met twee gescheiden camera’s.")
    rig.add_argument("--seeds", type=int, nargs="+", default=[7])
    rig.add_argument("--native", action="store_true")
    rig.add_argument("--no-feedback", action="store_true", help="Schakel extra controles vanuit sporen uit.")
    rig.add_argument("--record", type=Path, help="Bewaar de eerste seed als herhaling (.json.gz).")
    rig.add_argument("--json", type=Path, default=Path("results/motion.json"))
    bench = commands.add_parser("forecast-bench", help="Vergelijk 0.4 en 0.5 onder hetzelfde herkenningsbudget.")
    bench.add_argument("--seeds", type=int, nargs="+", default=[7])
    bench.add_argument("--tiles", type=int, default=12)
    bench.add_argument("--videos", action="store_true", help="Neem ook beide NanoDet-opnamen mee.")
    bench.add_argument("--repeats", type=int, default=3, help="Aantal metingen per echte video.")
    bench.add_argument("--record", type=Path, help="Bewaar de eerste seed als herhaling (.json.gz).")
    bench.add_argument("--json", type=Path, default=Path("results/forecast.json"))
    for name, description in (
        ("watch", "Bekijk aandacht en herkenning tijdens het afspelen van een video."),
        ("stress", "Meet de onafhankelijke aandachtslaag bij trage herkenning."),
        ("vision-bench", "Vergelijk NanoDet op dezelfde beelden met vaste timers."),
    ):
        parser = commands.add_parser(name, help=description)
        parser.add_argument("video", type=Path, default=SAMPLE, nargs="?")
        parser.add_argument("--frames", type=int, default=795 if name == "watch" else 96)
        parser.add_argument("--native", action="store_true", help="Bouw en gebruik de Linux C++17-scan.")
        parser.add_argument("--motion", action="store_true",
                            help="Schat camerabeweging en lichtwissels. Volg objecten bij watch en stress.")
        if name != "vision-bench":
            parser.add_argument("--predict", action="store_true", help="Gebruik drie voorspellingen per spoor.")
            parser.add_argument("--tiles", type=int, default=12, help="Gedeeld aantal extra modeltegels per frame.")
            parser.add_argument("--hz", type=float, default=5., help="Aanvragen per seconde met --predict, buffer van 2.")
            parser.add_argument("--feedback", action="store_true", help="Activeer --motion en spoorgebonden hercontroles.")
        if name == "watch":
            parser.add_argument("--port", type=int, default=8765)
            parser.add_argument("--open", action="store_true")
        else:
            parser.add_argument("--json", type=Path, default=Path(f"results/{name}.json"))
        if name == "stress":
            parser.add_argument("--delay-ms", type=int, default=500)
        elif name == "vision-bench":
            parser.add_argument("--labels", type=Path)
            parser.add_argument("--deadline-ms", type=int, default=350)


def execute(args):
    if args.command == "vision-setup":
        prepare(args.sample)
        return
    try:
        import cv2
        from .detector import NanoDet
        from .stream import stream
    except ImportError as exc:
        raise RuntimeError("Installeer de videolaag met python3 -m pip install -r requirements-vision.txt"
                           f" ({exc})") from exc
    from ..cli import write_json
    from ..core import Config
    if args.command in ("motion-lab", "forecast-bench"):
        if args.record and (args.record.resolve() == args.json.resolve()
                            or not args.record.name.endswith(".json.gz")):
            raise ValueError("Kies een apart .json.gz-bestand voor de herhaling.")
        if args.command == "forecast-bench":
            from ..rig.budget import suite
            from .assets import BIKES
            if args.json.resolve() in {p.resolve() for p in (SAMPLE, BIKES, WEIGHTS)}:
                raise ValueError("Kies een apart uitvoerpad.")
            write_json(args.json, suite(args.seeds, args.tiles, args.repeats, args.record, args.videos))
        else:
            from ..rig.trial import suite
            write_json(args.json, suite(args.seeds, args.native, args.record, not args.no_feedback))
        return
    if not WEIGHTS.is_file() or not args.video.is_file():
        raise ValueError("Controleer het videopad en draai python3 demo.py vision-setup --sample.")
    if not 1 <= args.frames <= 100_000:
        raise ValueError("Kies 1 t/m 100000 frames.")
    cv2.setNumThreads(1)
    if getattr(args, "predict", False):
        from .forecast import ScenarioMemory
        ScenarioMemory(args.tiles, args.hz)  # Validate before a web session starts.
    if args.command == "watch":
        from ..server import serve
        from .feed import Feed
        serve(Config(), port=args.port, open_browser=args.open,
              feed=Feed(args.video, args.frames, NanoDet(), args.native, args.motion, args.feedback,
                        predict=args.predict, tiles=args.tiles, hz=args.hz))
        return
    if args.json.resolve() in {args.video.resolve(), WEIGHTS.resolve()} or (
            getattr(args, "labels", None) and args.json.resolve() == args.labels.resolve()):
        raise ValueError("Kies een apart uitvoerpad.")
    if args.command == "stress":
        from .assets import DIGEST, checksum
        result = next(stream(args.video, args.frames, NanoDet(), args.delay_ms, native=args.native, motion=args.motion,
                             feedback=args.feedback, predict=args.predict, tiles=args.tiles, hz=args.hz))
        result.update(sha256=checksum(args.video), video=args.video.name, model_sha256=DIGEST)
        print(f"{result['frames']} frames, {result['stats']['completed']} analyses, "
              f"P99 aandacht {result['attention_p99_ms']} ms, "
              f"P99 herkenning {result['recognition_p99_ms']} ms")
    else:
        from .benchmark import compare
        result = compare(args.video, args.frames, args.labels, args.deadline_ms, args.native, args.motion)
        for row in result["runs"]:
            hits = row["on_time"] if row["on_time"] is not None else "—"
            print(f"{row['policy']:10s} {row['stride']}/{row['phase']}   {row['calls']:5d} analyses   "
                  f"{row['cpu_ms']:8.1f} ms CPU   op tijd {hits}")
    write_json(args.json, result)
    print(f"Rapport opgeslagen in {args.json}")
