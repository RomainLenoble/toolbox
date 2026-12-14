#!/usr/bin/env python3
"""
Retrieve one month of CAMS global reanalysis (EAC4, ADS) on MODEL LEVELS to force AROME:
3-D aerosol mixing ratios (11 species) + the "model_extra" variables (temperature,
specific_humidity, surface_pressure, surface_geopotential, 2m_temperature), 3-hourly.

    python get_cams_month.py YEAR MONTH [OUTROOT]
    python get_cams_month.py 2012 9 $LBCROOT

Output (OUTROOT default: ${LBCROOT:-.}):
    OUTROOT/YYYY/MM/raw_CAMS/cams_YYYYMMDD_HH.grib     HH = 00 03 ... 21
    OUTROOT/YYYY/MM/raw_CAMS/.raw_ready                written LAST
The month holds all its 3-hourly steps PLUS 00:00 of the first day of the next month
(8*ndays+1 files), as era5 raw/ does. Work files stay in raw_CAMS/_work/.

Environment:
    CHUNK_DAYS  days per request (default 5). A request refused as too large is split in two
                automatically down to 1 day, so a too-big value only costs one refusal.
    NWORKERS    requests in flight (default 2; the ADS probably runs few of yours at a time)
    ADS_KEY / ~/.adsapirc (key: <token>, path in ADS_RC)  credentials of the ADS (not the CDS)
    AREA        "N,W,S,E" (default 55,-12.5,36.5,22 as retrieve_cams_day.py)
    CAMS_RETRY_MAX  cdsapi retries when unreachable (default 10)

Run on a node WITH internet (login node), with the python env that has cdsapi and
grib_copy (eccodes). Re-running only fetches what is missing. Licence of EAC4 must be
accepted once on the dataset page.
"""
import calendar
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import cdsapi

DATASET = "cams-global-reanalysis-eac4"
ADS_URL = "https://ads.atmosphere.copernicus.eu/api"
AREA = [float(x) for x in os.environ.get("AREA", "55,-12.5,36.5,22").split(",")]  # N,W,S,E
TIMES = [f"{h:02d}:00" for h in range(0, 24, 3)]

AEROSOL_VARIABLES = [
    "dust_aerosol_0.03-0.55um_mixing_ratio",
    "dust_aerosol_0.55-0.9um_mixing_ratio",
    "dust_aerosol_0.9-20um_mixing_ratio",
    "hydrophilic_black_carbon_aerosol_mixing_ratio",
    "hydrophilic_organic_matter_aerosol_mixing_ratio",
    "hydrophobic_black_carbon_aerosol_mixing_ratio",
    "hydrophobic_organic_matter_aerosol_mixing_ratio",
    "sea_salt_aerosol_0.03-0.5um_mixing_ratio",
    "sea_salt_aerosol_0.5-5um_mixing_ratio",
    "sea_salt_aerosol_5-20um_mixing_ratio",
    "sulphate_aerosol_mixing_ratio",
]
MODEL_EXTRA = ["2m_temperature", "surface_geopotential", "surface_pressure",
               "specific_humidity", "temperature"]          # same as retrieve_cams_day.py
MODEL_LEVELS = [str(i) for i in range(1, 61)]


def ads_key():
    key = os.environ.get("ADS_KEY")
    if not key:
        rc = os.path.expanduser(os.environ.get("ADS_RC", "~/.adsapirc"))
        try:
            with open(rc) as f:
                for line in f:
                    if line.strip().startswith("key:"):
                        key = line.split(":", 1)[1].strip()
        except OSError:
            pass
    if not key:
        sys.exit("No ADS key: set ADS_KEY or put 'key: <token>' in ~/.adsapirc")
    return key


def out_name(rawdir, d, hh):
    return os.path.join(rawdir, f"cams_{d:%Y%m%d}_{hh:02d}.grib")


def done(path):
    return os.path.exists(path) and os.path.getsize(path) > 0


def too_large(exc):
    m = str(exc).lower()
    return any(s in m for s in ("cost limit", "too large", "request is too large", "exceeds"))


def fetch(client, rawdir, days):
    """Fetch the list of consecutive days, split into cams_YYYYMMDD_HH.grib. Split in two if refused."""
    if all(done(out_name(rawdir, d, h)) for d in days for h in range(0, 24, 3)):
        print(f"[skip] {days[0]} .. {days[-1]}", flush=True)
        return True
    request = {
        "model_level": MODEL_LEVELS,
        "variable": AEROSOL_VARIABLES + MODEL_EXTRA,
        "date": [f"{days[0]:%Y-%m-%d}/{days[-1]:%Y-%m-%d}"],
        "time": TIMES, "data_format": "grib", "area": AREA,
    }
    work = os.path.join(rawdir, "_work")
    os.makedirs(work, exist_ok=True)
    tag = f"{days[0]:%Y%m%d}_{days[-1]:%Y%m%d}"
    target = os.path.join(work, f"chunk_{tag}.grib")
    t0 = time.time()
    print(f"[req ] {days[0]} .. {days[-1]} ({len(days)} d)", flush=True)
    if not os.path.exists(target):
        tmp = target + ".tmp"
        if os.path.exists(tmp):
            os.remove(tmp)
        try:
            client.retrieve(DATASET, request, tmp)
        except Exception as exc:                      # noqa: BLE001
            if len(days) > 1 and too_large(exc):
                h = len(days) // 2
                print(f"[split] {tag} refused as too large -> {h} + {len(days) - h} days", flush=True)
                return fetch(client, rawdir, days[:h]) and fetch(client, rawdir, days[h:])
            print(f"[FAIL] {tag}: {exc}", flush=True)
            return False
        os.replace(tmp, target)
    print(f"[time] {tag}: {(time.time() - t0) / 60:.1f} min, {os.path.getsize(target) / 1e6:.0f} MB", flush=True)

    splitdir = os.path.join(work, "split_" + tag)
    shutil.rmtree(splitdir, ignore_errors=True)
    os.makedirs(splitdir)
    subprocess.run(["grib_copy", target, os.path.join(splitdir, "[dataDate]_[dataTime].grib")], check=True)
    n = 0
    for f in sorted(os.listdir(splitdir)):
        ymd, dt = f[:-5].split("_")
        os.replace(os.path.join(splitdir, f), os.path.join(rawdir, f"cams_{ymd}_{int(dt) // 100:02d}.grib"))
        n += 1
    shutil.rmtree(splitdir)
    if n != 8 * len(days):
        print(f"[FAIL] {tag}: {n} files, expected {8 * len(days)}; chunk kept: {target}", flush=True)
        return False
    os.remove(target)
    print(f"[ok  ] {tag}: {n} files", flush=True)
    return True


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    year, month = int(sys.argv[1]), int(sys.argv[2])
    root = sys.argv[3] if len(sys.argv) == 4 else os.environ.get("LBCROOT", ".")
    rawdir = os.path.join(root, f"{year:04d}", f"{month:02d}", "raw_CAMS")
    os.makedirs(rawdir, exist_ok=True)
    if os.path.exists(os.path.join(rawdir, ".raw_ready")):
        print(f"[skip] {year}-{month:02d}: .raw_ready exists (remove it to re-check)")
        return

    nd = calendar.monthrange(year, month)[1]
    first = date(year, month, 1)
    nxt = first + timedelta(days=nd)
    alldays = [first + timedelta(days=i) for i in range(nd + 1)]       # + 1st of next month
    cd = int(os.environ.get("CHUNK_DAYS", "5"))
    chunks = [alldays[i:i + cd] for i in range(0, len(alldays), cd)]
    print(f"CAMS {year}-{month:02d}: {first} .. {nxt}, {len(chunks)} chunk(s) of <= {cd} d, output {rawdir}", flush=True)
    print("Request (first chunk):")
    print(json.dumps({"model_level": "1..60", "variable": AEROSOL_VARIABLES + MODEL_EXTRA,
                      "time": TIMES, "area": AREA}, indent=1), flush=True)

    client = cdsapi.Client(url=ADS_URL, key=ads_key(),
                           retry_max=int(os.environ.get("CAMS_RETRY_MAX", "10")))
    with ThreadPoolExecutor(max_workers=int(os.environ.get("NWORKERS", "2"))) as ex:
        results = list(ex.map(lambda c: fetch(client, rawdir, c), chunks))
    if not all(results):
        sys.exit("INCOMPLETE (some chunks failed): rerun to retry only what is missing")

    # keep only 00:00 of the next month
    for hh in range(3, 24, 3):
        p = out_name(rawdir, nxt, hh)
        if os.path.exists(p):
            os.remove(p)
    expected = 8 * nd + 1
    found = sorted(f for f in os.listdir(rawdir) if f.startswith("cams_") and f.endswith(".grib"))
    if len(found) != expected:
        sys.exit(f"INCOMPLETE: {len(found)} cams_*.grib files, expected {expected}")
    open(os.path.join(rawdir, ".raw_ready"), "w").close()
    print(f"All CAMS files for {year}-{month:02d} done ({expected} files, marker .raw_ready)")


if __name__ == "__main__":
    main()
