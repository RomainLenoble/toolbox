#!/home/gmgec/mrgo/lenobler/miniforge3/bin/python3
import os
import re
import sys
from datetime import datetime, timedelta
import numpy as np
import epygram
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
import argparse

from lbc_config import load_config

epygram.init_env()  # required

# -------------------------------------------------------
# Parse timestamp from file like: CAMS_AROME_20121017.0300
# -------------------------------------------------------
def parse_timestamp(fname):
    m = re.search(r"(\d{8})\.(\d{4})", fname)
    if not m:
        return None
    date, time = m.groups()
    return datetime.strptime(date + time, "%Y%m%d%H%M")


# -------------------------------------------------------
# Interpolate two EPyGrAM resources (file1 → file2)
# -------------------------------------------------------
def interpolate_resources(res1, res2, alpha):
    """
    Linear interpolation:
      field_new = (1 - alpha) * field1 + alpha * field2
    """
    newfields = {}

    # Loop on all fields in the first file
    for key in res1.listfields():
        f1 = res1.readfield(key)

        # Read same field from second file
        f2 = res2.readfield(key)

        # Interpolate values
        fnew = f1.copy()                      # keep geometry + headers
        fnew.setdata((1 - alpha) * f1.getdata() + alpha * f2.getdata())

        newfields[key] = fnew

    return newfields


# -------------------------------------------------------
# Write a new GRIB file using template metadata
# -------------------------------------------------------
def write_grib_from_fields(template_path, fields_dict, new_time, outpath):
    template = epygram.formats.resource(template_path, "r")

    # Copy the template resource but write new fields
    out = epygram.formats.resource(outpath, "w",
                                 fmt=template.format,
                                 compression=None)

    for key, field in fields_dict.items():
        # Update date/time in each field's header
        field.validity.set(date_time=new_time)
        out.writefield(field)

    out.close()
    template.close()



# ---------------------------------------------------
# Function to process a single file pair
# ---------------------------------------------------
def process_file_pair(i, input_folder, files, output_folder, outname_prefix):
    f1 = files[i]
    f2 = files[i + 1]

    t1 = parse_timestamp(f1)
    t2 = parse_timestamp(f2)

    path1 = os.path.join(input_folder, f1)
    path2 = os.path.join(input_folder, f2)

    print(f"Processing: {f1} → {f2}", flush=True)

    # Open GRIB resources
    r1 = epygram.formats.resource(path1, "r")
    r2 = epygram.formats.resource(path2, "r")

    # Number of hours between files
    hours = int((t2 - t1).total_seconds() / 3600)

    # Interpolate missing hours
    if hours > 1:
        for h in range(1, hours):
            t_new = t1 + timedelta(hours=h)
            alpha = h / hours

            # resume support: skip hours already written by a previous run
            if os.path.exists(os.path.join(output_folder, f"{outname_prefix}{t_new:%Y%m%d.%H%M}")):
                continue

            fields_interp = interpolate_resources(r1, r2, alpha)

            outname = f"{outname_prefix}{t_new:%Y%m%d.%H%M}"
            outpath = os.path.join(output_folder, outname)
            write_grib_from_fields(path1, fields_interp, t_new, outpath + ".part")
            os.replace(outpath + ".part", outpath)

    r1.close()
    r2.close()


N_ATTEMPTS = 3  # attempts per file pair before giving up on it


def list_input_files(input_folder):
    return sorted(
        [f for f in os.listdir(input_folder)
         if re.search(r"\d{8}\.\d{4}", f) and not f.endswith(".part")],
        key=parse_timestamp
    )


def pair_outputs(f1, f2, output_folder, outname_prefix):
    """Paths of the hourly files to create between two consecutive input files."""
    t1, t2 = parse_timestamp(f1), parse_timestamp(f2)
    hours = int((t2 - t1).total_seconds() / 3600)
    return [os.path.join(output_folder, f"{outname_prefix}{t1 + timedelta(hours=h):%Y%m%d.%H%M}")
            for h in range(1, hours)]


def pending_pairs(files, output_folder, outname_prefix):
    """Consecutive-file pairs for which at least one hourly output is still
    missing (so completed pairs are never reopened on a rerun)."""
    return [(f1, f2) for f1, f2 in zip(files[:-1], files[1:])
            if any(not os.path.exists(o) for o in pair_outputs(f1, f2, output_folder, outname_prefix))]


def remove_part_files(folder):
    for f in os.listdir(folder):
        if f.endswith(".part"):
            os.remove(os.path.join(folder, f))


def run_pair_in_subprocess(f1, f2, args, output_folder, outname_prefix):
    """Interpolate one pair in its own process. A worker that dies silently
    while writing (leaving a truncated .part file) then only fails this pair,
    which is retried, instead of hanging a multiprocessing pool."""
    cmd = [sys.executable, os.path.abspath(__file__), "--input_folder", args.input_folder,
           "--output_folder", output_folder, "--config", args.config, "--pair", f1, f2]
    for attempt in range(1, N_ATTEMPTS + 1):
        res = subprocess.run(cmd)
        if res.returncode == 0:
            return None
        for o in pair_outputs(f1, f2, output_folder, outname_prefix):
            if os.path.exists(o + ".part"):
                os.remove(o + ".part")
        print(f"RETRY {attempt}/{N_ATTEMPTS} for {f1} -> {f2} (exit code {res.returncode})",
              file=sys.stderr, flush=True)
    return f"{f1} -> {f2}"


def main():
    parser = argparse.ArgumentParser(description="Interpolate CAMS files to the target Arome domain")
    parser.add_argument("--input_folder", type=str, required=True, help="Path to the input folder containing CAMS files")
    parser.add_argument("--output_folder", type=str, help="Path to the output folder where results will be saved")
    parser.add_argument("--config", type=str, required=True, help="Path to the YAML config file (see config/ALPX3.yaml)")
    parser.add_argument("--pair", nargs=2, metavar=("FILE1", "FILE2"),
                        help="(internal) interpolate only the hours between these two files")
    args = parser.parse_args()

    config = load_config(args.config)

    input_folder = args.input_folder
    output_folder = args.output_folder if args.output_folder is not None else args.input_folder
    os.makedirs(output_folder, exist_ok=True)

    outname_prefix = config["naming"]["cams_interp_prefix"]

    if args.pair:
        process_file_pair(0, input_folder=input_folder, files=list(args.pair),
                          output_folder=output_folder, outname_prefix=outname_prefix)
        return

    # Only the pairs whose outputs are missing are run, so a rerun resumes
    # where the previous one stopped and never recomputes finished files.
    remove_part_files(output_folder)
    todo = pending_pairs(list_input_files(input_folder), output_folder, outname_prefix)
    print(f"{len(todo)} file pair(s) to interpolate", flush=True)

    NPROC = config["runtime"]["nproc_time_interp"]
    failed = []
    with ThreadPoolExecutor(max_workers=NPROC) as executor:
        futures = [executor.submit(run_pair_in_subprocess, f1, f2, args, output_folder, outname_prefix)
                   for f1, f2 in todo]
        for fut in as_completed(futures):
            res = fut.result()
            if res:
                failed.append(res)
                print(f"ERROR pair failed after {N_ATTEMPTS} attempts: {res}", file=sys.stderr, flush=True)

    if failed:
        sys.exit(f"ERROR: {len(failed)} file pair(s) failed, see messages above.")


if __name__ == "__main__":
    main()
        
# for i in range(len(files) - 1):
#     f1 = files[i]
#     f2 = files[i + 1]

#     t1 = parse_timestamp(f1)
#     t2 = parse_timestamp(f2)

#     path1 = os.path.join(indir, f1)
#     path2 = os.path.join(indir, f2)

#     print(f"Processing: {f1} → {f2}", flush=True)

#     # Open both GRIB resources
#     r1 = epygram.formats.resource(path1, "r")
#     r2 = epygram.formats.resource(path2, "r")

#     # # Write the first file as-is, but normalized timestamp
#     # outname = f"{t1:%Y%m%d.%H%M}"
#     # fields_original = {k: r1.readfield(k) for k in r1.listfields()}
#     # write_grib_from_fields(path1, fields_original, t1,
#     #                        os.path.join(outdir, outname))

#     # Compute number of hours between files
#     hours = int((t2 - t1).total_seconds() / 3600)

#     # Interpolate missing hours
#     if hours > 1:
#         for h in range(1, hours):
#             t_new = t1 + timedelta(hours=h)
#             alpha = h / hours

#             fields_interp = interpolate_resources(r1, r2, alpha)

#             outname = f"CAMS_AROME_{t_new:%Y%m%d.%H%M}"
#             write_grib_from_fields(
#                 path1, fields_interp, t_new,
#                 os.path.join(outdir, outname)
#             )

#     r1.close()
#     r2.close()
