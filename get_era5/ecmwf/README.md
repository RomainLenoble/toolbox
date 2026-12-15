# get_era5/ecmwf — ERA5 from MARS on ECMWF Atos, one job per month

Scripts that retrieve ERA5 model-level analyses with `mars` on the ECMWF Atos HPC and
write them in the layout read by ECLIS (`atm_lbc_nudging`):

    OUTROOT/YYYY/MM/raw/era5_YYYYMMDD_HH.grib      (+ marker .raw_ready when the month is complete)

Each month folder holds the whole month **plus 00:00 of the first day of the next month**
(24 × ndays + 1 files).

| File | Role |
|---|---|
| `era5_year_ecmwf.py` | Retrieves a date range START..END (any length) with parallel MARS requests, splits the result into hourly files, resumes, retries. Run on ECMWF only. |
| `submit_months.sh` | Submits **one `sbatch` job per month** that runs `era5_year_ecmwf.py` for that month. |
| `era5_ecmwf_to_belenos.sh` | rsync of finished months to Belenos (not tested: whether Belenos can ssh to ECMWF is unknown). |

## MARS request

`class=ea, expver=1, stream=oper, type=an, levtype=ml, levelist=1/to/137,
param=129/130/131/132/133/138/152 (z t u v q vo lnsp), time 00..23 hourly,
AREA=8.8/-10.6/-8.5/10.8, ROTATION=-43.8/4.8, GRID=0.28125/0.28125`

The area is the AROME domain plus **one 0.28125° grid point on every side** (previous `8.5/-10.3/-8.2/10.5`): `gl` with
ORDER=3 aborts ("points outside your input domain") when the target domain is within one input point of the edge.

## Why one job per month

A MARS request is **single-threaded and CPU-bound** on the node that runs it. Measured on one request
(2012-11-29/30, 2 days = 32 976 fields, job 39273285):

| Step | Time |
|---|---|
| read from the MARS server | 22 s (21.8 GB) |
| post-processing on the node (spectral → grid, U/V from vo/d) | **1 h 44 min** |
| total wall time | **1 h 47 min** (~54 min per day) |
| output | 320.8 MB for 2 days → ~4.8 GB per month, ~58 GB per year |

So one request at a time costs ~27 h per month; the speed scales with the number of CPUs running
requests in parallel, **if the account is allowed that many active requests (not known)**.
One job per month with 8 CPUs ≈ 16 chunks of 2 days in 2 rounds ≈ **3.6 h per month**.

## Usage

Run on an Atos login node (copy the folder to `~/code/toolbox/get_era5/ecmwf/` first).

```bash
./submit_months.sh 201212 201308                          # DRY RUN: only prints the sbatch commands
SUBMIT=1 ./submit_months.sh 201212 201308 /ec/res4/scratch/fra6549/03_era5
```

Arguments: `FIRST_YYYYMM LAST_YYYYMM [OUTROOT]` (default OUTROOT `/ec/res4/scratch/fra6549/03_era5`).

| Variable | Default | Meaning |
|---|---|---|
| `SUBMIT` | 0 | 1 = really submit |
| `CPUS` | 8 | `--cpus-per-task` = number of parallel MARS requests per job |
| `CHUNK_DAYS` | 2 | days per MARS request (never crossing a month end) |
| `TIME` / `MEM` | 08:00:00 / 16G | job limits (a 2-day request used ~0.7 GB) |
| `MAXCONC` | 3 | months running at the same time. Sliding window: month *i* waits for month *i−MAXCONC* (`--dependency=afterany`) |
| `QOS` | nf | Slurm qos |
| `SCRIPT` | `$HOME/code/toolbox/get_era5/ecmwf/era5_year_ecmwf.py` | script run by each job |

Job logs: `OUTROOT/_logs/job_YYYYMM.<jobid>.out`; MARS logs: `OUTROOT/_logs/mars_<d1>_<d2>.log`.

## Monitoring and retrying

```bash
squeue -u fra6549 -o "%i %j %T %M %R"
ls -a OUTROOT/2013/01/raw | grep -c '^era5_2'          # expected 24*ndays+1
ls -a OUTROOT/2013/01/raw/.raw_ready                   # present when the month is complete
grep -E "FAIL|retry" OUTROOT/_logs/job_201301.*.out
```

Re-running `submit_months.sh` for a month resumes it: chunks whose hourly files all exist are
skipped. A month stopped by the time limit simply needs to be submitted again.

## Transferring the months to Belenos (`era5_ecmwf_to_belenos.sh`)

Copies each finished month `OUTROOT/YYYY/MM/raw/era5_*.grib` to the layout read by ECLIS,
`$DEST_ROOT/YYYY/MM/raw/`, with `rsync` over ssh. **Not tested yet**: it needs ssh between Belenos and
ECMWF in at least one direction. Test first (on Belenos: `ssh hpc-login hostname`).

```bash
# Pull mode (default): run ON BELENOS (login node); START/END are dates, the months are derived
ECMWF_ROOT=/ec/res4/scratch/fra6549/03_era5 DEST_ROOT=${LBCROOT:-/scratch/work/lenobler/DATA/LBC/ALPX3} DRY=1 \
    ./era5_ecmwf_to_belenos.sh 20121201 20130831        # DRY RUN: prints the rsync commands

ECMWF_ROOT=/ec/res4/scratch/fra6549/03_era5 DEST_ROOT=${LBCROOT:-/scratch/work/lenobler/DATA/LBC/ALPX3} \
    ./era5_ecmwf_to_belenos.sh 20121201 20130831

# Same, but keep polling until every month is ready (can start while the MARS jobs still run)
WAIT=1 POLL=600 ECMWF_ROOT=... DEST_ROOT=... ./era5_ecmwf_to_belenos.sh 20121201 20130831

# Push mode: run ON ECMWF, if only ECMWF can reach Belenos
PUSH=1 BELENOS_HOST=<belenos-ssh-alias> ECMWF_HOST= ECMWF_ROOT=... DEST_ROOT=... ./era5_ecmwf_to_belenos.sh ...
```

| Variable | Default | Meaning |
|---|---|---|
| `ECMWF_HOST` | `hpc-login` | ssh alias of ECMWF (empty = `ECMWF_ROOT` is a local path) |
| `ECMWF_ROOT` | `/ec/res4/hpcperm/fra6549/data/ERA5_ALPX3` | OUTROOT used for the MARS jobs. **Set it to `/ec/res4/scratch/fra6549/03_era5`**: the default is not where our data is |
| `DEST_ROOT` | `/scratch/work/lenobler/DATA/LBC/ALPX3` | LBCROOT of ECLIS (`ATM_NUDLBC_DATA_DIR`) |
| `PUSH` / `BELENOS_HOST` | 0 / empty | push mode and the Belenos ssh host |
| `WAIT` / `POLL` | 0 / 600 | 1 = loop until all months are transferred; seconds between two passes |
| `DRY` | 0 | 1 = only print |

Behaviour:
- A month is copied only when `raw/.raw_ready` exists on the ECMWF side.
- A month whose destination already holds 24 × ndays + 1 files is skipped, so re-running is safe.
- After each copy the file count at the destination is checked (`[ok]` / `[FAIL]`). If it is right, the
  script creates `raw/.raw_ready` at the destination (last step; read by `get_era5_ahead.sh`; ECLIS then
  writes its own `.lbc_ready` after interpolation). The ECMWF marker is not copied, it is recreated.
- A month skipped because its files are already there gets **no** new marker: touch it by hand if needed.
- Exit code 0 = all months done; 1 = a month failed or is still not ready.
- Only `era5_*.grib` is copied: `_work/` and logs stay on ECMWF.

## Cautions

- **Never run two jobs on the same dates in the same OUTROOT**: both would write the same
  `chunk_*.grib.tmp` and corrupt it. Cancel the old job first.
- The first day of a month is retrieved twice: once as the boundary hour (00:00) of the previous
  month's job and again in full by its own month job (~1 h of extra MARS time per month).
- The dry run prints the local `$HOME` in the script path; on ECMWF it is the ECMWF one.
- `scratch` on ECMWF may delete old files automatically (policy not checked): move finished months to `hpcperm`
  or to Belenos.
- ECMWF's sbatch wrapper may add options itself (`--licenses`, `--export=EC_user_time_limit=...`).
  `--export` without `ALL` drops the submission environment, so the script loads `ecmwf-toolbox`
  itself (`ensure_grib_copy()` in `era5_year_ecmwf.py`).

## Status record

First launch (2026-12-13): job 39273285 (whole range 2012-11..2013-08, 6 CPUs, 4-day chunks) was cancelled after
2012-11 had completed and 2012-12 was partly done; months 2012-12 .. 2013-08 were submitted as jobs
39320515 .. 39320524 (8 CPUs, 2-day chunks, max 3 at once). Their results are not yet known.
