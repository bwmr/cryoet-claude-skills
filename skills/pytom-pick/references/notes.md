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
