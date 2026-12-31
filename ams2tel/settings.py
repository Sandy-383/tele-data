"""Settings kept in the data folder: server address, driver key, in-game name."""
import json
import os
import threading
from pathlib import Path
from urllib.parse import urlsplit


def default_data_dir():
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AMS2Telemetry"


class Settings:
    def __init__(self, data_dir):
        self.path = Path(data_dir) / "settings.json"
        self._lock = threading.Lock()
        self.values = {"server": "", "key": "", "gameName": ""}
        try:
            saved = json.loads(self.path.read_text("utf-8"))
            self.values.update({k: str(saved[k]) for k in self.values if k in saved})
        except (OSError, ValueError):
            pass

    def update(self, new):
        values = dict(self.values)
        for k in values:
            if isinstance(new.get(k), str):
                values[k] = new[k].strip()
        values["server"] = values["server"].rstrip("/")
        if values["server"]:
            url = urlsplit(values["server"])
            local = url.hostname in ("127.0.0.1", "localhost")
            if not url.hostname or not (url.scheme == "https" or (url.scheme == "http" and local)):
                raise ValueError("The server address must start with https://")
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(values), "utf-8")
            self.values = values
