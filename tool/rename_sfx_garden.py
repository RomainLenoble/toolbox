#!/usr/bin/env python3
"""
Add the patch-style X001GD_* records to a SURFEX FA restart that stores the TEB garden
fields as SFX.GD_* (SFX.GD_TG1.., SFX.GD_WG1.., SFX.GD_WGI1.., SFX.GD_WR, SFX.GD_RES).

Symptom fixed: PREP aborts in FACIL1 with
    ARTICLE-CHAMP "X001GD_WG1" INEXISTANT
when reading the garden fields (prep_teb_garden_extern -> read_surf).

The SFX.GD_* records are kept; X001GD_* copies (same words, same length) are added.
The input file is never modified: it is copied to the output file first.

Usage:
    rename_sfx_garden.py rst.sfx rst.sfx_gd.fa
"""
import argparse
import os
import shutil
import sys

import numpy as np
import epygram
from falfilfa4py import LFI

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fix_sfx_fa_encoding import lfi_open, lfi_records, lfi_read  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('infile')
    parser.add_argument('outfile')
    args = parser.parse_args()
    if os.path.abspath(args.infile) == os.path.abspath(args.outfile):
        sys.exit('input and output must differ')

    epygram.init_env()
    shutil.copyfile(args.infile, args.outfile)
    unit = lfi_open(args.outfile, 'OLD')
    records = lfi_records(unit)
    added = 0
    for name, (length, _) in records.items():
        if not name.startswith('SFX.GD_'):
            continue
        new = 'X001' + name[4:]
        if new in records:
            continue
        words = lfi_read(unit, name, length)
        LFI.wlfiecr(unit, new, len(words), words)
        added += 1
    LFI.wlfifer(unit, 'KEEP')
    print('%s: %d X001GD_* records added' % (args.outfile, added))


if __name__ == '__main__':
    main()
