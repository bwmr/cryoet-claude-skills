# m-refine through Relay (EXECUTION_BACKEND=relay)

Use this file INSTEAD of SKILL.md "Setup check", procedure steps 3-8 as scripts (`create_population.sbatch`,
`mcore_round.sbatch`, env files, `cryoet_submit`) and "Monitoring". Keep the questions to ask, "General rules" and
`references/recipe.md`: they describe M, not the launcher. Relay's MCP tools are `mcp__<RELAY_MCP_SERVER>__*`; the loop
mechanics (create -> configure -> connect -> read back -> confirm -> queue, no polling, queue by job type, never touch
jobs you did not create) are warptools-preprocess `references/relay.md` sections 0-3. Facts below were read in Relay's
source (`Refund/Jobs/M/*`); items marked UNTESTED have not run on a real Relay job yet.

## 0. What Relay changes about M (read first)

- **Isolation is built in.** Every job that takes a `Population` (Create data source, Create species, M refinement,
  Estimate weights, Modify species) deep-copies the upstream job directory into its own and rewrites the `.population`
  paths; MCore/EstimateWeights then change only that copy. The upstream job is never modified. So: no private XML copy,
  no snapshots, no lock, no clone-before-testing - a test or a swap is a BRANCH (a second job on the same upstream
  output). Revert = continue from the earlier job. Cost: each round duplicates the population on disk (XMLs, species
  half-maps, `refinement_temp/`, which Estimate weights needs; current Relay no longer copies `tasks/` and `logs/`);
  budget a few GB per round and say so.
- **One M refinement job = one MCore invocation = one round.** The job chain is the round history; label jobs (alias)
  `it0`, `r1`, ... A re-run of a job wipes it and re-copies from upstream (a clean redo of that round only).
- **No REST port, no device list.** Relay always passes `--port 0` (REST server off: no collisions) and no
  `--devicelist`; MCore uses every GPU the job can see. On a Managed queue Relay sets `CUDA_VISIBLE_DEVICES` to the
  reserved GPUs, so `NGpus` is the GPU count. `PerDevice` (default 1) = workers per GPU.
- **Read every M refinement back with `get_job` right before `queue_job`**, including after `clone_job`. Relay builds
  before 2026-12-03 did not save `RefineVolumeWarp`, `RefineTiltMovies`, `RefineDoming`, `CtfZernike2`, `CtfZernike4`
  (lost on clone/restart, grids kept); on such a build set them again after every clone. Seen again on 2026-12-08 (`RefineVolumeWarp` true -> false on
  clone): treat every boolean as unreliable after `clone_job` and set the term toggles explicitly in `configure_job`. Record each round's toggles
  and grids in the project record either way.
- **Queues by expected runtime.** Relay queues are usually named by their time limit; pick the shortest one that fits
  (Create mask / species / data source, Import particle positions, Estimate weights, M it0 and geometry rounds of a
  few 10k particles typically fit 1 h; look up earlier jobs' runtimes, e.g. `sacct` job name `relay-<jobId>`). Long
  queues start much later.
- **Re-running a parent does not need the children reset.** Queued (Waiting) children pick up the parent's new
  outputs when it finishes; leave them queued (never abort/clear them just because a parent failed or is re-run).
  `clear_job` is refused while any dependent is queued, and a Waiting job cannot be rewired or reconfigured.
- **`delete_job` removes the job directory and does NOT check dependents:** deleting a parent silently
  disconnects its children (seen 2026-12-14). Before a cleanup, walk `get_job` outputs and delete leaves first;
  never delete a job whose descendants are kept. Save the job notes to a file first; they go with the job.
- **Label branches and fixes.** When several parallel branches are queued for an A/B test, or a job replaces a wrong
  one, set an alias and a short note on each (`update_job_info`: what it varies, e.g. "3x3 imagegrid, volwarp 6x8";
  the result once measured) instead of the default "Clone of J..". Notes replace existing text: read them first and
  append. Leave ordinary single-line jobs alone. Without `update_job_info`, give the user a table to paste.
- **No Cs reset.** Create data source copies the tilt-series XMLs verbatim. For XMLs that an earlier M run refined,
  make the reset copy first (step 1).
- **Species from RELION only.** Create species always uses `--particles_relion`; `--particles_m` (keeping M's pose
  trajectories for a new species) is not available. Get species exports M's table with the FIRST temporal sample only.
  A new pixel size or particle set from an M population therefore loses the trajectories in Relay: say so, and offer
  the direct backend for that swap.
- **Tilt movies write OUTSIDE the isolation.** `RefineTiltMovies` re-exports every tilt's average (+ even/odd) and
  movie XML (`TiltSeries.MPARefinement.cs` `tiltMovie.ExportMovie`) into the Motion & CTF job's folder (`relay/<J>/average`,
  `relay/<J>/*.xml`), which every downstream job reads; the population copy does not cover it. In one live run this
  replaced 2,037 of 2,080 averages with bin-2 copies carrying the tilt-movie motion: a later it0 lost 0.4 A, and the
  one series left half-done (mixed average sizes) stalled every M job at "Loading tilt series and masks...". M also
  opens the frames at `<TiltSeries DataDirectory>/<MoviePath>` (the Motion & CTF folder), not at the movie XML's
  `DataDirectory`. Before a tilt-movie round, back up `average/` (+ even/odd) and the movie XMLs, and run it only when
  you can afford to restore them; otherwise skip tilt movies (they did not help in the live run: 7.12 -> 7.20 A, guard
  fell). To restore: re-run the Motion & CTF command into a scratch processing folder (it reproduced the surviving
  originals byte-for-byte), compare with any untouched originals, then move the files in. A `--strict` fs_motion run
  reports FAILED if the frames folder holds `*_gain.tiff` files; check that the failures are only those.
  Second dataset (dense, ~300 particles/TS, 70S + 50S species, after geometry + per-tilt defocus): tilt movies again
  worse on both species (5.83 -> 5.88 A and 6.88 -> 6.93 A, external guard fell by up to 0.05 at 6.5 A). The rewritten
  averages were half-size but kept the full-resolution pixel size in the MRC header. If the Motion & CTF folder holds
  no raw frames (frames imported from elsewhere), M needs them there: symlink each `<movie>.tiff` into it before the
  round, remove the links after. Simpler restore than re-running Motion & CTF: an `rsync -a` copy of `average/*.mrc`,
  `*_motion.json` and the movie XMLs taken right before the round (~100 GB for 2,262 K3 tilts without even/odd),
  copied back and checked by name + size (XMLs byte-identical). Tilt movies have not helped on any dataset so far: offer them only on request.
- **Half-maps cannot come back into Relay** (Import map takes one map): measure M's half-maps with the read-only
  helpers (section 3) and the relion-refine direct `postprocess.sbatch`, never with a Relay Post-processing job.

## 1. The chain

| step | Relay job (typeName) | runs | queue | key fields / ports |
|---|---|---|---|---|
| population | Create population | in-process, writes an empty `.population` | light | `PopulationName`; no inputs |
| data source | Create data source | `MTools create_source` | heavy (CPU) | in `Population` + `TiltSeries` (ONE tilt-series job: the one the RELION particles were extracted from); `DataSourceName`. Chain one per tilt-series job; MTools refuses a series already in the population |
| species | Create species | `MTools create_species` | heavy (1 GPU) | in `Population`, `Map` = Refine 3D `Reference` (unfil half-maps), `Mask` = Import mask of the BINARY mask, `Particles` = Refine 3D `Particles` (`run_data.star`); `SpeciesName` (new), `DiameterAngst` (int), `Symmetry`, `AngPixResample`, `Lowpass`, `UseDenoiser` (true), `TemporalSamples` (Relay default 2: set 1 or 3 deliberately), `IgnoreUnmatched` false |
| round | M refinement | `MCore` | heavy (GPU) | in/out `Population`; fields below |
| weights | Estimate weights | `EstimateWeights` | heavy (1 GPU) | directly after an M refinement (it reads that job's `refinement_temp/<source>/*_fsc.mrc`); `EstimationMode` Regular (`ResolveTilts` = `--resolve_frames`, `ResolveItems` = `--resolve_items`, at least one true: Relay refuses neither) / Spatial / Reset. `--source` names one source, but EstimateWeights fits every source in the population |
| species edit | Modify species | in-process | light | `SpeciesId`; symmetry, header pixel size (no resampling), diameter, denoiser; optional `Mask` input replaces the species mask |
| back to RELION | Get tilt series | in-process: **Local queue only** | light | in `Population` + the original `TiltSeries` (a Tomogram selection subset works); `DataSourceId` = INDEX of the data source in the population (0 for the first/only one), NOT the Create data source job id (out of range -> ArgumentOutOfRangeException) -> a tilt-series set with M's refined XMLs (check: GridMovement/GridVolumeWarp sizes = the M round's) for relion-refine's Extract or Reconstruct tomograms. On a cluster queue Relay writes an EMPTY submit.sh: the job "Finishes" with no output and a downstream Reconstruct tomograms "succeeds" on 0 files |
| species out | Get species | in-process | light | `SpeciesId` -> `Map` (filtered average + halves) and `Particles` (A, first temporal sample) |

M refinement fields -> MCore flags (Relay names on the left; same meaning as recipe.md):
`Iterations` `--iter` (0 = reconstruct only; recipe default 3) - `FirstIterationFraction` - `NParticles`
`--min_particles` (Relay default 1: set the recipe's value) - `WeightThreshold` - `RefineImageWarp` + `RefineImageWarpGrid`
`[W,H]` -> `--refine_imagewarp WxH` - `RefineStageAngles` - `RefineVolumeWarp` + `RefineVolumeWarpGrid` `[X,Y,Z,T]` -
`RefinePoses` `--refine_particles` - `RefineTiltMovies` - `RefineMag` - `CtfDefocus` (+ `CtfDefocusExhaustive`) -
`CtfMinResolution` (8) - `CtfZernike3`/`5`/`2`/`4` - `CtfCs` (avoid, recipe.md) - `NGpus`, `PerDevice`, `MemoryPerWorker`
(GB per worker), `CTFBatch`, `UseHostMemory`. Leave `UseWorkerPool` off unless the user asks. Grids are JSON lists.

## 2. Procedure

1. **Seed.** From the relion-refine record: the Refine 3D job (its `Particles` and `Reference` ports), the soft mask, the
   Post-processing job's `postprocess.mrc`, the tilt-series job(s) its Extract jobs used, the export pixel size. Read-only
   check for a previous M run in those XMLs:
   `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/_lib/reset_ctf_cs.py" <tilt-series job dir>/*.xml --cs_mm <nominal Cs> --zero_zernike_odd --out_dir <scratch> --dry_run`
   (Import Warp metadata keeps its XMLs in the job directory; for other tilt-series jobs find the `*.xml` folder first;
   `--cs_mm` is required unless `MICROSCOPE_CS_MM` is set). If it reports a fitted Cs / odd Zernikes, write the reset copy
   to a folder OUTSIDE every Relay job directory (without `--dry_run`), bring it in with Import Warp metadata (warptools
   `relay.md`), and use that tilt-series output below. Never edit XMLs inside a job directory.
   - **Movie paths (verified failure).** MTools create_source hashes the RAW first movie of every series at
     `DataDirectory` (XML attribute, if set) + `MoviePath`; M later reads the averages from `average/` next to that path.
     WarpTools extraction never reads raw movies and takes its base from the settings, so XMLs that extract fine can still
     fail in Create data source (`FileNotFoundException ... GetDataHash`). XMLs imported from another project (stale
     `DataDirectory`, relative `../<jobId>/` movie paths) need a prepared copy: a folder per tilt-series set with links to
     the raw movies plus an `average` link to the Motion & CTF job's `average/`, and XML copies whose `MoviePath` lines are
     ABSOLUTE paths into it (Import Warp metadata of those copies). Check every tilt resolves to both files first.
   - **Stored grid sizes.** Read the XMLs' `GridMovementX` / `GridVolumeWarpX` sizes before choosing grids: imported
     XMLs can already carry a non-zero image-warp field, and a different `RefineImageWarpGrid` resamples it (xml_diff
     ERROR). Use the stored size; choose freely only where the stored grid is 1x1.
2. **Binary mask** (outside job dirs), then Import mask with `PixelSize` = the export pixel size:
   `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/make_binary_mask.py" --map <postprocess job dir>/postprocess.mrc --soft-mask <soft mask> --mw-kda <MW> --out <dir>/mask_binary.mrc`.
3. **Population + iter 0.** Create population -> Create data source (one per tilt-series job, chained) -> Create
   species -> M refinement with `Iterations` 0, alias `it0`; build and read back all of them, then queue them together
   (Relay starts each when its inputs are ready). Later rounds are queued one at a time, after judging the previous one. Before queueing the species, check the particle count per
   tilt series (`run_data.star`) against `M_MIN_PTCL_PER_TS` and recommend a schedule (recipe.md "Choosing a schedule").
   **Several species** (e.g. a complex and a subunit from different refinements): set the SAME `AngPixResample` on
   every Create species (usually the finest export pixel) - with mixed pixel sizes MCore rebuilt one species at the
   other's pixel size (lessons.md); `m_status.py` on the it0 population refuses mixed sizes. A particle subset prepared
   outside Relay (e.g. removing particles already in another species, compared in A) comes back through **Import
   particle positions** (in-process, light queue; it copies the STAR with every column, poses and shifts included; the
   path must be one Relay's host can read). Set its `PixelSize` to the coordinates' pixel size
   (`_rlnTomoTiltSeriesPixelSize` for WarpTools exports): without it the job takes the first pixel size it finds in
   the STAR, which can be `_rlnDetectorPixelSize` left over from template matching. ("Import particles" is a
   different job type that may need tools the Relay host lacks.)
   After it0: section 3 checks (transfer, iter-0 measurement). A large gap to the RELION number is a transfer problem:
   stop and look.
4. **Rounds.** Each round = a new M refinement whose `Population` input is the previous round's output (clone the
   previous round job, then `disconnect_jobs` its input and connect the previous round's `Population` output; or create
   it fresh). Set the cumulative toggles of recipe.md, repeat the SAME grid sizes every round, read back, confirm, queue
   on the heavy queue. A round with weights is a chain of three jobs queued together: M refinement -> Estimate weights ->
   M refinement `Iterations` 0 (reconstruct with the new weights); measure both refinements. Before queueing, run the box-128 check (section 3) on the
   upstream job. After each round: section 3 audit + measurement; continue / add a term / stop exactly as in SKILL.md.
5. **Weights.** Estimate weights needs the per-series FSCs that only a refinement pass writes: directly after it0
   (`Iterations` 0) it crashes ("No items with FSC data found"). Put it after a round with `Iterations` >= 1, then an M
   refinement with `Iterations` 0 to reconstruct with the weights. Set `CoresPerWorker` within the queue's CPU count
   (default 16; a request the queue can never satisfy waits forever). Per-tilt weights (`ResolveTilts`) can be worth more
   than a round: seen +0.16 A on top of the first geometry round, closing an it0 gap to RELION of ~1.1 A (RELION estimates
   per-tilt noise, M it0 weights all tilts equally). So a large it0 gap with exact positions (check_transfer) and a high
   cross-FSC to the RELION map is not yet a transfer problem: re-judge it after round 1 + weights. Reset mode undoes the
   weights; continuing from the job before is equivalent.
6. **Branches** (particle-set tests, schedule alternatives): a second job on the same upstream `Population` output.
   Never queue two jobs that must be compared against different upstream states without naming both in the report.
7. **Final.** Measure the chosen round's species half-maps with relion-refine's direct `postprocess.sbatch` (`HALF1`,
   `HALF2` = `<job dir>/species/<sp>/<sp>_half{1,2}.mrc`, `ANGPIX` = species pixel size, `MASK` = the RELION soft mask,
   `OUTDIR` outside every job dir). For a re-export at M's geometry: Get tilt series (that round's `Population` + the
   original tilt-series job) -> relion-refine Extract with `Positions` = a RELION particle set of the same particles.

## 3. Read-only helpers on Relay job directories (write only OUTSIDE job dirs)

`<J>` = `<space root>/<jobId>`; the population file is `<J>/<PopulationName>.population`; the species is in
`<J>/species/<sp>/`; XMLs are in `<J>/sources/<source>/`. Keep one measurement folder per population outside the space
root (e.g. `<project>/m_rounds/<population>/`) for `rounds_measured.csv`.

- **Box-128 / density check before a round** (read-only, no `--save-round`):
  `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/m_status.py" --population <J_prev>/<pop>.population`.
- **Audit what a round changed** (no snapshots needed: the upstream job is the "before"):
  `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/xml_diff.py" --before <J_prev>/sources/<source> --after <J>/sources/<source> --expect <terms>`
  (`--expect none` for it0; there MCore's write of the settings' tomogram thickness into `VolumeDimensionsAngstrom` is
  benign when the settings' `DimensionsZ` is what extraction used). Count "Final score" lines in
  `<J>/refinement_temp/logs/*-refine-*.log` (not `std.out`; none on any series = the box-128 no-op).
- **Measure on the fixed RELION mask + cross-FSC guard**:
  `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/measure_halfmaps.py" --half1 <J>/species/<sp>/<sp>_half1.mrc --half2 <J>/species/<sp>/<sp>_half2.mrc --mask <RELION soft mask> --label "<alias> <sp>" --ref <guard map> --ref-apix <A> [--ref-kind relion --ref-max-res <RELION res>] --csv <m_rounds>/rounds_measured.csv`
  (label the iter-0 row `iter0 <sp>`; same guard map for every row). The GUARD line compares with the LAST row of the
  CSV: with branches, keep one CSV per lineage (or re-measure the parent right before) so a row is never judged against a
  sibling. External guard (preferred: a RELION-map guard flagged a real round-1 gain as FELL at 12 A, the shared-noise
  artefact of SKILL.md): an EMDB map of the same complex, Gaussian-filtered (~2 A sigma), resampled onto the species grid
  and fitted to the it0 map in BOTH hands with ChimeraX (`volume gaussian`, `volume resample onGrid`, `volume flip axis z`,
  `fitmap ... search 300 radius 60 metric correlation`; keep the clearly better hand, saved `onGrid` the species map).
- **Transfer check after it0**:
  `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/check_transfer.py" --population <J_it0>/<pop>.population --particles <Refine 3D dir>/run_data.star --relion-res <A on the same mask> --csv <m_rounds>/rounds_measured.csv`.
- Relay also bakes `.relay/fsc_<species>.png` per finished round; that is M's own (grown-mask) FSC, not the number to report.

Verified on a live chain (3,898 particles, 6 series, 2 mid-range GPUs): `m_status.py` and `check_transfer.py` read Relay's
population and species paths; a round takes ~10 min; each job directory holds ~170-200 MB (the species maps dominate).
Untested: Create data source with tomostars that have no XML (MTools may crash: give it only processed series).

## 4. Lessons from the first live Relay run (70S ribosomes, 3,898 particles, 6 series, ~650/TS, 4.25 A/px)

Seeded from a RELION refine at 11.3 A (post-processed, B -75, same mask throughout). Each step judged on the RELION mask
and against an external EMDB map of the same complex (EMD-12334, hand-checked), one CSV per lineage:
- it0 12.4 A (no weights yet) -> r1 stage angles + image warp + poses 11.2 -> + per-TILT weights 11.05 -> r2 + volume warp
  10.4 -> r3 same terms 10.36 (plateau) -> + per-SERIES weights 9.67 (largest single gain; 4 of 6 series down-weighted) ->
  r4 9.61 -> + magnification 9.53 -> 24 more rounds of the same set 9.20 (flat over the last three). Post-processed like
  the RELION job: 9.23 A (fscrand_hi 0.033) vs 11.33 A, nominal pixel units. Rounds ~10 min each on two mid-range GPUs.
- Rejected (each a branch, judged against its parent): per-tilt defocus with `CtfMinResolution` raised to 10 at ~9.5 A
  (no gain, astigmatism angle swung 60+ deg); re-fitting per-TILT weights after the geometry moved (worse, twice); per-tilt
  + per-series together after r4 (worse). Fit per-tilt weights once after r1, per-series weights after a plateau.
- Dense second dataset (47 series, ~15k 70S + ~8k 50S, 2.832 A): three weights arms from the same plateaued parent,
  each Estimate weights -> M `Iterations` 0. Own FSC0.143 moved by at most 0.05 A in every arm; the external cross-FSC
  separated them: per-series x per-tilt (`ResolveItems` + `ResolveTilts`) > per-tilt > per-series (FSC=0.5 vs the EMDB
  map 7.48 -> 7.11 A for the 70S). One arm's 50S read 6.46 A on the fixed mask with fscrand_hi 0.053; relion_postprocess
  on the same halves gave 6.84 A (fscrand 0.021): treat a sudden own-FSC jump after weights as suspect until
  postprocessed. With many series, compare all three arms; the 6-series result above is not general.
- **Magnification = pixel-size calibration.** `RefineMag` settled the anisotropic part in two rounds, but the isotropic part
  moved only ~0.1-0.2% per MCore invocation (`Iterations` 9 moved it no faster than 3) and needed ~25 rounds to settle at a
  few percent, while the own FSC kept improving slowly. A voxel-size scan of the maps against the EMDB map (ChimeraX
  `fitmap` at a series of `volume voxelSize` values, starting from a correct global fit) predicted the same scale, and M's
  map moved toward that optimum as the correction grew. So: when `MagnificationCorrection`'s diagonal keeps drifting, check
  the site calibration (`cryoet_calibrated_pixel <nominal pixel> <microscope>`, microscope from the project record's
  `acquisition.microscope`, config `PIXEL_CALIBRATION`). With one, compare it with
  the drift and offer to reprocess at the calibrated pixel size; without one, calibrate (EMDB map or atomic model) and ask
  the user to record the result in `PIXEL_CALIBRATION` as `<microscope>:<nominal>:<calibrated>` (site data: never in the skill) instead of spending dozens of rounds.
  Report resolutions as nominal (the voxel label is unchanged) with the scale caveat. While the scale moves, the cross-FSC to an external map rises
  from the scale match itself: do not read that rise as resolution.
- Final number: relion-refine `postprocess.sbatch` on `<J>/species/<sp>/<sp>_half{1,2}.mrc` with the RELION soft mask
  resampled onto the species box (`prep_reference.py --mask --box <species box>`), `ADHOC_BFAC` and `MTF` as in the RELION
  Post-processing job (near 10 A the auto B-factor fit has no range). Tilt-movie refinement was not tried in Relay: it
  works on movie-level files that sit outside the population copy, so isolation does not cover it.

### Second live run (ribosome 70S + 50S as two species, ~15k + ~5k particles, 52 series, 2.83 A/px)

- Two species from different exports: Create species at the SAME `AngPixResample` (see lessons.md); the 50S set had
  50S particles that were really 70S removed beforehand (overlap within 50 A, compared in A).
- it0 7.6 min, geometry rounds (stage angles + image warp + poses, 3 iterations) 14-26 min on 2 GPUs: 1 h queue.
  it0 70S 8.91 A vs RELION 8.48 (same mask), r1 7.82 A; 50S 11.44 -> 11.40.
- The XMLs carried a 3x3 image-warp field from local tilt alignment. Resampling it to a FINER grid (4x6) in r1 measured
  like keeping 3x3; resampling to a COARSER grid (2x3) lost ~0.5 A (70S) / 1 A (50S) and the external guard fell:
  coarsening destroys the inherited field, refining it is tolerated. Mind orientation (lessons.md: image vs volume grid).
- EMDB guard maps fitted with `scripts/fit_guard.py`; one candidate rejected for a ~11% scale mismatch (docstring).
- **Class-subset test needs a same-pose control.** A subset added as a new species (select_3d_classes -> Create
  species on the refined population -> M `Iterations` 0) carries RELION poses, while the original species carries
  M-refined poses. Comparing them blamed the subset (91% of the particles: 7.92 vs 7.45 A). Add the FULL RELION set as
  one more species in the same job and compare subsets with that one.
- **The same applies to a resampling test.** Create species takes only a RELION ParticleSet, so a finer-pixel copy of a
  species (`AngPixResample`) can't inherit M poses. Add the fine species and a control at the original pixel size,
  both from the same RELION particles. Then refine poses only (all geometry/CTF terms off) and compare the two. Do this
  when the FSC is near Nyquist (e.g. 7.1 A at 2.832 A/px is 80% of Nyquist), before adding more refinement terms.
  **Do not put the two pixel sizes in one population.** In one live run, adding a 2.124 A species to a 2.832 A
  population and refining poses wrecked every 2.832 A species, while the fine one stayed healthy (70S 7.12 -> 13.6 A,
  50S 10.2 -> 22 A, even though the 50S poses did not move). Build the fine species and the control in separate
  branches from the same parent, and measure every species after the first job.
- `CUFFT_INTERNAL_ERROR` in M's std.err about a second before the final writes is benign when the job finishes and
  the half-maps are written.
- **A fresh population that keeps M's geometry:** Get tilt series (in-process, LOCAL queue only; `DataSourceId` is the
  INDEX of the source, not a job id) -> Create population -> Create data source gives XMLs byte-identical to the
  parent's. Get species (`SpeciesId` = index) gives the M poses as a ParticleSet for Create species. Use this to put
  every species at a new pixel size without mixing sizes. Modify species changes only the header pixel size; never use
  it to resample.
- **MCore limits:** the worker stall timeout is fixed at 120 s, and a series that stalls 4 times is "poisoned". Relay
  then marks the job Failed even though the half-maps are written, so check `species/*/` before re-running.
  `continue_job` is not supported for M. The task dir is forced to `<job>/tasks`, so node-local scratch cannot be used.
  When a series stalls in several jobs, check its inputs (average sizes, paths) before blaming the GPUs.
- **Once the geometry plateaus, particle selection beats more terms.** In the live run the 50S gained 0.75 A
  (10.2 -> 9.45, guard up) from a no-alignment class3D of its RELION particles (K5, T4, its own mask; keep the
  sharp class, 61%), tested in M against a same-pose control species. The full M course on the clean set
  (poses, geometry + CTF + mag, re-fitted weights, CtfZernike3) then added < 0.2 A, and Zernike3 / weight
  re-fits were identical to their controls at 7-10 A. So try selection on the weakest species before spending
  rounds on terms.
- **Test "rescued" and "trimmed" subsets in M before adopting them.** A supervised local-alignment rescue put 81%
  of the discarded classes back into the good class, yet adding them made the map worse (10.09 vs 9.45 A).
  Re-classifying the good class at T 4 and T 8 gave splits that agreed on only 60% of the particles; the subsets
  gained < 0.1 A over the same-pose control, i.e. the weak classes were noise. Run two T values and only act on
  classes both find.
- **Get species keeps only the first temporal sample.** A species rebuilt from it starts ~0.2 A worse (70S 7.12 ->
  7.32); one poses-only round (3 iter) restores it. Start any new-population branch with that round.
- **Masks that cut through a complex (50S/30S body masks) need a soft measurement mask.** Dilate and give a cosine edge
  of several pixels before FSC; the sharp split masks gave fscrand ~0.4. Bodies gained only ~0.1 A in their region.
- A Create mask with a fixed threshold taken from another map's scale gave an EMPTY mask: check every binary mask's
  volume against the expected one (`make_binary_mask.py --mw-kda`) before Create species.

## 5. Record

`project_state.py add <PROJECT> m_populations '{"name", "relay": {"project_id", "space_id", "population_job_ids": [...]},
"rounds": [{"alias", "job_id", "upstream_job_id", "toggles": {...}, "grids": {...}, "fsc0143_relion_mask", "xfsc"}],
"rounds_csv": "<m_rounds>/rounds_measured.csv", "source_refinement": ...}'`; update `best_round` / `resolution_A` (the
RELION-mask number) as rounds finish. Downstream Relay stages connect by job id and port.
