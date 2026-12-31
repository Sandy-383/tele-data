"""Profile pictures, kept by the lap server. Each driver can only change their own.

Each picture has a round part of 256 x 256, shown beside the name, and the whole photo,
shown large for whoever leads. The browser makes both before sending them, which also
drops hidden details such as where the photo was taken.
"""
import base64
import hashlib
import json
import os
import re
from pathlib import Path

PICTURE_ID = re.compile(r"^[0-9a-f]{32}$")
COLOUR = re.compile(r"#[0-9a-f]{6}")
MAX_PICTURE = 150_000
MAX_WHOLE = 600_000
MAX_REQUEST = (MAX_PICTURE + MAX_WHOLE) * 4 // 3 + 300


def picture_type(data, most=MAX_WHOLE):
    """The kind of picture, or None if it is not one we accept. WebP keeps a cut-out background."""
    if 100 < len(data) <= most:
        if data[:3] == b"\xff\xd8\xff" and data[-2:] == b"\xff\xd9":
            return "image/jpeg"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
    return None


def _decode(image, most):
    data = base64.b64decode(image, validate=True) if isinstance(image, str) else b""
    if not picture_type(data, most):
        raise ValueError("That is not a usable picture.")
    return data


def split_name(name):
    """"<id>" is the round part, "<id>/full" the whole photo. Returns the id and whether it is whole."""
    picture_id, _, kind = name.partition("/")
    return (picture_id, kind == "full") if PICTURE_ID.fullmatch(picture_id) and kind in ("", "full") else (None, False)


class Pictures:
    def __init__(self, folder, lock):
        self.folder = Path(folder) / "pictures"
        self.index = self.folder / "pictures.json"
        self.lock = lock
        self.items = json.loads(self.index.read_text("utf-8")) if self.index.exists() else {}

        self.suit_index = self.folder / "suits.json"
        self.suits = json.loads(self.suit_index.read_text("utf-8")) if self.suit_index.exists() else {}

    def list_suits(self):
        """{driver name: [colour, colour]} of those who chose the background behind their photo themselves."""
        with self.lock:
            return dict(self.suits)

    def list(self, driver):
        """{driver name: picture id}. The id changes with the picture, so browsers can keep it."""
        with self.lock:
            return dict(self.items)

    def get(self, name):
        picture_id, whole = split_name(name)
        if picture_id not in self.items.values():
            return None
        path = self.folder / f"{picture_id}.full"
        if not whole or not path.exists():                  # saved before whole photos were kept
            path = self.folder / f"{picture_id}.jpg"
        return path.read_bytes()

    def change(self, driver, wish):
        """{"image": base64, "full": base64}, or {"image": None} to go back to initials. "suit" is two
        colours for the background, or None to take them from the photo; it may also come alone."""
        wish = wish if isinstance(wish, dict) else {}
        image, suit = wish.get("image", ""), wish.get("suit")
        if suit is not None and not (isinstance(suit, list) and len(suit) == 2
                                     and all(isinstance(c, str) and COLOUR.fullmatch(c) for c in suit)):
            raise ValueError("Those are not two colours.")
        with self.lock:
            if "image" in wish or "suit" not in wish:
                self._change_picture(driver, image, wish)
            suits = {name: known for name, known in self.suits.items() if name != driver["name"]}
            if suit and image is not None:
                suits[driver["name"]] = suit
            if suits != self.suits:
                self.folder.mkdir(exist_ok=True)
                self._write(self.suit_index, json.dumps(suits, indent=1).encode())
                self.suits = suits

    def _change_picture(self, driver, image, wish):
        items = {name: known for name, known in self.items.items() if name != driver["name"]}
        if image is not None:
            data = _decode(image, MAX_PICTURE)
            whole = _decode(wish["full"], MAX_WHOLE) if wish.get("full") is not None else b""
            picture_id = hashlib.sha256(data + whole).hexdigest()[:32]
            self.folder.mkdir(exist_ok=True)
            if whole:
                self._write(self.folder / f"{picture_id}.full", whole)
            self._write(self.folder / f"{picture_id}.jpg", data)
            items[driver["name"]] = picture_id
        elif driver["name"] not in self.items:
            return
        self._write(self.index, json.dumps(items, indent=1).encode())
        old = self.items.get(driver["name"])
        self.items = items
        if old and old not in items.values():
            for kind in ("jpg", "full"):
                (self.folder / f"{old}.{kind}").unlink(missing_ok=True)

    @staticmethod
    def _write(path, data):
        temp = path.with_name(path.name + ".tmp")
        temp.write_bytes(data)
        os.replace(temp, path)
