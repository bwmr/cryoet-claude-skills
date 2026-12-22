# 3D classification (particle series)

`scripts/class3d.sbatch` runs both kinds (under EXECUTION_BACKEND=relay see `relay.md` for the job-type equivalents).
Recipe after TomoGuide (Engel lab, RELION 5 tomo).

## When
- **Cleaning picks** (template matching over-picks: membranes, ice, other complexes) - right after the first coarse
  export, before spending GPU-hours on refinement at finer pixels.
- **States / sub-populations** (e.g. ribosome tRNA/factor states, membrane-bound vs free) - on a refined set.
- Not as a default resolution step: test the benefit (below). Generous at bin4, strict at bin2; do not classify at
  bin1 unless the feature only shows there.

## Recipe
1. **Initial average from the picker's poses** (no alignment): a 1-iteration `--skip_align` bench arm (`bench_iter1.sbatch`,
   SKILL.md step 5c) - it should already look like the target when the picks carry template-matching angles. If not:
   de novo model (lessons "Initial models").
2. **Fast alignment = Class3D K=1, local searches** (`ALIGN=1 K=1`): `--sigma_ang 3 --healpix_order 3`, offsets
   range 2 / step 1 export px (TM centred them), `--particle_diameter` ~90% of the box in A, on GPU MPI ranks = GPUs
   + 1 (exclusive-process GPUs: 3 ranks on 1 GPU die with "CUDA-capable device(s) is/are busy or unavailable"),
   `--strict_highres_exp` = the binned Nyquist (2 x export pixel: no overfitting on noise), `--ctf_intact_first_peak`
   in the first coarse round, `--ini_high` 40-50 A. Cheaper than Refine3D (no half-set machinery); not gold-standard,
   so its resolution is only a guide. Watch `_rlnCurrentResolution` per iteration and take the iteration where it
   stops improving (and the map looks better, not only the number).
3. **Classification without alignment** (`ALIGN=0`, CPU): input = the chosen iteration's `run_itNNN_data.star` (poses)
   and its map as reference, `--ini_high` slightly above the resolution reached, K 4-6, a mask around the particle (or
   around the region expected to differ). **T sweep**: separate jobs at T = 0.5, 1, 2, 4 (higher T = more, finer
   classes, more noise fitting). 25 iterations; converged when `_rlnChangesOptimalClasses` flattens near 0 (often
   ~iteration 20). Read class sizes + resolutions with `relion_star_printtable run_itNNN_model.star
   data_model_classes rlnClassDistribution rlnEstimatedResolution`, then LOOK at the classes (ChimeraX, same level).
   **Failure signature** (typical of small, low-resolution, over-picked sets at bin4): all K classes ~1/K, sizes frozen
   from iteration 2, `_rlnMaxValueProbDistribution` = 1.0 for every particle, class maps more different the higher T
   = random splits fitted to noise. Check it by cross-tabulating classes against
   anything known (pick category, TM score, tomogram): equal mixes in every class = nothing separated. Then use the
   subset test below instead of reading the class maps.
4. **Select** classes (filter `run_itNNN_data.star` on `_rlnClassNumber`), keeping
   generously at bin4. Re-refine the subset with Refine3D (gold-standard), then judge on ONE mask.

## Masks for classification/refinement
Create from a good class map low-passed a little coarser than its resolution (e.g. 25 A at ~20 A), binarise at a LOW
threshold (all low-resolution features inside), extend ~3 px, soft edge; check the enclosed volume (SKILL.md: masks
by volume, fscrand_hi). For a bin1 mask, smooth the bin1 map (Gaussian) before choosing the threshold.

## Test the benefit with a same-pose control
A subset that keeps RELION poses compared against the full set with M-refined poses mixes two effects. Run the
no-align classification (K ~5, high T) on the consensus poses, then check which classes are real states and which are
junk-like. Add the subset AND an "all particles, same poses" control species/run to M and compare those two only.
Illustration (ribosome-like, large compact high-contrast complex): dropping junk classes gave a small gain, and the
states were not the global resolution limit at 7-8 A; do not expect more on other targets without testing.

## Are new picks real? Subset backprojection with size-matched controls
Works where unsupervised classification fails, and answers the "is the pick the right species" question directly. After
the K=1 alignment, split its `run_itNNN_data.star` by category (e.g. new picks on nothing / new picks on another
species / picks that match the current set) and draw 3 random size-matched subsets of the matched picks as controls.
Backproject each with its aligned poses: `relion_refine_mpi --ios <subset opt set> --ref <K=1 map> --K 1 --iter 1
--skip_align` (minutes on CPU; `relion_reconstruct` does not read tomo optimisation sets). Low-pass ~25 A, normalise in
the mask, compare: CC with each control (controls among themselves = the noise floor), and density in the parts that
tell the species apart. Target-specific example (ribosomes picked with a 70S template): compare the 30S-lobe to
50S-lobe density ratio with the controls'. A candidate set matching the controls (CC and ratio) is real 70S; a lower
CC with a ratio near 0 means 50S subunits hit by the 70S template. Check that no 30S density grew from the
reference (reference-bias control).

## Postprocess at low resolution
`--auto_bfac` needs a Guinier range: it is unreliable worse than ~6 A. Use a fixed B (`ADHOC_BFAC`, e.g. about -75 near
10 A, more negative at coarser resolution) and say which B was used; the FSC does not depend on it.
