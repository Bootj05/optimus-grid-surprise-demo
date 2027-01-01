"""Package the recorded demo into a self-contained HTML file, no network fetch."""

import gzip
import json
from pathlib import Path

from ..cli import _atomic_text
from ..server import WEB_ROOT


def export(path: Path):
    html = (WEB_ROOT / "watch.html").read_text(encoding="utf-8")
    css = (WEB_ROOT / "watch.css").read_text(encoding="utf-8")
    js = (WEB_ROOT / "watch.js").read_text(encoding="utf-8")
    raw = gzip.decompress((WEB_ROOT / "take.json.gz").read_bytes()).decode("utf-8")
    data = json.dumps(json.loads(raw), separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    html = html.replace('<link rel="icon" href="/icon.svg">', "")
    html = html.replace('<link rel="stylesheet" href="/watch.css">', "<style>" + css + "</style>")
    html = html.replace('<script defer src="/watch.js"></script>', "")
    html = html.replace("</body>", f"<script>window.gridRecording={data};\n{js}</script></body>")
    _atomic_text(path, html)


if __name__ == "__main__":
    export(Path("results/Optimus-Grid.html"))
