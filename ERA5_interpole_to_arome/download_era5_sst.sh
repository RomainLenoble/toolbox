#!/bin/bash

#SBATCH --job-name=get_era5_sst_alex
#SBATCH --time=04:00:00

# Download ERA5 hourly SST (surface analysis, param 34.128) for the ALEX case.
# One GRIB file per day with the 24 hourly fields, so that the daily mean
# (SST for the whole day, as used by SURFEX CINTERPOL_SST='READAY') can be
# computed afterwards, e.g. with cdo: cdo daymean era5_sst_YYYYMMDD.grib out.grib
#
# Dates: ALEX campaign = 2020-09-28 00:30 -> 2020-10-04 23:00 (ECLIS/ALEX/cases.yaml).
# END_DATE is one day later: the last SURFEX step lands on 00 UTC of 5 Oct and the
# daily-SST window must cover run days + 1.
START_DATE=20200928
END_DATE=20201005

OUTDIR=/ec/res4/hpcperm/fra6549/data/05_alex/sst

# Same domain as download_era5_snapshots.sh (rotated lat-lon, GRID 0.2) so that the
# SST fields go through the same interpolation chain as the ERA5 snapshots.
# NB: ERA5 SST is missing over land; MARS interpolation near the coast may mix
# or mask points. If coastal sea points are wrong, retrieve instead the native
# regular grid (no ROTATION, GRID=0.25/0.25, a lat/lon box around the domain)
# and interpolate yourself with a land-filling step.
AREA="8.5/-10.3/-8.2/10.5"
ROTATION="-43.8/4.8"
GRID="0.2/0.2"

mkdir -p "${OUTDIR}"

current=${START_DATE}

while [[ ${current} -le ${END_DATE} ]]; do

  target="${OUTDIR}/era5_sst_${current}.grib"

  if [[ -s "${target}" ]]; then
    echo "${target} already exists, skipping"
  else

    mars << EOF2
retrieve,
    class=ea,
    AREA=${AREA},ROTATION=${ROTATION},
    dataset=era5,
    expver=1,
    stream=oper,
    type=an,
    levtype=sfc,
    param=34,
    date=${current},
    time=00:00:00/to/23:00:00/by/1,
    target="${target}",
    GRID=${GRID}
EOF2

  fi

  current=$(date -d "${current} +1 day" +%Y%m%d)

done
