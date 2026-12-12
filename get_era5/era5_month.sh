#!/bin/bash
# Download one month of ERA5 model-level analyses from the CDS, in chunks of
# CHUNK_DAYS days (max 2 allowed by the CDS cost limit at 137 levels), and
# split them into hourly files  ${OUTDIR}/era5_YYYYMMDD_HH.grib.
#
# RUN IT ON THE LOGIN NODE (tmux / nohup), NOT with sbatch: compute and transfer
# nodes of Belenos have no internet access (tested: "No route to host" to the CDS).
#
#   nohup ./era5_month.sh 2012 9 > era5_2012_09.log 2>&1 &
#
# Environment overrides:
#   OUTDIR      where the hourly files go   (default: ${LBCROOT:-.}[/${EXPE}]/YYYY/MM/raw)
#               = the layout used by the ECLIS run-ahead LBC plugin
#   CHUNK_DAYS  days per CDS request        (default 2)
#   NWORKERS    requests kept in flight     (default 2). The CDS runs only ONE request of
#               yours at a time; the 2nd worker just keeps the queue non-empty while the
#               first one downloads and splits. More workers do not speed anything up.
#
# Content of OUTDIR when done: era5_YYYYMMDD_HH.grib for the whole month PLUS 00:00 of
# the first day of the next month (24*ndays+1 files) - nothing else starting with "era5_2",
# because the interpolation processes every such file. The marker ${OUTDIR}/.raw_ready is
# written LAST. The first day of the next month is downloaded in full (a request costs
# the same for 1 or 2 days) and then trimmed to 00:00.
#   CONDA_SH / CONDA_ENV  conda setup for the python 3.12 env with cdsapi + eccodes.
#
# Re-running only retries what is missing (complete chunks are skipped).
# ERA5_CDS_RETRY_MAX (default 10) caps cdsapi's retries when the CDS is unreachable.

set -u

YEAR=${1:?usage: $0 YEAR MONTH}
MONTH=$((10#${2:?usage: $0 YEAR MONTH}))
MM=$(printf "%02d" "${MONTH}")

CHUNK_DAYS=${CHUNK_DAYS:-2}
NWORKERS=${NWORKERS:-2}
OUTDIR=${OUTDIR:-${LBCROOT:-.}${EXPE:+/${EXPE}}/${YEAR}/${MM}/raw}
CONDA_SH=${CONDA_SH:-/home/gmgec/mrgo/lenobler/miniforge3/etc/profile.d/conda.sh}
CONDA_ENV=${CONDA_ENV:-cds}

# Where retrieve_days.py lives: next to this script.
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
RETRIEVE=${HERE}/retrieve_days.py
[[ -f ${RETRIEVE} ]] || { echo "retrieve_days.py not found in ${HERE}"; exit 2; }

# shellcheck disable=SC1090
source "${CONDA_SH}" && conda activate "${CONDA_ENV}" || { echo "cannot activate ${CONDA_ENV}"; exit 2; }
command -v grib_copy >/dev/null || { echo "grib_copy (eccodes) not in PATH"; exit 2; }

mkdir -p "${OUTDIR}"
if [[ -e ${OUTDIR}/.raw_ready ]]; then
    echo "[skip] ${YEAR}-${MM}: ${OUTDIR}/.raw_ready exists (remove it to force a re-check)"
    exit 0
fi

FIRST=$(printf "%s-%02d-01" "${YEAR}" "${MONTH}")
NEXT=$(date -d "${FIRST} +1 month" +%Y-%m-%d)          # first day of the next month
LAST=${NEXT}
NDAYS_MONTH=$(( ( $(date -d "${NEXT}" +%s) - $(date -d "${FIRST}" +%s) ) / 86400 ))
NDAYS_TOTAL=$(( ( $(date -d "${LAST}" +%s) - $(date -d "${FIRST}" +%s) ) / 86400 + 1 ))

echo "ERA5 ${YEAR}-${MM}: ${FIRST} .. ${LAST} (${NDAYS_TOTAL} days, last one trimmed to 00:00), chunks of ${CHUNK_DAYS} day(s),"
echo "${NWORKERS} request(s) in flight, output ${OUTDIR}"

export OUTDIR RETRIEVE

# One line per chunk: "START NDAYS"
chunks() {
    local d=${FIRST} left=${NDAYS_TOTAL} n
    while (( left > 0 )); do
        n=$(( left < CHUNK_DAYS ? left : CHUNK_DAYS ))
        echo "${d} ${n}"
        d=$(date -d "${d} +${n} day" +%Y-%m-%d)
        left=$(( left - n ))
    done
}

chunks | xargs -P "${NWORKERS}" -L1 bash -c 'python "${RETRIEVE}" "$1" "$2" "${OUTDIR}"' _
status=$?

# Check the result
# Only after ALL chunks are fine: trim the next month's first day to 00:00
if [[ ${status} -ne 0 ]]; then
    echo "INCOMPLETE (some chunks failed) - rerun to retry only what is missing"
    exit 1
fi
nx=$(date -d "${NEXT}" +%Y%m%d)
for h in $(seq -w 1 23); do rm -f "${OUTDIR}/era5_${nx}_${h}.grib"; done

expected=$(( NDAYS_MONTH * 24 + 1 ))
found=0
for i in $(seq 0 $(( NDAYS_MONTH - 1 ))); do
    d=$(date -d "${FIRST} +${i} day" +%Y%m%d)
    found=$(( found + $(ls "${OUTDIR}"/era5_${d}_??.grib 2>/dev/null | wc -l) ))
done
[[ -s ${OUTDIR}/era5_${nx}_00.grib ]] && found=$(( found + 1 ))
total_era5=$(ls "${OUTDIR}"/era5_2* 2>/dev/null | wc -l)
echo "hourly files: ${found} / ${expected} (all era5_2* files in the folder: ${total_era5})"

if [[ ${found} -ne ${expected} || ${total_era5} -ne ${expected} ]]; then
    echo "INCOMPLETE or unexpected extra files - rerun to retry only what is missing"
    exit 1
fi
touch "${OUTDIR}/.raw_ready"
echo "All ERA5 files for ${YEAR}-${MM} done (marker: ${OUTDIR}/.raw_ready)"
