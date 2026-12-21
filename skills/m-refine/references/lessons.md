# M lessons (general form: symptom -> check)

Behaviour below was read from, or confirmed against, the Warp 2.0 source; re-check after a Warp upgrade.

- **Mask convention.** M grows any input mask by ~3 x Softness (Softness = GlobalRes / (2 x pixel)), i.e. ~1.5 x
  GlobalRes in A of dilation plus a cosine edge. On identical poses M's number comes out worse than RELION's; never
  compare them. Measure everything on the RELION soft mask (`measure_halfmaps.py`).
- **Iter 0 = transfer cost.** M iter 0 on RELION's poses, measured on RELION's mask, should land within a few tenths
  of an A of the RELION result. A larger gap means a transfer problem (pixel size in the half-map headers, mask grid,
  particle coordinates units, hand).
- **Cross-FSC ~0 against the guard = frame offset, not a bad map.** A species created from a RELION refinement whose
  frame differs from the guard's (relion-refine lessons: local-only refine keeps the priors' frame) measures ~0.08 at
  20 A. Fit the half-maps rigidly into the guard/mask frame first, then measure. `measure_halfmaps.py`'s GUARD verdict
  between a RELION row and an M iteration-0 row is not meaningful (nothing was fitted in between).
- **M's stored *_mask.mrc is the tight BINARY input** - measuring on it gives fscrand_hi far above 0.05.
- **Rescale a mask by pixel size before padding** to a different box, or it shrinks in A and fakes a better number
  (fscrand_hi jumps). `measure_halfmaps.py` does this.
- **Inherited image warp is real signal.** Zeroing or resizing it costs resolution that pose refinement does not
  recover. It is frame-locked to the tilt-series alignment: never carry it (or poses) into a different alignment -
  reused poses after an alignment change give a map that is many A worse.
- **Resize trap** (image AND volume warp): any size passed to `--refine_imagewarp` / `--refine_volumewarp` other than
  the stored one resamples the field. The size stored in the population's LastRefinementOptions is an inert default;
  the XML grid dimensions are what count (xml_diff prints them on change).
- **Volume warp may not engage** - check that GridVolumeWarp* actually changed (xml_diff).
- **Pose refinement vs good poses.** On culled/sparse sets M pose refinement can steadily erase the gain from
  culling, even with a matched reference. Discriminator: particles per tilt series.
- **Shared-term overfitting** shows as own-FSC up, cross-FSC down (and sometimes fscrand rising). Revert.
- **Cross-FSC** must use the unfiltered half-map average and the same reference file for a whole series of rounds
  (iter 0 included); an unsharpened map is the better reference (a sharpened map works but reads lower).
- **The RELION map is not an independent guard beyond its own resolution.** `run_class001.mrc` comes from the same
  particles and poses as M's half-maps, so above the RELION resolution its cross-FSC is shared noise: inflated at
  iter 0 and falling as soon as M moves poses - a real gain then reads as overfitting. Symptom: own-FSC up, both
  half-maps up, cross-FSC vs RELION down mostly at fine resolution. Check: cross-FSC vs an external map of the same
  complex (hand- and pixel-matched) - if it rises too, the gain is real. Prefer such a map (or a held-out-particle
  reconstruction) as `GUARD_REF`; with only the RELION map, score cross-FSC coarser than the RELION resolution
  (`GUARD_REF_KIND=relion RELION_RES=..`).
- **Iter-0 audit noise.** MCore's first write turns empty `ZernikeCoeffsOdd/Even` into zero lists and fills a
  placeholder `VolumeDimensionsAngstrom` Z (1 -> the tomogram thickness). Neither is a refined value; `xml_diff.py`
  compares numerically and reports them as `ok`/`info`. If an audit still flags iter 0, read `check_transfer.py`'s
  verdict (it runs regardless) before treating the population as broken.
- **Rewritten tomostars orphan particles**: species particles are matched to series by a hash of the series name +
  the start of its `.tomostar`; after a rewrite every series falls below `--min_particles` and is skipped - a very fast
  round with no "Final score" lines.
- **Box exactly 128 px** - silent no-op (see SKILL.md).
- **One pixel size for all species in a population (seen once, Warp 2.0 / Relay).** Two species at different pixel
  sizes (one created at the coarser export pixel, one at a finer one) ran fine, but MCore iter 0 rebuilt the coarser
  species at the finer species' pixel size: its map came out magnified by the pixel ratio while the header kept the
  coarse pixel size. Symptom: that species measures several A worse than its RELION map on the same mask, its cross-FSC
  to the RELION map is ~0 even at 20 A, its own half-maps still agree at low resolution, and `check_transfer.py`
  passes; the other species looks normal, and the same species alone in a population is fine. Check: `m_status.py`
  refuses a population whose species pixel sizes differ; to confirm on a finished round, rescale the map by the pixel
  ratio and correlate it with the RELION map (~0.95 after rescaling vs ~0.3-0.45 before). Fix: create every species
  at one pixel size (`--angpix_resample`, Relay `AngPixResample`), usually the finest, then run iter 0 again.
- **Compare particle sets in A, not pixels.** Two exports of the same tomograms at different pixel sizes have
  `_rlnCoordinate*` in different units (each set's `_rlnTomoTiltSeriesPixelSize` for WarpTools exports). Convert with
  `coord * pixel - origin_A` before deduplicating or checking overlap between species: comparing raw pixels makes the
  overlap look much smaller (or larger) than it is. Put particles that belong to the same complex in only one species.
- **Runtime/memory**: `--perdevice` > 1 needs spare VRAM (fine on 80 GB cards at moderate boxes); host RAM of a few
  hundred GB is normal. Tilt movies and magnification are the slow terms.
- **Logs**: refine-log names differ between builds (e.g. `000000-refine-<series>.log`); a too-specific glob finds
  nothing silently.
- **Weight threshold**: the CLI default `--weight_threshold 0.05` is used; the value stored in the .population is not.
  At high total dose it Fourier-crops late tilts around 5-6 A - only a limit for sub-5 A work.
- **MCore --iter 0 rewrites every XML byte-wise** (new attributes) without changing values - diff parsed values.
- `relion_tomo_reconstruct_particle` / `relion_reconstruct` cannot reconstruct WarpTools particle series; M (iter 0)
  or relion_refine can.
- **Single-series WarpTools reruns rewrite processed_items.json wholesale** - keep a copy in every population
  (create_population and every snapshot do).
- **`--min_particles` counts all species** in a series, so a sparse species can be refined on the strength of a
  dense companion.
- **Iter-0 gap from weighting, not transfer.** M iter 0 has no fitted per-tilt weights while RELION estimates per-tilt
  noise, so iter 0 can measure ~1 A worse than RELION on the same mask with exact positions (check_transfer) and a high
  cross-FSC to the RELION map. Re-judge the transfer after round 1 + per-tilt weights before calling it a transfer problem.
- **Weights pattern (one live test).** Fit per-tilt weights once after the first geometry round; fit per-series weights
  after a plateau (the largest single gain in that test, down-weighting the worse series). Re-fitting per-tilt weights after
  the geometry had moved, or per-tilt + per-series together, made it worse. Judge every weights fit like a round.
- **EstimateWeights needs a preceding refinement pass**: it reads `refinement_temp/<source>/<TS>_fsc.mrc`, which only an
  MCore run with `--iter` >= 1 writes; after `--iter 0` it crashes ("No items with FSC data found").
- **Magnification is a pixel-size calibration.** `--refine_mag` settles the anisotropic part in a couple of rounds, but the
  isotropic part moves only ~0.1-0.2% per MCore invocation (more `--iter` does not speed it up) and can take ~25 rounds to
  walk a few-percent pixel error, while own-FSC creeps up and the cross-FSC to an external map rises from the scale match
  itself (not resolution). Compare with the site calibration (`cryoet_calibrated_pixel`, config `PIXEL_CALIBRATION`) or
  scan the map's voxel size against an EMDB map (ChimeraX `fitmap` per `volume voxelSize`, from a correct global fit);
  calibrate and fix the pixel upstream rather than spending rounds. Report resolutions as nominal with the scale caveat.
- **CTF refinement near 9-10 A gains nothing**: raising `--ctf_minresolution` to let `--ctf_defocus` run at ~9.5 A gave no
  gain and an unstable astigmatism angle; the default gate (8 A) is right.
- **`MTools create_source` reads the raw first movie of every series** (data hash) at XML `DataDirectory` + `MoviePath`, which
  WarpTools never touches: XMLs that extract fine can still fail here when movie paths are relative to another project.
- **External guards and noise.** Against an external map, cross-FSC samples near zero carry no signal; judge the guard only
  where it is clearly above noise (`measure_halfmaps.py` skips samples < 0.05 before and after).
- **OPEN**: do series skipped by `--min_particles` still contribute to the reconstruction? The source skips only the
  refinement step for them (TiltSeries.MPARefinement.cs); the reconstruction path is unverified. Check before relying.

- **Image-warp and volume-warp grids live in different frames.** `--refine_imagewarp WxH` is laid over the raw tilt
  image (acquisition orientation, `GridMovementX Width x Height`), `--refine_volumewarp XxYxZxT` over the tomogram.
  With a tilt axis near 90 deg (here 86.6 deg, 5760x4092 frames -> 4092x5760 tomograms) the aspects are opposite:
  image warp 6x4, volume warp 6x8. A 4x6 image grid on those frames was a portrait grid on landscape images (it
  still matched 3x3 in round 1, but is not the intended test). Read the frame size and `<AxisAngle>` first.
