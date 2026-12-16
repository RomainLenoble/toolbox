#!/bin/bash
# Download one month of ERA5 hourly SST (24 fields per day) from the CDS (era5_sst_days.py) into
#   ${SST_DIR}/YYYY/MM/raw_sst/era5_sst_YYYYMMDD.grib
# = the layout read by ECLIS (add_daily_sst.py), same YYYY/MM tree as the LBC.
#
# RUN IT ON THE LOGIN NODE (tmux / nohup), NOT with sbatch: compute nodes of Belenos have no internet.
#
#   nohup ./era5_sst_month.sh 2012 9 > sst_2012_09.log 2>&1 &
#
# The month folder holds the days of the month PLUS the first NEXT_DAYS days of the next month
# (default 1: the SURFEX daily-SST window covers run days + 1) - those files live in the next month's
# folder and are checked here too. Marker ${SST_DIR}/YYYY/MM/raw_sst/.sst_ready is written LAST.
#
# Environment overrides:
#   SST_DIR      root of the SST tree   (default: ${SSTROOT:-.})
#   NEXT_DAYS    days of the next month to add (default 1)
#   ERA5_SST_AREA / ERA5_SST_GRID / ERA5_SST_ROTATION   see era5_sst_days.py
#   CONDA_SH / CONDA_ENV   conda setup of the python env with cdsapi + eccodes (default: cds)
#   ERA5_CDS_RETRY_MAX     cdsapi retries when the CDS is unreachable (default 10)
# Re-running only retries what is missing.

set -u

YEAR=${1:?usage: $0 YEAR MONTH}
MONTH=$((10#${2:?usage: $0 YEAR MONTH}))
MM=$(printf "%02d" "${MONTH}")

SST_DIR=${SST_DIR:-${SSTROOT:-.}}
NEXT_DAYS=${NEXT_DAYS:-1}
CONDA_SH=${CONDA_SH:-/home/gmgec/mrgo/lenobler/miniforge3/etc/profile.d/conda.sh}
CONDA_ENV=${CONDA_ENV:-cds}

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SCRIPT=${HERE}/era5_sst_days.py
[[ -f ${SCRIPT} ]] || { echo "era5_sst_days.py not found in ${HERE}"; exit 2; }

if [[ -f ${CONDA_SH} ]]; then
    # shellcheck disable=SC1090
    source "${CONDA_SH}" && conda activate "${CONDA_ENV}" || { echo "cannot activate ${CONDA_ENV}"; exit 2; }
fi
command -v grib_copy >/dev/null || { echo "grib_copy (eccodes) not in PATH"; exit 2; }

MARKER=${SST_DIR}/${YEAR}/${MM}/raw_sst/.sst_ready
if [[ -e ${MARKER} ]]; then
    echo "[skip] ${YEAR}-${MM}: ${MARKER} exists (remove it to force a re-check)"
    exit 0
fi

FIRST=$(printf "%s-%02d-01" "${YEAR}" "${MONTH}")
NEXT=$(date -d "${FIRST} +1 month" +%Y-%m-%d)
LAST=$(date -d "${NEXT} +$((NEXT_DAYS - 1)) day" +%Y-%m-%d)
[[ ${NEXT_DAYS} -ge 1 ]] || LAST=$(date -d "${NEXT} -1 day" +%Y-%m-%d)

echo "ERA5 SST ${YEAR}-${MM}: ${FIRST} .. ${LAST}, output ${SST_DIR}"
python "${SCRIPT}" "${FIRST}" "${LAST}" "${SST_DIR}" || { echo "INCOMPLETE - rerun to retry only what is missing"; exit 1; }

# Check the result
expected=0; found=0
d=${FIRST}
while [[ ! ${d} > ${LAST} ]]; do
    expected=$((expected + 1))
    f=${SST_DIR}/$(date -d "${d}" +%Y/%m)/raw_sst/era5_sst_$(date -d "${d}" +%Y%m%d).grib
    [[ -s ${f} ]] && found=$((found + 1))
    d=$(date -d "${d} +1 day" +%Y-%m-%d)
done
echo "daily files: ${found} / ${expected}"
if [[ ${found} -ne ${expected} ]]; then
    echo "INCOMPLETE - rerun to retry only what is missing"
    exit 1
fi
touch "${MARKER}"
echo "All SST files for ${YEAR}-${MM} done (marker: ${MARKER})"
