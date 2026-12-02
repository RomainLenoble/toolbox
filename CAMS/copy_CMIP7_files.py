#!/usr/bin/env python3
"""Copy the CMIP7 FastTrack emission files to another machine, keeping the folder structure.

Usage: copy_CMIP7_files.py [user@]host:/dest/dir
  -> /dest/dir/aer_anthro/historical/BC-em-anthro_...nc
     (the tree below CMIP7-FastTrack/ is kept, nothing above it)
Run it on the machine that holds the files.
"""
import subprocess
import sys

path_CMIP7_FastTrack_aer_anthro = '/cnrm/mosca/USERS/nabat/DATA/EMISSIONS/AEROSOLS/NETCDF_src/CMIP7-FastTrack/aer_anthro/historical/'
version = "-em-anthro_input4MIPs_emissions_CMIP_CEDS-CMIP-2025-04-18_gn_"
date = '200001-202312'

file_aer_anthro_BC  = path_CMIP7_FastTrack_aer_anthro + 'BC' + version + date + '.nc'
file_aer_anthro_OC  = path_CMIP7_FastTrack_aer_anthro + 'OC' + version + date + '.nc'
file_aer_anthro_SO2 = path_CMIP7_FastTrack_aer_anthro + 'SO2' + version + date + '.nc'
file_aer_anthro_NH3 = path_CMIP7_FastTrack_aer_anthro + 'NH3' + version + date + '.nc'

path_CMIP7_FastTrack_biomass_burning = '/cnrm/mosca/USERS/nabat/DATA/EMISSIONS/AEROSOLS/NETCDF_src/CMIP7-FastTrack/biomass-burning/historical/'
version = "_input4MIPs_emissions_CMIP_DRES-CMIP-BB4CMIP7-2-1_gn_"
date1 = '175001-189912'
date2 = '190001-202312'

file_BC_1  = path_CMIP7_FastTrack_biomass_burning + 'BC' + version + date1 + '.nc'
file_OC_1  = path_CMIP7_FastTrack_biomass_burning + 'OC' + version + date1 + '.nc'
file_SO2_1 = path_CMIP7_FastTrack_biomass_burning + 'SO2' + version + date1 + '.nc'
file_BC_2  = path_CMIP7_FastTrack_biomass_burning + 'BC' + version + date2 + '.nc'
file_OC_2  = path_CMIP7_FastTrack_biomass_burning + 'OC' + version + date2 + '.nc'
file_SO2_2 = path_CMIP7_FastTrack_biomass_burning + 'SO2' + version + date2 + '.nc'

files = [file_aer_anthro_BC, file_aer_anthro_OC, file_aer_anthro_SO2, file_aer_anthro_NH3,
         file_BC_1, file_OC_1, file_SO2_1, file_BC_2, file_OC_2, file_SO2_2]

if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    dest = sys.argv[1]
    # -R (--relative) recreates the source path under dest, starting after the '/./' marker;
    # rsync goes over ssh like scp
    root = 'CMIP7-FastTrack/'
    sources = [f.replace(root, root + './', 1) for f in files]
    subprocess.run(['rsync', '-avR', '--progress'] + sources + [dest], check=True)
