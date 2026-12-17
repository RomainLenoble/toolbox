# ARRA input extraction from Hendrix

`extrat_hendrix_david.sh` fetches ARRA GRIB inputs (AROME forecasts
eurw1s100 / eurw1s40, +0h..+3h, 8 cycles/day) from Hendrix with `ftget`.

## Usage
    ./extrat_hendrix_david.sh YYYYMMDD YYYYMMDD [get|check|reget]

- get    : download everything (60 s timeout per cycle, then file by file)
- check  : list empty cycle dirs and missing/empty files (no download)
- reget  : check, then re-download what is missing

Environment overrides:
- `LOCALROOT` : destination root (default `$WORKDIR/ARRA/grib_in`)
- `SKIP_NODECHECK=1` : do not require a `belenostransfert` node for get/reget
- `GRIDS` : grids to fetch (default `"eurw1s100 eurw1s40"`), e.g. `GRIDS=eurw1s40`
    - eurw1s100 : 0.01 deg, 2801x1791 (~1 km)
    - eurw1s40  : 0.025 deg, 1121x717 (~2.5 km)
    - same box for both: 37.5N-55.4N, 12W-16E (regular lat/lon)
- `TMO_FILE` (s, default 1800) and `NTRY` (default 2) : timeout and attempts per file
- `SKIP_EXISTING` (default 1) : skip files already present and non-empty
  (each file is written to `<file>.part` then renamed, so a failed transfer
  never leaves an empty/truncated file)

Output: `$LOCALROOT/YYYYMMDDTHH00A/grid.arome-forecast.<dom>+000X:00.grib`
Diagnostics: `~/DIAG/<timestamp>_extrat_hendrix_david_<action>_<d1>_<d2>`
Experiment code/owner per period: table `expes` in the script
(2010-09..2016-08 -> GZ15 / sellyy).

## Example: Sept and Nov 2012 into NO_SAVE
    export LOCALROOT=/cnrm/mosca/USERS/lenobler/NO_SAVE/ARRA
    export SKIP_NODECHECK=1
    ./extrat_hendrix_david.sh 20120901 20120930 get
    ./extrat_hendrix_david.sh 20121101 20121130 get
    # then verify / fill holes
    ./extrat_hendrix_david.sh 20120901 20120930 reget
    ./extrat_hendrix_david.sh 20121101 20121130 reget

Login to Hendrix: `ftget` reads `~/.ftuas` (create it with `ftmotpasse`), not `~/.netrc`.

Not implemented: the `*_svh` options (parsed but unused).

## Credentials (~/.netrc)
`ftget` logs in to Hendrix with the credentials in `~/.netrc`. The file must
not be readable by other users, otherwise the login may be refused
(`530 Please login with USER and PASS`). Command used to fix the rights:

    chmod 600 ~/.netrc
    ls -l ~/.netrc      # expected: -rw-------
