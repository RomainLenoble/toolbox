#!/bin/bash
#SBATCH --job-name=cams_lbc_month
#SBATCH --nodes=1
#SBATCH --time=03:00:00
#SBATCH --cpus-per-task=32
#SBATCH --mem=128G
#SBATCH -p shared
#
# One month: ERA5 LBC (already interpolated)  +  CAMS aerosols (get_CAMS raw_CAMS)  ->  merged LBC.
#
#   sbatch [--wait] sbatch_create_LBC_month.sh YEAR MONTH            (or: ... sbatch_create_LBC_month.sh MONTH_DIR)
#
#   MONTH_DIR = $LBCROOT/YYYY/MM  with, as input,
#        raw_CAMS/cams_YYYYMMDD_HH.grib   3-hourly, month + 00:00 of the next month (8*ndays+1 files)
#        lbc/ALPX3ERA5LBCYYYYMMDD.HH00    hourly ERA5 LBC (24*ndays+1 files), from sbatch_interpole_multiproc.sh
#   and, as output,
#        lbc_cams/ALPX3ERA5LBCYYYYMMDD.HH00   same names and times as lbc/, with the 11 CAMS MMR fields added
#        .lbc_cams_ready                      written LAST (month complete); lbc_cams/ left empty of tmp files
# Environment (optional):
#   LBCROOT      root of the YYYY/MM tree (needed with the YEAR MONTH form)
#   LBC_MODE     create_LBC.py --mode (default: none = mass mixing ratios, as in the Hymex LBC. 'concentration'
#                converts to number concentrations for LIMA and needs lib/lima_utils)
#   LBC_CONFIG   default $TOOLBOX/CAMS/config/ALPX3_getcams.yaml
#   LBC_TOOL_DIR toolbox CAMS folder (set it when submitted from elsewhere: under sbatch BASH_SOURCE is slurm's copy)
#   SKIP_EXISTING=1  keep CAMS-interpolated files already in lbc_cams/tmp_interp (re-run after a crash)
#   KEEP_TMP=1   keep lbc_cams/tmp_interp (hourly CAMS on the AROME grid), default: removed on success
# Exit code != 0 and no marker if anything fails (create_LBC.py stops on any missing/failed file).

source /home/gmgec/mrgo/lenobler/SAVE/code/GL/config/setenv.belenos
module load gcc/14.1.0
module use ~mary/public/modulefiles
module load python/3.7.6nomkl
module load epygram
module load ffmpeg/4.4
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONUNBUFFERED=1
ulimit -s unlimited
set -u

HERE=${LBC_TOOL_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}
CONFIG=${LBC_CONFIG:-$HERE/config/ALPX3_getcams.yaml}

if [ $# -eq 2 ] ; then
    MONTH_DIR=${LBCROOT:?LBCROOT must be set with the YEAR MONTH form}/$(printf "%04d/%02d" "$1" "$((10#$2))")
elif [ $# -eq 1 ] ; then
    MONTH_DIR=${1%/}
else
    echo "usage: sbatch $0 YEAR MONTH | MONTH_DIR" ; exit 2
fi
RAW=$MONTH_DIR/raw_CAMS ; ERA5=$MONTH_DIR/lbc ; OUT=$MONTH_DIR/lbc_cams

[ -e "$RAW/.raw_ready" ] || { echo "no $RAW/.raw_ready: CAMS month not complete"; exit 3; }
[ -d "$ERA5" ] || { echo "no $ERA5"; exit 3; }
rm -f "$MONTH_DIR/.lbc_cams_ready"
mkdir -p "$OUT"
echo "CAMS+ERA5 LBC for $MONTH_DIR (mode: ${LBC_MODE:-MMR}, config $CONFIG)"

python3 "$HERE/create_LBC.py" --ERA5 "$ERA5" --CAMS "$RAW" --output "$OUT" --config "$CONFIG" \
    ${LBC_MODE:+--mode $LBC_MODE} ${SKIP_EXISTING:+--skip_existing} || { echo "create_LBC.py FAILED"; exit 1; }

# check: same number of files as lbc/ (same names)
n_in=$(ls "$ERA5"/ALPX3ERA5LBC* 2>/dev/null | wc -l)
n_out=$(ls "$OUT"/ALPX3ERA5LBC* 2>/dev/null | wc -l)
if [ "$n_in" -ne "$n_out" ] || [ "$n_out" -eq 0 ] ; then
    echo "INCOMPLETE: $n_out files in $OUT, $n_in in $ERA5" ; exit 1
fi
[ "${KEEP_TMP:-0}" = 1 ] || rm -rf "$OUT/tmp_interp"
touch "$MONTH_DIR/.lbc_cams_ready"
echo "done: $n_out merged files in $OUT, marker $MONTH_DIR/.lbc_cams_ready"
