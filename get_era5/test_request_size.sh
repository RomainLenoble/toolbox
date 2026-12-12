#!/bin/bash
# Timing tests for CDS ERA5 requests. Run on the machine where cdsapi works
# (python 3.12 env + CA bundle set), NOT as a big sbatch job: it only waits.
#
#   ./test_request_size.sh parallel [NJOBS]   NJOBS single-day requests at once (default 3)
#   ./test_request_size.sh size [NDAYS]       one request of NDAYS days (default 7)
#
# Compare with the reference: 1 day alone = ~16 min "running" (~20 min total).
#   parallel: if each job still takes ~20 min, parallel workers give a real speedup.
#             if they take ~NJOBS x longer, the CDS serialises your requests.
#   size:     if NDAYS days takes much less than NDAYS x 20 min, use bigger requests.
#
# Output goes to $TESTDIR (default ./test_era5), start dates are different from
# 2012-09-09 so earlier files are not reused. Each job's log: $TESTDIR/job_*.log

set -u
MODE=${1:-parallel}
N=${2:-}
TESTDIR=${TESTDIR:-./test_era5}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "${TESTDIR}"

run_job() {   # start_date ndays tag
    local t0 t1
    t0=$(date +%s)
    python "${HERE}/retrieve_days.py" "$1" "$2" "${TESTDIR}" > "${TESTDIR}/job_$3.log" 2>&1
    local rc=$?
    t1=$(date +%s)
    echo "[job $3] start=$1 ndays=$2 rc=${rc} elapsed=$(( (t1 - t0) / 60 )) min $(( (t1 - t0) % 60 )) s"
}

T0=$(date +%s)
case "${MODE}" in
  parallel)
    N=${N:-3}
    for i in $(seq 0 $((N - 1))); do
        d=$(date -d "2012-09-10 +${i} day" +%Y-%m-%d)
        run_job "${d}" 1 "p${i}" &
    done
    wait
    ;;
  size)
    N=${N:-7}
    run_job 2012-09-20 "${N}" "size${N}"
    ;;
  *)
    echo "usage: $0 parallel [NJOBS] | size [NDAYS]"; exit 1 ;;
esac
T1=$(date +%s)
echo "[total] mode=${MODE} n=${N} wall=$(( (T1 - T0) / 60 )) min $(( (T1 - T0) % 60 )) s"
echo "Per-job details (accepted/running/successful lines): grep -H status ${TESTDIR}/job_*.log"
