#!/usr/bin/env python3
"""
Retrieve N consecutive days of ERA5 model-level analyses in ONE CDS request,
then split into hourly files  <outdir>/era5_YYYYMMDD_HH.grib  (same names as
era5_parallel.sh).

Usage:
    python retrieve_days.py START_DATE NDAYS OUTDIR [--keep]

    python retrieve_days.py 2012-09-01 7 /path/to/outdir

Test of the request size: run it with NDAYS=5 or 7 and compare the
"running -> successful" time printed by cdsapi with 1 day (~16 min).
The script prints the elapsed time of each step.

Needs: cdsapi, and grib_copy (eccodes) in the PATH.
Skips the chunk if all hourly files already exist.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import date, timedelta

import cdsapi

DATASET = "reanalysis-era5-complete"
AREA = "8.5/-10.3/-8.2/10.5"      # N/W/S/E (in the rotated frame if ROTATION is set)
GRID = "0.28125/0.28125"          # native ERA5 resolution
ROTATION = None                   # e.g. "-43.8/4.8"; copy what your retrieve_day.py uses.
                                  # Not sure the CDS honours it: check the output gridType.
PARAMS = "129/130/131/132/133/138/152"
LEVELS = "/".join(str(i) for i in range(1, 138))
TIMES = "/".join(f"{h:02d}:00:00" for h in range(24))


def days(start, n):
    d0 = date.fromisoformat(start)
    return [d0 + timedelta(days=i) for i in range(n)]


def hourly_name(outdir, d, hh):
    return os.path.join(outdir, f"era5_{d:%Y%m%d}_{hh:02d}.grib")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    keep = "--keep" in sys.argv
    if len(args) != 3:
        sys.exit(__doc__)
    start, ndays, outdir = args[0], int(args[1]), args[2]
    os.makedirs(outdir, exist_ok=True)
    dlist = days(start, ndays)

    def done(path):
        return os.path.exists(path) and os.path.getsize(path) > 0

    if all(done(hourly_name(outdir, d, h)) for d in dlist for h in range(24)):
        print(f"[skip] {dlist[0]} .. {dlist[-1]}: all hourly files exist")
        return

    request = {
        "class": "ea", "expver": "1", "stream": "oper", "type": "an",
        "levtype": "ml", "levelist": LEVELS, "param": PARAMS,
        "date": f"{dlist[0]:%Y-%m-%d}/to/{dlist[-1]:%Y-%m-%d}",
        "time": TIMES, "area": AREA, "grid": GRID, "format": "grib",
    }
    if ROTATION:
        request["rotation"] = ROTATION

    # Work files live in a sub-folder: the interpolation step processes every
    # file of OUTDIR starting with "era5_2", so chunk files must not sit there.
    workdir = os.path.join(outdir, "_work")
    os.makedirs(workdir, exist_ok=True)
    target = os.path.join(workdir, f"chunk_{dlist[0]:%Y%m%d}_{dlist[-1]:%Y%m%d}.grib")
    print("Dataset:", DATASET)
    print("Target: ", target)
    print("Request:")
    print(json.dumps({k: (v if k != "levelist" else "1/.../137")
                      for k, v in request.items()}, indent=2))
    sys.stdout.flush()

    # --- 1. retrieval (reuse a complete chunk file if one is already there)
    t0 = time.time()
    if not os.path.exists(target):
        tmp = target + ".tmp"
        if os.path.exists(tmp):
            os.remove(tmp)
        # cdsapi retries 500 x 120 s by default when the CDS is unreachable (a
        # node without internet would hang ~16 h): cap it, override with the env.
        retry_max = int(os.environ.get("ERA5_CDS_RETRY_MAX", "10"))
        cdsapi.Client(retry_max=retry_max).retrieve(DATASET, request, tmp)
        os.replace(tmp, target)
    t1 = time.time()
    print(f"[time] retrieval + download: {(t1 - t0) / 60:.1f} min "
          f"({os.path.getsize(target) / 1e9:.2f} GB)")

    # --- 2. split by date and time
    splitdir = os.path.join(workdir, "split_" + dlist[0].strftime("%Y%m%d"))
    shutil.rmtree(splitdir, ignore_errors=True)
    os.makedirs(splitdir)
    subprocess.run(["grib_copy", target, os.path.join(splitdir, "[dataDate]_[dataTime].grib")],
                   check=True)

    n_ok = 0
    for f in sorted(os.listdir(splitdir)):
        ymd, dt = f[:-5].split("_")
        hh = int(dt) // 100                       # dataTime is HHMM, unpadded
        os.replace(os.path.join(splitdir, f),
                   os.path.join(outdir, f"era5_{ymd}_{hh:02d}.grib"))
        n_ok += 1
    shutil.rmtree(splitdir)
    print(f"[time] split: {(time.time() - t1):.0f} s, {n_ok} hourly files")

    if n_ok != 24 * ndays:
        sys.exit(f"[FAIL] expected {24 * ndays} hourly files, got {n_ok}; "
                 f"chunk file kept: {target}")
    if not keep:
        os.remove(target)
    print(f"[ok] {dlist[0]} .. {dlist[-1]}: {n_ok} hourly files written")


if __name__ == "__main__":
    main()
