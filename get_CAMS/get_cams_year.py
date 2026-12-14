#!/usr/bin/env python3
"""CAMS EAC4 (ADS) on model levels for a long period: 3-D aerosol mixing ratios + model_extra,
3-hourly, written in the ECLIS layout with a month folder raw_CAMS:

    OUTROOT/YYYY/MM/raw_CAMS/cams_YYYYMMDD_HH.grib      HH = 00 03 ... 21
    OUTROOT/YYYY/MM/raw_CAMS/.raw_ready                 month complete

Each month holds its 3-hourly steps PLUS 00:00 of the first day of the next month (8*ndays+1 files),
like raw/ of era5_year_ecmwf.py. Same command line as era5_year_ecmwf.py:

Usage:  get_cams_year.py START END [OUTROOT] [--chunk-days 5] [--workers 2] [--retries 2] ...
        get_cams_year.py 20120901 20130831 $LBCROOT
START, END: YYYYMMDD (whole months from the month of START to the month of END are retrieved).
Needs internet (login node of Belenos), python with cdsapi, and grib_copy (eccodes).
ADS key: env ADS_KEY or ~/.adsapirc ("key: <token>", path in ADS_RC). Re-running only retries what
is missing. A request refused as too large is split in two (down to 1 day). A request never crosses a
month end; the 00:00 of the next month is copied from the next month's folder when it is part of the
period, otherwise fetched with a small 1-step request.
"""
import argparse, calendar, concurrent.futures as cf, datetime as dt, json, os, shutil, subprocess, sys, time

import cdsapi

DATASET = "cams-global-reanalysis-eac4"
ADS_URL = "https://ads.atmosphere.copernicus.eu/api"
TIMES = [f"{h:02d}:00" for h in range(0, 24, 3)]
AEROSOL = [
    "dust_aerosol_0.03-0.55um_mixing_ratio", "dust_aerosol_0.55-0.9um_mixing_ratio",
    "dust_aerosol_0.9-20um_mixing_ratio",
    "hydrophilic_black_carbon_aerosol_mixing_ratio", "hydrophilic_organic_matter_aerosol_mixing_ratio",
    "hydrophobic_black_carbon_aerosol_mixing_ratio", "hydrophobic_organic_matter_aerosol_mixing_ratio",
    "sea_salt_aerosol_0.03-0.5um_mixing_ratio", "sea_salt_aerosol_0.5-5um_mixing_ratio",
    "sea_salt_aerosol_5-20um_mixing_ratio", "sulphate_aerosol_mixing_ratio",
]
MODEL_EXTRA = ["2m_temperature", "surface_geopotential", "surface_pressure",
               "specific_humidity", "temperature"]
e = lambda k, d=None: os.environ.get(k, d)


def day(s):
    return dt.datetime.strptime(s, "%Y%m%d").date()


def ads_key():
    key = e("ADS_KEY")
    if not key:
        try:
            with open(os.path.expanduser(e("ADS_RC", "~/.adsapirc"))) as f:
                for line in f:
                    if line.strip().startswith("key:"):
                        key = line.split(":", 1)[1].strip()
        except OSError:
            pass
    if not key:
        sys.exit("No ADS key: set ADS_KEY or put 'key: <token>' in ~/.adsapirc")
    return key


def fname(raw, d, hh):
    return os.path.join(raw, f"cams_{d:%Y%m%d}_{hh:02d}.grib")


def ok(p):
    return os.path.exists(p) and os.path.getsize(p) > 0


def too_large(exc):
    m = str(exc).lower()
    return any(s in m for s in ("cost limit", "too large", "exceeds"))


class Run:
    def __init__(self, a):
        self.a = a
        self.area = [float(x) for x in a.area.split("/")]
        self.client = cdsapi.Client(url=ADS_URL, key=ads_key(), retry_max=a.retry_max)

    def raw(self, y, m):
        return os.path.join(self.a.outroot, f"{y:04d}", f"{m:02d}", "raw_CAMS")

    def fetch(self, raw, days, times, tag):
        """One request for consecutive `days` x `times`; split into cams_YYYYMMDD_HH.grib."""
        work = os.path.join(raw, "_work")
        os.makedirs(work, exist_ok=True)
        target = os.path.join(work, f"chunk_{tag}.grib")
        req = {"model_level": [str(i) for i in range(1, 61)], "variable": AEROSOL + MODEL_EXTRA,
               "date": [f"{days[0]:%Y-%m-%d}/{days[-1]:%Y-%m-%d}"], "time": times,
               "data_format": "grib", "area": self.area}
        t0 = time.time()
        print(f"[req ] {tag}", flush=True)
        for attempt in range(self.a.retries + 1):
            if os.path.exists(target):
                break
            tmp = target + ".tmp"
            try:
                self.client.retrieve(DATASET, req, tmp)
                os.replace(tmp, target)
            except Exception as exc:                                   # noqa: BLE001
                if len(days) > 1 and too_large(exc):
                    h = len(days) // 2
                    print(f"[split] {tag} too large -> {h}+{len(days) - h} d", flush=True)
                    a1, a2 = days[:h], days[h:]
                    return (self.fetch(raw, a1, times, f"{a1[0]:%Y%m%d}_{a1[-1]:%Y%m%d}")
                            and self.fetch(raw, a2, times, f"{a2[0]:%Y%m%d}_{a2[-1]:%Y%m%d}"))
                print(f"[FAIL] {tag} attempt {attempt + 1}: {exc}", flush=True)
                if attempt < self.a.retries:
                    time.sleep(self.a.retry_sleep)
        if not os.path.exists(target):
            return False
        print(f"[time] {tag}: {(time.time() - t0) / 60:.1f} min, {os.path.getsize(target) / 1e6:.0f} MB", flush=True)
        sp = os.path.join(work, "split_" + tag)
        shutil.rmtree(sp, ignore_errors=True)
        os.makedirs(sp)
        subprocess.run(["grib_copy", target, os.path.join(sp, "[dataDate]_[dataTime].grib")], check=True)
        n = 0
        for f in sorted(os.listdir(sp)):
            ymd, t = f[:-5].split("_")
            os.replace(os.path.join(sp, f), os.path.join(raw, f"cams_{ymd}_{int(t) // 100:02d}.grib"))
            n += 1
        shutil.rmtree(sp)
        if n != len(days) * len(times):
            print(f"[FAIL] {tag}: {n} files, expected {len(days) * len(times)}; kept {target}", flush=True)
            return False
        if not self.a.keep_chunk:
            os.remove(target)
        print(f"[ok  ] {tag}: {n} files", flush=True)
        return True

    def chunk_job(self, raw, days):
        if all(ok(fname(raw, d, h)) for d in days for h in range(0, 24, 3)):
            return True
        return self.fetch(raw, days, TIMES, f"{days[0]:%Y%m%d}_{days[-1]:%Y%m%d}")

    def boundary(self, y, m):
        """00:00 of the 1st of the next month into this month's raw_CAMS."""
        raw = self.raw(y, m)
        nxt = dt.date(y, m, calendar.monthrange(y, m)[1]) + dt.timedelta(days=1)
        dst = fname(raw, nxt, 0)
        if ok(dst):
            return True
        src = fname(self.raw(nxt.year, nxt.month), nxt, 0)
        if ok(src):
            shutil.copy2(src, dst)
            return True
        return self.fetch(raw, [nxt], ["00:00"], f"{nxt:%Y%m%d}_00h")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("start"); p.add_argument("end")
    p.add_argument("outroot", nargs="?", default=e("OUTROOT", e("LBCROOT", ".")))
    p.add_argument("--chunk-days", type=int, default=int(e("CHUNK_DAYS", 5)))
    p.add_argument("--workers", type=int, default=int(e("NWORKERS", 2)))
    p.add_argument("--retries", type=int, default=int(e("RETRIES", 2)))
    p.add_argument("--retry-sleep", type=int, default=int(e("RETRY_SLEEP", 120)))
    p.add_argument("--retry-max", type=int, default=int(e("CAMS_RETRY_MAX", 10)))
    p.add_argument("--keep-chunk", action="store_true", default=e("KEEP_CHUNK") == "1")
    p.add_argument("--area", default=e("AREA", "55/-12.5/36.5/22"))    # N/W/S/E
    a = p.parse_args()
    s, en = day(a.start), day(a.end)
    months, (y, m) = [], (s.year, s.month)
    while (y, m) <= (en.year, en.month):
        months.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    run = Run(a)
    print(f"CAMS EAC4 {months[0]} .. {months[-1]}: {len(months)} month(s), chunks of <= {a.chunk_days} d, "
          f"{a.workers} worker(s), output {a.outroot}", flush=True)
    print(json.dumps({"model_level": "1..60", "variable": AEROSOL + MODEL_EXTRA, "time": TIMES,
                      "area": run.area}, indent=1), flush=True)

    jobs = []
    for (y, m) in months:
        raw = run.raw(y, m)
        os.makedirs(raw, exist_ok=True)
        if os.path.exists(os.path.join(raw, ".raw_ready")):
            print(f"[skip] {y}-{m:02d}: .raw_ready exists")
            continue
        nd = calendar.monthrange(y, m)[1]
        ds = [dt.date(y, m, 1) + dt.timedelta(days=i) for i in range(nd)]
        jobs += [(raw, ds[i:i + a.chunk_days]) for i in range(0, nd, a.chunk_days)]
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        res = list(ex.map(lambda j: run.chunk_job(*j), jobs))
    bad = res.count(False)

    for (y, m) in months:                          # boundary + checks + marker, month by month
        raw = run.raw(y, m)
        if os.path.exists(os.path.join(raw, ".raw_ready")):
            continue
        nd = calendar.monthrange(y, m)[1]
        if not run.boundary(y, m):
            bad += 1
        found = [f for f in os.listdir(raw) if f.startswith("cams_") and f.endswith(".grib")]
        if len(found) == 8 * nd + 1:
            open(os.path.join(raw, ".raw_ready"), "w").close()
            print(f"[done] {y}-{m:02d}: {len(found)} files, .raw_ready written", flush=True)
        else:
            print(f"[INCOMPLETE] {y}-{m:02d}: {len(found)} files, expected {8 * nd + 1}", flush=True)
            bad += 1
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
