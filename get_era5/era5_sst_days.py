#!/usr/bin/env python3
"""ERA5 hourly SST from the CDS, one GRIB file per day in the ECLIS layout:

    SST_DIR/YYYY/MM/raw_sst/era5_sst_YYYYMMDD.grib        (24 messages: sea_surface_temperature, K, 00..23 UTC)

Product `reanalysis-era5-single-levels` in GRIB. The daily mean is computed afterwards by
add_daily_sst.py (ECLIS), which needs exactly these 24 hourly fields.
(`derived-era5-single-levels-daily-statistics` is not used: it returned a non-GRIB file that
grib_copy could not read, and it was slow.)
One request per calendar month of the requested range; days already present with 24 messages are
skipped, so re-running only retries what is missing.

Usage:
    era5_sst_days.py START END SST_DIR            START/END = YYYYMMDD or YYYY-MM-DD, END included
    era5_sst_days.py 20200928 20201005 /path/SST_DIR
    era5_sst_days.py 20200928 20201005 SST_DIR --rotation -43.8/4.8 --area 8.5/-10.3/-8.2/10.5

Domain (defaults, override with options or ERA5_SST_AREA / ERA5_SST_GRID / ERA5_SST_ROTATION):
    area  56/-14/36/24 (N/W/S/E): geographic bounding box (+1 deg) of the rotated ALPX3 domain
          (rotated AREA 8.5/-10.3/-8.2/10.5, ROTATION -43.8/4.8 -> lat 37.1..54.7, lon -12.5..22.5)
    grid  0.28125/0.28125 (same as the LBC)
    --rotation is only sent to the CDS when given (whether the CDS honours it: check the gridType).
ERA5 SST is masked over land: the land filling is done by add_daily_sst.py.

Needs cdsapi with a credential for https://cds.climate.copernicus.eu in ~/.cdsapirc (or CDSAPI_URL /
CDSAPI_KEY), the dataset licence accepted once on the website, and grib_copy / grib_count (eccodes)
in the PATH. Run it on a machine with internet access (Belenos: login node only).
"""
import argparse
import calendar
import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile

import cdsapi

DATASET = "reanalysis-era5-single-levels"


def parse_day(s):
    return dt.datetime.strptime(s.replace("-", ""), "%Y%m%d").date()


def day_path(sst_dir, d):
    return os.path.join(sst_dir, f"{d:%Y}", f"{d:%m}", "raw_sst", f"era5_sst_{d:%Y%m%d}.grib")


def count(path):
    """Number of GRIB messages in a file (0 if missing, empty or unreadable)."""
    if not (os.path.isfile(path) and os.path.getsize(path) > 0):
        return 0
    r = subprocess.run(["grib_count", path], capture_output=True, text=True)
    return int(r.stdout.split()[0]) if r.returncode == 0 else 0


def have(path):
    return count(path) == 24


def months(days):
    """Group a list of dates by (year, month)."""
    out = {}
    for d in days:
        out.setdefault((d.year, d.month), []).append(d)
    return out


def retrieve_month(client, args, ym, todo):
    request = {
        "product_type": "reanalysis",
        "variable": ["sea_surface_temperature"],
        "year": f"{ym[0]}",
        "month": f"{ym[1]:02d}",
        "day": [f"{d.day:02d}" for d in todo],
        "time": [f"{h:02d}:00" for h in range(24)],
        "area": [float(x) for x in args.area.split("/")],
        "grid": [float(x) for x in args.grid.split("/")],
        "data_format": "grib",
        "download_format": "unarchived",
    }
    if args.rotation:
        request["rotation"] = [float(x) for x in args.rotation.split("/")]

    os.makedirs(args.sst_dir, exist_ok=True)
    tmpdir = tempfile.mkdtemp(prefix="sst_tmp_", dir=args.sst_dir)
    try:
        big = os.path.join(tmpdir, "month.grib")
        client.retrieve(DATASET, request, big)
        for d in todo:
            part = os.path.join(tmpdir, f"{d:%Y%m%d}.grib")
            subprocess.run(["grib_copy", "-w", f"dataDate={d:%Y%m%d}", big, part], check=True)
            n = count(part)
            if n != 24:
                raise RuntimeError(f"{d}: {n} message(s) for this date in the CDS answer (expected 24)")
            dest = day_path(args.sst_dir, d)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            os.replace(part, dest)
            print(f"[ok] {dest}", flush=True)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("start", type=parse_day)
    p.add_argument("end", type=parse_day, help="last day, included")
    p.add_argument("sst_dir")
    p.add_argument("--area", default=os.environ.get("ERA5_SST_AREA") or "56/-14/36/24", help="N/W/S/E")
    p.add_argument("--grid", default=os.environ.get("ERA5_SST_GRID") or "0.28125/0.28125")
    p.add_argument("--rotation", default=os.environ.get("ERA5_SST_ROTATION") or None,
                   help="south pole lat/lon, e.g. -43.8/4.8 (then --area is in the rotated frame)")
    args = p.parse_args()
    if args.end < args.start:
        sys.exit("END is before START")

    ndays = (args.end - args.start).days + 1
    days = [args.start + dt.timedelta(days=i) for i in range(ndays)]
    missing = [d for d in days if not have(day_path(args.sst_dir, d))]
    if not missing:
        print(f"all {ndays} days already present in {args.sst_dir}")
        return
    print(f"{len(missing)} / {ndays} days to download ({missing[0]} .. {missing[-1]}), area {args.area}"
          + (f" rotation {args.rotation}" if args.rotation else ""), flush=True)

    client = cdsapi.Client(retry_max=int(os.environ.get("ERA5_CDS_RETRY_MAX", 10)))
    failed = 0
    for ym, todo in sorted(months(missing).items()):
        try:
            retrieve_month(client, args, ym, todo)
        except Exception as e:  # keep going with the other months, rerun retries the failed ones
            failed += 1
            print(f"[FAIL] {ym[0]}-{ym[1]:02d}: {e}", file=sys.stderr, flush=True)
    if failed:
        sys.exit(f"{failed} month(s) failed - rerun to retry only what is missing")


if __name__ == "__main__":
    main()
