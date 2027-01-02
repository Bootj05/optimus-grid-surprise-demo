"""Package a recorded demo into a self-contained HTML file, no network fetch."""

import argparse
import gzip
import json
from pathlib import Path

from ..cli import _atomic_text
from ..server import WEB_ROOT


def export(path: Path, motion=False):
    page, payload, name = (("motion", "rig", "rigRecording") if motion else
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
    html = html.replace("</body>", f"<script>window.{name}={data};\n{js}</script></body>")
    _atomic_text(path, html)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--motion", action="store_true", help="Exporteer de vier 3D-proeven.")
    use_motion = parser.parse_args().motion
    export(Path("results/Optimus-Grid-0.4.html" if use_motion else "results/Optimus-Grid.html"), use_motion)
