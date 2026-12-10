# Stage graph and decision points

| stage (skill) | needs | produces | typical compute | optional? |
|---|---|---|---|---|
| warptools-preprocess | movies or stacks, mdocs, gain ref, pixel size, dose | Warp project: motion/CTF, aligned tilt series, CTF, tomograms | GPU; hours per 50-100 series | core |
| teamtomo-preprocess | a Warp project (XMLs) or raw tilt series | tomograms from Warp XMLs, or TeamTomo alignments written back as a Warp arm | multi-GPU, 1 job | yes (TEAMTOMO_REPO) |
| pytom-pick | tomograms + Warp XMLs of the same geometry, a template map | merged coordinate STAR (TM pixels, tomostar names), per-tomogram counts | 1 GPU per tomogram: ~10 min at bin8, ~40 min at bin4 | yes (PYTOM_ENV); or a user-supplied STAR from any picker |
| relion-refine | Warp project, particle STAR, reference, mask | particle series, Refine3D dir, half maps, postprocess, FSC | multi-GPU, hours-days | core |
| tomodrgn-run | export with `--dont_premultiply`, a consensus refinement | VAE, k-means classes, selection STARs | 1 GPU, hours | yes (TOMODRGN_ENV) |
| m-refine | a RELION refinement + its Warp project | cloned M population, per-round half maps, refined geometry/CTF | multi-GPU, hours per round | yes (MCore) |
| chimerax-figures | maps (+ half maps, locres, models) | .cxc + bundle to open in ChimeraX | none (local render) | yes |

Decision points the director must put to the user (not decide silently):
1. **Alignment method** (fiducial / patch / AreTomo / TeamTomo) - gold beads present? compare arms on a few series first.
2. **Defocus hand** - after alignment, before CTF (`ts_defocus_hand --check`).
3. **Particle source** - which STAR, at what pixel size, how many per tomogram; sanity-check positions on a tomogram.
   With pytom-pick: template source and hand (both hands on 3-4 tomograms when the template is not from these
   particles), TM pixel, diameter, extraction cut-off; validate picks by coarse extraction + classification.
4. **Reference** - external EMDB map (low-pass, correct box/pixel, `--firstiter_cc`) or de novo.
5. **Map hand vs. reference/model** - after the first good refinement; record in `decisions`.
6. **tomoDRGN classes to keep** - the user chooses from the class-review aid; never auto-select.
7. **When to stop M rounds** - a round that does not improve the fixed-mask FSC, or whose cross-FSC suggests
   overfitting, ends the schedule.
8. **Re-pick after M?** - once M has refined the geometry: reconstruct tomograms from the refined tilt series and
   template-match again with the refined map (pytom-pick "Re-pick after refinement"); worth it when the first picks
   came from a poor template or poor tomograms. Adopt the new set only after it is validated and compared.
Validate the chain on 2-3 tilt series before committing a full dataset.
