"""Small local HTTP server: whitelisted static assets and read-only simulation."""

from __future__ import annotations

from dataclasses import fields
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from urllib.parse import parse_qs, urlsplit
import webbrowser

from . import __version__
from .core import Config
from .experiment import run_experiment
from .scenarios import SCENARIOS
from .strategies import STRATEGIES

WEB_ROOT = Path(__file__).resolve().parent.parent / "web"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/forecast": ("forecast.html", "text/html; charset=utf-8"),
    "/forecast.js": ("forecast.js", "text/javascript; charset=utf-8"),
    "/forecast.css": ("forecast.css", "text/css; charset=utf-8"),
    "/interrupts.json": ("interrupts.json", "application/json"),
    "/forecast.json": ("forecast.json.gz", "application/json"),
    "/motion": ("motion.html", "text/html; charset=utf-8"),
    "/motion.js": ("motion.js", "text/javascript; charset=utf-8"),
    "/motion.css": ("motion.css", "text/css; charset=utf-8"),
    "/rig.json": ("rig.json.gz", "application/json"),
    "/watch": ("watch.html", "text/html; charset=utf-8"),
    "/watch.js": ("watch.js", "text/javascript; charset=utf-8"),
    "/watch.css": ("watch.css", "text/css; charset=utf-8"),
    "/take.json": ("take.json.gz", "application/json"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/favicon.ico": ("icon.svg", "image/svg+xml"),
}


def config_from_query(query: str, defaults: Config) -> Config:
    params = parse_qs(query, keep_blank_values=True, max_num_fields=30)
    names = {field.name for field in fields(Config)}
    unknown = set(params) - names
    if unknown:
        raise ValueError("unknown parameter: " + ", ".join(sorted(unknown)))
    values = defaults.to_dict()
    integers = {"width", "height", "frames", "step", "refresh_frames", "seed", "tile_size"}
    for key, entries in params.items():
        if len(entries) != 1 or not entries[0]:
            raise ValueError(f"provide exactly one non-empty value for {key}")
        raw = entries[0]
        values[key] = raw if key == "scenario" else int(raw) if key in integers else float(raw)
    config = Config(**values)
    if config.frames > 360 or config.width > 64 or config.height > 48 or config.width * config.height * config.frames > 216_000:
        raise ValueError("browser limit: <=360 frames, <=64×48 grid, <=216,000 cell-frames; use CLI for larger runs")
    return config


def make_server(config: Config | None = None, host: str = "127.0.0.1", port: int = 8765, *, feed=None) -> ThreadingHTTPServer:
    defaults = Config() if config is None else config
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("port must be between 0 and 65535")
    slots = threading.BoundedSemaphore(1)

    class Handler(BaseHTTPRequestHandler):
        server_version = "OptimusGrid/" + __version__
        sys_version = ""

        def _respond(self, status: int, data: bytes, content_type: str, head_only: bool = False) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            if urlsplit(self.path).path in ("/take.json", "/rig.json", "/forecast.json") and status == 200:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            if not head_only:
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def _json(self, status: int, payload: dict, head_only: bool = False) -> None:
            data = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
            self._respond(status, data, "application/json; charset=utf-8", head_only)

        def _stream(self, query, head_only):
            if head_only or feed is None:
                self._json(405 if head_only else 404, {"error": "no live stream"}, head_only)
                return
            params = parse_qs(query, keep_blank_values=True, max_num_fields=1)
            if set(params) - {"delay"} or params.get("delay", ["0"])[0] not in ("0", "500"):
                raise ValueError("use delay=0 or delay=500")
            delay = int(params.get("delay", ["0"])[0])
            if not slots.acquire(blocking=False):
                self._json(503, {"error": "De vorige proef loopt nog."})
                return
            packets = feed.packets(delay)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.connection.settimeout(8)
                for packet in packets:
                    message = json.dumps(packet, allow_nan=False, separators=(",", ":"))
                    self.wfile.write(message.encode("utf-8") + b"\n")
                    self.wfile.flush()
            except OSError:
                pass  # Reader disconnected. Cancel pending previews and inference.
            finally:
                packets.close()
                slots.release()

        def do_GET(self) -> None:
            self._get(False)

        def do_HEAD(self) -> None:
            self._get(True)

        def _get(self, head_only: bool) -> None:
            try:
                if len(self.path) > 4096:
                    self._json(414, {"error": "request URI too long"}, head_only)
                    return
                url = urlsplit(self.path)
                if url.path in STATIC:
                    filename, mime = STATIC[url.path]
                    self._respond(200, (WEB_ROOT / filename).read_bytes(), mime, head_only)
                elif url.path == "/api/watch-info":
                    self._json(200, {"live": feed is not None, "native": bool(feed and feed.native),
                                     "motion": bool(getattr(feed, "motion", False)), "name": feed.path.name if feed else "vtest.avi"}, head_only)
                elif url.path == "/api/watch":
                    self._stream(url.query, head_only)
                elif url.path == "/api/catalog":
                    self._json(200, {"version": __version__, "defaults": defaults.to_dict(),
                                     "scenarios": SCENARIOS, "strategies": STRATEGIES}, head_only)
                elif url.path == "/api/health":
                    self._json(200, {"ok": True, "version": __version__}, head_only)
                elif url.path == "/api/run":
                    if head_only:
                        self._json(405, {"error": "use GET for /api/run"}, True)
                        return
                    selected = config_from_query(url.query, defaults)
                    if not slots.acquire(blocking=False):
                        self._json(503, {"error": "an experiment is running; retry after it finishes"})
                        return
                    try:
                        self._json(200, run_experiment(selected))
                    finally:
                        slots.release()
                else:
                    self._json(404, {"error": "not found"}, head_only)
            except ValueError as exc:
                self._json(400, {"error": str(exc)}, head_only)
            except (OSError, RuntimeError) as exc:
                self.log_error("request failed: %s", exc)
                self._json(500, {"error": "could not complete request; see server log"}, head_only)

    return ThreadingHTTPServer((host, port), Handler)


def serve(config: Config, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False, *, feed=None) -> None:
    server = make_server(config, host, port, feed=feed)
    address = f"http://{host}:{server.server_port}/"
    if feed is not None:
        address += "watch"
    print(f"Optimus Grid {__version__}: {address}", flush=True)
    print("Lokale demonstrator · offline · stop met Ctrl+C", flush=True)
    if host not in ("127.0.0.1", "localhost"):
        print("Luistert op een netwerkadres. Deze ontwikkelserver heeft geen accounts of TLS.", flush=True)
    if open_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
