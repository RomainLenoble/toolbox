# PREP interpolation ALPX3 (cy46 config) - modification log

Command: `sbatch job_pgd_prep_fix -p 0 -c conf/v7_ALPX3_interp_cy46` (PREP only).

## Try 1 - FAILED
PREP aborts in FACIL1: `ARTICLE-CHAMP "X001GD_WG1" INEXISTANT` (prep_teb_garden_extern -> read_surf).
Cause: the source restart (sfxrestart20200928.sfx) stores the garden state as `SFX.GD_TG1..14`,
`SFX.GD_WG1..14`, `SFX.GD_WGI1..14`, `SFX.GD_WR`, `SFX.GD_RES` (no patch prefix); PREP reads `X001GD_*`.
(The garden snow fields are already `X001*_GD*`.)

## Fix 1 (not yet run on the cluster)
- new `tool/rename_sfx_garden.py`: adds 44 `X001GD_*` copies of the `SFX.GD_*` records (tested locally on
  the real restart: values identical, originals kept).
- `job_pgd_prep_fix`: new option `RENAME_GARDEN=1` runs it before PREP.
- `conf/v7_ALPX3_interp_cy46`: `RENAME_GARDEN=1`.
