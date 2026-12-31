"""Laps on this PC plus the shared laps on Cloudflare."""
import base64
import gzip
import io
import json
import math
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path

from . import events
from .pictures import picture_type, split_name
from .recorder import COLUMNS
from .tracks import Tracks

NOT_SHARED = "Championships are shared through the server laptop. Connect to it in Settings first."
LAP_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9]{6}$")
MAX_LAP_BYTES = 30 * 1024 * 1024


class CloudError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def check_columns(data):
    """Refuse lap data that would break the charts."""
    lengths = set()
    for name in COLUMNS:
        column = data[name]
        if not isinstance(column, list) or not all(map(_number, column)):
            raise ValueError(f"bad column {name}")
        lengths.add(len(column))
    if len(lengths) != 1 or lengths.pop() < 2:
        raise ValueError("columns differ in length")


def check_meta(meta):
    if not (LAP_ID.match(str(meta.get("id"))) and _number(meta.get("lapTime"))
            and _number(meta.get("trackLength")) and isinstance(meta.get("sectors"), list)):
        raise ValueError("bad lap description")


class Library:
    def __init__(self, data_dir, settings):
        self.settings = settings
        self.lap_dir = Path(data_dir) / "laps"
        self.cache_dir = Path(data_dir) / "cache"
        for folder in (self.lap_dir, self.cache_dir):
            folder.mkdir(parents=True, exist_ok=True)
        self._uploaded_file = Path(data_dir) / "uploaded.json"
        try:
            self._uploaded = set(json.loads(self._uploaded_file.read_text("utf-8")))
        except (OSError, ValueError):
            self._uploaded = set()
        self._meta_cache = {}
        self.tracks = Tracks(lambda lap_id: self.get(lap_id)["data"])
        self._remote = None            # None until the server has answered
        self._rejected = set()
        self.championships = {"list": [], "error": NOT_SHARED}
        self._pictures, self._pictures_error = {}, None
        self._suits = None              # None: the lap server is too old to keep background colours
        self.me = None
        self.wake = threading.Event()
        self.status = "Sharing is off. Add the server in Settings."

    # ---------- server ----------
    def _call(self, path, method="GET", body=None, headers=None):
        values = self.settings.values
        request = urllib.request.Request(values["server"] + path, data=body, method=method, headers={
            "Authorization": f"Bearer {values['key']}", "User-Agent": "Mozilla/5.0 (compatible; AMS2Telemetry/1.0)",
            **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read(MAX_LAP_BYTES)
        except urllib.error.HTTPError as error:
            try:
                message = json.loads(error.read())["error"]
            except (ValueError, KeyError, TypeError):
                message = {
                    403: "blocked by Cloudflare's bot check, tell the admin (error 403)",
                    502: "the lap server program is not running (error 502)",
                    530: "the server laptop is offline (error 530)",
                }.get(error.code, f"server error {error.code}")
            raise CloudError(message, error.code) from None
        except (OSError, ValueError) as error:
            raise CloudError(f"cannot reach the server ({getattr(error, 'reason', error)})") from None

    def reconnect(self):
        self.me, self._remote = None, None
        self._rejected.clear()
        self.championships = {"list": [], "error": "Connecting to the server laptop…"}
        self.status = "Connecting…"
        self.wake.set()

    def sync(self):
        """Upload anything new, then refresh the shared list."""
        values = self.settings.values
        if not values["server"] or not values["key"]:
            self.me, self._remote = None, None
            self.status = "Sharing is off. Add the server in Settings."
            self.championships = {"list": [], "error": NOT_SHARED}
            return
        try:
            if self.me is None:
                self.me = json.loads(self._call("/api/me"))
            failed = None
            for meta in self._local():
                if meta["id"] in self._uploaded or meta["id"] in self._rejected:
                    continue
                try:
                    self._upload(meta)
                except CloudError as error:
                    if error.status not in (400, 409, 413):
                        raise
                    self._rejected.add(meta["id"])
                    failed = str(error)
            remote = {}
            for meta in json.loads(self._call("/api/laps")):
                try:
                    check_meta(meta)
                    remote[meta["id"]] = meta
                except (ValueError, AttributeError):
                    continue
            self._remote = remote
            self._fetch_championships()
            self._fetch_pictures()
            self._fetch_suits()
            self.status = f"Shared as {self.me['name']}" + (f". A lap was refused: {failed}" if failed else "")
        except CloudError as error:
            self.status = f"Not synced: {error}"
        except (ValueError, KeyError, TypeError):
            self.status = "Not synced: that address is not a lap server"

    def _fetch_championships(self):
        try:
            self.championships = {"list": json.loads(self._call("/api/championships")), "error": None}
        except CloudError as error:
            if error.status != 404:
                raise
            self.championships = {"list": [], "error": "The server laptop needs the newest AMS2LapServer.exe for championships."}

    def change_championship(self, wish):
        if self.championships["error"]:
            raise CloudError(self.championships["error"])
        answer = self._call("/api/championships", "POST", json.dumps(wish).encode())
        self.championships = {"list": json.loads(answer), "error": None}
        return self.championships

    def _fetch_pictures(self):
        try:
            self._pictures, self._pictures_error = json.loads(self._call("/api/pictures")), None
        except CloudError as error:
            if error.status != 404:
                raise
            self._pictures, self._pictures_error = {}, "The server laptop needs the newest AMS2LapServer.exe for pictures."

    def _fetch_suits(self):
        try:
            self._suits = json.loads(self._call("/api/suits"))
        except CloudError as error:
            if error.status != 404:
                raise
            self._suits = None

    def pictures(self):
        return {"pictures": self._pictures, "suits": self._suits, "me": self.me and self.me["name"], "error": self._pictures_error}

    def change_picture(self, wish):
        if not self.me or self._pictures_error:
            raise CloudError(self._pictures_error or "not connected to the server laptop")
        self._pictures = json.loads(self._call("/api/pictures", "POST", json.dumps(wish).encode()))
        self._fetch_suits()
        return self.pictures()

    def picture(self, name):
        """A picture's bytes. The id changes with the picture, so a kept copy is never out of date."""
        picture_id, whole = split_name(name)
        if picture_id not in self._pictures.values():
            return None
        path = self.cache_dir / f"{picture_id}.{'full' if whole else 'jpg'}"
        if not path.is_file():
            try:
                data = self._call(f"/api/picture/{name}")
            except CloudError as error:
                if whole and error.status == 404:            # an older lap server only has the round part
                    return self.picture(picture_id)
                raise
            if not picture_type(data):
                raise CloudError("that picture is damaged")
            path.write_bytes(data)
        return path.read_bytes()

    def _upload(self, meta):
        raw = (self.lap_dir / f"{meta['id']}.json").read_bytes()
        summary = dict(json.loads(raw)["meta"], gameName=meta.get("driver", ""))
        encoded = base64.b64encode(json.dumps(summary).encode()).decode()
        self._call(f"/api/laps/{meta['id']}", "PUT", gzip.compress(raw),
                   {"Content-Type": "application/gzip", "X-Lap-Meta": encoded})
        self._uploaded.add(meta["id"])
        self._uploaded_file.write_text(json.dumps(sorted(self._uploaded)), "utf-8")

    def run(self, stop, every=20):
        while not stop.is_set():
            try:
                self.sync()
            except Exception as error:      # never let syncing die quietly
                self.status = f"Sync error: {error!r}"
            self.wake.wait(every)
            self.wake.clear()

    # ---------- laps ----------
    def _local(self):
        laps = []
        for path in self.lap_dir.glob("*.json"):
            try:
                stamp = path.stat().st_mtime_ns
                if path not in self._meta_cache or self._meta_cache[path][0] != stamp:
                    meta = json.loads(path.read_text("utf-8"))["meta"]
                    check_meta(meta)
                    self._meta_cache[path] = (stamp, meta)
                laps.append(self._meta_cache[path][1])
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return laps

    def list(self):
        remote = self._remote
        laps = {}
        for meta in self._local():
            # An uploaded lap that is not on the server was deleted there, which older versions allowed.
            if remote is not None and meta["id"] in self._uploaded and meta["id"] not in remote:
                continue
            driver = self.me["name"] if self.me else meta.get("driver")
            laps[meta["id"]] = dict(meta, driver=driver, shared=False)
        for lap_id, meta in (remote or {}).items():
            laps[lap_id] = {**laps.get(lap_id, {}), **meta, "shared": True}
        found = events.assign(laps.values())
        for lap_id, meta in laps.items():
            meta["event"] = found.get(lap_id)
        return sorted(laps.values(), key=lambda m: m["id"], reverse=True)

    def get(self, lap_id):
        listed = next((m for m in self.list() if m["id"] == lap_id), None)
        if not listed:
            return None
        for folder in (self.lap_dir, self.cache_dir):
            path = folder / f"{lap_id}.json"
            if path.is_file():
                data = json.loads(path.read_text("utf-8"))["data"]
                break
        else:
            packed = self._call(f"/api/laps/{lap_id}")
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(packed)) as stream:
                    raw = stream.read(MAX_LAP_BYTES)
                data = json.loads(raw)["data"]
                check_columns(data)
            except (OSError, EOFError, ValueError, KeyError, TypeError):
                raise CloudError("that shared lap is damaged") from None
            (self.cache_dir / f"{lap_id}.json").write_bytes(raw)
        return {"meta": listed, "data": data}

    def track(self, lap_id):
        return self.tracks.get(self.list(), lap_id)
