"""Creates a secret key per driver.  python make_keys.py YourName Friend1 Friend2 ...

The first name is the admin (can delete shared laps). Writes driver_keys.json
(upload it as a secret) and driver_keys.txt (send each friend their own line).
"""
import json
import secrets
import sys
from pathlib import Path

names = [n.strip() for n in sys.argv[1:] if n.strip()]
if not names:
    raise SystemExit(__doc__)
here = Path(__file__).parent
if (here / "driver_keys.json").exists():
    raise SystemExit("driver_keys.json already exists. Delete it first to issue new keys.")
keys = {secrets.token_urlsafe(24): {"name": n, "admin": i == 0} for i, n in enumerate(names)}
(here / "driver_keys.json").write_text(json.dumps(keys), encoding="utf-8")
(here / "driver_keys.txt").write_text(
    "".join(f"{v['name']}: {k}\n" for k, v in keys.items()), encoding="utf-8")
print("Wrote driver_keys.json and driver_keys.txt. Keep both private.")
