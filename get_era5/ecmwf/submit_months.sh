#!/bin/bash
# Submit ONE JOB PER MONTH of ERA5 (MARS) on ECMWF Atos, each job running era5_year_ecmwf.py
# for that month with CPUS parallel MARS requests (a MARS request is single-threaded and CPU-bound:
# ~54 min per day measured, so more CPUs = proportionally faster, if the account allows it).
#
# Usage:  ./submit_months.sh FIRST_YYYYMM LAST_YYYYMM [OUTROOT]            (prints the sbatch commands)
#         SUBMIT=1 ./submit_months.sh 201301 201308 /ec/res4/scratch/fra6549/03_era5
#
# Environment (defaults in brackets):
#   CPUS [8]  cpus-per-task = parallel MARS requests per job      TIME [08:00:00]  MEM [16G]
#   CHUNK_DAYS [2]  days per MARS request (16 chunks per month => 2 rounds of 8 => ~3.6 h per month)
#   MAXCONC [3]  months running at the same time (sliding window via --dependency=afterany): the MARS
#                limit on active requests per account is NOT known, do not set it high blindly
#   SCRIPT [$HOME/code/toolbox/get_era5/ecmwf/era5_year_ecmwf.py]   QOS [nf]
# WARNING: do not run it for months another job is still retrieving (same OUTROOT => same chunk files).
set -eu
FIRST=${1:?usage: $0 FIRST_YYYYMM LAST_YYYYMM [OUTROOT]}
LAST=${2:?usage: $0 FIRST_YYYYMM LAST_YYYYMM [OUTROOT]}
OUTROOT=${3:-/ec/res4/scratch/fra6549/03_era5}
CPUS=${CPUS:-8}; TIME=${TIME:-08:00:00}; MEM=${MEM:-16G}; CHUNK_DAYS=${CHUNK_DAYS:-2}
MAXCONC=${MAXCONC:-3}; QOS=${QOS:-nf}
SCRIPT=${SCRIPT:-$HOME/code/toolbox/get_era5/ecmwf/era5_year_ecmwf.py}
SUBMIT=${SUBMIT:-0}
LOGDIR=$OUTROOT/_logs; [ "$SUBMIT" = 1 ] && mkdir -p "$LOGDIR"

ids=()
ym=$FIRST
while [ "$ym" -le "$LAST" ]; do
  y=${ym:0:4}; m=${ym:4:2}
  start=${y}${m}01
  end=$(date -d "${start} + 1 month - 1 day" +%Y%m%d)
  dep=()
  n=${#ids[@]}
  if [ "$n" -ge "$MAXCONC" ]; then dep=(--dependency=afterany:${ids[$((n-MAXCONC))]}); fi
  cmd=(sbatch --parsable --job-name=era5_$ym --qos="$QOS" --cpus-per-task="$CPUS" --time="$TIME" --mem="$MEM"
       --output="$LOGDIR/job_${ym}.%j.out" "${dep[@]}"
       --export=ALL,CHUNK_DAYS="$CHUNK_DAYS",NWORKERS="$CPUS"
       "$SCRIPT" "$start" "$end" "$OUTROOT")
  if [ "$SUBMIT" = 1 ]; then
    id=$("${cmd[@]}"); echo "$ym -> job $id ${dep[*]:-}"
  else
    id=DRY$n; echo "${cmd[*]}"
  fi
  ids+=("$id")
  ym=$(date -d "${start} + 1 month" +%Y%m)
done
[ "$SUBMIT" = 1 ] || echo "(dry run: nothing submitted; use SUBMIT=1)"
