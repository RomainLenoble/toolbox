#!/bin/bash
#
# Get yearly NetCDF files of an experiment from hendrix.
# File names are:  <var>_..._<freq>_<start>-<end>.nc   (one file per year)
#   e.g. cltop_ALPX-3_ERA5_evaluation_r1i1p1f1_CNRM-MF_CNRM-AROME46t1_v1-r1_mon_201501-201512.nc
#
# Usage: ./get_expe.sh [-c config] [-n] [-y years] [-v "var:freq ..."]
#                      [-p expe_path] [-s subdir] [-o outdir]
#   -c  config file (default: get_expe.conf next to this script)
#   -n  dry run: only list what would be downloaded
# Parameters are read from the config file; the other options override it.
# Login: ftlist/ftget need your hendrix credentials (~/.ftuas, ~/.netrc).

usage() { sed -n '/^# Usage/,/^# Login/p' "$0" ; exit 1 ; }
OPTS="c:ny:v:p:s:o:h"

# 1st pass: find the config file
CONFIG=$(dirname "$0")/get_expe.conf
while getopts "$OPTS" opt ; do
  case $opt in
    c) CONFIG=$OPTARG ;;
    h|\?) usage ;;
  esac
done
if [ ! -f "$CONFIG" ] ; then
  echo "Error: config file '$CONFIG' not found" >&2 ; exit 1
fi
[[ $CONFIG == */* ]] || CONFIG=./$CONFIG
OUTDIR="" ; TMO=7200
source "$CONFIG" || exit 1

# 2nd pass: command-line options override the config file
DRYRUN=0
OPTIND=1
while getopts "$OPTS" opt ; do
  case $opt in
    c) ;;
    n) DRYRUN=1 ;;
    y) YEARS=$OPTARG ;;
    v) VARS=$OPTARG ;;
    p) EXPE=$OPTARG ;;
    s) SUBDIR=$OPTARG ;;
    o) OUTDIR=$OPTARG ;;
  esac
done
shift $((OPTIND - 1))
[ $# -eq 0 ] || usage
for p in YEARS VARS EXPE SUBDIR ; do
  if [ -z "${!p}" ] ; then echo "Error: $p is not set ($CONFIG)" >&2 ; exit 1 ; fi
done
OUTROOT=/cnrm/mosca/USERS/$USER/NO_SAVE/EXPE

EXPE=${EXPE%/}
OUTDIR=${OUTDIR:-$OUTROOT/$(basename "$EXPE")}
REMOTE=$EXPE/$SUBDIR

# Expand ranges: "2000-2002 2010" -> 2000 2001 2002 2010
years=""
for y in $YEARS ; do
  if [[ $y =~ ^[0-9]{4}$ ]] ; then
    years="$years $y"
  elif [[ $y =~ ^([0-9]{4})-([0-9]{4})$ ]] ; then
    years="$years $(seq ${BASH_REMATCH[1]} ${BASH_REMATCH[2]} | tr '\n' ' ')"
  else
    echo "Error: bad year '$y'" >&2 ; exit 1
  fi
done

listing=$(mktemp) || exit 1
trap 'rm -f "$listing"' EXIT

# One listing of the remote directory, kept as "size name"
echo "Listing $REMOTE ..."
ftlist "$REMOTE" 2>/dev/null | awk '/^-/ && /\.nc$/ {n=split($NF,p,"/"); print $5, p[n]}' > "$listing"
if [ ! -s "$listing" ] ; then
  echo "Error: no .nc file listed in $REMOTE (check the path and your hendrix login)" >&2
  exit 1
fi

[ $DRYRUN -eq 1 ] || mkdir -p "$OUTDIR" || exit 1

nfail=0
for vf in $VARS ; do
  var=${vf%%:*}
  freq=${vf#*:}
  if [[ $vf != *:* || -z $var || -z $freq ]] ; then
    echo "Error: '$vf' should be var:freq" >&2 ; nfail=$((nfail+1)) ; continue
  fi
  for year in $years ; do
    # the period starts with the year: _mon_201501-..., _1hr_201501010100-...
    matches=$(awk -v re="^${var}_.*_${freq}_${year}[0-9]*-[0-9]+[.]nc\$" '$2 ~ re' "$listing")
    if [ -z "$matches" ] ; then
      echo "NOT FOUND : $var $freq $year" ; nfail=$((nfail+1)) ; continue
    fi
    while read -r size name ; do
      tgt=$OUTDIR/$name
      if [ -f "$tgt" ] && [ "$(stat -c %s "$tgt")" = "$size" ] ; then
        echo "SKIP (already there) : $name" ; continue
      fi
      echo "GET ($((size / 1000000)) MB) : $name"
      [ $DRYRUN -eq 1 ] && continue
      # download to .part, keep it only if the size matches hendrix
      rm -f "$tgt.part"
      timeout ${TMO}s ftget "$REMOTE/$name" "$tgt.part" < /dev/null
      if [ -f "$tgt.part" ] && [ "$(stat -c %s "$tgt.part")" = "$size" ] ; then
        mv -f "$tgt.part" "$tgt"
      else
        rm -f "$tgt.part"
        echo "FAILED : $name" >&2 ; nfail=$((nfail+1))
      fi
    done <<< "$matches"
  done
done

[ $DRYRUN -eq 1 ] || echo "Files are in $OUTDIR"
if [ $nfail -gt 0 ] ; then
  echo "$nfail request(s) failed or not found" >&2
  exit 1
fi
