# relion-refine through Relay (EXECUTION_BACKEND=relay)

Use this file INSTEAD of SKILL.md "Setup check", step 2's script, step 7's `sbatch` block and "Submitting and monitoring".
Keep "Always ask", the ideas in steps 0-6 (duplicates, reference and hand, memory), "General rules" and "Never": they
describe the data and RELION, not the launcher. Relay's MCP tools are `mcp__<RELAY_MCP_SERVER>__*`. Facts below were checked
in Relay's source or on real jobs; anything not confirmed is marked OPEN or untested. For loop mechanics (create ->
configure -> connect -> read back -> confirm -> queue, no polling, queues by job type, never touch jobs you did not
create) read warptools-preprocess `references/relay.md` sections 0-3 once; they apply unchanged. This skill is RELION 5
tomography (particle series, `--ios`) only.

## 1. The chain

| step | Relay job (typeName) | runs | queue | notes |
|---|---|---|---|---|
| positions | Import particle positions | copies a STAR | light | `PixelSize` = the coordinate unit of the file (the direct skill's `--coords_angpix`); out `Particles` (no optimisation set) |
| export | Extract particles (Tilt-series.Extraction) | `ts_export_particles` | heavy (GPU) | `OutputType=Tiltseries`, `StackFormat=Relion` (premultiplied; `Beam` = unpremultiplied for tomoDRGN); in `TiltSeries` (exactly ONE upstream job) + `Positions` (one job: Import positions, or a Refine 3D `Particles` output, step 10); out `Particles` with `particles.star`, `particles_tomograms.star`, `particles_optimisation_set.star`. Particles whose tomogram is not in that tilt-series set are dropped without a warning |
| duplicates | Deduplicate particles (Relay) | in-process, 3D after re-centring on refined shifts, per tomogram | light | `Distance` 20 A, `Removal` Worse\|Both, `Score` Auto (first of bmSignalScale, rlnLogLikeliContribution, rlnMaxValueProbDistribution, ...), `CoordinatePixelSize` empty (taken from the set); several `Particles` inputs merge; report in `deduplication.json`. NOT the separate "Deduplicate particles" (RELION/Beam wrapper, heavy): it mishandles Warp pixel coordinates |
| reference | Initial reference | `relion_refine --grad --denovo_3dref` | heavy (GPU) | de novo from particles, not from a map; `NClasses` K, `NIterations` 100, `TauFudge` 4 |
| reference (given) | Import map | copies one map | light | one map only (average); marked not-absolute-scale |
| mask | Create mask / Import mask | `relion_mask_create` / copy | heavy (CPU) / light | `BinarizationThreshold`, `ExtendMaskBy`, `SoftEdgeWidth` |
| refine | 3D refinement | `mpirun -n NProcesses relion_refine_mpi` | heavy (GPU) | in `Particles` (several jobs allowed: Relay merges them into `<job>/inputs/Particles/`; verified with two Extract jobs, every particle kept), `Reference` (MapList), `Mask` (optional); out `Particles` (`run_data.star`), `Reference` (half-maps + average), `Mask` (pass-through) |
| measure | Post-processing | `relion_postprocess` | heavy (CPU) | in `Map` (needs half-maps) and `Mask`; out `MapUnmasked`, `MapMasked` |
| selection | Particle selection, 3D class selection | none | light | **3D class selection: use the MCP tool `select_3d_classes`** (projectId, spaceId, jobId of a finished Class3D / Initial reference / Beam classification, `classes` "2", "1,3" or "2-4", optional `iteration`); it creates and runs the selection job; connect its `Particles` output downstream, get its maps with `list_job_results` / `get_job_result_link`. If the tool is missing, the MCP connection predates it: ask the user to `/mcp reconnect` (Relay tools appear only after a reconnect). Particle selection (score/filter cuts) is still UI-only; unattended fallback for it: write the subset STAR and bring it back with **Import particle positions** (in-process, light queue; keeps coordinates and angles), then Extract again. NOT "Import particles": that is a cluster job running `beam import`, which needs the Beam CLI on the queue's PATH (`beam: command not found`, exit 127, where it is not installed) |

Which type may use which queue is in the warptools reference (section 0 and 2): every row marked heavy is a cluster job
and FAILS on the local queue (Relay refuses the mismatch at `queue_job`).

## 2. What differs from running relion_refine_mpi yourself

- **No resume.** A re-run wipes the job directory and starts from iteration 0 (`--continue` does not exist). To keep a
  result, clone the job before changing anything. Aborting leaves the iterations written so far (partial results). So the
  direct skill's "resubmit the identical command to continue" does not apply: a crash costs the whole run; size memory
  and GPUs conservatively and run the smoke test first.
- **Aborted jobs: ask the user to Finalize.** An aborted or stopped job has no connectable outputs. *Finalize* (a GUI
  action, not in MCP) marks it Finished and exposes its last written iteration on its output ports (a refine's
  `Particles` and `Reference` half-maps). When downstream jobs need those, ask the user to finalize it (name the job id)
  instead of exporting `run_itNNN_*` files and bringing them back with Import map / Import particle positions.
- **Merging particle sets.** Use "Deduplicate particles (Relay)" (several Particles inputs; Removal `Worse`, Score
  `Auto|None|Column`, None = the first-listed input wins a duplicate). Some Relay builds refuse to merge sets from different Extract
  jobs: two Warp exports of the same tomograms differ only in the job-local `dummy_tiltseries.mrc` path, and affected
  builds reject that as "different definitions or tilt-series data". Extracted and positions-only sets never merge, and Extract takes a single Positions input. If the deployed build
  rejects it, ask the user to update the Relay deployment rather than working around it with a hand-made combined-positions import
  (users prefer the Relay-native graph).
  **Merge like with like.** The merger (deploy-20261210, `ParticleStarMerger.CheckColumns`) demands the SAME column set
  in every input's `data_particles`. A refinement's `run_data.star` has `rlnRandomSubset`; a 3D class selection, a
  Class3D output fed from selections, and a Deduplicate output do not. So "selection + refine output" (e.g. a core set +
  re-centred movers) fails at staging with `Cannot merge Particles inputs ... extra columns: [rlnRandomSubset]`, in
  Deduplicate and in 3D refinement alike. A K=1 no-alignment Class3D pass does NOT strip the column (it keeps what its
  input had). What works: refine each set on its own first and merge the refine outputs (or merge selections before any
  refinement). Check before wiring: `awk '/^data_particles/{p=1;next} p&&/^data_/{exit} p&&/^_/{print $1}' <star> | sort`
  on each input. (Earlier builds merged these; space-1 of the E. coli run did so on 2026-12-12.)
- **Failed or wrong jobs: clear and re-run** (`clear_job`, fix the parameters, `queue_job`) rather than cloning, and
  delete jobs left obsolete with bad outputs, so the tree stays readable. A Finished job's input edges can be swapped
  (disconnect/connect) without resetting it when the new source carries the same data (e.g. a 3D class selection
  replacing an Import map of the same class); Relay refuses while the job has running or queued dependents. Record the
  swap in the job notes (`update_job_info`).
- **Fields are rewritten.** `HealpixOrder` N emits `--healpix_order max(1, N-1)`: the direct skill's `HEALPIX=2` is
  `HealpixOrder = 3`. `OffsetSampling` S emits `--offset_step 2*S`. `LocalSearchesFrom` goes to
  `--auto_local_healpix_order` unchanged. Read the emitted flags back from the top of `get_job_stdout` / `submit.sh`.
- **Always emitted:** `--auto_refine --split_random_halves --oversampling 1 --flatten_solvent --norm --scale --pad 2
  --pool 10 --dont_combine_weights_via_disc`. `MaskWithZeros` (default true) adds `--zero_mask`, as the direct script does.
  `--tau2_fudge` always (`TauFudge`, 1).
- **Reference is the average map only** (`--ref` = the Reference port's average map). A reference that has only
  half-maps (a default Reconstruct map) gives a bare `--ref`; never use one.
- **Greyscale is automatic.** `--firstiter_cc` is added when the reference is not absolute-scale (Import map, Reconstruct
  map); refine and Initial-reference outputs are absolute-scale. That is the direct skill's `EXTERNAL_REF=1`, except you
  cannot diagnose "without `--firstiter_cc`": an imported reference always runs with it (so iteration 1 always looks
  perfect; judge a foreign reference by the hand test below, not by iteration 1). Set `InitialLowPass` 60 for an external
  reference, 40 for your own.
- **Grid mismatch.** `AutoResizeReference` (default true) emits `--trust_ref_size`, which (Relay's field help) makes RELION
  re-scale and re-box a reference/mask whose pixel or box size differs instead of dying (verified: iteration 0 prints
  "Resizing input reference(s) to pixel_size= ... and box size= ..."). For an EXTERNAL map, put reference and mask on the
  export grid yourself (`prep_reference.py`, below) and set `AutoResizeReference` false so a mismatch fails loudly. For a
  previous Relay refinement of the same particles at another pixel size, connecting its `Reference` output directly with
  `AutoResizeReference` true is fine (and keeps absolute greyscale: no `--firstiter_cc`); confirm the Resizing line.
- **Mask:** connecting one adds `--solvent_mask` AND `--solvent_correct_fsc`. Always connect a mask for the final refine.
- **No `--preread_images` option, no GPU ids.** `UseScratch` (a path) becomes `--scratch_dir`. `--gpu` is bare: RELION
  uses every GPU the job can see; `NGpus` is only the queue request. Preread goes in `AdditionalArguments`
  (`--preread_images`) and then `UseScratch` must be EMPTY (never both).
- **Scratch by default.** When the config has `SCRATCH_ROOT` (node-local disk) and preread is not chosen, set `UseScratch`
  on every Refine 3D, 3D classification and Initial reference job to a JOB-UNIQUE directory such as
  `$SCRATCH_ROOT/relay_p<project>s<space>_j<jobId>`, created (`mkdir -p`) before queueing. Never give two jobs the same
  path: RELION wipes `<UseScratch>/relion_volatile` when a job starts, so a second job deletes the first one's staged
  particles mid-run. Remove the directory after the job finishes if RELION left it (it cleans up only on success).
- **No GPU for 3D classification without alignment.** With `DoAlignment` false and `UseBlush` false RELION does no
  GPU work: set `UseGpu` and `UseGpuWorkers` false so the job goes to a CPU partition (shorter wait, no idle GPU) and
  give it CPU ranks/threads instead. Blush regularisation needs a GPU even without alignment. Recipe (K=1 local
  alignment, then no-align T sweep 0.5/1/2/4, selection, same-pose control): `classification.md`.
- **`clear_job` also clears the job's notes** (alias kept): re-set them with `update_job_info` after a clear.
  An Aborted job can be reconfigured before the clear; clear right after abort may be refused until staging stops.
- **Resources:** `NProcesses` (MPI ranks; odd, >= 3: GPUs + 1), `NThreads` (per rank), `MemoryPerWorker` GB with total
  `(NProcesses - 1) * MemoryPerWorker`. Relay requests `NProcesses * NThreads` CPU cores, and that must not exceed the
  queue's core count (the `CPU cores: N` line in the header of any rendered `submit.sh` of that queue): e.g. on a
  16-core Managed queue, `NProcesses` 3 x `NThreads` 6 = 18 is rejected at staging (`Failed`, see step 8); 3 x 5 runs. Leave `UseWorkerPool` off (it replaces MPI with `relion_refine_pool` on an external
  scheduler; the user asks for that explicitly).
- **Offset units are export PIXELS** (check the field label: some builds label it Angstrom, but the value is px. Verified: `OffsetRange` 5, `OffsetSampling` 1 ->
  `--offset_range 5 --offset_step 2`, and RELION's `run_sampling.star` stored `_rlnOffsetRangeOriginal` = 5 x and
  `_rlnOffsetStepOriginal` = 2 x the export pixel size in A). Same values as the direct skill; they scale with the pixel size.
- **Never in `AdditionalArguments`:** `--maxsig`, `--always_cc` (SKILL.md "Never"), `--delete_intermediate`, `--preread_images` together with a scratch path,
  `--denovo_3dref` (use the Initial reference job).

## 3. Procedure

1. **Ask** (SKILL.md "Always ask"): export pixel size and box; GPUs. Then read, not ask: coordinate unit, expected counts,
   which tilt-series output holds the geometry, particle diameter.
2. **Export.** If particles were already exported at the wanted pixel size and box on the same geometry, reuse that
   Extract job's output; otherwise create an Extract particles job (`OutputPixelSize`, `OutputBoxSize`, `ParticleDiameter`,
   `NGpus`). It copies the upstream XMLs when staged, which is the direct skill's "isolate the geometry" for free; if M
   ever refined those XMLs, import them with Cs reset first (m-refine). Check on disk in the job directory: particles and
   tilt-series counts against the expected numbers (a few fewer is normal when edge particles lack tilts), no negative
   coordinates, optics `_rlnImagePixelSize`/`_rlnImageSize` equal what you asked, premultiplied as intended. OPEN: the
   direct skill replaces the optimisation set of some WarpTools 2.x builds (empty `_rlnTomoParticlesFile`, relative image paths) with
   a self-contained one; refining from Relay's usually works, but check `particles_optimisation_set.star` names an
   existing particles file before queueing a refine.
3. **Duplicates, before EVERY refinement** (cross-half pairs invalidate the FSC and cannot be fixed afterwards). Run
   Deduplicate particles (Relay) on the light queue (one job may take every Extract output that will be refined
   together), then confirm with the read-only audit on its output. Always run the audit with
   `$CRYOET_PYTHON` (it needs numpy), on a STAR that has optics, i.e. the Extract job's `particles.star` (the Import positions
   output has none and cannot be audited):
   `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/dedup_audit.py" --star <space root>/<extract or dedup jobId>/particles.star --radius 20`
   (expect 0 pairs; its `deduplication.json` gives kept/removed counts and the nearest-neighbour histogram). Relay's dedup
   has no same-half policy and keeps the best-scoring twin; after a refinement, re-audit the
   REFINED centres (`run_data.star`, add `--coords-angstrom` only for `fold_origins.py` output) because re-picks converge.
4. **Reference and mask.** Own map: use the Initial reference output (K=1 connects to Refine 3D's Reference; K>1 needs a
   class selection: `select_3d_classes`) or a previous refinement's `Reference`. External or flipped map: build it on the export
   grid first, outside any Relay job directory:
   `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/prep_reference.py" --ref map.mrc --angpix <export A/px> --box <box> --lowpass <A> --out ref.mrc`
   (add `--flip z --out ref_zflip.mrc` for the other hand), then Import map. Masks: size by VOLUME, not diameter
   (`prep_reference.py --mask ... --mask-volume-check <A^3>` also clamps to [0,1]); Create mask from a refined map or Import mask.
5. **Reference hand, mandatory when the reference did not come from these particles** (a wrong-hand seed does not error:
   it converges to the wrong hand and stalls). Untested in Relay and costly (no particle subset exists): the Relay form is two
   Refine 3D jobs, one per hand (Import map of `ref.mrc` and of `ref_zflip.mrc`), same particles, `AdditionalArguments`
   `--iter 3`; compare the iteration-3 resolution and posteriors (`refine_status.py --jobdir <job dir>` prints both;
   clearly sharper = that hand; a tie = undetermined, ask). Because Relay always adds `--firstiter_cc`, only the direct
   skill's step 5b applies. The direct backend's `bench_iter1.sbatch` (1 GPU, N=200) is the cheaper test where RELION is
   installed on this machine: offer it. Record the decision in `decisions` either way.
6. **Memory.** `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/estimate_ram.py" --star <particles_abspath-style STAR> --gpus G
   --node-ram-gb <queue node RAM>` picks preread vs scratch: preread = `AdditionalArguments --preread_images` and empty
   `UseScratch`; scratch = `UseScratch` set to node-local disk. Set `MemoryPerWorker` so that `(NProcesses - 1) *
   MemoryPerWorker` is the estimate. A Managed queue has fixed capacity, and a request ABOVE it does not wait: the job goes
   to `Failed` at staging (cores verified; memory/GPUs assumed the same). Check cores = `NProcesses * NThreads` and memory
   against the queue before queueing.
7. **Refine.** Create Refine 3D: `Particles` <- dedup (or extract), `Reference`, `Mask`; set the fields from "Always
   ask" and section 2 (`MaskDiameter` = particle diameter, `Symmetry`, `HealpixOrder` 3, `OffsetRange` 5, `OffsetSampling` 1,
   `LocalSearchesFrom` 4-5, `DoCtfCorrection` true, `InitialLowPass`, `UseBlush` false unless asked, `NGpus`, `NProcesses`
   = GPUs + 1, `NThreads`, `MemoryPerWorker`, `UseScratch`). Show the user the parameters and queue, then `queue_job` with the
   heavy queue. Do not wait: report and return on the next turn.
8. **Monitor.** `get_job_log` with `iteration` (the RELION lines for that iteration: resolution, accuracy, sampling) and
   `get_job_stdout`. For the verdicts of the direct skill run, read-only, on the job directory
   `<space root>/<jobId>`: `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/refine_status.py" --jobdir <dir> [--input-n N]`
   (it reads Relay's layout and its `SUCCESS` marker; every `run_itNNN_*` file is kept). Relay status `Finished` plus the
   `SUCCESS` file decides success, not an exit code. A crash or stall means a full re-run: say so before cancelling
   anything (abort only your own job). File names on disk: RELION's stdout/stderr are `<job dir>/std.out` / `std.err`
   (not `stdout`), the rendered script is `submit.sh`, and Relay's own files (`log_itNNNN.txt`, `error.txt`,
   `staging.txt`, plots) are in `<job dir>/.relay/`. A shell watcher for a long refine waits on `SUCCESS` and on the
   `relion_refine_mpi ... --pipeline_control <jobId>` process disappearing (crash); `get_job_stdout` reads `std.out`.
   **A job Relay rejects before launch leaves no trace where a watcher usually looks**: status `Failed`, no `std.out` /
   `std.err`, `get_job_stderr` and `get_job_log` return `exists: false`; the only reason is in `<job dir>/.relay/error.txt`
   (e.g. `The request ResourceVector { Cores = 18, ... } exceeds queue capacity ResourceVector { Cores = 16, ... }`). A
   watcher that waits for `SUCCESS` or for errors in `std.err` then sleeps forever (GPUs can sit idle for hours). Read
   `get_job` once a minute or so after queueing (`Running` = admitted), and in a shell watcher treat a non-empty
   `.relay/error.txt` WITHOUT a `std.out` as failed. Not with one: while the job runs, `error.txt` mirrors `std.err`
   (RELION's harmless `unknown label: rlnLCCmax` and `relion-4 definition of projection matrices` warnings). To re-run,
   clone the failed job, fix the resource fields, queue the clone (failure recipe in warptools-preprocess `relay.md`).
9. **Measure.** Create Post-processing: `Map` <- the refine's `Reference` port (it needs the half-maps), `Mask`, and
   `CalibratedPixelSize` = the true export pixel size from the optics table (not the half-map header, which RELION rounds;
   -1 would use the header). If the data were processed at a nominal pixel size and the site has a calibration
   (`cryoet_calibrated_pixel <raw nominal pixel> <microscope>`, microscope from the project record's
   `acquisition.microscope`, config `PIXEL_CALIBRATION`), report the resolution both ways: nominal,
   and scaled by calibrated / nominal, labelled. `EstimateBfactor` or `ManualBfactor`, `DetectorMtf` if known. Then
   `"$CRYOET_PYTHON" "${CLAUDE_SKILL_DIR}/scripts/fsc_report.py" <space root>/<postprocess jobId>/postprocess.star`:
   FSC 0.143 and `fscrand_hi` (<= 0.05 or the mask is too tight). A resolution equal to 2 x the pixel size is the Nyquist
   limit, not a measurement: re-export at a finer pixel size (step 10). Local resolution is not available in Relay: use the direct
   backend's `postprocess.sbatch LOCRES=1`. Another program's half-maps (M) cannot be imported into Relay (Import map takes
   one map): measure them with `postprocess.sbatch HALF1 HALF2 ANGPIX OUTDIR` locally, with `OUTDIR` outside every Relay job
   directory.
10. **Re-export finer from the refined centres** (Nyquist-limited result, or a new box). Check first that the tilt-series
   averages exist at or below the new pixel size (Frame-series `BinFactor`; the MRC header of one average in the
   Motion & CTF job's `average/`). Keep the physical box (new box = old box x old px / new px, rounded to an even size).
   - Clone each Extract job that fed the refine (one per tilt-series job: `TiltSeries` takes one), `disconnect_jobs` its
     `Positions`, connect the refine's `Particles` there, set `OutputPixelSize` / `OutputBoxSize`. Verified on real jobs:
     WarpTools folds the refined `rlnOrigin*Angst` into the coordinates exactly once, carries the angles and
     `rlnRandomSubset` (the half split continues), and drops the other tilt-series sets' particles. Check the per-tomogram
     counts in each new `particles.star` against `run_data.star` (a few edge losses are normal) and re-run the duplicate
     audit on the new STARs.
   - Reference: connect the previous refine's `Reference` output directly and set `AutoResizeReference` true (RELION
     rescales it; absolute scale, so no `--firstiter_cc`). Alternative: `prep_reference.py --ref run_class001.mrc --angpix
     <new> --box <new> --lowpass 40` + Import map (forces `--firstiter_cc`). Mask: the same mask through `prep_reference.py
     --mask` (compare the reported volume with the old mask's), Import mask (Create species and post-processing need it on
     the new grid anyway).
   - Angular prior: `--sigma_ang` priors the INPUT angles from the first iteration (+-3 sigma), so every later refinement
     stays local around the picker / template-matching angles. If a finer re-export leaves the FSC unchanged, the test is
     one refine without it (global search): if the poses still move < ~1 deg median and the curve is the same, the poses
     were already right and the limit is the data (geometry, CTF, particle count: M), not the prior. Without the prior, set
     `LocalSearchesFrom` 4 (RELION's default): with 5, the 1.875 deg step is still a GLOBAL search, several hours per
     iteration for a few thousand particles at a modest box.
   - Clone the Refine 3D, rewire `Particles` (both new extracts), `Reference`, `Mask`; set `InitialLowPass` to at least
     `HalfmapJoinResolution` (40): the map came from BOTH halves of these particles, so a finer start shares that band
     between the halves; everything else unchanged (offsets are pixels, so they scale). Clone Post-processing, wire it to
     the new refine and mask, `CalibratedPixelSize` = the new pixel size. Read back every job, then queue the whole chain at
     once (Relay starts each job when its inputs are ready).
   - Reading the result: with the same physical box the Fourier shells fall at the same resolutions, so an identical
     number after re-export (same shell, now well inside Nyquist) means the earlier value was already the real limit,
     not that the re-export failed. Report it as "now measured", not as a gain. Check it: the curves should agree shell by
     shell up to the old Nyquist, and the new one must keep some correlation beyond it (zero beyond it = the images were
     upsampled, i.e. the source averages were binned); poses that moved < ~1 deg median mean the refine only reproduced
     the previous one (expected with `--sigma_ang` and refined priors). When the FSC tail is flat around 0.1-0.15, the
     refine's "Final resolution" and the post-process 0.143 crossing can differ by up to ~1 A on the same mask: report the post-process number and say the tail is flat.

**Report** as in SKILL.md: particles in, particles in `run_data.star`, iterations, masked resolution, fscrand_hi, mask
(file + volume), duplicates removed, with raw counts.

## 4. Record

`project_state.py add <PROJECT> refinements '{"name", "relay": {"project_id", "space_id", "job_id"}, "dir": "<space root>/<jobId>",
"data_star": ".../run_data.star", "half1": ".../run_half1_class001_unfil.mrc", "half2": ".../run_half2_class001_unfil.mrc",
"mask": ..., "angpix": ..., "box": ..., "n_particles": ..., "resolution_A": ..., "fsc_criterion": "0.143 masked"}'`. Downstream Relay
stages (M) connect by job id and port; the paths serve the helper scripts and direct-backend steps.
