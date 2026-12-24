# warptools-preprocess through Relay (EXECUTION_BACKEND=relay)

Use this file instead of SKILL.md sections 1, 4, 5, 8 (setup check, `init_project.sh`, `submit_chain.sh`, Slurm
monitoring). Keep section 3 (inspect, then ask), section 6's rules about WHAT the hand check means, section 9 (general
rules) and `pitfalls.md`: they describe the data, not the launcher. Relay's MCP tools are `mcp__<RELAY_MCP_SERVER>__*`
(`RELAY_MCP_SERVER` from the config, default `relay`). Facts below were checked in Relay's source; where a fact could not
be verified it is marked OPEN. Never improvise around an OPEN item: ask, or use the direct backend for that step.

## 0. Before anything

1. `list_projects` and `list_queues` must both succeed (a registered server is not necessarily reachable). If they
   fail, stop and send the user to the director's "Install the Relay MCP server".
2. Queues come from the config. `RELAY_QUEUE_ID` = every cluster-type job; `RELAY_QUEUE_LIGHT_ID` (empty = local, -1) =
   in-process jobs. Relay refuses a mismatch at `queue_job` (if a build accepts it instead, the job fails at start and can then only be
   cloned). Table in section 2.
3. Never touch jobs you did not create in this run: a space may hold other people's or earlier running jobs. Check
   `list_jobs` for `Running`/`Waiting` before anything that could affect them, and never delete, clear or re-queue a job
   you did not create.

## 1. Project, space, view

Ask which Relay project and space to use. For a NEW dataset make a new space: `create_space` needs an existing,
writable directory (`rootDirectory`, absolute; same path on Relay and on the worker host). Then `create_view`.
Access is per token and per level (project, space, job): a token that can create spaces and jobs may still be refused
`create_project` ("lacks EditRun access for Project operations"). Do not work around it: add the space to a project the
user names, or ask them to create the project in Relay's UI or to issue a broader token. Job
directories are `<space root>/<jobId>`: everything below reads from and writes to those, so record the space root.
The director's PROJECT directory (holds `cryoet_project.json`) may be that space root or a sibling; ask.

## 2. The chain (typeName -> what it runs)

| step | Relay job (typeName) | runs | queue | input port <- output port |
|---|---|---|---|---|
| frames | Frame-series data set | nothing: checks files, writes `processing.settings` | light | - -> `DataSet` |
| motion + CTF | Motion & CTF | `fs_motion_and_ctf` | heavy (GPU) | `DataSet` <- frames `DataSet`; out `Micrographs` |
| import | Tilt-series data set | `ts_import` (CPU-only but a cluster job) | heavy | `Micrographs` <- motion `Micrographs`; out `DataSetTs` |
| drop series/tilts | Deselect tilts | rewrites tomostars | light | interactive: needs the UI, not parameters |
| align (pick one or more) | Etomo alignment / AreTomo 2 | `ts_etomo_patches` or `ts_etomo_fiducials` / `ts_aretomo` or `ts_aretomo3` | heavy (GPU) | `DataSetTs` <- import (or deselect) `DataSetTs`; out `TiltSeries` |
| external alignment | Create tilt stack, then Import alignments | `ts_stack`, then `ts_import_alignments` | heavy | stack `DataSetTs` <- import; Import alignments `TiltSeries` <- stack `TiltSeries` |
| refine alignment (optional) | MissAlignment | iterative alignment refinement (`iter0..N`, `*_alignment_loss.json`) | heavy (GPU) | `TiltSeries` <- aligner `TiltSeries`; out `TiltSeries` WITHOUT CTF: a CTF job must follow |
| CTF + hand | CTF estimation (Tilt-series.CTF) | `ts_ctf` | heavy (GPU) | `TiltSeries` <- aligner `TiltSeries`; out `TiltSeries` |
| tomograms | Reconstruct tomograms | `ts_reconstruct` | heavy (GPU) | `TiltSeries` <- CTF `TiltSeries`; out `Tomograms` |
| M-refined XMLs back | Import Warp metadata | copies XMLs | light | `TiltSeries` <- any TiltSeriesSet |

Aligners start fresh XMLs from the tomostars: they must hang off the import (or deselect) job, never off a CTF output.
The same holds for a **MissAlignment** refinement job hung off an aligner: its XMLs carry no tilt-series CTF, so the
CTF job goes AFTER MissAlignment (aligner -> MissAlignment -> CTF estimation -> Reconstruct / template matching), never
before it (see "Failures" below).
Several aligners off one import job are the Relay equivalent of `--variant` arms (separate directories, no collisions);
connect a CTF job (and a Reconstruct job) to each arm. Particle export (`Extract particles`) belongs to relion-refine.

**Pattern B: alignment and CTF already done in another Warp project** (the usual case when tilt series were aligned and
CTF-fitted with the direct scripts or on another machine): Tilt-series data set -> **Skip alignment** (in-process;
field `TiltAxisAngle`, writes zero-shift metadata) -> **Import Warp metadata** (in-process; `MetadataDir` = the folder of
that project's per-series XMLs; matched by series name) -> Reconstruct tomograms / Extract particles. No aligner and no
CTF job runs in Relay. Check the log says `Replaced metadata for N of N`; anything less means a naming mismatch, and
the unmatched series keep zero-shift metadata and no CTF, which silently ruins them downstream.

Each job runs in `<space root>/<jobId>` with its own `processing.settings` and XMLs: there is no shared
`warp_tiltseries` folder. Downstream jobs copy the upstream XMLs at the moment they are staged.
Re-running a job wipes its directory (and so its XMLs, tomograms, logs); dependents keep what they already copied.
Clone a job instead of re-running it when the old result matters.

## 3. Doing a step (same loop every time)

1. `create_job` (typeGuid from `list_job_types`, looked up by typeName) -> `configure_job` -> `connect_jobs` for each
   port -> `get_job` and READ BACK every parameter (`configure_job` only says `ok`; a value that did not stick shows up
   in `get_job`). Plain JSON values work, including lists for grid fields (`"MotionGridDims": [1, 1, 6]`,
   `"CTFGridDims": [2, 2]`, `"TomogramDimensions": [4096, 4096, 1000]`). In-process jobs (frame-series import) run
   when queued with no `queueId`, show `Running` for a few seconds while they render a preview card, then `Finished`.
2. Show the user the parameters and the queue, get a yes, then `queue_job` with the right `queueId`. Parameters,
   connections and consumed upstream files cannot change while a job is owned; to change them, abort and clone.
   **Queue a whole chain at once**: a job whose inputs are not finished waits (WaitingForDependencies) and Relay starts
   it when they are, in FIFO order among ready jobs. Build and read back every job of the chain, show them together,
   queue them all. Exceptions: steps that need a human choice first (2D/3D class selection, particle/tomogram selection,
   Deselect tilts) and steps whose settings depend on an upstream result (a QC check, the hand test, a re-export after
   reading the FSC). If an upstream job fails, its queued downstream jobs stay `Waiting` (no propagation). To fix the
   chain: a waiting job cannot be rewired ("pending execution work"), so abort the waiting ones first. An aborted or failed
   job is queued again after `clear_job` ("Job cannot be started" until it is cleared); clearing wipes its directory and
   needs Manage access. Without Manage access, clone it instead (see "A failed job" below), rewire the clones, queue.
3. Do NOT sit in a polling loop. Submit, read `get_job` once to confirm it left Building, report, and come back on the
   user's next turn. `get_job` has status and parameters only: no progress counts, no error text, no per-series
   numbers. `list_job_results` is empty for every step in this chain (outputs are not downloadable). Where to read:

   | job | read | success line / what to check |
   |---|---|---|
   | Motion & CTF, Tilt-series data set, aligners, CTF, Reconstruct (WarpTools) | `get_job_stdout`, errors in `get_job_stderr` | stdout starts with `Running command <verb> with:` and the FULL flag list: check it against what you meant (`dont_invert` on the import, `dont_invert` on reconstruct, `angpix`, `tilt_exposure`, `override_axis`). It ends `Finished: N processed, M failed` (fs/ts steps) or `Successfully parsed N MDOC files, M failed` (import); N must equal the series/movie count and M be 0 |
   | Frame-series data set, Skip alignment, Import Warp metadata, Deselect tilts (run in-process) | `get_job_log` (no stdout exists) | data set: `Found N files`, image and gain dimensions agree, `Data set imported successfully`; skip alignment: `Done: N tilt series`; import metadata: `Replaced metadata for N of N tilt series` (fewer than N = names did not match) |

   The first lines of a long stdout are what `lines` cuts off: ask for enough lines (up to 1000) when you need the flag echo.
4. After each step: check the outputs on DISK in the job directory (counts of XMLs, tomostars, `average/`,
   `reconstruction/`; `processed_items.json`, `failed_items.json`), because Relay does not surface them. Compare with the
   expected series count.

Resources: `NGpus` (ask the user, within what the queue offers), `PerDevice` (default 2; AreTomo 1),
`MemoryPerWorker` (GB per process; defaults 8-16). Queue kinds are configured inside Relay, not here: a Managed queue
(Relay runs the job itself on this host, fixed cores/memory/GPUs, strict FIFO admission) or an external scheduler such
as Slurm. `list_queues` shows only `local` or `cluster`, so the skill just uses the queue id and never assumes a
scheduler. Keep `UseWorkerPool` off: a Managed queue cannot serve a pool, and a Slurm worker fleet is something the user
asks for explicitly. Keep every request within the queue's capacity (the `CPU cores / Memory (GB) / GPUs` header line of
a rendered `submit.sh`): on a Managed queue a request above it does NOT wait, the job is `Failed` at staging with no
`std.out`/`std.err` and the reason only in `<job dir>/.relay/error.txt` (`... exceeds queue capacity ...`; this applies
to cores, memory and GPUs alike). Requests within capacity wait their turn (FIFO) as usual.

## 4. Parameters: direct question -> Relay field

Acquisition values are never guessed (SKILL.md section 3: inspect_mdoc, then confirm each with the user).

| direct input | Relay job.field | note |
|---|---|---|
| pixel size, bin | Frame-series `PixelSize`, `BinFactor` | pixel size as saved, before binning |
| dose per tilt (movie) | Frame-series `OverallExposure` | enter the dose per TILT: Relay derives the per-frame dose from it and the number of frames in each file (no per-frame entry, no sign flip like `--exposure`). Also becomes `ts_import --tilt_exposure` |
| EER groups (NFRAMES) | Frame-series `EerGrouping`, `EerFrames` | |
| gain, flip | `GainPath`, `GainFlipX/Y`, `GainTranspose` | orientation must match the movie header; test on one movie |
| Cs, kV, amplitude contrast | Frame-series `Cs/Voltage/AmplitudeContrast` AND Motion & CTF `CTFCs/CTFVoltage/CTFAmplitude` AND CTF `Cs/Voltage/Amplitude` | Frame-series values do NOT reach Warp's settings; set all three places. Defaults differ (Motion 0.07, CTF 0.1): set explicitly |
| tomogram dims | Tilt-series data set `TomogramDimensions` | default 4096x4096x1000: generous Z |
| `TS_IMPORT_DONT_INVERT=0` | `InvertTiltAngles = true` (default) | reversed switch: true means `--dont_invert` is NOT passed. `TS_IMPORT_DONT_INVERT=1` is `InvertTiltAngles = false`. Never mix within one project |
| tilt axis override | `OverrideTiltAxis` | only when `inspect_mdoc` warns |
| drop dark tilts | `MinIntensity` (0.3) on the import; `MinFov` (0.3) on the aligner | |
| tilt-series MDOC | `MdocDirectory`, `FileSearchPattern` (default `*.mdoc`) | |
| alignment method | Etomo `Mode` (patches/fiducials), `PatchSizeAngstroms`, `FiducialSizeAngstroms`, `BeadsTarget`, `AngPix` | `FiducialSizeAngstroms` is really **nm** (WarpTools `--fiducial_size`); `BeadsTarget` UI default 20, WarpTools 50 |
| AreTomo | `Version`, `AlignZ`/`AlignZ3`, `DoAxisAngleSearch` (int iterations), `InitialAxisAngle` | Etomo's `DoAxisAngleSearch` is a bool: different types |
| external .xf | Import alignments `AlignmentsDir`, `AngPix` | `AngPix` = pixel size the .xf shifts were computed at; the input is a Create tilt stack output |
| recon pixel, contrast | Reconstruct `AngPix` (10), `NoInvert` | `NoInvert` is `ts_reconstruct --dont_invert` = CONTRAST, unrelated to `InvertTiltAngles` |
| halves | Reconstruct `DoHalfmapFrames` | needs Motion & CTF `OutAverageHalves` |

## 5. Defocus hand: part of the CTF job, not a separate gate

The direct backend checks the hand in its own step, shows the number, then sets it before ts_ctf. In Relay the check is
built into the CTF estimation job: with `AutoHand` = N (series used, 1-100) the job determines the hand on N series and
estimates the CTF with the correct hand in the same run; with `AutoHand` empty or 0 no check runs. So:
1. Set `AutoHand` to min(10, series count) on the CTF job and tell the user it decides and applies the hand in one run.
2. After the run read `get_job_stdout` for the "Average correlation: X" line and the flip message; show the number and
   the verdict (positive = no flip, negative = flip), and record it in `decisions` with the job id. Typical output:
   `Checking defocus handedness for all tilt series... Average correlation: -0.978`, `...needs to be flipped...`,
   `Flipping the defocus handedness...`, then `Now running CTF estimation ... with correct defocus handedness`. The job runs
   `ts_ctf` TWICE (a first pass on the N series to decide, then the real fit), so budget about twice the CTF time; the
   reconstruct job's XMLs then show `AreAnglesInverted: True` (`qc_summary.py` column `inv`).
3. Relay has no way to force a flip or no-flip other than leaving `AutoHand` empty (no flip applied). If the user wants to
   override the verdict, a forced flip needs the direct backend (`submit_chain.sh --hand flip`); say so.
4. The rest of section 6 of SKILL.md is unchanged: this tests the defocus gradient under the chosen import convention,
   not the map hand; a flip on a `--dont_invert` import is a question about outside coordinates first.

## 6. QC from disk (Relay exposes none)

`qc_summary.py` reads a Warp processing folder: point it at the CTF (or Reconstruct) job directory,
`<space root>/<ctf jobId>`, with `--cs <Cs>`. OPEN: not yet run against a Relay job directory; if its layout assumptions
(`reconstruction/`, tilt stack names) do not hold, report which and fall back to counting files. Smoke test first on a new
dataset: Relay has no `--series` filter, so make a small test space with a symlinked subset of movies and MDOCs rather than
running the whole set blind.

## 7. Record (so relion-refine / m-refine can continue)

`project_state.py set <PROJECT> relay '{"server": "<name>", "project_id": N, "space_id": N, "view_id": N, "space_root": "...",
"heavy_queue": N, "light_queue": N}'`, then per arm `add stages.warptools-preprocess.arms` with
`{"name", "processing_dir": "<space root>/<ctf jobId>", "aligner", "jobs": {"import": id, "align": id, "ctf": id, "recon": id}}`
and `tomograms.<arm>` = `{"dir": "<space root>/<recon jobId>/reconstruction", "angpix": ...}`. Downstream Relay stages connect
by job id and port, not by directory: keep the ids.

## 8. Failures seen on real runs (symptom -> cause -> what to do)

- **Etomo `Finished: 0 processed, N failed`, stderr `tiltalign ... exited with status 134`**, and in the series' `align.log`
  `free(): invalid next size (normal)`: an IMOD `tiltalign` build corrupted its heap. Patch tracking itself (`xcorr_pt`)
  had worked. It can depend on the patch size / pixel size combination (a small `PatchSizeAngstroms` at a coarse `AngPix`);
  try a larger patch / different pixel size before blaming the data, then AreTomo.
- **AreTomo job fails at once, stderr `WarpTools: command not found`**: the queue's `aretomo2` module block replaced PATH
  (`export PATH=/path/to/AreTomo2` without `:$PATH`). The fix is in Relay's queue configuration, not here. Read the rendered
  `<job dir>/submit.sh` to see what the queue actually generated; it is the quickest diagnosis of any "command not found".
- **A failed or aborted job is re-run with `clear_job` then `queue_job`** ("Job cannot be started" until cleared). `clear_job`
  wipes the job directory and needs Manage access; ask before clearing a job you did not create. With EditRun only:
  change nothing on the failed job, `clone_job` it (copies parameters and input connection), `disconnect_jobs` the failed
  job from its downstream job, `connect_jobs` the clone, `queue_job` the clone. A failed job's parameters can still be edited
  before cloning.
- **Series named differently from the positions you hold**: positions are matched by tomostar name, which is the MDOC file
  name. If the coordinates carry a suffix the raw MDOC lacks (e.g. `_st`), copy the MDOC into your test directory under the
  name the coordinates use and keep the frames as symlinks; ts_import finds the frames from the MDOC's `SubFramePath`.
  Verify the frame lists are identical before trusting the mapping.
- **No dots in the space root's folder name.** With a space root whose folder name contains a dot (e.g. `sampleA_1.5x`), Extract particles
  (`ts_export_particles`) can write every path in `particles.star`, `particles_tomograms.star` and the optimisation set with a
  spurious `<folder name>/` prefix (relative to the PARENT of the space root), and the next RELION job dies with
  `MetaDataTable::read: File <folder name>/<id>/particles.star does not exist`. Renaming the folder (dot -> dash) and
  re-running (clone) gives correct `<id>/particles.star` paths. Check a fresh Extract output's
  `particles_optimisation_set.star`: its paths must start with the job id. Ask the user before naming or renaming a space root.
- **MissAlignment output has no CTF; template matching on it fails.** Tomograms and XMLs from an aligner ->
  MissAlignment -> Reconstruct chain without a CTF job came out with placeholder CTF in every XML (`<Param
  Name="Defocus" Value="1">`, a 1x1x1 `<GridCTF>` with `Value="0"`), and pytom template matching with `--warp-xml-file`
  on them failed (seen with an Etomo and with an Import alignments job upstream; in
  both, the XMLs going INTO MissAlignment had no CTF either, so whether MissAlignment would also drop an existing CTF
  fit is not settled - treat its output as CTF-free either way. Fix: connect a CTF estimation job to the MissAlignment
  output and reconstruct from the CTF job (re-run the Reconstruct job; tomograms reconstructed without CTF are not
  phase-flipped). Point everything that reads XMLs (template matching, extraction, M) at the CTF job's XMLs, not the
  MissAlignment job's. Check before any downstream step: `grep -c 'Node' <xml>` inside `<GridCTF>` should equal the
  tilt count, with defocus values in um (e.g. 2-4), not one node of 0. MissAlignment XMLs imported from a manual run
  in which `ts_ctf` ran afterwards (Pattern B) are fine: check the same way.
- **Import Warp metadata "N metadata files match no tilt series"**: harmless when the folder holds more series than your
  subset; the line that matters is `Replaced metadata for N of N tilt series`, near the TOP of the log.
- **QC works on Relay job directories**: `qc_summary.py <space root>/<job id> --cs <Cs>` on the CTF or Reconstruct job
  (CTF resolution, defocus, hand `inv`, tomogram present) and `--compare <other aligner job dir>` to show two alignment arms
  really differ. On an aligner job it shows the IMOD residual but no CTF (the CTF comes later).
- **Extract (or reconstruct) fails with `FileNotFoundException: .../<space root>/<N>/<movie>.tiff`** after importing XMLs
  from ANOTHER Relay project: those XMLs store every tilt's movie path relative to that project's job numbering
  (`../<id of its Motion & CTF job>/<movie>.tiff`), and `<N>` is that old id resolved in YOUR space (often your tilt-series
  import job, which holds no movies). Check with
  `grep -o -m1 '[^"> ]*<one movie name>[^"< ]*' <imported xml>`: it must read `../<your Motion & CTF job id>/...`. Fix, without
  touching any job directory (this rewrite is enough for WarpTools; for M, which also reads the raw movies, use absolute
  movie paths instead: m-refine `references/relay.md` "Movie paths"): copy the XMLs for your series into a folder of your own, `sed 's#\.\./<old id>/#../<your id>/#g'`
  each copy (only those relative paths carry the old number; same file size, still valid XML), point Import Warp metadata at
  that folder, and re-run (clone the finished import and the failed extract; see the clone recipe above). Creating your jobs
  in the same order as the original space (so the ids match) also avoids it. Imports from the SAME numbering (or from a
  project whose Motion & CTF job id happens to equal yours) work unchanged.
- **Space moved from another machine (e.g. a cluster session re-added as a Relay space): two stale path layers.**
  (1) Tilt-series XML `DataDirectory` = the old absolute path: harmless, because Relay rewrites it at staging to the upstream
  job directory, so the relative `../<id>/` movie paths still resolve. (2) The per-movie XMLs in the Motion & CTF job
  (`<movie>.xml`, `Movie DataDirectory="<old path>/frames"`): Extract particles (ts_export_particles) opens the raw movie headers
  through them and fails with `DirectoryNotFoundException: <old path>/frames` although every average exists. Check:
  `grep -ho 'DataDirectory="[^"]*"' <space root>/<Motion & CTF job>/*.xml | sort -u`. Fix without touching anyone's job
  directory: a folder of your own holding copies of the per-movie XMLs with `DataDirectory` set to where the frames live now,
  plus symlinks to everything else in the Motion & CTF job (`average/`, even/odd, ...); tilt-series XML copies whose movie
  paths point into that folder (relative to the upstream job directory Relay stages, or absolute); bring those in with
  Import Warp metadata. Verified: 52/52 series extracted after the fix. Whether to fix the user's own jobs in place is the user's decision.
