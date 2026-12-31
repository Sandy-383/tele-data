"""End-to-end sharing check against a locally running copy of the server.

In cloud/: put DRIVER_KEYS in .dev.vars, then `npx wrangler dev --port 8787 --persist-to NEW_FOLDER`.
It needs empty storage each time, because laps cannot be deleted afterwards.
"""
import base64
import json
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from ams2tel.library import CloudError, Library
from ams2tel.settings import Settings
from test_telemetry import record

def pc(folder, key, server):
    settings = Settings(folder)
    settings.update({"server": server, "key": key})
    return Library(folder, settings)


def check(label, ok):
    print(("PASS " if ok else "FAIL ") + label)
    if not ok:
        raise SystemExit(1)


def check_sharing(server):
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as c:
        record(Path(a) / "laps", 2)
        admin, friend, stranger = pc(a, "test-admin", server), pc(b, "test-friend", server), pc(c, "wrong-key", server)
        admin.sync()
        friend.sync()
        stranger.sync()
        shared = friend.list()
        check("friend sees the admin's two laps", len(shared) == 2 and all(m["shared"] for m in shared))
        check("name comes from the key", {m["driver"] for m in shared} == {"Admin"})
        lap = friend.get(shared[0]["id"])
        mine = admin.get(shared[0]["id"])
        check("downloaded data is identical", lap["data"] == mine["data"])
        check("wrong key sees nothing", stranger.list() == [] and "unknown driver key" in stranger.status)
        path = f"/api/laps/{shared[0]['id']}"
        for name, person in (("friend", friend), ("admin", admin)):
            try:
                person._call(path, "DELETE")
                refused = False
            except CloudError as error:
                refused = error.status == 403
            check(f"server refuses the {name}'s delete", refused)
        fake = base64.b64encode(json.dumps(dict(mine["meta"], lapTime=1.0)).encode()).decode()
        admin._call(path, "PUT", b"changed", {"X-Lap-Meta": fake})
        friend.sync()
        same = next(m for m in friend.list() if m["id"] == shared[0]["id"])
        check("a saved lap cannot be replaced", same["lapTime"] == mine["meta"]["lapTime"]
              and friend._call(path) == admin._call(path) != b"changed")
        check("both laps are still there", len(friend.list()) == 2 and len(admin.list()) == 2)


if __name__ == "__main__":
    check_sharing("http://127.0.0.1:8787")
