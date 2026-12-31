"""Serves the app's own screen and data, to this PC only."""
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .library import CloudError
from .pictures import MAX_REQUEST, picture_type

WEB = Path(__file__).parent / "web"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/ranking.js": ("ranking.js", "text/javascript; charset=utf-8"),
    "/analytics.js": ("analytics.js", "text/javascript; charset=utf-8"),
    "/pictures.js": ("pictures.js", "text/javascript; charset=utf-8"),
    "/championship.js": ("championship.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
}
LAP_PATH = re.compile(r"^/api/laps/([0-9-]+)$")
TRACK_PATH = re.compile(r"^/api/track/([0-9-]+)$")


def make_server(recorder, library, port):
    settings = library.settings

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, body, content_type="application/json", cache="no-store"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, value, status=200):
            self._send(status, json.dumps(value).encode())

        def _local(self):
            # Refuse requests that reached us through some other host name.
            host = self.headers.get("Host", "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def _trusted(self):
            # The custom header stops websites from changing things behind your back.
            return self._local() and self.headers.get("X-Telemetry") == "1"

        def do_GET(self):
            if not self._local():
                return self._json({"error": "forbidden"}, 403)
            path = self.path.split("?")[0]
            if path in STATIC:
                name, content_type = STATIC[path]
                return self._send(200, (WEB / name).read_bytes(), content_type)
            if path == "/api/status":
                return self._json(dict(recorder.status, sync=library.status))
            if path == "/api/laps":
                return self._json(library.list())
            if path == "/api/championships":
                return self._json(library.championships)
            if path == "/api/pictures":
                return self._json(library.pictures())
            if path.startswith("/api/picture/"):
                try:
                    picture = library.picture(path.removeprefix("/api/picture/"))
                except (CloudError, OSError) as error:
                    return self._json({"error": str(error)}, 502)
                return self._send(200, picture, picture_type(picture), "max-age=86400") if picture else self._json({"error": "not found"}, 404)
            if path == "/api/settings":
                values = settings.values
                return self._json({"server": values["server"], "gameName": values["gameName"],
                                   "hasKey": bool(values["key"])})
            match, track = LAP_PATH.match(path), TRACK_PATH.match(path)
            if match or track:
                try:
                    lap = library.get(match[1]) if match else library.track(track[1])
                except (CloudError, OSError, ValueError) as error:
                    return self._json({"error": str(error)}, 502)
                if lap:
                    return self._json(lap)
            self._json({"error": "not found"}, 404)

        def do_POST(self):
            if not self._trusted() or self.path not in ("/api/settings", "/api/championships", "/api/pictures"):
                return self._json({"error": "forbidden"}, 403)
            try:
                length = min(int(self.headers.get("Content-Length", 0)), MAX_REQUEST)
                new = json.loads(self.rfile.read(length))
                if self.path == "/api/championships":
                    return self._json(library.change_championship(new))
                if self.path == "/api/pictures":
                    return self._json(library.change_picture(new))
                if not new.get("key"):
                    new.pop("key", None)          # blank means "keep the saved key"
                settings.update(new)
            except (CloudError, ValueError, AttributeError) as error:
                return self._json({"error": str(error)}, 400)
            library.reconnect()
            self._json({"ok": True})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
