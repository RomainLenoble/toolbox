#!/home/gmgec/mrgo/lenobler/miniforge3/bin/python3
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import argparse
from Interpol_CAMS_to_ALPX3 import interpole_file
from lbc_config import load_config


N_ATTEMPTS = 3


def _interpole_one(input_file, output_file, all_particles, list_FA_name, config, output_folder):
    """Run gl on one file in its own work dir (naminterp/climate_aladin are
    rewritten by every call, so parallel runs must not share them)."""
    work_dir = tempfile.mkdtemp(prefix=".work_", dir=output_folder)
    try:
        # gl occasionally aborts on a transient file-system error when opening
        # its output (LFIOUV KREP=-11), so retry before giving up.
        for attempt in range(1, N_ATTEMPTS + 1):
            try:
                interpole_file(
                    input_file, output_file, all_particles,
                    list_FA_name=list_FA_name, config=config, work_dir=work_dir,
                )
                break
            except subprocess.CalledProcessError:
                if os.path.exists(output_file):
                    os.remove(output_file)  # drop any partial output
                if attempt == N_ATTEMPTS:
                    raise
                print(f"RETRY {attempt}/{N_ATTEMPTS - 1} for {input_file}", file=sys.stderr, flush=True)
                time.sleep(5 * attempt)
        # keep one copy of the namelist (identical for all files) for history
        tmp_nam = os.path.join(output_folder, f".naminterp_{os.path.basename(work_dir)}")
        shutil.copy(os.path.join(work_dir, "naminterp"), tmp_nam)
        os.replace(tmp_nam, os.path.join(output_folder, "naminterp"))
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def interpole_folder(input_folder, output_folder, config, all_particles, list_FA_name, skip_existing=False):
    prefix = config["naming"]["cams_input_prefix"]
    pattern = re.compile(config["naming"]["cams_input_datetime_regex"])
    dt_format = config["naming"]["cams_input_datetime_format"]
    interp_prefix = config["naming"]["cams_interp_prefix"]
    nproc = config["runtime"]["nproc_cams_interp"]

    jobs = []
    n_skipped = 0
    for filename in sorted(os.listdir(input_folder)):
        if filename.startswith(prefix):
            match = pattern.search(filename)
            if match:
                date_str = match.group(1)  # 'YYYY-MM-DD-HH'
                dt = datetime.strptime(date_str, dt_format)
                output_filename = f"{interp_prefix}{dt.strftime('%Y%m%d.%H00')}"
                output_file = os.path.join(output_folder, output_filename)
                if skip_existing and os.path.exists(output_file) and os.path.getsize(output_file) > 0:
                    n_skipped += 1
                    continue
                jobs.append((os.path.join(input_folder, filename),
                             os.path.join(output_folder, output_filename)))

    if skip_existing:
        print(f"--skip_existing: {n_skipped} file(s) already present, {len(jobs)} to interpolate", flush=True)
    if not jobs and not n_skipped:
        raise SystemExit(
            f"ERROR: no file in {input_folder} matches prefix '{prefix}' and "
            f"regex '{pattern.pattern}'; check the 'naming' section of the config."
        )

    # gl runs as an external process, so threads are enough (and avoid forking
    # a process that has loaded the epygram/ecCodes libraries).
    failed = []
    with ThreadPoolExecutor(max_workers=nproc) as executor:
        futures = {}
        for input_file, output_file in jobs:
            print(f"Processing {input_file} -> {output_file}", flush=True)
            fut = executor.submit(_interpole_one, input_file, output_file,
                                  all_particles, list_FA_name, config, output_folder)
            futures[fut] = input_file
        for fut in as_completed(futures):
            try:
                fut.result()
            except Exception as e:
                failed.append(futures[fut])
                print(f"ERROR processing {futures[fut]}: {e}", file=sys.stderr, flush=True)

    if failed:
        raise SystemExit(f"ERROR: {len(failed)} file(s) failed in the CAMS interpolation.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Interpolate CAMS files to the target Arome domain")
    parser.add_argument("--input_folder", type=str, required=True, help="Path to the input folder containing CAMS files")
    parser.add_argument("--output_folder", type=str, required=True, help="Path to the output folder where results will be saved")
    parser.add_argument("--mode", type=str, required=False, default="", help="aerosol properties, default: no conversion, see lima_utils to choose the values,")
    parser.add_argument("--skip_existing", action="store_true", help="Skip output files that already exist (they must be complete)")
    parser.add_argument("--config", type=str, required=True, help="Path to the YAML config file (see config/ALPX3.yaml)")
    args = parser.parse_args()

    config = load_config(args.config)

    os.makedirs(args.output_folder, exist_ok=True)

    #####################
    # Select aerosol mode
    #####################
    # if args.mode.lower() == 'mmr':
        # all_particles = []
        # list_FA_name = config["aerosols"]["mmr_faname"]
    if args.mode.lower() == 'concentration':
        import lib.lima_utils as lu
        all_particles = lu.get_scaling_aerosol(case=args.mode, GL_interp=True)  
        list_group = [[aer_specie['faname']]*len(aer_specie['shortname']) for aer_specie in all_particles]
        list_FA_name = [j for i in list_group for j in i]
    else:
        all_particles = []
        list_FA_name = config["aerosols"]["mmr_faname"]


    interpole_folder(args.input_folder, args.output_folder, config, all_particles, list_FA_name,
                     skip_existing=args.skip_existing)