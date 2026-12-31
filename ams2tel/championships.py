"""Championships: a name, a start and an end. Kept by the lap server for everybody.

Which races belong to one, and the standings, follow from the laps (web/ranking.js),
so nothing here can get out of step with them.
"""
import json
import math
import os
import re
import secrets
import time
from pathlib import Path

LAP_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9]{6}$")
POINTS = ("f1", "close")
MOST = 100


class Championships:
    def __init__(self, folder, lock, clock=time.time):
        self.path = Path(folder) / "championships.json"
        self.lock = lock
        self.clock = clock
        self.items = json.loads(self.path.read_text("utf-8")) if self.path.exists() else []

    def _save(self, items):
        temp = self.path.with_name(self.path.name + ".tmp")
        temp.write_text(json.dumps(items, indent=1), "utf-8")
        os.replace(temp, self.path)
        self.items = items

    def list(self, driver):
        with self.lock:
            return [dict(c, canEdit=self._may_edit(c, driver)) for c in self.items]

    @staticmethod
    def _may_edit(championship, driver):
        return driver["admin"] or championship["by"] == driver["name"]

    def change(self, driver, wish):
        """Carries out one request from a signed-in driver. Raises ValueError if it cannot."""
        if not isinstance(wish, dict):
            raise ValueError("bad request")
        with self.lock:
            if wish.get("action") == "start":
                return self._start(driver, wish)
            found = next((c for c in self.items if c["id"] == wish.get("id")), None)
            if not found:
                raise ValueError("That championship no longer exists.")
            if not self._may_edit(found, driver):
                raise PermissionError(f"Only {found['by']} or the admin can change this championship.")
            changed = dict(found)
            if wish["action"] == "end":
                changed["end"] = round(self.clock())
            elif wish["action"] == "reopen":
                changed["end"] = None
            elif wish["action"] == "skip":
                lap, on = wish.get("lap"), wish.get("on") is True
                if not (isinstance(lap, str) and LAP_ID.match(lap)):
                    raise ValueError("bad race")
                changed["skipped"] = [s for s in found["skipped"] if s != lap] + ([lap] if on else [])
                if len(changed["skipped"]) > 500:
                    raise ValueError("Too many races left out.")
            elif wish["action"] != "delete":
                raise ValueError("bad request")
            self._save([changed if c is found else c for c in self.items
                        if not (c is found and wish["action"] == "delete")])

    def _start(self, driver, wish):
        name = " ".join(str(wish.get("name") or "").split())
        if not 0 < len(name) <= 60:
            raise ValueError("Give it a name of up to 60 characters.")
        if any(c["name"].casefold() == name.casefold() for c in self.items):
            raise ValueError("There is already a championship with that name.")
        if len(self.items) >= MOST:
            raise ValueError("There are too many championships. Delete an old one first.")
        now, start = round(self.clock()), wish.get("start")
        if start is None:
            start = now
        if isinstance(start, bool) or not isinstance(start, (int, float)) or not math.isfinite(start) or not 0 < start <= now + 60:
            raise ValueError("bad start")
        if wish.get("points") not in POINTS:
            raise ValueError("bad points")
        self._save(self.items + [{"id": secrets.token_hex(6), "name": name, "by": driver["name"], "start": round(start),
                                  "end": None, "points": wish["points"], "bonus": wish.get("bonus") is True, "skipped": []}])
