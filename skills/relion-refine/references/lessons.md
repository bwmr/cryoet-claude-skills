# Lessons behind the rules

Each item: the rule, what you see when it is broken, and how to check. Numbers are illustrative; dataset-specific
detail is in `worked-example-empiar10499.md`.

## Export
- **Coordinate units.** M species coordinates are Angstrom (`--coords_angpix 1`); RELION/tomoDRGN STARs are in
  their own pixel size; tomogram picks in the tomogram's pixel size. A wrong value shifts or scales every particle.
  Check: max coordinate x coords_angpix should match the tomogram extent in A. In the OUTPUT STAR coordinates are in
  export pixels (`_rlnImagePixelSize`): Angstrom = coord x export pixel. Using the tilt-series pixel silently turns a
  "20 A" duplicate audit into a ~30 A one.
- **Premultiplication.** RELION wants premultiplied series (default; `_rlnCtfDataAreCtfPremultiplied 1`). tomoDRGN
  wants `--dont_premultiply` (flag 0) - that is the tomodrgn-run skill.
- **`--ctf_intact_first_peak` on premultiplied 2D stacks squares the damping.** Special case of WarpTools 2D particle
  series (premultiplied by default), and equally of RELION's own `relion_tomo_subtomo --stack2d` (premultiplied unless
  `--no_ctf`). For 2D stacks RELION 5 sets the CTF to 1 below its first peak and then squares it for premultiplied
  data, while the images carry the full CTF^2 (`ml_optimiser.cpp`; the developers' "TODO: ignore CTF until first peak
  of premultiplied CTF?"). Maps made with the flag keep the low frequencies scaled by <CTF^2>; without premultiplying,
  by <|CTF|> (the flag's normal design). 3D pseudo-subtomograms read the CTF from the stored volume: the flag has no
  effect there - so a recipe that used it on pseudo-subtomograms (TomoGuide) does not carry over to 2D stacks.
  Measured (582 70S, bin4, defocus ~5.8 um, first peak ~43 A; same particles backprojected with / without the flag,
  amplitude ratio per shell vs the prediction from their own defoci):
  | shell | premultiplied (Warp default) | mean CTF^2 | not premultiplied (`--dont_premultiply`) | mean abs(CTF) |
  |---|---|---|---|---|
  | 500-200 A | 0.012 | 0.011 | 0.111 | 0.104 |
  | 200-100 A | 0.050 | 0.057 | 0.231 | 0.228 |
  | 70-50 A | 0.51 | 0.58 | 0.84 | 0.75 |
  Symptom: an edge-enhanced map (bright rims, grey interior), and any comparison with `--ctf` maps (supervised
  classification references, masks from it, FSC against another map) skewed below ~50 A. Rule: with premultiplied 2D
  stacks leave `--ctf_intact_first_peak` off (Relay: IgnoreCtfUntilFirstPeak = false).
- **Empty optimisation set.** Some WarpTools 2.x builds write `_rlnTomoParticlesFile` empty and image paths relative
  to `metadata/`, while RELION resolves them against its cwd. Symptom: RELION cannot find particles or images. Always
  write your own optimisation set with absolute paths (`make_optset.py`); leave Warp's as-is.
- **Same pixel size, different set = clobber.** Stack names embed the pixel size and an index; a second export at
  the same pixel size into the same `particleseries/` overwrites by index and corrupts the older STAR without any
  error. Use `--output_processing` (`OUTPROC`).
- **Queue-dir lock.** An earlier export's manager can stay resident and keep the default `tasks/` lock ("Another
  manager is already using queue dir"): use a job-unique `--task_dir` (the script does).
- **GPU OOM in disguise.** Exporting inside another GPU job's allocation fails with cuFFT `CUFFT_ALLOC_FAILED`.
- **Contaminated geometry.** M/MCore runs on another species leave refined Cs and odd Zernikes in the XMLs. Symptom:
  `make_optset.py` warns that Cs varies between optics groups or differs from nominal. Export from an isolated copy
  with Cs reset and odd Zernikes zeroed (`scripts/_lib/reset_ctf_cs.py`); keep defocus, warp and alignment.
- **Stale per-particle optics columns** ride along from older exports (e.g. `_rlnImageSize 100` on a box-192 set).
  RELION ignores them; tomoDRGN reads the particle copy first. `make_optset.py` warns.
- **Deselected tilts count as missing.** With a reduced tilt set, `--max_missing_tilts` must allow for the
  deselected tilts too, or whole series vanish from the export. Set it from the number of disabled tilts per series.
- **`--max_missing_tilts` drops edge particles** when the geometry changes (e.g. after an alignment swap a few
  dozen out of tens of thousands): real, not a bug - report the count.
- `--input_data` lists must be on shared storage; a compute node cannot see the login node's /tmp.

## Layout and resources
- 1 leader + 1 follower per GPU, odd total (gold-standard splits followers between halves). Many followers with few
  threads each (e.g. 12 ranks x 4 threads) was much slower despite 100% GPU utilisation.
- A node that aborts a rank twice (CUDA error 700, "Aborted") can then deadlock MPI and hold the GPUs for hours.
  Exclude that node; the same job usually finishes on 2 GPUs / 3 ranks elsewhere.
- VRAM: a box ~200 particle-series refine can fill an 80 GB GPU. Check `nvidia-smi` memory early in iteration 1
  before choosing finer sampling or larger `--pool`.
- Preread RAM ~= one float copy x (workers + 2) + working set (measure per-process RSS; `sstat` counts page cache).
  Scratch staging runs at the node disk's speed (~10 min per 100 GB on local NVMe/xfs) regardless of MPI layout. A
  network scratch mount, or a small /tmp, is worse than reading in place.
- Watch GPU power, not utilisation: low power at 0% = staging or stalled; high power at 100% = real compute.
- `--mem=0` means "the site default" on many Slurm setups, which may be far below the node's RAM: always explicit.

## Reference, sampling, mask
- **Greyscale.** An EMDB map can be orders of magnitude too faint relative to the particles. Symptoms: flat
  posteriors (median significant samples in the thousands, MaxValueProb ~0), iteration-0 SSNR orders of magnitude
  low, "Estimated accuracy angles" of ~30 deg at iteration 1 (healthy: a few deg), an ETA of days for iteration 1.
  `--firstiter_cc` fixes it; `--scale` alone cannot (group scales only update after iteration 1). It is NOT caused by
  scratch/preread, mpirun/srun, particle count or box size - do not tune those first.
- **`--firstiter_cc` hides a bad reference in iteration 1.** CC mode makes hard assignments: every particle shows 1
  significant sample and MaxValueProb 1.0 whatever the reference, even a wrong-frame map. Diagnose greyscale and
  hand WITHOUT the flag (bench_iter1 arms); a healthy own-data reference gives single-digit median samples and
  MaxValueProb ~0.3.
- **Hand.** Seeding with the wrong-hand map converges to the wrong hand and stalls far worse than the data allow
  (several-fold worse resolution). The defocus-hand check of the tilt series does not test the reference. Check
  BEFORE the first full refinement (SKILL.md step 5): bench both hands without `--firstiter_cc`; if both are flat
  (greyscale), iteration 1 cannot separate them - bench both WITH `--firstiter_cc --scale` for 3 iterations and compare
  resolution/posteriors, or correlate a reference-free map (`--skip_align` from independent poses, or de novo) with
  both hands. Record the choice in the project's decisions. For a final map, fit map and Z-flip against the public map.
- **A consensus map from the same particles is not an independent reference.** It shares their noise and poses, so
  agreement with it is only meaningful up to its own (FSC) resolution; use a map from other particles or a model.
- **Sampling.** `--healpix_order 2` (15 deg) global start; `--auto_local_healpix_order 3` for coarse/quick runs.
  Keeping a finer stage global multiplies cost ~8x per halving of the step - watch the log's OrientationalSampling.
  Offsets are in EXPORT pixels.
- **`--sigma_ang` priors the INPUT angles from the first iteration** (+-3 sigma), so with picker or template-matching angles
  every refinement stays local around them. If a finer re-export leaves the FSC unchanged, refine once without it (global
  search): poses that still move < ~1 deg median with the same FSC curve mean the poses were right and the data is the
  limit. Without a prior, keep the 1.875 deg step local (`--auto_local_healpix_order 4`): global there costs hours/iteration.
- **Same physical box = same Fourier shells.** An identical number after re-exporting finer (same box in A) means the
  earlier value was already the real limit, not that the re-export failed: the curves agree shell by shell to the old
  Nyquist and the new one keeps some correlation beyond it (zero beyond it = upsampled images from binned averages).
- **Flat FSC tail.** With the FSC hovering around 0.1-0.15 over 1-2 A, the refine's final resolution and the post-process
  0.143 crossing can differ by ~1 A on the same mask: report the post-process number and say the tail is flat.
- **`--solvent_correct_fsc`.** A solvent mask alone does not drive sampling: without the flag RELION refines against
  the unmasked FSC (often half the masked resolution). It is honoured on `--continue` (switch-on only).
  `refine_status.py` notes it when the optimiser has a mask but the flag is off.
- **Mask size by VOLUME.** A sphere "slightly larger than the subunit" can enclose 4x the molecule; the refine then
  runs for days without converging, angle changes oscillating (healthy runs collapse to ~1-2 deg).
- **Mask resampling.** Fourier rescaling rings (values slightly < 0 and > 1) make `relion_postprocess` abort, while
  the header min/max still look fine. Clamp from the array (`prep_reference.py` does).
- **Pixel size.** RELION writes rounded pixel sizes into half-map headers (e.g. 2.2526 for 2.25): take `--angpix`
  from the optics table.
- `--norm` is a silent no-op for particle series (`_rlnDoCorrectNorm 0`); only `--scale` is live.

## Initial models
- `relion_refine` single process (NOT `_mpi`: it stalls at the end of iteration 1 on the MPI barrier) with `--grad
  --denovo_3dref --iter 100 --auto_sampling --oversampling 1 --pad 1 --pool 10 --tau2_fudge 4 --healpix_order 1`; no
  `--norm`/`--scale`.

## Measuring and comparing
- **fscrand_hi** = max |phase-randomised masked FSC| finer than 12 A must be <= 0.05. Tightening a mask always raises
  it; an eroded mask can report a resolution 1-2 A better than the truth at fscrand_hi ~0.5. Dilate until every arm
  passes, then compare all arms on ONE mask.
- **Never compare a RELION FSC to M's own FSC**: M grows the mask (~1.5x GlobalRes) before its FSC; on identical
  poses that alone moves the number by ~1 A. Re-measure M half-maps on the RELION mask with
  `postprocess.sbatch HALF1=.. HALF2=..`.
- **Rescale a mask by pixel size before padding** it into a bigger box; padding alone shrinks it in Angstrom and
  gives a fake high resolution (with fscrand_hi far above 0.05).
- **A local-only refinement keeps the frame of its PRIORS, not of the reference.** Refine3D with `--sigma_ang`
  (local searches from the first iteration) on particles whose poses come from another frame (template matching,
  another refinement) reconstructs in that frame: seen 8.8 deg / 4.4 A off the reference's frame, carried unchanged
  through M. Symptom: the map looks right and its own FSC is fine, but the cross-FSC against an external guard in the
  old frame is ~0 (0.08 at 20 A instead of ~0.8) and a fixed mask from the old frame sits off the density. Fix before
  measuring: one rigid fit (rotation + shift) of the half-map average onto the old-frame map, applied to both halves
  (the re-pick project's `frame_fit/fit_into_frame.py`); prevent it with a first global iteration (no `--sigma_ang`)
  or by re-expressing the priors in the reference frame.
- **Cross-half duplicates** (re-picks within ~20 A in opposite halves) correlate the half-maps directly; a few
  hundred pairs in tens of thousands can make a ~7 A map read ~5 A. fscrand_hi cannot see it; the FSC plateaus at
  0.10-0.14 toward Nyquist instead of decaying. Audit before every refinement; it cannot be undone after.
- **The scheduler's exit code is not the verdict**: RELION often aborts in MPI teardown AFTER
  `RELION_JOB_EXIT_SUCCESS` (exit 134/139; it has hung for a day). The marker plus complete outputs is the truth.
- **Selection by `_rlnMaxValueProbDistribution`**: rank within each half against that half's own reference so halves
  stay independent; re-refine the subset with a full search.
- `relion_tomo_reconstruct_particle` cannot reconstruct WarpTools particle series (all-zero maps from the dummy tilt
  series); `relion_reconstruct` cannot either. Only `relion_refine` and MCore can.

## Shell traps in job scripts
- `x=$(ls glob | wc -l)` under `set -eo pipefail` kills the job on an empty directory: use `find`.
- `grep` that legitimately matches nothing under `pipefail` exits 1: wrap as `{ grep ... || true; }`.
- `set -u` breaks `conda activate` and many env scripts: `export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}"` first.
- `while pgrep -f 'foo.py'` matches its own shell forever: `pgrep -f '[f]oo\.py'`.
- Relative STAR paths resolve against the job's cwd: submit with `--chdir`, or use the `_abspath` files.
- `srun` inside a batch job (Slurm >= 22.05) does not inherit `--cpus-per-task`: export `SRUN_CPUS_PER_TASK`
  (refine3d.sbatch does). `srun -n N` with N above the allocation's `--ntasks` is refused.
