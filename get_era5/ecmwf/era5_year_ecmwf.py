#!/usr/bin/env python3
#SBATCH --job-name=get_era5_year
#SBATCH --time=48:00:00
#SBATCH --qos=nf
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --output=get_era5_year.%j.out

"""ERA5 model-level analyses from MARS (ECMWF Atos), for a long period, written directly in the ECLIS layout:

    OUTROOT/YYYY/MM/raw/era5_YYYYMMDD_HH.grib

Each month folder holds the hours of the month PLUS 00:00 of the first day of the next month
(24*ndays+1 files, required by the ECLIS plugin atm_lbc_nudging with ATM_INTERPOL_GL=1). A marker
raw/.raw_ready is written as soon as a month is complete, so the transfer can start while the
retrieval goes on (era5_ecmwf_to_belenos.sh).

Usage:  sbatch era5_year_ecmwf.py 20120901 20130831 [OUTROOT]     (or run it directly)
        era5_year_ecmwf.py START END [OUTROOT] [--chunk-days 4] [--workers 4] [--retries 2] ...
Re-running only retries what is missing. Standard library only; calls `mars` and `grib_copy`.
Defaults of the MARS request = get_era5/era5_parallel.sh. CHUNK_DAYS / workers are NOT measured.
"""
import argparse, calendar, concurrent.futures as cf, datetime as dt, os, shutil, subprocess, sys, threading, time

LOCK = threading.Lock()
MARS = """retrieve,
    class=ea,
    AREA={area},ROTATION={rotation},
    dataset=era5,
    expver=1,
    stream=oper,
    type=an,
    levtype=ml,
    levelist={levels},
    param={params},
    date={date},
    time={time},
    target="{target}",
    GRID={grid}
"""


def day(s):
    return dt.datetime.strptime(s, "%Y%m%d").date()


def ym_days(y, m):
    return calendar.monthrange(y, m)[1]


class Job:
    def __init__(self, a):
        self.a = a
        self.root = a.outroot
        self.work = os.path.join(self.root, "_work")
        self.logs = os.path.join(self.root, "_logs")
        for d in (self.root, self.work, self.logs):
            os.makedirs(d, exist_ok=True)

    # ---- paths -------------------------------------------------------------------------------------
    def raw(self, d):
        return os.path.join(self.root, f"{d:%Y}", f"{d:%m}", "raw")

    def hfile(self, d, h):
        return os.path.join(self.raw(d), f"era5_{d:%Y%m%d}_{h:02d}.grib")

    def have(self, d, h):
        p = self.hfile(d, h)
        return os.path.isfile(p) and os.path.getsize(p) > 0

    # ---- MARS --------------------------------------------------------------------------------------
    def mars(self, dspec, tspec, target, log):
        a = self.a
        req = MARS.format(area=a.area, rotation=a.rotation, levels=a.levels, params=a.params,
                          date=dspec, time=tspec, target=target, grid=a.grid)
        with open(log, "w") as f:
            return subprocess.run(["mars"], input=req, text=True, stdout=f, stderr=subprocess.STDOUT).returncode

    def mars_retry(self, dspec, tspec, target, log, label):
        tmp = target + ".tmp"
        for t in range(self.a.retries + 1):
            if os.path.exists(tmp):
                os.remove(tmp)
            rc = self.mars(dspec, tspec, tmp, log)
            if rc == 0 and os.path.isfile(tmp) and os.path.getsize(tmp) > 0:
                os.replace(tmp, target)
                return True
            print(f"[retry] {label}: MARS failed (rc={rc}, try {t + 1}/{self.a.retries + 1}, see {log})", flush=True)
            if os.path.exists(tmp):
                os.remove(tmp)
            if t < self.a.retries:
                time.sleep(self.a.retry_sleep)
        return False

    # ---- split a multi-day GRIB into hourly files in the month folders -----------------------------
    def split(self, grib, tag):
        sd = os.path.join(self.work, f"split_{tag}")
        shutil.rmtree(sd, ignore_errors=True)
        os.makedirs(sd)
        r = subprocess.run(["grib_copy", grib, os.path.join(sd, "[dataDate]_[dataTime].grib")],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if r.returncode != 0:
            print(f"[FAIL] {tag}: grib_copy: {r.stderr.strip()[:200]}", flush=True)
            return -1
        n = 0
        for fn in sorted(os.listdir(sd)):
            if not fn.endswith(".grib"):
                continue
            ds, tm = fn[:-5].split("_")
            d, h = day(ds), int(tm) // 100
            os.makedirs(self.raw(d), exist_ok=True)
            os.replace(os.path.join(sd, fn), self.hfile(d, h))
            n += 1
        shutil.rmtree(sd, ignore_errors=True)
        return n

    # ---- month bookkeeping -------------------------------------------------------------------------
    def check_month(self, y, m):
        """Link the boundary hour (next month 00:00) into this month; write .raw_ready when complete."""
        with LOCK:
            d1 = dt.date(y, m, 1)
            nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
            rd = self.raw(d1)
            if not os.path.isdir(rd):
                return False
            if self.have(nxt, 0):
                dst = os.path.join(rd, f"era5_{nxt:%Y%m%d}_00.grib")
                if not os.path.isfile(dst) or os.path.getsize(dst) == 0:
                    try:
                        os.link(self.hfile(nxt, 0), dst)
                    except OSError:
                        shutil.copy2(self.hfile(nxt, 0), dst)
            n = len([f for f in os.listdir(rd) if f.startswith("era5_2") and f.endswith(".grib")])
            if n == ym_days(y, m) * 24 + 1:
                open(os.path.join(rd, ".raw_ready"), "a").close()
                print(f"[month ready] {y}{m:02d}", flush=True)
                return True
            return False

    # ---- one chunk (consecutive days of one month) -------------------------------------------------
    def chunk(self, d1, d2):
        label = f"{d1:%Y%m%d}..{d2:%Y%m%d}"
        days = [d1 + dt.timedelta(i) for i in range((d2 - d1).days + 1)]
        if all(self.have(d, h) for d in days for h in range(24)):
            print(f"[skip] {label}: all hourly files exist", flush=True)
            return True
        grib = os.path.join(self.work, f"chunk_{d1:%Y%m%d}_{d2:%Y%m%d}.grib")
        log = os.path.join(self.logs, f"mars_{d1:%Y%m%d}_{d2:%Y%m%d}.log")
        if not (os.path.isfile(grib) and os.path.getsize(grib) > 0):
            dspec = f"{d1:%Y%m%d}" if d1 == d2 else f"{d1:%Y%m%d}/to/{d2:%Y%m%d}"
            if not self.mars_retry(dspec, "00/to/23/by/1", grib, log, label):
                print(f"[FAIL] {label}: MARS failed", flush=True)
                return False
        n = self.split(grib, f"{d1:%Y%m%d}_{d2:%Y%m%d}")
        if n != 24 * len(days):
            print(f"[FAIL] {label}: {n} hourly files, expected {24 * len(days)} (chunk kept: {grib})", flush=True)
            return False
        if not self.a.keep_chunk:
            os.remove(grib)
        print(f"[ok]   {label}: {n} hourly files", flush=True)
        self.check_month(d1.year, d1.month)
        pm = d1.replace(day=1) - dt.timedelta(1)
        self.check_month(pm.year, pm.month)
        return True

    def chunks(self, start, end):
        d = start
        while d <= end:
            e = min(d + dt.timedelta(self.a.chunk_days - 1), d.replace(day=ym_days(d.year, d.month)), end)
            yield d, e
            d = e + dt.timedelta(1)

    # ---- boundary hour after the last day ----------------------------------------------------------
    def boundary(self, end):
        last = end + dt.timedelta(1)
        if self.have(last, 0):
            return True
        tgt = os.path.join(self.work, f"last_{last:%Y%m%d}.grib")      # unique: month jobs run concurrently
        if not self.mars_retry(f"{last:%Y%m%d}", "00", tgt, os.path.join(self.logs, f"mars_last_{last:%Y%m%d}.log"),
                               f"boundary {last:%Y%m%d}"):
            print(f"[FAIL] boundary {last:%Y%m%d}", flush=True)
            return False
        n = self.split(tgt, f"last_{last:%Y%m%d}")
        os.remove(tgt)
        if n != 1:
            print(f"[FAIL] boundary {last:%Y%m%d}: {n} files", flush=True)
            return False
        return True

    def run(self, start, end):
        a = self.a
        print(f"ERA5 {start:%Y%m%d} -> {end:%Y%m%d}, chunks of {a.chunk_days} days, {a.workers} workers, output {self.root}", flush=True)
        ok = True
        with cf.ThreadPoolExecutor(a.workers) as ex:
            for r in ex.map(lambda c: self.chunk(*c), list(self.chunks(start, end))):
                ok &= bool(r)
        ok &= self.boundary(end)
        y, m = start.year, start.month
        while (y, m) <= (end.year, end.month):
            self.check_month(y, m)
            rd = self.raw(dt.date(y, m, 1))
            n = len([f for f in os.listdir(rd) if f.startswith("era5_2") and f.endswith(".grib")]) if os.path.isdir(rd) else 0
            exp = ym_days(y, m) * 24 + 1
            if os.path.isfile(os.path.join(rd, ".raw_ready")):
                print(f"month {y}{m:02d}: complete ({n} files)")
            else:
                print(f"month {y}{m:02d}: INCOMPLETE ({n} / {exp} files)")
                ok = False
            y, m = y + (m == 12), m % 12 + 1
        print("All retrievals done." if ok else "Some parts failed: resubmit to retry only what is missing.")
        return 0 if ok else 1


def ensure_grib_copy():
    """grib_copy comes from `module load ecmwf-toolbox` on Atos. A batch job only inherits the
    submission shell's environment, so load the module here if needed and stop right away (before
    any 48 h run) when the tool is still missing."""
    if shutil.which("grib_copy"):
        return
    r = subprocess.run(["bash", "-lc", "module load ecmwf-toolbox >/dev/null 2>&1 && env -0"],
                       capture_output=True, text=True)
    if r.returncode == 0:
        for item in r.stdout.split("\0"):
            k, sep, v = item.partition("=")
            if sep and k in ("PATH", "LD_LIBRARY_PATH", "ECCODES_DEFINITION_PATH", "ECCODES_SAMPLES_PATH"):
                os.environ[k] = v
    if shutil.which("grib_copy") is None:
        sys.exit("grib_copy not found: run 'module load ecmwf-toolbox' before submitting")


def main():
    e = os.environ.get
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("start"); p.add_argument("end")
    p.add_argument("outroot", nargs="?", default=e("OUTROOT", "/ec/res4/hpcperm/fra6549/data/ERA5_ALPX3"))
    p.add_argument("--chunk-days", type=int, default=int(e("CHUNK_DAYS", 4)))
    p.add_argument("--workers", type=int, default=int(e("NWORKERS", e("SLURM_CPUS_PER_TASK", 4))))
    p.add_argument("--retries", type=int, default=int(e("RETRIES", 2)))
    p.add_argument("--retry-sleep", type=int, default=int(e("RETRY_SLEEP", 120)))
    p.add_argument("--keep-chunk", action="store_true", default=e("KEEP_CHUNK") == "1")
    p.add_argument("--area", default=e("AREA", "8.8/-10.6/-8.5/10.8"))
    p.add_argument("--rotation", default=e("ROTATION", "-43.8/4.8"))
    p.add_argument("--grid", default=e("GRID", "0.28125/0.28125"))
    p.add_argument("--params", default=e("PARAMS", "129/130/131/132/133/138/152"))  # z t u v q vo lnsp
    p.add_argument("--levels", default=e("LEVELS", "1/to/137"))
    a = p.parse_args()
    s, en = day(a.start), day(a.end)
    if en < s:
        sys.exit("END before START")
    ensure_grib_copy()
    sys.exit(Job(a).run(s, en))


if __name__ == "__main__":
    main()
