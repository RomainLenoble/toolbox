#!/bin/bash

#SBATCH --job-name=get_era5_IOP_14
#SBATCH --time=20:00:00
#SBATCH --qos=nf
#SBATCH --cpus-per-task=4          # one CPU per worker (MARS regrids/rotates client-side)
#SBATCH --mem=128G
#SBATCH --output=get_era5_IOP_14.%j.out

set -u

module load ecmwf-toolbox 2>/dev/null   # provides grib_copy / grib_count on Atos

# ----------------------------------------------------------------------------
# Number of parallel MARS requests (one request = one full day, 24 hours).
# Priority: NWORKERS env var > SLURM cpus-per-task > 4
#   e.g.  NWORKERS=6 sbatch get_era5_parallel.sh
#   or    sbatch --cpus-per-task=6 get_era5_parallel.sh
# ----------------------------------------------------------------------------
NWORKERS=${NWORKERS:-${SLURM_CPUS_PER_TASK:-4}}

# Keep the daily GRIB file after splitting? (0 = delete, 1 = keep)
KEEP_DAILY=${KEEP_DAILY:-0}

START_DATE=20120901
END_DATE=20121101

OUTDIR=/ec/res4/hpcperm/fra6549/data/06_Hymex
LOGDIR=${OUTDIR}/logs
DAILYDIR=${OUTDIR}/daily
mkdir -p "${OUTDIR}" "${LOGDIR}" "${DAILYDIR}"

# param=133/130/138/152/131/132/134/156/235/172/129,

# ----------------------------------------------------------------------------
# Retrieve one full day in a single MARS request, then split it into
# hourly files: ${OUTDIR}/era5_YYYYMMDD_HH.grib  (same names as before)
# ----------------------------------------------------------------------------
retrieve_day() {
    local date=$1
    local daily=${DAILYDIR}/era5_${date}.grib
    local log=${LOGDIR}/mars_${date}.log
    local hour

    # Skip the day if all 24 hourly files already exist
    local missing=0
    for hour in $(seq -w 0 23); do
        [[ -s ${OUTDIR}/era5_${date}_${hour}.grib ]] || missing=1
    done
    if [[ ${missing} -eq 0 ]]; then
        echo "[skip] ${date}: all 24 hourly files exist"
        return 0
    fi

    # --- 1. MARS retrieval (skipped if a complete daily file is already there)
    if [[ ! -s ${daily} ]]; then
        rm -f "${daily}.tmp"
        mars > "${log}" 2>&1 << EOF
retrieve,
    class=ea,
    AREA=  8.5/-10.3/ -8.2/ 10.5,ROTATION=-43.8/  4.8,
    dataset=era5,
    expver=1,
    stream=oper,
    type=an,
    levtype=ml,
    levelist=1/to/137,
    param=129/130/131/132/133/138/152,
    date=${date},
    time=00/to/23/by/1,
    target="${daily}.tmp",
    GRID=0.28125/0.28125
EOF
        local rc=$?
        if [[ ${rc} -ne 0 || ! -s ${daily}.tmp ]]; then
            echo "[FAIL] ${date}: MARS retrieval failed (rc=${rc}, see ${log})"
            rm -f "${daily}.tmp"
            return 1
        fi
        mv "${daily}.tmp" "${daily}"
    fi

    # --- 2. Split by time into a temporary directory
    local splitdir=${DAILYDIR}/split_${date}
    rm -rf "${splitdir}"
    mkdir -p "${splitdir}"
    if ! grib_copy "${daily}" "${splitdir}/[dataTime].grib" >> "${log}" 2>&1; then
        echo "[FAIL] ${date}: grib_copy failed (see ${log})"
        rm -rf "${splitdir}"
        return 1
    fi

    # --- 3. Rename 0.grib, 100.grib, ..., 2300.grib -> era5_YYYYMMDD_HH.grib
    local f dt hh n_ok=0
    for f in "${splitdir}"/*.grib; do
        dt=$(basename "${f}" .grib)
        hh=$(printf "%02d" $((10#${dt} / 100)))
        mv "${f}" "${OUTDIR}/era5_${date}_${hh}.grib"
        n_ok=$((n_ok + 1))
    done
    rmdir "${splitdir}"

    if [[ ${n_ok} -ne 24 ]]; then
        echo "[FAIL] ${date}: expected 24 hourly files, got ${n_ok} (daily file kept: ${daily})"
        return 1
    fi

    [[ ${KEEP_DAILY} -eq 1 ]] || rm -f "${daily}"
    echo "[ok]   ${date}: 24 hourly files written"
    return 0
}
export -f retrieve_day
export OUTDIR LOGDIR DAILYDIR KEEP_DAILY

echo "Retrieving ${START_DATE} -> ${END_DATE} with ${NWORKERS} parallel workers (1 request per day)"

# ----------------------------------------------------------------------------
# One line per date, xargs keeps at most NWORKERS days running at once
# ----------------------------------------------------------------------------
current=${START_DATE}
while [[ ${current} -le ${END_DATE} ]]; do
    echo "${current}"
    current=$(date -d "${current} +1 day" +%Y%m%d)
done | xargs -P "${NWORKERS}" -n 1 bash -c 'retrieve_day "$1"' _

status=$?
if [[ ${status} -ne 0 ]]; then
    echo "Some days failed - resubmit the job to retry only what is missing."
    exit 1
fi
echo "All retrievals done."