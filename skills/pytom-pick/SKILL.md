---
name: pytom-pick
description: Pick particles in WarpTools tomograms by template matching with pytom-match-pick on a Slurm cluster or a workstation - template and mask from your own map (or an EMDB map) at the tomogram pixel, a template-hand test on a few tomograms, one GPU array task per tomogram with per-tilt angles, defocus and dose read from the Warp tilt-series XML (--warp-xml-file), tomogram (slab) masks, candidate extraction with an automatic false-positive cut-off, merging into one coordinate STAR named by tomostar (subunit picks near full-particle picks removed), a comparison with an existing particle set, hand-off to relion-refine or to Relay's "Import particle positions", and re-picking on tomograms reconstructed from M-refined geometry. Use this whenever the user wants to template-match, pick ribosomes or another complex in tomograms, run pytom / pytom_match_template.py / pytom_extract_candidates.py, make a TM template or mask, choose an angular search or extraction threshold, check the template hand, merge pytom STARs for Warp/RELION/Relay, or re-pick after refinement - even if they just say "find the particles in these tomograms".
---

# Template matching with pytom-match-pick on Warp tomograms

Turns tomograms from a WarpTools (or Relay) processing folder plus a template into a coordinate STAR that
relion-refine exports (`ts_export_particles`) or Relay imports. Per-tomogram tilt angles, per-tilt defocus and
accumulated dose come from the Warp tilt-series XML via `--warp-xml-file`: the tomograms and the XMLs must be the SAME
geometry (same processing folder / Relay job). Read `references/notes.md` before a first run or a re-pick.

## 0. Backend
- `direct` and `relay` alike: pytom always runs as a Slurm array (or a local loop) OUTSIDE Relay - Relay has no pytom
  job type (its "Template matching" job is Warp's own `ts_template_match`, a different program).
- `relay` (`EXECUTION_BACKEND=relay` only): the tomograms are a Relay "Reconstruct tomograms" job's `reconstruction/` folder; the XMLs are the folder of
  the tilt-series job that fed it (e.g. "Import Warp metadata", or M "Get tilt series" for refined geometry). Bring the
  merged STAR back with **Import particle positions** (in-process: light queue) and set its `PixelSize` to the TM
  tomogram pixel (the STAR's `rlnDetectorPixelSize`); then Extract particles from the SAME tilt-series job.
- `direct`: tomograms and XMLs are the WarpTools processing folder (`<proc>/reconstruction`, `<proc>/*.xml`); hand the
  merged STAR to relion-refine (`ts_export_particles` with `COORDS_ANGPIX` = the TM pixel).

## 1. Setup check
```
source "${CLAUDE_SKILL_DIR}/scripts/_lib/cryoet_config.sh" || echo "no config: run the cryoet-workflow skill's setup"
cryoet_have pytom || echo "pytom-match-pick not configured (PYTOM_ENV) - stop and ask"
cryoet_activate pytom && command -v pytom_match_template.py pytom_extract_candidates.py
```
No config -> send the user to cryoet-workflow setup. No pytom -> say so (key `PYTOM_ENV`, e.g.
`module:pytom-match-pick/0.14.0`) and stop. `--help` needs a GPU node in some builds (cupy import): do not
diagnose an install from a CPU node's `--help` crash.

## 2. Inputs / Outputs (handoff)
| artifact | path pattern | produced / consumed | by |
|---|---|---|---|
| tomograms (non-inverted, CTF-corrected Warp output) | `<proc>/reconstruction/<series>_<tag>.mrc` (tag e.g. `11.33Apx`) | consumed | warptools-preprocess, Relay Reconstruct tomograms, teamtomo |
| tilt-series XMLs of that geometry | `<proc>/<series>.xml` | consumed (`--warp-xml-file`) | same |
| tomogram masks (optional) | `<dir>/<series>_<tag>_mask.mrc` | consumed | Slabify, IMOD models, membrain |
| map for the template | half-maps / map | consumed | relion-refine, m-refine, EMDB |
| template + mask | `templates/<sp>_<px>A_box<N>_inv.mrc`, `masks/<sp>_..._r<R>.mrc` | produced | this skill |
| per-tomogram results | `<RESULTSDIR>/<stem>_{scores,angles}.mrc`, `_job.json`, `_particles.star`, `_extraction_graph.svg` | produced | this skill |
| merged picks | `picks_<sp>.star` (TM pixels, `rlnMicrographName <series>.tomostar`) | produced | relion-refine (`COORDS_ANGPIX` = TM pixel), Relay Import particle positions |

Record: `project_state.py add <PROJECT> particle_sets '{"name": "...", "star": "...", "coords_angpix": <TM px>,
"n_particles": N, "source": "pytom-pick", "parent": "<tomogram arm / M job>"}'`.

## 3. Always ask
1. **Which tomograms** (arm / Relay job, pixel tag) and confirm the XML folder of the same geometry. Pixel: bin8
   (~10-11 A) is the cheap default for large complexes (ribosomes); bin4 costs ~4-8x per tomogram (section 6).
   bin8 finds the easy particles but can miss harder ones (observed on ribosomes: nearly all picks that matched an
   existing set were re-found, but clearly fewer of the genuinely new real particles, which scored just below the
   bin8 automatic cut-off). For a re-pick that should ADD particles, test bin4 on a few tomograms first. Smaller
   complexes (e.g. < ~500 kDa) or thin filaments need a finer pixel (bin4 or finer); test, do not assume bin8.
2. **Template source**: own map (best) > SPA/EMDB map > `molmap` from a model (worst). Own map = half-maps of the best
   refinement, low-passed to the TM Nyquist (2 x pixel) or coarser.
3. **Target class**: the numbers below (10 deg search, bin8/bin4, 400 A high-pass, spherical mask) are for large
   compact high-contrast complexes such as ribosomes. Symmetric particles (capsids, rings): fewer rotations needed,
   symmetry-related duplicates at extraction. Elongated/filamentous: larger box and finer angular search, non-spherical
   mask. Membrane proteins: tomogram masks matter most. Small complexes: finer pixel, finer angular step.
4. **Particle diameter** per species (A) and **how many GPUs in parallel** (array `%N`).
5. **Tomogram masks** available? (restrict to the lamella / compartment; cuts false positives on membranes and ice).

## 4. Procedure
1. **Template + mask** on the TM grid: `"$CRYOET_PYTHON" scripts/make_template.py --map h1.mrc --map2 h2.mrc
   --angpix <TM px> --box <~1.5-2x diameter in px> --mask-radius-px <radius+2-3 px> --out-template .. --out-mask ..`
   (inverted by default: dark protein, as in non-inverted Warp tomograms). Look at one slice; the box must hold the
   whole particle.
2. **Hand test (new data, or a template from elsewhere):** also make `--flip-hand`, match BOTH on 3-4 tomograms. The
   right hand gives sharper score peaks and clearly more picks above the automatic cut-off; the wrong hand can still
   give plausible-looking picks. Record the decision. A template from these particles' own refinement already has
   the tomogram hand: skip.
3. **Pilot**: one task (`--array=0`), check the log (GPU, runtime, peak memory), `_extraction_graph.svg`, and the
   picks on the tomogram (IMOD point model, or ArtiaX in ChimeraX: chimerax-figures notes). Then the array:
   ```
   source "${CLAUDE_SKILL_DIR}/scripts/_lib/cryoet_config.sh"
   CRYOET_SBATCH_OPTS="--array=1-<N-1>%<P> -o <RESULTSDIR>/logs/%x_%A_%a.out" TOMO_DIR=<proc>/reconstruction \
   ANGPIX=<tag> XML_DIR=<proc> TEMPLATE=<tpl> MASK=<mask> DIAMETER=<A> RESULTSDIR=<dir> [TMASK_DIR=<dir>] \
     cryoet_submit gpu 1 00:30:00 "${CLAUDE_SKILL_DIR}/scripts/pytom_array.sbatch"
   ```
   One array per species (e.g. full particle and subunit = two arrays, two RESULTSDIRs). `--dry-run` style: show the command first.
4. **Merge**: `"$CRYOET_PYTHON" scripts/merge_picks.py --in '<RESULTSDIR>/*_particles.star' --angpix-tag <tag>
   --out picks_<sp>.star [--compare <current set> --angpix-other <its coordinate pixel>]`. Subunit species:
   `--exclude-near picks_<full>.star --radius <~half the full particle radius, e.g. 50 A for a ribosomal subunit vs the full ribosome>`. Report picks
   per tomogram and the totals. For a RELION/Relay refinement STAR always pass `--angpix-other` = its optics
   `rlnImagePixelSize`: the per-particle `rlnDetectorPixelSize` there is the stale picking pixel (symptom: "kept 0").
   A subunit template also hits full particles (ribosome 50S template: most of its picks lay on full 70S): pick both,
   and drop subunit picks within ~half the full-particle radius of a full-particle pick; compare subunit picks only
   after `--exclude-near` the full-particle picks.
   The reverse happens too (a full-particle template picks a sizeable fraction of existing subunit particles, more so
   at finer pixel with Nyquist-filtered templates): count new full-particle picks that sit on current subunit
   particles separately; only classification separates them.
5. **Validate before replacing anything**: export/extract a coarse set (relion-refine), reconstruct from the TM angles
   (no alignment) or refine 1 class with local searches, then classify without alignment to drop junk
   (relion-refine `references/classification.md`). Only then compare with the current set by tomogram + coordinates
   (`--compare`: new / kept / lost).

## 5. Re-pick after refinement
Refined geometry (M, or a better alignment arm) gives better tomograms, and a refined map is the best template.
- Tomograms from the refined geometry: Relay (`EXECUTION_BACKEND=relay`) - M **Get tilt series** from the best M refinement -> **Reconstruct
  tomograms** (non-inverted, at the TM pixel); direct (CLI) - `ts_reconstruct` on a COPY of the M-refined processing folder
  (never the M population's live folder), or teamtomo-preprocess XML -> tomograms. Relay-only traps: Get tilt series runs
  on the LOCAL queue only (on a cluster queue it "Finishes" with no output and the reconstruction "succeeds" on 0
  files), and its `DataSourceId` is the data source INDEX in the population (0), not a job id. For a subset, put a
  Tomogram selection before it. Check the tomogram count after every reconstruction (direct: `ls reconstruction/*.mrc | wc -l`).
- `XML_DIR` = the REFINED XMLs (the Get tilt series / copied folder), so per-tilt defocus and the geometry match the
  tomograms. Template = the refined half-maps low-passed to the TM Nyquist (hand is already right).
- Tomogram masks from the old geometry still fit when the refinement only moved tilt-level geometry by a few pixels
  at the TM pixel; regenerate them when the tomogram size or pixel changed.
- Judge by validated particles, not peak counts: new picks that survive classification and a refinement on ONE mask
  with ONE reference, compared with the existing set (same particle count control if possible).
- Fastest decisive check: after K=1 local alignment, backproject the new picks by category (on nothing / on another
  species) next to size-matched subsets of the re-found picks (relion-refine `references/classification.md`, "Are
  new picks real?"); the no-align class sweep may not separate anything. Typical outcome (ribosomes, bin4, refined
  geometry): most of the current set is re-found, picks on nothing can be real particles (a gain of order 10%), and
  full-particle picks sitting on a current subunit particle are that subunit - drop them within ~half the full-particle
  radius of a subunit pick.

## 6. Costs (pytom-match-pick 0.14, 10 deg, random-phase correction on; observed on ribosomes, ~500 px Z)
- bin8 (~11 A): ~10 min per tomogram per species on one GPU, ~16 GB RAM. bin4 (~5.7 A): ~40 min on a recent
  datacentre GPU with `SPLIT="2 2 1"`, ~40 GB RSS: request `--mem=64G`.
- GPU class changes runtime several-fold (a consumer-class GPU took ~4-6x longer, and one task hit a 4 h limit in
  extraction): request memory and time for the slowest GPU you may land on, constrain to fast/large-memory GPUs or
  allow several hours, and time a pilot tomogram first. A timed-out task with `*_job.json` written only needs
  extraction: resubmit it (matching is skipped).
- Extraction (`pytom_extract_candidates.py`) costs seconds per candidate on a GPU node: `-n 2000` with a low cut-off
  can take ~1 h; it stops at the automatic cut-off (hundreds of candidates per bin4 tomogram, ~15 min).
- Other cut-offs: `--tophat-filter`, and CellArchLab's `tm_find_thresh` (a line fit to the sorted voxel scores). Compare
  any alternative cut-off against the automatic one in a pilot (picks kept, validated particles lost) before
  switching; on ribosomes at bin4 neither beat it (details in `references/notes.md`, Extraction).
- 7 deg instead of 10 deg ~3x; random-phase correction ~2x; a spherical mask or symmetry is cheaper.

## 7. Rules
- Same geometry for tomogram and `--warp-xml-file`; series names in the STAR = tomostar names (`merge_picks.py`).
- Template contrast matches the tomograms (inverted template for non-inverted tomograms); low-pass >= TM Nyquist.
- `--non-spherical-mask` only with a non-spherical template mask (2x cost otherwise for nothing).
- Coordinates are in TM pixels: give that pixel to every importer (`COORDS_ANGPIX`, Relay `PixelSize`).
- Over-pick and clean by classification rather than under-pick, unless the goal is a quick clean first average.
- Never write results into the tomogram folder or a Relay job directory.

## References
- `references/notes.md` - parameter choices with their reasons, extraction cut-offs, pitfalls. Dataset-specific
  worked examples may exist as `references/worked-example-*.md`.
- Script headers (`bash scripts/pytom_array.sbatch --help`, `scripts/*.py --help`) document every variable.
