# Destination Board (VATSIM)

A static web page that shows destinations from a departure airport by flight time,
which of them have ATC online right now, when ATC is usually online there, and which
real airline flights (with flight numbers) fly each route.

## Setup (GitHub Pages)

1. Create a new public GitHub repository and upload all of these files to it.
2. Settings -> Pages -> Source: "Deploy from a branch", branch `main`, folder `/ (root)`.
3. Actions tab -> `collect` -> Run workflow. From then on it records ATC coverage
   about every 15 minutes into a branch called `data`. The page finds it automatically.
4. Real flights (optional): create a free account at opensky-network.org, create an API
   client on the Account page, then add two repository secrets under
   Settings -> Secrets and variables -> Actions: `OPENSKY_CLIENT_ID` and `OPENSKY_CLIENT_SECRET`.
   To change the list of departure airports, add a repository variable `FLIGHT_AIRPORTS`
   (for example `EETN,EFHK,ESSA`).

Without OpenSky credentials the page only shows flights currently filed on VATSIM.

## Good to know

- ATC patterns only become meaningful after about 1-2 weeks of collection.
- For real routes the flight time is the time seen in the air (ADS-B), not scheduled block time.
- In "All airports" mode the time is an estimate (distance / speed plus climb and descent).
- Only airport positions are counted: DEL, GND, TWR, APP, DEP (not CTR/FSS).

## Files

- `index.html`, `lib.js`: the page and its logic
- `scripts/collect_atc.py`: takes an ATC sample from the VATSIM feed
- `scripts/collect_flights.py`: real flights from OpenSky
- `scripts/build_airports.py`: airport and airline database (`data/`)
- `tests/lib.test.js`: run with `node tests/lib.test.js`
