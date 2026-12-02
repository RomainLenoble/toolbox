#!/home/gmgec/mrgo/lenobler/miniforge3/bin/python3
import argparse
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
import numpy as np
from concurrent.futures import ProcessPoolExecutor, as_completed

from lbc_config import load_config

                
def process_file(filename_LBC, pattern_CAMS, AROME_prefix, list_date_CAMS, 
                 folder_LBC_ERA5, folder_CAMS, folder_output, 
                 CAMS_prefix, merge_output_prefix, tolerance, merge_exe):
    match = pattern_CAMS.search(filename_LBC)
    if not match:
        return None
    
    date_str = match.group(1)  # 'YYYYMMDD.HH00'
    dt = datetime.strptime(f"{date_str}", "%Y%m%d.%H00")

    # Compute absolute time differences
    time_diffs = np.abs(list_date_CAMS - dt)

    # Find the index of the closest datetime
    ind_closest_date = np.argmin(time_diffs)
    time_diff = time_diffs[ind_closest_date]

    # Check if the difference is within the configured tolerance
    if time_diff < tolerance:
        filename_CAMS = f"{CAMS_prefix}{list_date_CAMS[ind_closest_date].strftime('%Y%m%d.%H00')}"
        merge_filename = f"{merge_output_prefix}{date_str}"

        cmd = [
            merge_exe,
            "--inputs", os.path.join(folder_LBC_ERA5, AROME_prefix + date_str),
            os.path.join(folder_CAMS, filename_CAMS),
            "--output", os.path.join(folder_output, merge_filename)
        ]

        # Run subprocess
        subprocess.run(cmd, check=True)
        return f"Done: {merge_filename}"

    return f"MISSING: {filename_LBC} (closest CAMS is {time_diff} away, tolerance {tolerance})"


def main():
    parser = argparse.ArgumentParser(description='Merge two folder to create output in an other folder')
    parser.add_argument('--ERA5', type=str, required=True,
                        help='Path to the ERA5 LBC directory.')
    parser.add_argument('--CAMS', type=str, required=True,
                        help='Path to the CAMS interpolated over the target Arome geometry.')
    parser.add_argument('--output', type=str, required=True,
                        help='Path to the folder.')
    parser.add_argument('--config', type=str, required=True,
                        help='Path to the YAML config file (see config/ALPX3.yaml)')

    args = parser.parse_args()

    config = load_config(args.config)

    # Assign arguments to variables
    folder_LBC_ERA5 = args.ERA5+'/'
    folder_CAMS = args.CAMS+'/'
    folder_output = args.output+'/'


    CAMS_prefix = config["naming"]["cams_interp_prefix"]
    AROME_prefix = config["naming"]["era5_prefix"]
    merge_output_prefix = config["naming"]["merge_output_prefix"]
    tolerance = timedelta(hours=config["runtime"]["match_tolerance_hours"])
    max_workers = config["runtime"]["max_workers_merge"]

    pattern_CAMS = re.compile(r"(\d{8}.\d{4})")


    os.makedirs(folder_output, exist_ok=True)

    merge_exe = os.path.join(config["paths"]["scripts_dir"], "merge_files.py")

    # merge all folder from LBC folder
    # get all dates from CAMS
    list_date_CAMS = []
    for filename_CAMS in os.listdir(folder_CAMS):
        if filename_CAMS.startswith(CAMS_prefix):
            match = pattern_CAMS.search(filename_CAMS)
            if match:
                date_str = match.group(1)  # 'YYYYMMDD.HH00'
                dt = datetime.strptime(f"{date_str}", "%Y%m%d.%H00")
                list_date_CAMS.append(dt)

    list_date_CAMS = np.array(list_date_CAMS)

    if len(list_date_CAMS) == 0:
        sys.exit(f"ERROR: no file starting with '{CAMS_prefix}' found in {folder_CAMS}")

    filenames = sorted(f for f in os.listdir(folder_LBC_ERA5) if f.startswith(AROME_prefix))
    if not filenames:
        sys.exit(f"ERROR: no file starting with '{AROME_prefix}' found in {folder_LBC_ERA5}; "
                 f"check naming.era5_prefix in the config.")

    # ERA5 dates outside the CAMS period cannot be merged: leave them out
    # (they are not an error), but any gap inside the period is reported.
    date_min, date_max = list_date_CAMS.min(), list_date_CAMS.max()
    in_period = []
    for f in filenames:
        m = pattern_CAMS.search(f)
        if m and date_min <= datetime.strptime(m.group(1), "%Y%m%d.%H00") <= date_max:
            in_period.append(f)
    print(f"{len(in_period)} ERA5 file(s) inside the CAMS period {date_min} -> {date_max}, "
          f"{len(filenames) - len(in_period)} outside (not merged)", flush=True)
    filenames = in_period
    if not filenames:
        sys.exit("ERROR: no ERA5 file falls inside the CAMS period.")

    n_failed = 0
    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(process_file, f, pattern_CAMS, AROME_prefix, list_date_CAMS,
                            folder_LBC_ERA5, folder_CAMS, folder_output,
                            CAMS_prefix, merge_output_prefix, tolerance, merge_exe): f
            for f in filenames
        }

        for future in as_completed(futures):
            try:
                result = future.result()
                if result:
                    print(result)
                    if result.startswith("MISSING"):
                        n_failed += 1
            except Exception as e:
                print(f"Error processing {futures[future]}: {e}")
                n_failed += 1

    if n_failed:
        sys.exit(f"ERROR: {n_failed} file(s) not merged, see MISSING/Error lines above.")


if __name__ == "__main__":
    main()