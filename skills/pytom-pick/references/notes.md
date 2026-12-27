# pytom-pick notes: choices, cut-offs, pitfalls

Each item: the rule, what you see when it is broken, and how to check. Sources: TomoGuide (Engel lab,
tomoguide.github.io; EMPIAR-11830 cytoribosomes) and in-cell ribosome (70S + 50S) pilots. Numbers below are for large
compact high-contrast complexes such as ribosomes; for other target classes adapt them (symmetric: fewer rotations,
elongated/filamentous: larger box, finer angular step, non-spherical mask; small complexes: finer pixel and angular
step; membrane proteins: tomogram masks).

## Matching parameters
- **Angular search 10 deg** (the `pytom_array.sbatch` default) is enough for ribosome-sized complexes (~15k
  rotations); 7 deg (~50k) costs ~3x. Smaller or less spherical targets may need a finer step. With `ANGSEARCH=""`
  pytom derives the step from `--particle-diameter` and the resolution.
- **Random-phase correction** (`--random-phase-correction --rng-seed 69`): ~2x cost, sharper and better-normalised
  peaks, recommended especially for harder targets (TomoGuide).
- **High-pass 400 A** (sbatch default, ribosome-tuned) suppresses lamella-scale gradients without losing ribosome signal; much smaller values start to
  remove true signal. `--tophat-filter` at extraction is the other knob against broad high-score blobs.
- **Per-tilt weighting / CTF model.** `--warp-xml-file` supplies tilt angles, per-tilt defocus and dose. TomoGuide adds
  `--per-tilt-weighting` and `--tomogram-ctf-model phase-flip` (even for CTF-corrected tomograms). The sbatch
  defaults use neither (`PER_TILT=0`, no CTF model): test them as an arm on the pilot tomograms before switching.
- **Template** from these particles' refinement > SPA map > `molmap` (worst). Low-pass to about the TM Nyquist
  (TomoGuide); a ~20 A low-pass worked for ribosomes at 5-11 A/px (finer than the Nyquist is not usable at the TM pixel). Box ~1.5-2x the diameter; spherical mask a few px beyond the
  particle radius.
- **Template hand.** The wrong hand still gives plausible picks; compare both hands on 3-4 tomograms (peak sharpness,
  number above the automatic cut-off). A template refined from these particles already has the tomogram hand.
- **Tomogram masks** (Slabify on denoised tomograms, IMOD boundary models, compartment segmentations such as
  membrain-seg) remove picks outside the lamella and on ice; also pass them at extraction (`TMASK_DIR` does both).

## Extraction
- `-n` = maximum peaks (set well above the expected count, e.g. 2000), cut-off automatic from
  `--number-of-false-positives` (default 1): the extraction graph (`_extraction_graph.svg`) shows the score
  histogram, the fitted noise and the cut-off. Raise NFP to pick more, lower to pick fewer.
- `-c -1` forces exactly `-n` peaks (no cut-off) - for "top N per tomogram" over-picking.
- Missed true particles: set `-n` a bit above the number extracted and force it with `-c -1`. False positives on
  membranes, ice, chloroplast/other ribosomes: tighter tomogram mask, then classification.
- `--relion5-compat` writes RELION-5 centred Angstrom coordinates; for Warp `ts_export_particles` and Relay keep the
  default pixel coordinates and give the TM pixel to the importer.
- How pytom extracts (0.14, `pytom_tm/extract.py`): scores outside the tomogram mask and within one particle radius
  of the edges -> 0; then greedy: take the global maximum, blank a sphere of the particle radius, repeat until the
  cut-off or `-n`. Automatic cut-off = `erfcinv(2 NFP / search space) * sqrt(2) * sigma` (sigma = std of the score
  map from `_job.json`). The greedy order does not depend on the cut-off, so a stricter threshold = the existing
  picks with `rlnLCCmax >= thr` (no re-run needed to test one). Without tophat, `rlnLCCmax` = the score-map voxel.
- **`--tophat-filter`**: white top-hat of the score map (connectivity-1 cross), a Gaussian fit to the noise part of
  the top-hat histogram, a second cut-off on the top-hat values; only voxels above it stay eligible, and the normal
  cut-off then acts on their RAW scores (`rlnLCCmax` stays the raw score). It keeps sharp, 1-2 voxel peaks. On
  ribosomes at bin4 with Nyquist-filtered templates (broad peaks) it removed most real particles (about an order of
  magnitude fewer picks on a pilot tomogram). Do not use it for large particles with Nyquist-filtered templates; test
  it (pilot + `_tophat_filter.svg`) for small targets with sharp peaks.
- **Alternative threshold: CellArchLab `tm_find_thresh`**
  (github.com/CellArchLab/cryoet-scripts, `tm/tm_find_thresh`). Python (numpy, mrcfile, matplotlib):
  `tm_find_thresh --scoremap <stem>_scores.mrc --mask <tomogram mask> [--tol 0.01 --ini 1000 --mult 1.1 --minval 0
  --save_thr_scoremap]`. It sorts all masked voxel scores above `--minval`, fits a line to the top `--ini`, grows
  the fit by `--mult` until the mean absolute residual exceeds `--tol`, and returns the score there. It writes a plot
  to the working directory and optionally a thresholded map. It gives a threshold, not peaks: apply it with
  `pytom_extract_candidates.py -c <thr>`, or filter existing picks on `rlnLCCmax >= thr`.
  Tested on a ribosome bin4 re-pick, it was no better than pytom's automatic cut-off: the default `--tol` fits the
  background plateau of pytom maps (a threshold below pytom's in every tomogram) and needs ~100 GB RAM per bin4 map
  (`np.polyfit` on ~5e8 voxels; 32 GB was OOM-killed); lower tol raises the threshold but the tol that reaches the
  noise floor differs per tomogram, so no single value works; where stricter it dropped validated new particles about
  as fast as false hits. To compare any alternative cut-off: run it on a pilot subset and count validated particles
  kept vs hits dropped.
  Treat it as a cross-check on a tomogram's score distribution, not a replacement for the automatic cut-off.

## Merging and names
- pytom names each pick by the tomogram file stem (`<series>_<tag>`). Warp/Relay match `<series>.tomostar`;
  `merge_picks.py` strips the tag and prefixes like `rec_` (RELION-5 tomograms) and appends `.tomostar`.
- Two species from one sample (full ribosome + free subunit): match both, then drop subunit picks within ~half the
  full-particle radius (~50 A for 50S vs 70S) of a full-particle pick (`--exclude-near`). Expect a single-digit
  percent of a refined subunit set to be lost to this overlap.

## Bin level (cost/benefit; ribosomes)
- bin8 is a cheap default for large complexes: in a bin4 vs bin8 comparison on ribosomes bin4 added few full-particle
  picks beyond bin8 and subunit recall fell further, at ~4x the cost. Re-test with a pilot when the target is smaller
  or the aim is to add hard-to-find particles (SKILL.md section 3).

## Running
- One GPU per task; array `%N` caps concurrency. A finished `_job.json` makes the task skip matching (resume after
  timeouts); extraction re-runs, so a cut-off change is a cheap resubmission.
- `pytom_match_template.py --help` can crash on a CPU node (GPU library import): not an install problem.
- Scores/angles volumes are full-tomogram size (GBs at bin4): keep RESULTSDIR on scratch and delete
  `_scores.mrc`/`_angles.mrc` once extraction is final if space is tight.
