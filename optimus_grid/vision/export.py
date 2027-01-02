"""Package a recorded demo into a self-contained HTML file, no network fetch."""

import argparse
import gzip
import json
from pathlib import Path

from ..cli import _atomic_text
from ..server import WEB_ROOT


def export(path: Path, motion=False, forecast=False):
    page, payload, name = (("forecast", "forecast", "forecastRecording") if forecast else
                           ("motion", "rig", "rigRecording") if motion else
                           ("watch", "take", "gridRecording"))
    html = (WEB_ROOT / f"{page}.html").read_text(encoding="utf-8")
    js = (WEB_ROOT / f"{page}.js").read_text(encoding="utf-8")
    raw = gzip.decompress((WEB_ROOT / f"{payload}.json.gz").read_bytes()).decode("utf-8")
    data = json.dumps(json.loads(raw), separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    html = html.replace('<link rel="icon" href="/icon.svg">', "")
    for style in dict.fromkeys(["watch", page]):
        css = (WEB_ROOT / f"{style}.css").read_text(encoding="utf-8")
        html = html.replace(f'<link rel="stylesheet" href="/{style}.css">', "<style>" + css + "</style>")
    html = html.replace(f'<script defer src="/{page}.js"></script>', "")
    if forecast:
        trace = json.loads((WEB_ROOT / "interrupts.json").read_text(encoding="utf-8"))
        hardware = json.dumps(trace, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
        html = html.replace("</body>", f"<script>window.irqRecording={hardware};</script></body>")
    html = html.replace("</body>", f"<script>window.{name}={data};\n{js}</script></body>")
    _atomic_text(path, html)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--motion", action="store_true", help="Exporteer de vier 3D-proeven.")
    choice.add_argument("--forecast", action="store_true", help="Exporteer de zes proeven van 0.5.")
    args = parser.parse_args()
    version = "-0.5" if args.forecast else "-0.4" if args.motion else ""
    export(Path(f"results/Optimus-Grid{version}.html"), args.motion, args.forecast)
