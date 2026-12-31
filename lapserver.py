"""The lap server for the server laptop. Stores every driver's laps on this computer.

Listens only on this computer; a Cloudflare Tunnel gives it an https address on
your domain that the drivers' programs can reach. The same address opened in a
browser shows the race pages, after signing in with a driver key. Speaks the same protocol as cloud/src/worker.js.
"""
import argparse
import base64
import hmac
import json
import math
import os
import re
import secrets
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ams2tel.championships import Championships
from ams2tel.pictures import MAX_REQUEST, Pictures, picture_type
from ams2tel.website import Website, read_wish

MAX_BYTES = 3 * 1024 * 1024
MIN_FREE_DISK = 1024 ** 3
LAP = re.compile(r"^/api/laps/([0-9]{8}-[0-9]{6}-[0-9]{6})$")
TEXT = ("track", "variation", "car", "carClass", "compound", "recorded", "gameName")
NUMBERS = ("session", "trackLength", "lapTime", "trackTemp")
OPTIONAL = ("lapNumber", "endedAt", "raceStart", "position", "finished")


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def clean_meta(header):
    raw = json.loads(base64.b64decode(header or "", validate=True))
    if not isinstance(raw, dict):
        raise ValueError("bad lap description")
    meta = {k: str(raw.get(k) or "")[:80] for k in TEXT}
    for k in NUMBERS:
        if not is_number(raw.get(k)):
            raise ValueError(f"bad {k}")
        meta[k] = raw[k]
    if not meta["track"] or meta["lapTime"] <= 0:
        raise ValueError("missing track or lap time")
    for k in OPTIONAL:
        if is_number(raw.get(k)):
            meta[k] = raw[k]
    meta["valid"] = raw.get("valid") is True
    meta["drsFitted"] = raw.get("drsFitted") is True
    sectors = raw.get("sectors")
    meta["sectors"] = [s for s in sectors if is_number(s)][:5] if isinstance(sectors, list) else []
    return meta


def write_file(path, data):
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(data)
    os.replace(temp, path)        # never leaves a half-written file under the real name


class Store:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.laps = self.folder / "laps"
        self.laps.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.keys_file = self.folder / "drivers.json"
        self.drivers = json.loads(self.keys_file.read_text("utf-8")) if self.keys_file.exists() else {}
        self.championships = Championships(self.folder, self.lock)
        self.pictures = Pictures(self.folder, self.lock)
        self.metas = {}
        for path in self.laps.glob("*.meta.json"):
            try:
                meta = json.loads(path.read_text("utf-8"))
                if self.body(meta["id"]).is_file():
                    self.metas[meta["id"]] = meta
            except (OSError, ValueError, KeyError):
                print(f"Skipped unreadable file {path.name}")

    def body(self, lap_id):
        return self.laps / f"{lap_id}.json.gz"

    # ---------- drivers ----------
    def _save_drivers(self, drivers):
        write_file(self.keys_file, json.dumps(drivers, indent=1).encode())
        self.drivers = drivers

    def add_driver(self, name):
        with self.lock:
            if not name or len(name) > 40:
                raise ValueError("Give a name of up to 40 characters.")
            if any(d["name"].casefold() == name.casefold() for d in self.drivers.values()):
                raise ValueError(f"{name} already has a key.")
            key = secrets.token_urlsafe(24)
            # the first driver added is the admin
            self._save_drivers({**self.drivers, key: {"name": name, "admin": not self.drivers}})
            return key

    def remove_driver(self, name):
        with self.lock:
            left = {k: d for k, d in self.drivers.items() if d["name"].casefold() != name.casefold()}
            if len(left) == len(self.drivers):
                raise ValueError(f"No driver called {name}.")
            if left and not any(d["admin"] for d in left.values()):
                raise ValueError("That is the admin, who cannot be removed.")
            self._save_drivers(left)

    def driver_for(self, key):
        found = None
        for known, driver in list(self.drivers.items()):
            if hmac.compare_digest(known.encode(), key.encode()):
                found = driver
        return found

    # ---------- laps ----------
    def add_lap(self, lap_id, meta, body):
        with self.lock:
            if lap_id in self.metas:      # a saved lap never changes
                return
            write_file(self.body(lap_id), body)
            write_file(self.laps / f"{lap_id}.meta.json", json.dumps(meta).encode())
            self.metas[lap_id] = meta


def make_lap_server(store, port):
    website = Website(store)

    class Handler(BaseHTTPRequestHandler):
        timeout = 60              # drop connections that stall
        server_version, sys_version = "LapServer", ""

        def log_message(self, *args):
            pass

        def _send(self, status, body, content_type="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, value, status=200):
            self._send(status, json.dumps(value).encode())

        def do_POST(self):
            kept = {"/api/championships": (store.championships, 2000),
                    "/api/pictures": (store.pictures, MAX_REQUEST)}.get(self.path)
            if not kept:
                return website.post(self, self.path.split("?")[0])
            driver = store.driver_for(self.headers.get("Authorization", "").removeprefix("Bearer "))
            if not driver:
                self.close_connection = True
                return self._json({"error": "unknown driver key"}, 401)
            answer, status = read_wish(self, driver, *kept)
            self._json(answer, status)

        def _handle(self):
            page = self.path.split("?")[0]
            if self.command == "GET" and website.handles(page):
                return website.get(self, page)
            key = self.headers.get("Authorization", "").removeprefix("Bearer ")
            driver = store.driver_for(key)
            if not driver:
                return self._json({"error": "unknown driver key"}, 401)
            method = self.command
            if method == "GET" and self.path == "/api/me":
                return self._json({"name": driver["name"], "admin": driver["admin"]})
            if method == "GET" and self.path == "/api/laps":
                with store.lock:
                    return self._json(list(store.metas.values()))
            if method == "GET" and self.path == "/api/championships":
                return self._json(store.championships.list(driver))
            if method == "GET" and self.path == "/api/pictures":
                return self._json(store.pictures.list(driver))
            if method == "GET" and self.path == "/api/suits":
                return self._json(store.pictures.list_suits())
            if method == "GET" and self.path.startswith("/api/picture/"):
                picture = store.pictures.get(self.path.removeprefix("/api/picture/"))
                return self._send(200, picture, picture_type(picture)) if picture else self._json({"error": "not found"}, 404)
            match = LAP.match(self.path)
            if not match:
                return self._json({"error": "not found"}, 404)
            lap_id = match[1]
            if method == "GET":
                if lap_id not in store.metas:
                    return self._json({"error": "not found"}, 404)
                return self._send(200, store.body(lap_id).read_bytes(), "application/gzip")
            if method == "DELETE":
                return self._json({"error": "saved laps cannot be deleted"}, 403)
            self._upload(lap_id, driver)

        def _upload(self, lap_id, driver):
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                length = 0
            if not 0 < length <= MAX_BYTES:
                self.close_connection = True
                return self._json({"error": "bad size"}, 413)
            body = self.rfile.read(length)
            if len(body) != length:
                self.close_connection = True
                return
            existing = store.metas.get(lap_id)
            if existing:
                if existing["driver"] == driver["name"]:
                    return self._json({"ok": True})
                return self._json({"error": "id already used"}, 409)
            try:
                meta = clean_meta(self.headers.get("X-Lap-Meta"))
            except ValueError as error:
                return self._json({"error": str(error)}, 400)
            if shutil.disk_usage(store.laps).free < MIN_FREE_DISK:
                return self._json({"error": "the server laptop's disk is almost full"}, 507)
            # The name comes from the key, so nobody can upload as somebody else.
            meta.update(id=lap_id, driver=driver["name"])
            store.add_lap(lap_id, meta, body)
            print(f"{time.strftime('%H:%M')}  {driver['name']}: {meta['track']}, {meta['lapTime']:.3f} s")
            self._json({"ok": True}, 201)

        do_GET = do_PUT = do_DELETE = _handle

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


HELP = "Commands: keys | add NAME | remove NAME | quit"


def show_keys(store):
    for key, driver in store.drivers.items():
        print(f"  {driver['name']}{' (admin)' if driver['admin'] else ''}: {key}")


def command(store, line):
    """Runs one typed command. Returns False to quit."""
    word, _, name = line.strip().partition(" ")
    name = name.strip()
    try:
        if word == "keys":
            show_keys(store)
        elif word == "add":
            print(f"  {name}: {store.add_driver(name)}")
        elif word == "remove":
            store.remove_driver(name)
            print(f"  {name}'s key no longer works. Their laps are kept.")
        elif word == "quit":
            return False
        elif word:
            print(HELP)
    except ValueError as error:
        print(error)
    return True


def main():
    parser = argparse.ArgumentParser(description="AMS2 lap server")
    parser.add_argument("--data", default=str(Path.home() / "AMS2LapServer"))
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()
    store = Store(args.data)
    try:
        server = make_lap_server(store, args.port)
    except OSError:
        print(f"Port {args.port} is in use. Is the lap server already running?")
        time.sleep(8)
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"AMS2 lap server is running on port {args.port}. Keep this window open.")
    print(f"Laps are stored in {store.laps} ({len(store.metas)} so far)")
    try:
        if not store.drivers:
            names = input("\nFirst start. Type the driver names separated by commas, yours first:\n> ")
            for name in names.split(","):
                command(store, f"add {name}") if name.strip() else None
            print("Send each driver only their own key.")
        print(HELP)
        while command(store, input("> ")):
            pass
    except EOFError:              # started without a keyboard, for example by a scheduler
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    server.shutdown()


if __name__ == "__main__":
    main()
