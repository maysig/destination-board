#!/usr/bin/env python3
"""Records VATSIM ATC coverage history.

Each run takes one "sample" from the VATSIM live feed and adds it to the
weekday x hour (UTC) counters. The page only needs data/atc-stats.json.

Usage:
  python3 scripts/collect_atc.py --out data
  python3 scripts/collect_atc.py --out /tmp/x --feed sample-feed.json   (test)

Slot index = weekday * 24 + hour, where Monday = 0, time in UTC.
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import re
import sys
import urllib.request

FEED_URL = "https://data.vatsim.net/v3/vatsim-data.json"
# Airport positions. ATIS and observers do not count as ATC coverage.
POSITIONS = {"DEL", "GND", "TWR", "APP", "DEP"}
TOWER_LEVEL = {"TWR", "APP", "DEP"}
UNSTAFFED_FREQ = "199.998"


def parse_controllers(feed):
    """Returns {ICAO: {"any": bool, "twr": bool, "positions": [...]}}."""
    airports = {}
    for c in feed.get("controllers", []):
        callsign = (c.get("callsign") or "").upper()
        parts = callsign.split("_")
        if len(parts) < 2:
            continue
        icao, suffix = parts[0], parts[-1]
        if not re.fullmatch(r"[A-Z]{4}", icao) or suffix not in POSITIONS:
            continue
        if c.get("facility") == 0 or str(c.get("frequency")) == UNSTAFFED_FREQ:
            continue
        entry = airports.setdefault(icao, {"any": False, "twr": False, "positions": []})
        entry["any"] = True
        if suffix in TOWER_LEVEL:
            entry["twr"] = True
        entry["positions"].append(suffix)
    return airports


def slot_of(now):
    return now.weekday() * 24 + now.hour


def empty_stats(now):
    return {
        "v": 1,
        "since": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated": None,
        "samples": [0] * 168,
        "airports": {},
    }


def load_stats(path, now):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("v") == 1 and len(data.get("samples", [])) == 168:
            return data
    except (OSError, ValueError):
        pass
    return empty_stats(now)


def apply_sample(stats, airports, now):
    slot = slot_of(now)
    stats["samples"][slot] += 1
    for icao, info in airports.items():
        rec = stats["airports"].setdefault(icao, {"any": [0] * 168, "twr": [0] * 168})
        if info["any"]:
            rec["any"][slot] += 1
        if info["twr"]:
            rec["twr"][slot] += 1
    stats["updated"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    return stats


def fetch_feed(url):
    req = urllib.request.Request(url, headers={"User-Agent": "vatsim-planner/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data", help="kaust, kus atc-stats.json asub")
    ap.add_argument("--feed", help="kohalik feed-fail (testimiseks)")
    ap.add_argument("--now", help="ISO aeg UTC (testimiseks)")
    args = ap.parse_args()

    now = (
        dt.datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        if args.now
        else dt.datetime.now(dt.timezone.utc)
    )
    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "atc-stats.json"

    try:
        if args.feed:
            feed = json.loads(pathlib.Path(args.feed).read_text(encoding="utf-8"))
        else:
            feed = fetch_feed(os.environ.get("VATSIM_FEED_URL", FEED_URL))
    except Exception as exc:  # a network failure must not break the workflow
        print(f"Failed to load the VATSIM feed: {exc}", file=sys.stderr)
        return 0

    stats = load_stats(path, now)
    airports = parse_controllers(feed)
    apply_sample(stats, airports, now)

    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(stats, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    print(f"proov slotti {slot_of(now)}: ATC {len(airports)} lennujaamas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
