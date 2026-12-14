# get_CAMS — CAMS EAC4 on model levels, month by month, to force AROME

Two scripts: one downloads a month of CAMS global reanalysis (EAC4, Atmosphere Data Store),
the other copies finished months to the LBC folder tree used by ECLIS.

| File | Role |
|---|---|
| `get_cams_month.py` | Downloads one month (3-D aerosols + model_extra, model levels) and splits it into 3-hourly files. Needs internet: **login node**. |
| `get_cams_year.py` | Same as `get_cams_month.py` for a whole period, with the command line of `era5_year_ecmwf.py`. |
| `rsync_cams.sh` | Copies finished months `.../YYYY/MM/raw_CAMS` to another root (local or over ssh). |

Tested: syntax and a dry run of `rsync_cams.sh` only. The download itself has not been run yet.

## Content of a month

    OUTROOT/YYYY/MM/raw_CAMS/cams_YYYYMMDD_HH.grib     HH = 00 03 06 09 12 15 18 21
    OUTROOT/YYYY/MM/raw_CAMS/.raw_ready                 written last = month complete

The month holds all its 3-hourly steps **plus 00:00 of the first day of the next month**
(8 × ndays + 1 files, like `raw/` for ERA5). Work files go to `raw_CAMS/_work/` and are removed
once split.

## Variables (same lists as `../CAMS/retrieve_cams_day.py`, model levels 1–60)

- Aerosol mixing ratios (3-D): dust ×3 bins (0.03–0.55, 0.55–0.9, 0.9–20 µm), sea salt ×3 bins
  (0.03–0.5, 0.5–5, 5–20 µm), hydrophilic/hydrophobic black carbon, hydrophilic/hydrophobic organic
  matter, sulphate.
- `model_extra`: `temperature`, `specific_humidity`, `surface_pressure`, `surface_geopotential`,
  `2m_temperature`.
- Area `[N,W,S,E] = 55, -12.5, 36.5, 22` (override with `AREA="N,W,S,E"`), dataset
  `cams-global-reanalysis-eac4`.

## Download: `get_cams_month.py YEAR MONTH [OUTROOT]`

Prerequisites: python env with `cdsapi` and `grib_copy` (eccodes), e.g. the Belenos env `cds`
(Python 3.12; 3.13 fails on the proxy certificate), and an **ADS** key (the ADS is not the CDS):

    export ADS_KEY=<token>            # or a file ~/.adsapirc with the line:  key: <token>
    # accept the EAC4 licence once on the dataset page, otherwise requests are refused

    conda activate cds
    nohup python get_cams_month.py 2012 9 $LBCROOT > cams_2012_09.log 2>&1 &

`OUTROOT` defaults to `$LBCROOT` (or `.`). Compute and transfer nodes of Belenos have no internet:
run it on the login node (tmux / nohup).

| Variable | Default | Meaning |
|---|---|---|
| `CHUNK_DAYS` | 5 | days per request. A request refused as "too large" is split in two automatically, down to 1 day |
| `NWORKERS` | 2 | requests in flight (the ADS probably runs only a few of yours at a time) |
| `AREA` | `55,-12.5,36.5,22` | `N,W,S,E` |
| `ADS_KEY` / `ADS_RC` | `~/.adsapirc` | credentials |
| `CAMS_RETRY_MAX` | 10 | cdsapi retries when the ADS is unreachable |

Re-running resumes: chunks whose files all exist are skipped; if `.raw_ready` exists the month is
skipped (remove it to re-check). Exit code ≠ 0 if a chunk failed or the file count is not 8 × ndays + 1.

Several months: `for m in $(seq 1 12); do python get_cams_month.py 2013 $m $LBCROOT; done`.

## Download a period: `get_cams_year.py START END [OUTROOT]`

Same syntax as `../get_era5/ecmwf/era5_year_ecmwf.py` (START, END = YYYYMMDD; whole months from the
month of START to the month of END):

    python get_cams_year.py 20120901 20130831 $LBCROOT --chunk-days 5 --workers 2

Options (env in brackets): `--chunk-days` [CHUNK_DAYS, 5], `--workers` [NWORKERS, 2], `--retries`
[RETRIES, 2], `--retry-sleep` [RETRY_SLEEP, 120 s], `--retry-max` [CAMS_RETRY_MAX, 10], `--keep-chunk`
[KEEP_CHUNK=1], `--area N/W/S/E` [AREA, 55/-12.5/36.5/22]; OUTROOT defaults to `$OUTROOT`, else `$LBCROOT`.
Requests never cross a month end and run in parallel across months. The 00:00 of the next month is copied
from the next month's folder when it is in the period, otherwise fetched with a 1-step request.
Months with `.raw_ready` are skipped; same output and cautions as the monthly script.
Not run yet (syntax only).

### Same period as the ERA5 retrieval on ECMWF (2012-11 .. 2013-08)

The ERA5 months retrieved on ECMWF are 2012-11 to 2013-08 (`../get_era5/ecmwf/`). Same period for CAMS,
on the Belenos login node, into the same LBC tree:

    conda activate cds
    export ADS_KEY=<token>                      # or ~/.adsapirc
    cd ~/code/toolbox/get_CAMS                  # wherever the toolbox is on Belenos
    nohup python get_cams_year.py 20121101 20130831 $LBCROOT --chunk-days 5 --workers 2 \
        > cams_201211_201308.log 2>&1 &

Result: `$LBCROOT/2012/11/raw_CAMS` ... `$LBCROOT/2013/08/raw_CAMS` next to the ERA5 `raw/` folders
(`$LBCROOT` = `/scratch/work/lenobler/DATA/LBC/ALPX3` by default in the ECLIS scripts; check it on Belenos).
Expected: 8 × ndays + 1 files per month (2013-02: 225), 10 `.raw_ready` markers. Check progress with:

    grep -E "\[(ok|done|FAIL|split|INCOMPLETE)" cams_201211_201308.log
    ls $LBCROOT/2013/0?/raw_CAMS/.raw_ready

Test first on one month with `python get_cams_year.py 20121101 20121130 $LBCROOT` (it also fetches the
00:00 of 2012-12-01 with one extra small request). If the ADS refuses `--chunk-days 5`, the split is
automatic; set the size that works to avoid refused requests. If the CAMS data are downloaded elsewhere
(not on Belenos), copy them afterwards with `BELENOS_HOST=<alias> ./rsync_cams.sh 201211 201308`.

## Copy: `rsync_cams.sh START END` (YYYYMM)

    DRY=1 ./rsync_cams.sh 201212 201308                         # only prints
    ./rsync_cams.sh 201212 201308                               # local copy
    BELENOS_HOST=<ssh-alias> ./rsync_cams.sh 201212 201308      # push over ssh
    WAIT=1 POLL=600 ./rsync_cams.sh 201212 201308               # loop until all months are ready

| Variable | Default | Meaning |
|---|---|---|
| `SRC_ROOT` | `${LBCROOT:-.}` | where `get_cams_month.py` wrote |
| `DEST_ROOT` | `/scratch/work/lenobler/DATA/LBC/ALPX3` | LBCROOT of ECLIS (a path on `BELENOS_HOST` if set) |
| `BELENOS_HOST` | empty | ssh host of the destination; empty = local copy |
| `DRY` / `WAIT` / `POLL` | 0 / 0 / 600 | dry run / keep polling / seconds between passes |

- A month is copied only when the source `raw_CAMS/.raw_ready` exists.
- Only `cams_*.grib` is copied (not `_work/`); the destination keeps the same tree, with `raw_CAMS`
  instead of `raw`.
- After the copy the file count at the destination must be 8 × ndays + 1; then `raw_CAMS/.raw_ready`
  is written there (last step).
- A month already complete at the destination is skipped (no marker is created for it: `touch` it
  by hand if needed). Exit code 0 = all done, 1 = a failure or a month not ready.

## Cautions

- The ADS cost limits of EAC4 are not known: if `CHUNK_DAYS=5` is refused, the automatic split costs
  one refused request per chunk. Set `CHUNK_DAYS` to the size that works.
- `get_cams_month.py` writes only the model-level request. The pressure-level request and the 2-D
  aerosol fields of `../CAMS/retrieve_cams_day.py` are not included.
- Nothing here interpolates to the AROME grid: that remains the job of `../CAMS/` (`create_LBC.py` etc.).
