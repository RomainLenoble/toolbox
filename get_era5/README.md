# get_era5

Retrieve ERA5 model-level analyses from MARS on the ECMWF Atos HPC and split
them into hourly GRIB files.

## Script

`era5_parallel.sh` — SLURM job (`sbatch era5_parallel.sh`).

- One MARS request per day (24 hours), run in parallel with `xargs -P`.
  Number of workers: `NWORKERS` env var > `--cpus-per-task` > 4.
- The daily GRIB is split with `grib_copy` into `era5_YYYYMMDD_HH.grib`.
- Days whose 24 hourly files already exist are skipped, so resubmitting the
  job only retries what is missing.
- `KEEP_DAILY=1` keeps the daily GRIB file (default: deleted after splitting).
- Per-day MARS logs: `${OUTDIR}/logs/mars_YYYYMMDD.log`.

Settings to edit at the top of the script: `START_DATE`, `END_DATE`, `OUTDIR`.

## MARS request

- class=ea, dataset=era5, stream=oper, type=an, levtype=ml, levels 1–137
- params: `129/130/131/132/133/138/152` (z, t, u, v, q, vo, lnsp)
- area `8.8/-10.6/-8.5/10.8`, rotation `-43.8/4.8`, grid 0.28125/0.28125 (native ERA5 T639 resolution)

## Known pitfall (fixed)

The request used to include `156/235/172` (gh, skt, lsm). These do not exist
on model levels, so MARS failed every day after ~1h22 with:

```
Visiting database marser : expected 26352, got 16488
Last error is -43 ... Request failed
```

(26352 − 16488 = 24 h × 3 params × 137 levels.) The job then ran into its
20h time limit without producing any data. If `skt`/`lsm` are needed, retrieve
them in a separate `levtype=sfc` request.

## Testing

Before a long run, test one day: set `START_DATE` and `END_DATE` to the same
date (e.g. 20120901) and lower `--time`. A good request should finish in
minutes, not hours.

## Daily SST from the CDS (`era5_sst_month.sh`, `era5_sst_days.py`)

Hourly ERA5 SST (`reanalysis-era5-single-levels`, GRIB), one file per day in the same YYYY/MM tree
as the LBC: `SST_DIR/YYYY/MM/raw_sst/era5_sst_YYYYMMDD.grib` (24 messages, 00..23 UTC, K). The daily
mean is computed by ECLIS (`add_daily_sst.py`).

```bash
nohup ./era5_sst_month.sh 2012 9 > sst_2012_09.log 2>&1 &        # login node (internet), SST_DIR=${SSTROOT:-.}
./era5_sst_days.py 20200928 20201005 /path/SST_DIR               # any date range
```

- Resumable: days already present (24 messages) are skipped; `.sst_ready` is written last in `YYYY/MM/raw_sst/`.
  The month job also fetches the first day of the next month (daily-SST window = run days + 1).
- Default area `56/-14/36/24` (bounding box of the rotated ALPX3 domain), grid 0.28125; override with
  `--area/--grid/--rotation` or `ERA5_SST_AREA/GRID/ROTATION`. Land is masked (filled later by `add_daily_sst.py`).
- Needs a credential for https://cds.climate.copernicus.eu (not the ADS one) and the dataset licence accepted.
- NB: `eclis/toolbox/add_daily_sst.py` currently expects 24 hourly messages per file; it must accept 1 message.
