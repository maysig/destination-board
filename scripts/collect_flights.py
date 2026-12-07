#!/usr/bin/env python3
"""Collects real airline flights from the OpenSky Network and builds data/flights.json.

Needs an OpenSky API client (free account -> Account -> API client):
  OPENSKY_CLIENT_ID, OPENSKY_CLIENT_SECRET

What OpenSky provides: flights from a departure airport, based on ADS-B
observations, with callsign (e.g. FIN1331), arrival airport and first/last seen time.
Flight time is therefore time spent in the air, not scheduled block time.

Usage:
  python3 scripts/collect_flights.py --out data
Options: --airports EFHK,EETN,...  (or the FLIGHT_AIRPORTS environment variable)
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

TOKEN_URL = "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
API = "https://opensky-network.org/api"
DEFAULT_AIRPORTS = "EETN,EFHK,EVRA,EYVI,EFTU,EFOU,ESSA,ESGG,ENGM,EKCH,EPWA,EDDB,EDDF,EHAM,EGLL,ULLI"
KEEP_DAYS = 21
CALLSIGN = re.compile(r"^[A-Z]{3}[0-9]{1,4}[A-Z]?$")  # airline ICAO code + number


def http_json(req, timeout=60):
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def get_token(client_id, client_secret):
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST")
    return http_json(req)["access_token"]


def fetch_departures(token, airport, begin, end):
    q = urllib.parse.urlencode({"airport": airport, "begin": begin, "end": end})
    req = urllib.request.Request(
        f"{API}/flights/departure?{q}",
        headers={"Authorization": f"Bearer {token}", "User-Agent": "vatsim-planner/1.0"},
    )
    try:
        return http_json(req)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:  # OpenSky: no flights found
            return []
        raise


def day_records(flights, dep):
    """One day: [[callsign, arrival, minutes], ...] without duplicates."""
    seen = {}
    for f in flights:
        cs = (f.get("callsign") or "").strip().upper()
        arr = f.get("estArrivalAirport")
        first, last = f.get("firstSeen"), f.get("lastSeen")
        if not cs or not arr or arr == dep or not first or not last:
            continue
        if not CALLSIGN.match(cs):
            continue
        minutes = round((last - first) / 60)
        if not 15 <= minutes <= 900:
            continue
        seen[(cs, arr)] = minutes
    return [[cs, arr, m] for (cs, arr), m in sorted(seen.items())]


def derive_routes(raw, airlines):
    routes = {}
    days_total = len(raw)
    for date in sorted(raw):
        for dep, recs in raw[date].items():
            for cs, arr, minutes in recs:
                routes.setdefault(dep, {}).setdefault((cs, arr), []).append(minutes)
    out = {}
    min_days = 2 if days_total >= 3 else 1
    for dep, by_flight in routes.items():
        lst = []
        for (cs, arr), mins in by_flight.items():
            if len(mins) < min_days:
                continue
            al = airlines.get(cs[:3])
            number = re.sub(r"^[A-Z]{3}", "", cs)
            lst.append({
                "to": arr,
                "cs": cs,
                "fn": f"{al[0]}{number}" if al else cs,
                "al": al[1] if al else "",
                "min": round(statistics.median(mins)),
                "n": len(mins),
            })
        lst.sort(key=lambda x: (x["to"], x["cs"]))
        out[dep] = lst
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data")
    ap.add_argument("--airports", default=os.environ.get("FLIGHT_AIRPORTS") or DEFAULT_AIRPORTS)
    args = ap.parse_args()

    cid = os.environ.get("OPENSKY_CLIENT_ID")
    secret = os.environ.get("OPENSKY_CLIENT_SECRET")
    if not cid or not secret:
        print("OpenSky credentials missing, skipping real flights.", file=sys.stderr)
        return 0

    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_path = out_dir / "flights_raw.json"
    try:
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    try:
        airlines = json.loads((pathlib.Path("data") / "airlines.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        airlines = {}

    # yesterday (UTC day)
    today = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - dt.timedelta(days=1)
    begin, end = int(start.timestamp()), int(today.timestamp()) - 1
    date = start.strftime("%Y-%m-%d")

    try:
        token = get_token(cid, secret)
    except Exception as exc:
        print(f"Failed to get OpenSky token: {exc}", file=sys.stderr)
        return 0

    day = {}
    for dep in [a.strip().upper() for a in args.airports.split(",") if a.strip()]:
        try:
            day[dep] = day_records(fetch_departures(token, dep, begin, end), dep)
            print(f"{dep}: {len(day[dep])} flights")
        except urllib.error.HTTPError as exc:
            print(f"{dep}: HTTP {exc.code}", file=sys.stderr)
            if exc.code == 429:
                break  # daily credits used up
        except Exception as exc:
            print(f"{dep}: {exc}", file=sys.stderr)
        time.sleep(1)

    if day:
        raw[date] = day
    for old in sorted(raw)[:-KEEP_DAYS]:
        del raw[old]

    raw_path.write_text(json.dumps(raw, separators=(",", ":")), encoding="utf-8")
    flights = {
        "v": 1,
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "days": len(raw),
        "routes": derive_routes(raw, airlines),
    }
    (out_dir / "flights.json").write_text(
        json.dumps(flights, separators=(",", ":"), ensure_ascii=False), encoding="utf-8"
    )
    print(f"flights.json: {sum(len(v) for v in flights['routes'].values())} routes, {len(raw)} days")
    return 0


if __name__ == "__main__":
    sys.exit(main())
