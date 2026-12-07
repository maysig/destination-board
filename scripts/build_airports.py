#!/usr/bin/env python3
"""Builds data/airports.json and data/airlines.json from public databases.

Sources: OurAirports (airports) and OpenFlights (airline ICAO -> IATA).
Usage: python3 scripts/build_airports.py [output_folder]
"""
import csv
import io
import json
import pathlib
import re
import sys
import urllib.request

OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "data")
AIRPORTS_URL = "https://raw.githubusercontent.com/davidmegginson/ourairports-data/main/airports.csv"
AIRLINES_URL = "https://raw.githubusercontent.com/jpatokal/openflights/master/data/airlines.dat"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "vatsim-planner/1.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read().decode("utf-8", "replace")


def build_airports():
    rows = []
    for r in csv.DictReader(io.StringIO(get(AIRPORTS_URL))):
        icao = r["ident"]
        kind = r["type"]
        if not re.fullmatch(r"[A-Z]{4}", icao):
            continue
        if kind not in ("large_airport", "medium_airport", "small_airport"):
            continue
        # small airfields only if they have scheduled service
        if kind == "small_airport" and r["scheduled_service"] != "yes":
            continue
        size = {"large_airport": "L", "medium_airport": "M", "small_airport": "S"}[kind]
        rows.append([
            icao,
            r["name"],
            r["municipality"],
            r["iso_country"],
            round(float(r["latitude_deg"]), 3),
            round(float(r["longitude_deg"]), 3),
            size,
            r["iata_code"],
        ])
    rows.sort(key=lambda x: x[0])
    return rows


def build_airlines():
    out = {}
    for row in csv.reader(io.StringIO(get(AIRLINES_URL))):
        if len(row) < 8:
            continue
        name, iata, icao, active = row[1], row[3], row[4], row[7]
        if active != "Y" or icao in ("", "\\N", "N/A") or iata in ("", "\\N", "-", "N/A"):
            continue
        if not re.fullmatch(r"[A-Z]{3}", icao) or not re.fullmatch(r"[A-Z0-9]{2}", iata):
            continue
        out.setdefault(icao, [iata, name])
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    airports = build_airports()
    (OUT / "airports.json").write_text(
        json.dumps({"v": 1, "a": airports}, separators=(",", ":"), ensure_ascii=False),
        encoding="utf-8",
    )
    airlines = build_airlines()
    (OUT / "airlines.json").write_text(
        json.dumps(airlines, separators=(",", ":"), ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    print(f"airports: {len(airports)}, airlines: {len(airlines)}")


if __name__ == "__main__":
    main()
