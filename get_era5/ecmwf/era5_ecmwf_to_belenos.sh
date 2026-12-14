#!/bin/bash
# Transfer the monthly ERA5 raw folders produced by era5_year_ecmwf.py (ECMWF) into the layout read by
# ECLIS on Belenos:   $DEST_ROOT/YYYY/MM/raw/era5_YYYYMMDD_HH.grib   (24*ndays+1 files per month)
#
# Pull mode (default): run it ON BELENOS (login node), it fetches from the ECMWF host with rsync over ssh.
# Push mode (PUSH=1):  run it ON ECMWF, it pushes to a Belenos host. In both cases the machine that runs
#                      it must be able to ssh to the other one: this is NOT checked here (see below).
#
# Usage: era5_ecmwf_to_belenos.sh START END        (START, END: YYYYMMDD of the experiment, months are derived)
#        WAIT=1 era5_ecmwf_to_belenos.sh START END  (keep polling until every month is transferred: can be
#                                                    started while era5_year_ecmwf.py is still running)
# Environment (defaults in brackets):
#   ECMWF_HOST   [hpc-login]  ssh host of the ECMWF machine (alias as in toolbox/.../rsync_from_CEP.sh);
#                              empty = ECMWF_ROOT is a local path (tests)
#   ECMWF_ROOT   [/ec/res4/hpcperm/fra6549/data/ERA5_ALPX3]   OUTROOT of era5_year_ecmwf.py
#   DEST_ROOT    [/scratch/work/lenobler/DATA/LBC/ALPX3]       LBCROOT of ECLIS (ATM_NUDLBC_DATA_DIR)
#   BELENOS_HOST []  push mode only: ssh host of Belenos (DEST_ROOT is then a path on that host)
#   POLL         [600] seconds between two passes with WAIT=1 ;  DRY [0] : 1 = only print
# A month is transferred only when its marker raw/.raw_ready exists on the ECMWF side (the month is then
# complete, with the 00:00 hour of the next month) and is skipped when DEST already holds all its files.
# The transfer is checked: the number of files at the destination must be 24*ndays+1. The plugin of ECLIS
# stops a job whose raw/ does not hold exactly that number, so extra files named era5_2* are reported.
set -u
export TZ=UTC
START=${1:?usage: $0 START END}; END=${2:?usage: $0 START END}
ECMWF_HOST=${ECMWF_HOST-hpc-login}
ECMWF_ROOT=${ECMWF_ROOT:-/ec/res4/hpcperm/fra6549/data/ERA5_ALPX3}
DEST_ROOT=${DEST_ROOT:-/scratch/work/lenobler/DATA/LBC/ALPX3}
BELENOS_HOST=${BELENOS_HOST:-}
PUSH=${PUSH:-0}; WAIT=${WAIT:-0}; POLL=${POLL:-600}; DRY=${DRY:-0}
SSH_OPTS=${SSH_OPTS:-"ssh -c aes128-gcm@openssh.com -o Compression=no"}   # as in rsync_from_CEP.sh

nbdays() { date -d "${1:0:6}01 + 1 month - 1 day" +%d ; }
run() { if [ "$DRY" = 1 ] ; then echo "[dry] $*" ; else "$@" ; fi ; }
# remote/local helpers for the two sides
src_sh()  { if [ -n "$ECMWF_HOST" ] && [ "$PUSH" != 1 ] ; then ssh ${SSH_OPTS#ssh} "$ECMWF_HOST" "$@" ; else bash -c "$*" ; fi ; }
dst_sh()  { if [ "$PUSH" = 1 ] && [ -n "$BELENOS_HOST" ] ; then ssh ${SSH_OPTS#ssh} "$BELENOS_HOST" "$@" ; else bash -c "$*" ; fi ; }

transfer_month() {   # $1 = YYYYMM ; returns 0 done/skipped, 2 not ready yet, 1 error
  local ym=$1 y=${1:0:4} m=${1:4:2} nd exp n
  nd=$(nbdays ${ym}01) ; exp=$((nd*24+1))
  local sdir=$ECMWF_ROOT/$y/$m/raw ddir=$DEST_ROOT/$y/$m/raw
  n=$(dst_sh "ls $ddir/era5_2*.grib 2>/dev/null | wc -l")
  if [ "$n" -eq "$exp" ] ; then echo "[skip] $ym: destination already holds $exp files" ; return 0 ; fi
  if ! src_sh "test -f $sdir/.raw_ready" ; then echo "[wait] $ym: not ready on the ECMWF side ($sdir/.raw_ready)" ; return 2 ; fi
  dst_sh "mkdir -p $ddir"
  echo "[get ] $ym: $exp files -> $ddir"
  if [ "$PUSH" = 1 ] ; then
    run rsync -a --partial --include='era5_*.grib' --exclude='*' -e "$SSH_OPTS" "$sdir/" "${BELENOS_HOST:+$BELENOS_HOST:}$ddir/" || return 1
  else
    run rsync -a --partial --include='era5_*.grib' --exclude='*' -e "$SSH_OPTS" "${ECMWF_HOST:+$ECMWF_HOST:}$sdir/" "$ddir/" || return 1
  fi
  [ "$DRY" = 1 ] && return 0
  n=$(dst_sh "ls $ddir/era5_2*.grib 2>/dev/null | wc -l")
  if [ "$n" -ne "$exp" ] ; then echo "[FAIL] $ym: $n files at the destination, $exp expected" ; return 1 ; fi
  dst_sh "touch $ddir/.raw_ready" || return 1      # written LAST: read by ECLIS (get_era5_ahead.sh)
  echo "[ok  ] $ym: $n files, $ddir/.raw_ready written"
  return 0
}

months=(); m=${START:0:6}01
while [ ${m:0:6} -le ${END:0:6} ] ; do months+=(${m:0:6}) ; m=$(date -d "$m + 1 month" +%Y%m%d) ; done
status=0
while true ; do
  pending=0 ; status=0
  for ym in "${months[@]}" ; do
    transfer_month $ym ; rc=$?
    [ $rc -eq 2 ] && pending=1
    [ $rc -eq 1 ] && status=1
  done
  [ "$WAIT" = 1 ] && [ $pending -eq 1 ] && [ $status -eq 0 ] || break
  echo "$(date) months still pending, next pass in ${POLL}s" ; sleep $POLL
done
[ $pending -eq 1 ] && status=1
exit $status
