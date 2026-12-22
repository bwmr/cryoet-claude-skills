#!/bin/bash
#SBATCH --job-name=r5_class3d
#SBATCH --nodes=1
#SBATCH --time=1-00:00:00
# =============================================================================
# class3d.sbatch - RELION 5 particle-series 3D classification (relion_refine_mpi without --auto_refine), two modes:
#   ALIGN=1  fast alignment: usually K=1, LOCAL searches around the input poses (template-matching / refine angles),
#            small offset range, E-step limited to the binned Nyquist. GPU.
#   ALIGN=0  classification without alignment (--skip_align): K 4-6, run a T sweep (0.5/1/2/4) as separate jobs.
#            CPU ONLY - RELION does no GPU work without alignment (unless Blush): submit with `cryoet_submit cpu`.
# See references/classification.md for when to use which and how to read the result.
#
#   source "${CLAUDE_SKILL_DIR}/scripts/_lib/cryoet_config.sh"
#   ALIGN=1: CRYOET_SBATCH_OPTS="--chdir=<PROJECT> --ntasks=3 --cpus-per-task=8 --mem=<G>G -o <OUT>/slurm_%j.out" \
#            IOS=<..abspath_optimisation_set.star> REF=<ref> OUT=<Class3D/jobNNN> DIAM=<A> ALIGN=1 K=1 TAU=4 \
#            cryoet_submit gpu 2 12:00:00 "${CLAUDE_SKILL_DIR}/scripts/class3d.sbatch"
#   ALIGN=0: CRYOET_SBATCH_OPTS="--chdir=<PROJECT> --ntasks=5 --cpus-per-task=4 --mem=<G>G -o <OUT>/slurm_%j.out" \
#            IOS=<..> REF=<consensus map> MASK=<mask> OUT=<..> DIAM=<A> ALIGN=0 K=5 TAU=4 \
#            cryoet_submit cpu 0 08:00:00 "${CLAUDE_SKILL_DIR}/scripts/class3d.sbatch"
# Required env: IOS, REF (on the export grid), OUT (job dir; run root $OUT/run), DIAM (A; ~90% of the box in A is the
#   TomoGuide default), ALIGN (0|1), K (classes), TAU (--tau2_fudge).
# Optional env: MASK (solvent mask; for ALIGN=0 a mask around the region that differs focuses the classification),
#   ITER (25), INI_HIGH (40; slightly above the current resolution), STRICT_HIGHRES (A: --strict_highres_exp, e.g. the
#   binned Nyquist 2 x pixel), FIRST_PEAK (1 = --ctf_intact_first_peak, early coarse rounds), SIGMA_ANG (3 deg local
#   prior, ALIGN=1), HEALPIX (3 = 7.5 deg, ALIGN=1), OFFRANGE/OFFSTEP (EXPORT pixels, 2/1), MODE (preread|scratch|none,
#   default none = read in place), POOL (10), PAD (2), EXTRA_FLAGS, NGPU, NMPI, NJ.
# Resubmitting the same command continues from the newest complete iteration.
# Monitor: grep _rlnChangesOptimalClasses $OUT/run_it???_optimiser.star ; relion_star_printtable
#   $OUT/run_itNNN_model.star data_model_classes rlnClassDistribution rlnEstimatedResolution
# =============================================================================
set -eo pipefail
if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then sed -n '/^# ====/,/^# ====/p' "$0"; exit 0; fi
CRYOET_LIB="${CRYOET_LIB:-$(cd "$(dirname "$0")" && pwd)/_lib}"
source "$CRYOET_LIB/cryoet_config.sh" || exit 2
: "${IOS:?}" "${REF:?}" "${OUT:?}" "${DIAM:?}" "${ALIGN:?0|1}" "${K:?}" "${TAU:?}"

if [[ -n "${SLURM_GPUS_ON_NODE:-}" ]]; then NGPU=${NGPU:-$SLURM_GPUS_ON_NODE}
elif [[ -n "${CUDA_VISIBLE_DEVICES:-}" ]]; then NGPU=${NGPU:-$(awk -F, '{print NF}' <<< "$CUDA_VISIBLE_DEVICES")}; fi
NGPU=${NGPU:-0}; NMPI=${NMPI:-${SLURM_NTASKS:-3}}; NJ=${SLURM_CPUS_PER_TASK:-${NJ:-4}}
JOBID=${SLURM_JOB_ID:-local$$}
echo "=== RELION class3d: job ${JOBID} on $(hostname) $(date) | ALIGN ${ALIGN} K ${K} T ${TAU} | GPUs ${NGPU} MPI ${NMPI} x ${NJ}"
if [[ "${ALIGN}" == 1 ]]; then (( NGPU >= 1 )) || { echo "ERROR: ALIGN=1 needs GPUs (cryoet_submit gpu N)" >&2; exit 1; }
elif (( NGPU > 0 )); then echo "WARNING: ALIGN=0 does no GPU work - submit it as a CPU job next time"; fi
mkdir -p "${OUT}"
[[ -f "${OUT}/RELION_JOB_EXIT_SUCCESS" ]] && { echo "already finished"; exit 0; }
export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}"
cryoet_activate relion || exit 2
export OMP_NUM_THREADS=${NJ} SRUN_CPUS_PER_TASK=${NJ} SLURM_CPU_BIND=none OMPI_MCA_hwloc_base_binding_policy=none

CKPT=$(find "${OUT}" -maxdepth 1 -name 'run_it*_optimiser.star' 2>/dev/null | sort -V | tail -1)
SCR=""; IO=()
case "${MODE:-none}" in
  preread) IO=(--preread_images) ;;
  scratch) SCR=$(cryoet_scratch relion) && mkdir -p "$SCR" && IO=(--scratch_dir "$SCR") ;;
  none) ;;
  *) echo "ERROR: MODE preread|scratch|none" >&2; exit 1 ;;
esac
trap '[[ -n "$SCR" ]] && rm -rf "$SCR"' EXIT
RUNTIME=(--dont_combine_weights_via_disc --pool "${POOL:-10}" --pad "${PAD:-2}" --j "${NJ}" "${IO[@]}"
         --pipeline_control "${OUT}/")
(( NGPU > 0 )) && [[ "${ALIGN}" == 1 ]] && RUNTIME+=(--gpu "$(seq -s: 0 $((NGPU - 1)))")
if [[ -n "${CKPT}" ]]; then
    echo "CONTINUE from $(basename "${CKPT}")"; ARGS=(--continue "${CKPT}" --o "${OUT}/run" "${RUNTIME[@]}")
else
    ARGS=(--ios "${IOS}" --ref "${REF}" --o "${OUT}/run" --K "${K}" --tau2_fudge "${TAU}" --iter "${ITER:-25}"
          --particle_diameter "${DIAM}" --sym C1 --ctf --flatten_solvent --zero_mask --ini_high "${INI_HIGH:-40}"
          --oversampling 1 --scale)
    [[ -n "${MASK:-}" ]] && ARGS+=(--solvent_mask "${MASK}")
    [[ -n "${STRICT_HIGHRES:-}" ]] && ARGS+=(--strict_highres_exp "${STRICT_HIGHRES}")
    [[ "${FIRST_PEAK:-0}" == 1 ]] && ARGS+=(--ctf_intact_first_peak)
    if [[ "${ALIGN}" == 1 ]]; then
        ARGS+=(--healpix_order "${HEALPIX:-3}" --sigma_ang "${SIGMA_ANG:-3}" --offset_range "${OFFRANGE:-2}"
               --offset_step "${OFFSTEP:-1}")
    else
        ARGS+=(--skip_align)
    fi
    ARGS+=(${EXTRA_FLAGS:-} "${RUNTIME[@]}")
fi
LOG=${OUT}/relion_${JOBID}.log
echo "relion_refine_mpi ${ARGS[*]}" | tee -a "${LOG}"
rc=0; cryoet_mpirun "${NMPI}" relion_refine_mpi "${ARGS[@]}" >> "${LOG}" 2>&1 || rc=$?
echo "exit ${rc} at $(date)"
for f in $(find "${OUT}" -maxdepth 1 -name 'run_it*_optimiser.star' | sort -V | tail -3); do
    printf '%s  ' "$(basename "$f")"; awk '$1=="_rlnChangesOptimalClasses"{print "ChangesOptimalClasses", $2}' "$f"
done
M=$(find "${OUT}" -maxdepth 1 -name 'run_it*_model.star' | sort -V | tail -1)
[[ -n "$M" ]] && command -v relion_star_printtable >/dev/null && \
    relion_star_printtable "$M" data_model_classes rlnReferenceImage rlnClassDistribution rlnEstimatedResolution || true
[[ -f "${OUT}/RELION_JOB_EXIT_SUCCESS" ]] && exit 0
exit "${rc}"
