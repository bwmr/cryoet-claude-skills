# 3D classification (particle series)

`scripts/class3d.sbatch` runs both kinds; Relay: "3D classification" jobs (`DoAlignment`), selection with the MCP tool
`select_3d_classes` (`relay.md`). Recipe after TomoGuide (Engel lab, RELION 5 tomo), with our own numbers.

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
   `--strict_highres_exp` = the binned Nyquist (2 x export pixel: no overfitting on noise), `--ini_high` 40-50 A.
   TomoGuide adds `--ctf_intact_first_peak` in the first coarse round; on 3D pseudo-subtomograms it has no effect, on
   premultiplied 2D stacks (WarpTools default) it damps the low frequencies by <CTF^2> (lessons "ctf_intact_first_peak"):
   leave it off for Warp particle series. Cheaper than Refine3D (no half-set machinery); not gold-standard,
   so its resolution is only a guide. Watch `_rlnCurrentResolution` per iteration and take the iteration where it
   stops improving (and the map looks better, not only the number).
3. **Classification without alignment** (`ALIGN=0`, CPU): input = the chosen iteration's `run_itNNN_data.star` (poses)
   and its map as reference, `--ini_high` slightly above the resolution reached, K 4-6, a mask around the particle (or
   around the region expected to differ). **T sweep**: separate jobs at T = 0.5, 1, 2, 4 (higher T = more, finer
   classes, more noise fitting). 25 iterations; converged when `_rlnChangesOptimalClasses` flattens near 0 (often
   ~iteration 20). Read class sizes + resolutions with `relion_star_printtable run_itNNN_model.star
   data_model_classes rlnClassDistribution rlnEstimatedResolution`, then LOOK at the classes (ChimeraX, same level).
   **Failure signature** (seen at bin4, box 96, 41-tilt 2D stacks, 5.6k 70S re-picks): all K classes ~1/K, sizes frozen
   from iteration 2, `_rlnMaxValueProbDistribution` = 1.0 for every particle, class maps more different the higher T
   (CC 0.91 at T 0.5 -> 0.52 at T 4) = random splits fitted to noise. Check it by cross-tabulating classes against
   anything known (pick category, TM score, tomogram): equal mixes in every class = nothing separated. Then use the
   subset test below instead of reading the class maps.
4. **Select** classes (Relay: `select_3d_classes`; direct: filter `run_itNNN_data.star` on `_rlnClassNumber`), keeping
   generously at bin4. Re-refine the subset with Refine3D (gold-standard), then judge on ONE mask.

## Supervised classification (one reference per class)
Seeding classes with known maps (e.g. 70S / 50S / junk) only works when every reference is made the SAME way: same
reconstruction recipe, same CTF handling, similar particle count, same frame. Check the amplitudes in a few resolution
bands (inside the mask) before queuing; they should agree within tens of percent below ~30 A. Failure seen here:
70S ref = a K=1 alignment map made with `--ctf_intact_first_peak` (30-200x less amplitude below 30 A than `--ctf`
backprojections; looks edge-enhanced, bright rims around a grey interior), 50S/junk refs = `--ctf` backprojections,
classification also with `--ctf_intact_first_peak` -> class 1 took 100% from iteration 1, the other classes emptied
and stayed dead (an empty class reconstructs to zero). `--firstiter_cc` does not rescue it (it removes scale, not
spectral shape). Fix: all refs as backprojections with one recipe (for the main species, a random size-matched
subset of good picks), `--ctf_intact_first_peak` off. Read the class sizes after iteration 1-2 and abort if one class
takes everything.

A class seeded with a species that is rare in the set (here 50S, after the picks on known 50S were removed) drifts
into the main species within ~5-20 iterations (CC 0.99 with the 70S ref): read its map, not its label. Data point
(19.6k 70S re-picks, bin4 box 96, refs 70S / 50S / junk all `--ctf` backprojections, local +/-10 deg, T 4, 20 it):
premultiplied stacks with `--ctf_intact_first_peak` off -> junk class empty, everything in class 1 by iteration 10
(removed nothing); the same picks exported `--dont_premultiply` (Relay Beam) with the flag ON -> junk class 14%:
94% of a tomogram known to be junk, 3% of the previously refined picks, ~1/3 of the new picks. Only one pair of runs
(two things changed), so treat it as a hint, not a rule.
**Validate a junk class** before dropping it: backproject the new picks it took vs those it left (aligned poses,
size-matched kept controls; "Are new picks real?" below). Here: left = CC 0.989 (floor 0.994), contrast above the
controls; taken = CC 0.79 (floor 0.99), half the contrast -> ~half junk, so dropping it trades ~1,000 real particles
for ~1,000-1,300 junk. Group-level validation alone had missed that junk share (it averaged over it).

## Masks for classification/refinement
Create from a good class map low-passed a little coarser than its resolution (e.g. 25 A at ~20 A), binarise at a LOW
threshold (all low-resolution features inside), extend ~3 px, soft edge; check the enclosed volume (SKILL.md: masks
by volume, fscrand_hi). For a bin1 mask, smooth the bin1 map (Gaussian) before choosing the threshold.

## Test the benefit with a same-pose control
A subset that keeps RELION poses compared against the full set with M-refined poses mixes two effects. Our test
(70S ribosomes, 14,879 particles, 2.832 A/px): no-align K=5 T=4 on the RELION consensus poses, 25 iterations, 4.1 h on
CPU (5 MPI x 4 threads) -> classes 51/26/14/5/4%; three were real states (P-tRNA only; + A-site/factor; + E-site/L1,
head swivel), two (9%) junk-like. In M, all-particles-with-RELION-poses 7.96 A vs classes 1-3 (91%) 7.92 A vs class 3
alone (51%) 8.32 A -> dropping junk gained 0.04 A; states were not the global limit at 7-8 A. Pattern: add the
subset AND an "all particles, same poses" control species/run, compare those two only.

## Are new picks real? Subset backprojection with size-matched controls
Works where unsupervised classification fails, and answers the re-pick question directly. After the K=1 alignment,
split its `run_itNNN_data.star` by category (new picks on nothing / new picks on another species / picks that
match the current set) and draw 3 random size-matched subsets of the matched picks as controls. Backproject each
with its aligned poses: `relion_refine_mpi --ios <subset opt set> --ref <K=1 map> --K 1 --iter 1 --skip_align`
(minutes on CPU; `relion_reconstruct` does not read tomo optimisation sets). Low-pass ~25 A, normalise in the
mask, compare: CC with each control (controls among themselves = the noise floor), and density in the parts that
tell the species apart. Example (70S re-picks, 10 tomograms, bin4, 25 A): controls CC 0.972 with each other, 30S/50S
lobe ratio 0.64-0.69. Picks on nothing (582): CC 0.96, ratio 0.64 -> real 70S, +13%. Picks on current 50S (562):
CC 0.83, ratio 0.08 -> 50S subunits hit by the 70S template; no 30S grew from the 70S reference, so the alignment
did not create one (reference-bias control). Scripts: the re-pick project's `subset_recon/{make_subsets,compare}.py`.

## Postprocess at low resolution
`--auto_bfac` needs a Guinier range: it is unreliable worse than ~6 A. Use a fixed B (`ADHOC_BFAC`, e.g. -75 near
10 A; TomoGuide used -200 at bin4 Nyquist ~15 A) and say which B was used; the FSC does not depend on it.
