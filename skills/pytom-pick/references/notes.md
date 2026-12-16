# pytom-pick notes: choices, cut-offs, pitfalls

Each item: the rule, what you see when it is broken, and how to check. Sources: TomoGuide (Engel lab,
tomoguide.github.io; EMPIAR-11830 cytoribosomes) and our own ribosome pilot (52 tomograms, 70S + 50S).

## Matching parameters
- **Angular search 10 deg** is enough for ribosome-sized complexes (~15k rotations); 7 deg (~50k) costs ~3x. With
  `ANGSEARCH=""` pytom derives the step from `--particle-diameter` and the resolution.
- **Random-phase correction** (`--random-phase-correction --rng-seed 69`): ~2x cost, sharper and better-normalised
  peaks, recommended especially for harder targets (TomoGuide).
- **High-pass 400 A** suppresses lamella-scale gradients without losing ribosome signal; much smaller values start to
  remove true signal. `--tophat-filter` at extraction is the other knob against broad high-score blobs.
- **Per-tilt weighting / CTF model.** `--warp-xml-file` supplies tilt angles, per-tilt defocus and dose. TomoGuide adds
  `--per-tilt-weighting` and `--tomogram-ctf-model phase-flip` (even for CTF-corrected tomograms). Our validated runs
  used neither (`PER_TILT=0`, no CTF model): test them as an arm on the pilot tomograms before switching.
- **Template** from these particles' refinement > SPA map > `molmap` (worst). Low-pass to about the TM Nyquist
  (TomoGuide) - our pilot used 20 A at 5.7 and 11.3 A/px. Box ~1.5-2x the diameter; spherical mask a few px beyond the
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
  cut-off then acts on their RAW scores (`rlnLCCmax` stays the raw score). It keeps sharp, 1-2 voxel peaks. Data
  point (70S, bin4 5.66 A, lp11.3 own templates, broad peaks): top-hat cut-off ~0.05, and only 12-58% of the
  re-found 70S peaks passed (4-28% of the validated new 70S, 0-20% of the 50S hits); pilot tomogram 25 picks vs 242
  without. Do not use it for large particles with Nyquist-filtered templates; test it (pilot + `_tophat_filter.svg`)
  for small targets with sharp peaks.
- **Alternative threshold: CellArchLab `tm_find_thresh`**
  (github.com/CellArchLab/cryoet-scripts, `tm/tm_find_thresh`). Python (numpy, mrcfile, matplotlib):
  `tm_find_thresh --scoremap <stem>_scores.mrc --mask <tomogram mask> [--tol 0.01 --ini 1000 --mult 1.1 --minval 0
  --save_thr_scoremap]`. It sorts all masked voxel scores above `--minval`, fits a line to the top `--ini`, grows
  the fit by `--mult` until the mean absolute residual exceeds `--tol`, and returns the score there. It writes a plot
  to the working directory and optionally a thresholded map. It gives a threshold, not peaks: apply it with
  `pytom_extract_candidates.py -c <thr>`, or filter existing picks on `rlnLCCmax >= thr`.
  Tested on the 70S bin4 re-pick (52 tomograms, 10 with validated new picks); no better than pytom's automatic
  cut-off:
  - The default `--tol 0.01` fits the background plateau of pytom maps (every voxel is a maximum over all rotations,
    ~0.03-0.08): thr 0.03-0.13, below pytom's ~0.10-0.16 in all 52 tomograms. It also needs ~100 GB RAM per bin4
    map (`np.polyfit` on ~5e8 voxels; 32 GB was OOM-killed).
  - Lower tol raises the threshold, until a tomogram-specific tol where it falls to the noise floor (0.005 in some
    tomograms, > 0.01 in others), so no single tol works for all. At tol <= 0.002 the first fit already fails and thr
    = the 1,001st voxel.
  - Where it is stricter than pytom, it drops validated new 70S about as fast as 50S hits (tol 0.004: 55% vs 32% kept,
    and only 88% of the re-found 70S). It did not flag the tomograms with doubtful picks.
  Treat it as a cross-check on a tomogram's score distribution, not a replacement for the automatic cut-off.

## Merging and names
- pytom names each pick by the tomogram file stem (`<series>_<tag>`). Warp/Relay match `<series>.tomostar`;
  `merge_picks.py` strips the tag and prefixes like `rec_` (RELION-5 tomograms) and appends `.tomostar`.
- Two species from one sample (70S + free 50S): match both, then drop subunit picks within ~50 A of a full-particle
  pick (`--exclude-near`). Our 50S set lost ~7% (377 of ~5.2k) to that overlap after refinement.

## Pilot data point (bin4 vs bin8, 3 tomograms; not a rule)
- New templates (J151 M half-maps, 20 A) vs old (earlier RELION maps) at bin8: 70S recall of the current cleaned set
  80-99%, 50S 41-80%; bin4 (5.7 A) added few 70S picks beyond bin8 (e.g. 407 vs 375 union in the sparse tomogram) and
  50S recall fell further (0.31). For ribosomes at this data quality bin8 was the better cost/benefit; re-test when
  the target is smaller.
- Runtime: bin8 ~10 min/task (16 GB), bin4 ~38 min/task on H100 with `--volume-split 2 2 1`, ~40 GB RSS.

## Running
- One GPU per task; array `%N` caps concurrency. A finished `_job.json` makes the task skip matching (resume after
  timeouts); extraction re-runs, so a cut-off change is a cheap resubmission.
- `pytom_match_template.py --help` can crash on a CPU node (GPU library import): not an install problem.
- Scores/angles volumes are full-tomogram size (GBs at bin4): keep RESULTSDIR on scratch and delete
  `_scores.mrc`/`_angles.mrc` once extraction is final if space is tight.
