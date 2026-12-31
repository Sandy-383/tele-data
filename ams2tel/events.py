"""Works out which laps, from different drivers, belong to the same session.

Each PC only knows its own driver, so there is no shared session number. First
every driver's laps are split into runs, then runs that happened at the same time
on the same track are joined into one event.
"""
from collections import defaultdict
from datetime import datetime

GROUPED = {1, 2, 3, 5}      # practice, test, qualifying, race (not time trial)
PAUSE = 300                 # seconds between laps that ends a run
QUALIFYING, RACE = 3, 5
BEFORE_RACE = 2700          # longest wait between the last qualifying lap and the race
SAME_START = 60             # clocks on different PCs are not exactly equal


def end_time(meta):
    if isinstance(meta.get("endedAt"), (int, float)):
        return float(meta["endedAt"])
    try:                    # laps from older versions: local time without a zone
        return datetime.fromisoformat(str(meta.get("recorded"))).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _continues(run, meta, begin):
    previous = run["laps"][-1]
    a, b = previous.get("raceStart"), meta.get("raceStart")
    if a and b:
        return abs(a - b) <= SAME_START
    n, m = previous.get("lapNumber"), meta.get("lapNumber")
    if n and m and m <= n:
        return False
    return begin - run["end"] <= PAUSE


def _race_after(qualifying, races):
    """The next race on the same track with at least one of the same drivers."""
    following = [r for r in races if r["place"] == qualifying["place"] and r["drivers"] & qualifying["drivers"]
                 and -SAME_START <= r["start"] - qualifying["end"] <= BEFORE_RACE]
    return min(following, key=lambda r: r["start"], default=None)


def assign(laps):
    """Returns {lap id: event} for laps that belong to one.

    An event has "id", "start" and "session", plus this lap's number in "lap".
    "card" is the event it is shown under: a qualifying goes with the race after it.
    Older versions did not save the number, so it is then counted from the laps
    that driver has, and "estimated" is true.
    """
    places = defaultdict(lambda: defaultdict(list))
    for meta in laps:
        end = end_time(meta)
        if end is not None and meta.get("session") in GROUPED:
            place = (meta.get("track"), meta.get("variation"), meta["session"])
            places[place][meta.get("driver")].append((end, meta))

    everything = []
    numbers = {}
    for (track, variation, session), drivers in places.items():
        runs = []
        for driver, items in drivers.items():
            current = None
            for end, meta in sorted(items, key=lambda item: (item[0], item[1]["id"])):
                begin = end - meta["lapTime"]
                if current and _continues(current, meta, begin):
                    current["laps"].append(meta)
                    current["end"] = end
                else:
                    current = {"driver": driver, "start": begin, "end": end, "laps": [meta]}
                    runs.append(current)
        for run in runs:
            number = 0
            for meta in run["laps"]:
                known = meta.get("lapNumber")
                number = known or number + 1
                numbers[meta["id"]] = {"lap": number, "estimated": not known}
        events = []
        for run in sorted(runs, key=lambda r: r["start"]):
            best, best_overlap = None, 0
            for event in events:
                if run["driver"] in event["drivers"]:
                    continue        # nobody drives two runs of one session at once
                overlap = min(run["end"], event["end"]) - max(run["start"], event["start"])
                shorter = min(run["end"] - run["start"], event["end"] - event["start"])
                if overlap > 0.5 * shorter and overlap > best_overlap:
                    best, best_overlap = event, overlap
            if best is None:
                best = {"place": (track, variation), "session": session, "drivers": set(), "start": run["start"], "end": run["end"], "laps": []}
                events.append(best)
            best["drivers"].add(run["driver"])
            best["end"] = max(best["end"], run["end"])
            best["laps"] += run["laps"]
        everything += events

    for event in everything:
        event["id"] = min(m["id"] for m in event["laps"])
    races = [e for e in everything if e["session"] == RACE]
    result = {}
    for event in everything:
        card = _race_after(event, races) if event["session"] == QUALIFYING else None
        info = {"id": event["id"], "card": (card or event)["id"], "start": round(event["start"]),
                "session": event["session"]}
        for meta in event["laps"]:
            result[meta["id"]] = {**info, **numbers[meta["id"]]}
    return result
