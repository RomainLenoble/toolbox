import sys, cdsapi
date, target = sys.argv[1], sys.argv[2]   # date as YYYY-MM-DD
cdsapi.Client().retrieve("reanalysis-era5-complete", {
    "class": "ea",
     "expver": "1",
     "stream": "oper",
     "type": "an",
    "levtype": "ml",
    "levelist": "/".join(map(str, range(1, 138))),
    "param": "129/130/131/132/133/138/152",
    "date": date,
    "time": "/".join(f"{h:02d}:00:00" for h in range(24)),
    "area": "8.5/-10.3/-8.2/10.5",
    "grid": "0.28125/0.28125",
    "format": "grib",
}, target)