#!/bin/bash
#
# Goal: Gets/check ARRA input files from hendrix for some time period.
# Options : 
#  - check : check for missing files and empty directories in series
#  - check_svh : do a check, and diagnose if some of the missing files 
#  are in S. Van Hyfte's directories 
#  - reget : check and try to reget the files from hendrix
#  - reget_svh : check for holes in the timeseries, then check if some of 
#  the files are in S. Van Hyfte's directories, and if so, copy them.
# 
# Created : 2025/12 (David Salas y Melia, CNRM/GMAP)
# Modified: 2026/01/28 - possible check for files already on belenos, 
# on S. Van Hyfte's directories
# -----------------------------------------------------------------------------
# Parameters
# -----------------------------------------------------------------------------
# Output diagnostics directory
diagdir=~/DIAG
# Hendrix generic directory
HENDRIX_GENDIR=/home/_owner_/vortex/arome/arra/_code_/_initime_fc_/forecast
# Stephane Van Hyfte's generic directory (on belenos)
SVH_GENDIR=/scratch/work/vanhyftes/ARRA/Atm/new/_code_
# Local root path (where the extracted data will be stored)
LOCALROOT=${LOCALROOT:-./ARRA/grib_in}
# Hours of the different forecasts 
ll_h="0 3 6 9 12 15 18 21"
# Define and go to temporary directory
TEMPDIR=tmp$$
echo Temporary directory : $TEMPDIR
mkdir $TEMPDIR
cd $TEMPDIR
# Define the different sub-periods (if we get the data from hendrix)
cat << EOF > expes
196201 196508 GZPU bazile
196509 197008 H056 sellyy
197009 197708 GZE3 bazile
197709 198508 GYZR bazile
198509 199208 GYZT bazile
199209 200008 GYYY bazile
200009 201008 GYZD vanhyftes
201009 201608 GZ15 sellyy
201609 202012 H0LU vanhyftes
EOF
# Create generic list of files to get
# Grids to get (override: GRIDS=eurw1s40 or GRIDS="eurw1s40 eurw1s100")
#   eurw1s100 : 0.01 deg   (2801x1791, ~1 km)
#   eurw1s40  : 0.025 deg  (1121x717,  ~2.5 km)
# Both cover 37.5N-55.4N, 12W-16E.
GRIDS=${GRIDS:-"eurw1s100 eurw1s40"}
ll_files=""
for g in $GRIDS ; do
  for fc in 0000 0001 0002 0003 ; do
    ll_files="$ll_files grid.arome-forecast.$g+$fc:00.grib"
  done
done

touch list_ftget ; rm list_ftget ; touch list_ftget
for file in $ll_files ; do 
  echo $HENDRIX_GENDIR/$file $LOCALROOT/_initime_fc_/$file >> list_ftget
done

# -----------------------------------------------------------------------------
# Functions
# -----------------------------------------------------------------------------
# This function computes local file name (belenos/S. Van Hyfte's directories)
# from remote absolute name on hendrix
function get_belenos_svh_name
{
  inpfname=$1
  # Only data on eurw1s40 is available
  if ! echo $inpfname | grep eurw1s40 ; then 
    outfname=""
  else
    code=$(echo $inpfname | awk -F '/' '{print $7}')
    initime_fc=$(echo $inpfname | awk -F '/' '{print $8}')
    yyyymm=$((initime_fc/100))
    code=$(awk -v date=$yyyy$mm '$1 <= date && date <= $2 { print $3 }' expes)
    inidate_fc=$(echo $initime_fc | awk -F T '{print $1}') 
    hh_fc=$(echo $initime_fc | awk -F T '{print $2}' | sed -e "s/00A//g") 
    suffix=$(echo $inpfname | awk -F '/' '{print $10}' | awk -F+ '{print $2}' | sed -e "s/:00//g")
    outfname=$(echo $SVH_GENDIR | sed -e "s/_code_/$code/g")/forecast_${inidate_fc}${hh_fc}_+$suffix.grib
  fi
  echo $outfname
}
# Get one file from hendrix. The transfer goes to <tgt>.part and the file is
# renamed to <tgt> only if ftget succeeded, so a killed/failed transfer never
# leaves an empty or truncated <tgt> behind.
# Overridable: TMO_FILE (s per attempt), NTRY (attempts), SKIP_EXISTING (1/0)
TMO_FILE=${TMO_FILE:-1800}
NTRY=${NTRY:-2}
SKIP_EXISTING=${SKIP_EXISTING:-1}
function get_one {
  src=$1
  tgt=$2
  diagfile=$3
  if [ "$SKIP_EXISTING" = 1 -a -s $tgt ] ; then return 0 ; fi
  rm -f $tgt $tgt.part
  for try in $(seq 1 $NTRY) ; do
    timeout ${TMO_FILE}s ftget $src $tgt.part
    rc=$?
    if [ $rc -eq 0 -a -s $tgt.part ] ; then
      mv $tgt.part $tgt
      return 0
    fi
    rm -f $tgt.part
  done
  echo "FILE $src $tgt : GET FAILED (rc=$rc)" >> $diagfile
  return 1
}
function fget {
  files_to_get=$1
  diagfile=$2
  tim=$3
  while read -r src tgt ; do
    get_one $src $tgt $diagfile
  done < $files_to_get
}
# -----------------------------------------------------------------------------
# Input arguments
# -----------------------------------------------------------------------------
mess="$0 date1[YYYYMMDD] date2[YYYYMMDD] [get,check,check_svh,reget,reget_svh]"
if [ $# -ne 2 -a $# -ne 3 ] ; then
  echo $mess
  exit
fi

dat1=$1
dat2=$2

# Check that input is correct
if [[ ! $dat1 =~ ^[0-9]{8}$ ]]; then
  echo "Error: Input dat1=$dat1 should have format YYYYMMDD" >&2
  exit 1
fi
if [[ ! $dat2 =~ ^[0-9]{8}$ ]]; then
  echo "Error: Input dat2=$dat2 should have format YYYYMMDD" >&2
  exit 1
fi

if [[ $# -eq 2 ]] ; then
  action=get
else
  action=$3
fi
case $action in
  get|check|reget) check_svh=false ;;
  get_svh|reget_svh|check_svh) action=$(echo $action | cut -d_ -f1) ; check_svh=true ;;
  *) echo $mess ; exit ;;
esac
if [ -z "$SKIP_NODECHECK" ] && [ $action = "get" -o $action = "reget" ] ; then
  mach=$(uname -a | awk '{print $2}')
  nodetype=belenostransfert
  if [[ $mach != *$nodetype* ]] ; then
    echo You need to be on a $nodetype node to do action $action
    exit
  fi
fi

# NB action = check, on pourrait aussi verifier si la taille est
# conforme (ici on verifie juste si le fichier est non-vide...)

# -----------------------------------------------------------------------------
# Main program
# -----------------------------------------------------------------------------

# Loop on days
dat=$dat1

# Output file name
timestamp=$(date +"%Y%m%d_%Hh%M")
[ ! -d $diagdir ] && mkdir -p $diagdir
diagfile=$diagdir/${timestamp}_$(basename $0 .sh)_${action}_${dat1}_${dat2}
> $diagfile

while [ $dat -le $dat2 ] ; do
#
  echo DATE : $dat
  yyyy=$(echo $dat | cut -c 1-4)
  mm=$(echo $dat | cut -c 5-6)
  dd=$(echo $dat | cut -c 7-8)

# Get period code & owner of the data
  code=$(awk -v date=$yyyy$mm '$1 <= date && date <= $2 { print $3 }' expes)
  owner=$(awk -v date=$yyyy$mm '$1 <= date && date <= $2 { print $4 }' expes)

  for h in $ll_h ; do
    hh=$(printf "%02d" $h)
    initime_fc=${dat}T${hh}00A
    dir=$LOCALROOT/$initime_fc
    if [ ! -d $dir ] ; then
      mkdir -p $dir
    fi
    sed -e "s/_owner_/$owner/g" -e "s/_code_/$code/g" -e "s/_initime_fc_/$initime_fc/g" list_ftget > files_to_get
    if [ $action = "get" ] ; then
      fget files_to_get $diagfile $dat-${hh}h00
    else
      # Check #1 : empty directory - get all the needed files
      if [ -z "$(ls -A $dir)" ] ; then
        echo DIR $dir : EMPTY >> $diagfile
        if [ $action = "reget" ] ; then
          fget files_to_get $diagfile $dat-${hh}h00
        fi
      else
        # Check #2 : check if files are missing
        while read -r src tgt ; do
          if [ ! -s $tgt ] ; then
            echo FILE $tgt : MISSING >> $diagfile
            echo "HENDRIX SOURCE : $src" >> $diagfile
  	    if [ $action = "reget" ] ; then
              get_one $src $tgt $diagfile
            fi
          fi
        done < files_to_get
      fi
    fi
  done

# Next date
  dat=$(date -d "$dat +1 day" +%Y%m%d)
done

# Clean
cd ..
rm -rf $TEMPDIR
