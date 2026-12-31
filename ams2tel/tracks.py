"""The shape and numbered corners of each track, worked out from the group's laps."""
from . import corners

POINTS = 160


class Tracks:
    def __init__(self, load):
        self.load = load              # lap id -> recorded columns; may raise
        self.known = {}

    def get(self, laps, lap_id):
        """Uses the group's first few valid laps, so everybody gets the same numbers."""
        listed = next((m for m in laps if m["id"] == lap_id), None)
        if not listed:
            return None
        place = (listed["track"], listed["variation"])
        same = [m for m in laps if (m["track"], m["variation"]) == place]
        same.sort(key=lambda m: (not m["shared"], not m["valid"], m["id"]))
        same = [m for m in same if m["valid"] == same[0]["valid"]][:3]
        ids = tuple(m["id"] for m in same)
        if self.known.get(place, (None,))[0] != ids:
            data = []
            for meta in same:
                try:
                    data.append(self.load(meta["id"]))
                except Exception:     # damaged or out of reach: the others may do
                    continue
            if not data:
                raise ValueError("no lap of this track could be opened")
            step = max(1, len(data[0]["x"]) // POINTS)
            shape = [[round(x), round(z)] for x, z in zip(data[0]["x"][::step], data[0]["z"][::step])]
            info = {"outline": shape, "corners": corners.find(data, same[0]["trackLength"], place)}
            self.known[place] = (ids if len(data) == len(same) else None, info)
        return self.known[place][1]
