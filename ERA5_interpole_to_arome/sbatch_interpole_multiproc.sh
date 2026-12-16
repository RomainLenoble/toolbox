#!/bin/bash
#SBATCH --job-name=era5_interp
#SBATCH --nodes=1
#SBATCH --time=01:10:00
#SBATCH --cpus-per-task=32
#SBATCH -p shared

# This assumes the GL toolbox is installed at /home/gmgec/mrgo/lenobler/SAVE/code/GL in your own
source /home/gmgec/mrgo/lenobler/SAVE/code/GL/config/setenv.belenos
module load gcc/14.1.0
# Environment providing epygram, gl and ffmpeg. Edit/replace if your site
# uses a different module set.
module use ~mary/public/modulefiles
module load python/3.7.6nomkl
module load epygram
module load ffmpeg/4.4
# -----------------------------------------------------------------------------

export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
# gl (Fortran) can need a large stack; rlimits set here are inherited by
# the python3 process below and by the gl subprocess it launches.
ulimit -s unlimited

NNODES=$SLURM_JOB_NUM_NODES

# Resolve this repo's directory so the script called below is always the
# git-tracked version next to this sbatch file, not a stray personal copy.
# LBC_TOOL_DIR: set it when the job is submitted from elsewhere (e.g. by ECLIS):
# under sbatch BASH_SOURCE points to slurm's spool copy, not to this repo.
SCRIPT_DIR=${LBC_TOOL_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}

# --- run parameters: EDIT per submission ------------------------------------
# Domain settings live in this config file; override with LBC_CONFIG.
CONFIG=${LBC_CONFIG:-$SCRIPT_DIR/config/NFR25.yaml}
# Input/output folders: from the environment if set (LBC_INPUT_DIR / LBC_OUTPUT_DIR),
# otherwise paths.input_folder / paths.output_folder of the config are used.
# -----------------------------------------------------------------------------

EXTRA_ARGS=()
[[ -n ${LBC_INPUT_DIR:-} ]]  && EXTRA_ARGS+=(--input_folder  "$LBC_INPUT_DIR")
[[ -n ${LBC_OUTPUT_DIR:-} ]] && EXTRA_ARGS+=(--output_folder "$LBC_OUTPUT_DIR")
# Number of parallel gl runs: runtime.nproc of the config, unless LBC_NPROC is set.
[[ -n ${LBC_NPROC:-} ]] && EXTRA_ARGS+=(--nproc "$LBC_NPROC")

python3 "$SCRIPT_DIR/interpole_current_folder_multiproc.py" \
                                    --config "$CONFIG" \
                                    "${EXTRA_ARGS[@]}"
