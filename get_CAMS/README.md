# get_CAMS — CAMS EAC4 on model levels, month by month, to force AROME

Two scripts: one downloads a month of CAMS global reanalysis (EAC4, Atmosphere Data Store),
the other copies finished months to the LBC folder tree used by ECLIS.

| File | Role |
|---|---|
| `get_cams_month.py` | Downloads one month (3-D aerosols + model_extra, model levels) and splits it into 3-hourly files. Needs internet: **login node**. |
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
