#!/bin/bash
# Copy the monthly CAMS folders  SRC_ROOT/YYYY/MM/raw_CAMS  ->  DEST_ROOT/YYYY/MM/raw_CAMS
# (same organisation as the ERA5 raw/ folders, only the folder is named raw_CAMS).
#
#   ./rsync_cams.sh START END         START, END: YYYYMM  (e.g. 201212 201308)
#   DRY=1 ./rsync_cams.sh 201212 201308                      only print
#   BELENOS_HOST=belenos ./rsync_cams.sh 201212 201308       push to another machine over ssh
#   WAIT=1 POLL=600 ./rsync_cams.sh ...                      loop until every month is ready
#
# Environment (defaults in brackets):
#   SRC_ROOT   [${LBCROOT:-.}]  where get_cams_month.py wrote
#   DEST_ROOT  [/scratch/work/lenobler/DATA/LBC/ALPX3]  LBCROOT of ECLIS (a path on BELENOS_HOST if set)
#   BELENOS_HOST []  ssh host of the destination; empty = local copy
# A month is copied only when SRC raw_CAMS/.raw_ready exists; it is skipped when the destination
# already holds all its files. Only cams_*.grib is copied (not _work/); after the copy the number
# of files is checked (8*ndays+1) and DEST raw_CAMS/.raw_ready is written LAST.
set -u
export TZ=UTC
START=${1:?usage: $0 START END (YYYYMM)}; END=${2:?usage: $0 START END (YYYYMM)}
SRC_ROOT=${SRC_ROOT:-${LBCROOT:-.}}
DEST_ROOT=${DEST_ROOT:-/scratch/work/lenobler/DATA/LBC/ALPX3}
BELENOS_HOST=${BELENOS_HOST:-}
WAIT=${WAIT:-0}; POLL=${POLL:-600}; DRY=${DRY:-0}
SSH_OPTS=${SSH_OPTS:-"ssh -c aes128-gcm@openssh.com -o Compression=no"}

nbdays() { date -d "${1:0:6}01 + 1 month - 1 day" +%d ; }
dst_sh() { if [ -n "$BELENOS_HOST" ] ; then ssh ${SSH_OPTS#ssh} "$BELENOS_HOST" "$@" ; else bash -c "$*" ; fi ; }

transfer_month() {   # 0 done/skipped, 2 not ready, 1 error
  local ym=$1 y=${1:0:4} m=${1:4:2} nd exp n
  nd=$(nbdays ${ym}01); exp=$((nd*8+1))
  local sdir=$SRC_ROOT/$y/$m/raw_CAMS ddir=$DEST_ROOT/$y/$m/raw_CAMS
  n=$(dst_sh "ls $ddir/cams_*.grib 2>/dev/null | wc -l")
  if [ "$n" -eq "$exp" ] ; then echo "[skip] $ym: destination already holds $exp files" ; return 0 ; fi
  if [ ! -f "$sdir/.raw_ready" ] ; then echo "[wait] $ym: not ready ($sdir/.raw_ready)" ; return 2 ; fi
  echo "[put ] $ym: $exp files -> ${BELENOS_HOST:+$BELENOS_HOST:}$ddir"
  if [ "$DRY" = 1 ] ; then echo "[dry] rsync -a --partial --include='cams_*.grib' --exclude='*' $sdir/ ..." ; return 0 ; fi
  dst_sh "mkdir -p $ddir"
  rsync -a --partial --include='cams_*.grib' --exclude='*' -e "$SSH_OPTS" "$sdir/" "${BELENOS_HOST:+$BELENOS_HOST:}$ddir/" || return 1
  n=$(dst_sh "ls $ddir/cams_*.grib 2>/dev/null | wc -l")
  if [ "$n" -ne "$exp" ] ; then echo "[FAIL] $ym: $n files at the destination, $exp expected" ; return 1 ; fi
  dst_sh "touch $ddir/.raw_ready" || return 1
  echo "[ok  ] $ym: $n files, $ddir/.raw_ready written"
}

months=(); m=${START}01
while [ ${m:0:6} -le $END ] ; do months+=(${m:0:6}) ; m=$(date -d "$m + 1 month" +%Y%m%d) ; done
while true ; do
  pending=0; status=0
  for ym in "${months[@]}" ; do
    transfer_month $ym; rc=$?
    [ $rc -eq 2 ] && pending=1
    [ $rc -eq 1 ] && status=1
  done
  [ "$WAIT" = 1 ] && [ $pending -eq 1 ] && [ $status -eq 0 ] || break
  echo "$(date) months still pending, next pass in ${POLL}s" ; sleep $POLL
done
[ $pending -eq 1 ] && status=1
exit $status
