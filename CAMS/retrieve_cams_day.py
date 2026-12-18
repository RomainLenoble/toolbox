#!/usr/bin/env python3
"""
Retrieve one full day (8 x 3-hourly) of CAMS global reanalysis (EAC4) from
the Atmosphere Data Store (ADS) in a single request.

Usage:
    python retrieve_cams_day.py 2012-09-09 out.grib [model|pressure]

Credentials: the ADS is a different service from the CDS used for ERA5.
The script always uses the ADS URL and takes only the key, from either

    export ADS_KEY=<your-ads-token>
    or a file ~/.adsapirc containing the line:  key: <your-ads-token>
    (another path: export ADS_RC=/path/to/file)

Licence: accept the EAC4 terms on the dataset page once, or the request is refused.
"""
import json
import os
import sys

import cdsapi

DATASET = "cams-global-reanalysis-eac4"
# Must cover the target domain including its extension zone (ALPX3 needs
# about -12.3..22 E / 37.4..54.2 N), with margin on the west edge.
AREA = [56, -13.5, 35, 24]  # [North, West, South, East]
TIMES = [f"{h:02d}:00" for h in range(0, 24, 3)]

AEROSOL_VARIABLES = [
    "dust_aerosol_0.03-0.55um_mixing_ratio",
    "dust_aerosol_0.55-0.9um_mixing_ratio",
    "dust_aerosol_0.9-20um_mixing_ratio",
    "hydrophilic_black_carbon_aerosol_mixing_ratio",
    "hydrophilic_organic_matter_aerosol_mixing_ratio",
    "hydrophobic_black_carbon_aerosol_mixing_ratio",
    "hydrophobic_organic_matter_aerosol_mixing_ratio",
    "sea_salt_aerosol_0.03-0.5um_mixing_ratio",
    "sea_salt_aerosol_0.5-5um_mixing_ratio",
    "sea_salt_aerosol_5-20um_mixing_ratio",
    "sulphate_aerosol_mixing_ratio",
]

MODEL_LEVELS = [str(i) for i in range(1, 61)]
MODEL_EXTRA = ["2m_temperature", "surface_geopotential", "surface_pressure",
               "specific_humidity", "temperature"]

PRESSURE_LEVELS = ["1000", "925", "850", "700", "500"]
PRESSURE_EXTRA = ["temperature", "specific_humidity"]
AEROSOL_2D = [
    "total_aerosol_optical_depth_550nm",
    "dust_aerosol_optical_depth_550nm",
    "sea_salt_aerosol_optical_depth_550nm",
    "sulphate_aerosol_optical_depth_550nm",
    "black_carbon_aerosol_optical_depth_550nm",
    "organic_matter_aerosol_optical_depth_550nm",
    "boundary_layer_height",
    "10m_u_component_of_wind",
    "10m_v_component_of_wind",
    "total_precipitation",
    "total_cloud_cover",
    "mean_sea_level_pressure",
    "surface_pressure",
    "2m_temperature",
]


ADS_URL = "https://ads.atmosphere.copernicus.eu/api"


def ads_credentials():
    """ADS URL is fixed here; the key comes from ADS_KEY or ~/.adsapirc.
    This avoids silently falling back to the CDS ~/.cdsapirc."""
    key = os.environ.get("ADS_KEY")
    if not key:
        rc = os.path.expanduser(os.environ.get("ADS_RC", "~/.adsapirc"))
        try:
            with open(rc) as f:
                for line in f:
                    if line.strip().startswith("key:"):
                        key = line.split(":", 1)[1].strip()
        except OSError:
            pass
    if not key:
        sys.exit("No ADS key: set ADS_KEY or put 'key: <token>' in ~/.adsapirc")
    return ADS_URL, key


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    date, target = sys.argv[1], sys.argv[2]
    level_type = sys.argv[3] if len(sys.argv) == 4 else "model"

    if level_type == "model":
        request = {
            "model_level": MODEL_LEVELS,
            "variable": AEROSOL_VARIABLES + MODEL_EXTRA,
        }
    elif level_type == "pressure":
        request = {
            "pressure_level": PRESSURE_LEVELS,
            "variable": AEROSOL_VARIABLES + PRESSURE_EXTRA + AEROSOL_2D,
        }
    else:
        sys.exit("level type must be 'model' or 'pressure'")

    request.update({
        "date": [date],
        "time": TIMES,
        "data_format": "grib",
        "area": AREA,
    })
    url, key = ads_credentials()
    print(f"URL:     {url}")
    print(f"Dataset: {DATASET}")
    print(f"Target:  {target}")
    print("Request:")
    print(json.dumps(request, indent=2))
    sys.stdout.flush()
    cdsapi.Client(url=url, key=key).retrieve(DATASET, request, target)


if __name__ == "__main__":
    main()
