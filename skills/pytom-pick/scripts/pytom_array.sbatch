#!/bin/bash
#SBATCH --job-name=pytom_tm
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:30:00
# =============================================================================
# pytom_array.sbatch - pytom-match-pick template matching, ONE tomogram per array task, then candidate extraction.
# Per-tomogram tilt angles, per-tilt defocus and accumulated dose come from the Warp tilt-series XML
# (--warp-xml-file), so the tomograms must come from that geometry (same XMLs, same processing folder / Relay job).
#
#   source "${CLAUDE_SKILL_DIR}/scripts/_lib/cryoet_config.sh"
#   ls <TOMO_DIR>/*_<ANGPIX>.mrc | wc -l                     # N tomograms -> --array=0-(N-1)
#   CRYOET_SBATCH_OPTS="--array=0 -o <RESULTSDIR>/logs/%x_%A_%a.out" \
#   TOMO_DIR=<dir> ANGPIX=<tag>Apx XML_DIR=<dir with <series>.xml> TEMPLATE=<tpl.mrc> MASK=<mask.mrc> DIAMETER=<A> \
#   RESULTSDIR=<dir> [TMASK_DIR=<dir>] cryoet_submit gpu 1 00:30:00 "${CLAUDE_SKILL_DIR}/scripts/pytom_array.sbatch"
#   (test task 0 first; then --array=1-<N-1>%<max parallel>; finer-pixel tasks need more --mem and time, see SKILL.md section 6)
#
# Required env: TOMO_DIR, ANGPIX (filename tag between the series name and .mrc, e.g. 11.33Apx), XML_DIR, TEMPLATE,
#   MASK, DIAMETER (particle diameter in A: sets the angular step when ANGSEARCH is empty, and the extraction
#   exclusion radius), RESULTSDIR.
# Optional env: ANGSEARCH (10 deg, tuned for ribosome-sized particles; empty = derived from DIAMETER), SPLIT ("1 1 1"; "2 2 1" at bin4 to fit GPU memory),
#   TMASK_DIR (tomogram masks <tomo stem>_mask.mrc; empty = none), HIGHPASS (400 A, ribosome-tuned), RANDOM_PHASE (1),
#   PER_TILT (0; 1 = --per-tilt-weighting), CTF_MODEL (empty; phase-flip = template weighted as for phase-flipped
#   tomograms) - TomoGuide uses both; off by default (not tested as an arm here), test them on pilot tomograms,
#   NONSPHERICAL (0; 1 only with a non-spherical template mask), NCAND (2000, max peaks),
#   NFP (1 = --number-of-false-positives for the automatic cut-off), CUTOFF (empty; -1 forces NCAND peaks),
#   EXTRA_TM / EXTRA_EXTRACT (more flags), TOMO_LIST (file with tomogram paths, one per line; overrides the glob),
#   TASK (index; default SLURM_ARRAY_TASK_ID, for SCHEDULER=none loops), GPU_IDS ("0").
# A finished matching (<RESULTSDIR>/<stem>_job.json present) is skipped; extraction always re-runs (cheap), so a
# cut-off change is: resubmit with new NFP/CUTOFF/NCAND.
# =============================================================================
set -eo pipefail
if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then sed -n '/^# ====/,/^# ====/p' "$0"; exit 0; fi
CRYOET_LIB="${CRYOET_LIB:-$(cd "$(dirname "$0")" && pwd)/_lib}"
source "$CRYOET_LIB/cryoet_config.sh" || exit 2
: "${TOMO_DIR:?}" "${ANGPIX:?}" "${XML_DIR:?}" "${TEMPLATE:?}" "${MASK:?}" "${DIAMETER:?}" "${RESULTSDIR:?}"
ANGSEARCH=${ANGSEARCH-10}; SPLIT=${SPLIT:-1 1 1}; HIGHPASS=${HIGHPASS:-400}; RANDOM_PHASE=${RANDOM_PHASE:-1}
NCAND=${NCAND:-2000}; NFP=${NFP:-1}; GPU_IDS=${GPU_IDS:-0}
TASK=${TASK:-${SLURM_ARRAY_TASK_ID:?set TASK or submit as an array}}
cryoet_activate pytom || exit 2
mkdir -p "$RESULTSDIR"

if [[ -n "${TOMO_LIST:-}" ]]; then mapfile -t TOMOS < "$TOMO_LIST"
else mapfile -t TOMOS < <(find "$TOMO_DIR" -maxdepth 1 -name "*_${ANGPIX}.mrc" | sort); fi
(( ${#TOMOS[@]} > 0 )) || { echo "ERROR: no *_${ANGPIX}.mrc in $TOMO_DIR" >&2; exit 1; }
(( TASK < ${#TOMOS[@]} )) || { echo "ERROR: task $TASK >= ${#TOMOS[@]} tomograms" >&2; exit 1; }
TOMO=${TOMOS[$TASK]}
stem=$(basename "${TOMO%.mrc}")            # e.g. TS_01_11.33Apx
series=${stem%_"$ANGPIX"}                  # e.g. TS_01  (= Warp XML / tomostar name)
XML=$XML_DIR/$series.xml
[[ -s $XML ]] || { echo "ERROR: no Warp XML $XML for $stem" >&2; exit 1; }
job_json=$RESULTSDIR/${stem}_job.json
echo "task $TASK on $(hostname): $series ($stem) -> $RESULTSDIR"
command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

TMFLAGS=(-t "$TEMPLATE" -m "$MASK" -v "$TOMO" -d "$RESULTSDIR" --particle-diameter "$DIAMETER"
         --warp-xml-file "$XML" --high-pass "$HIGHPASS" --volume-split $SPLIT -g $GPU_IDS)
[[ -n "$ANGSEARCH" ]] && TMFLAGS+=(--angular-search "$ANGSEARCH")
[[ "${PER_TILT:-0}" == 1 ]] && TMFLAGS+=(--per-tilt-weighting)
[[ -n "${CTF_MODEL:-}" ]] && TMFLAGS+=(--tomogram-ctf-model "$CTF_MODEL")
[[ "$RANDOM_PHASE" == 1 ]] && TMFLAGS+=(--random-phase-correction --rng-seed 69)
[[ "${NONSPHERICAL:-0}" == 1 ]] && TMFLAGS+=(--non-spherical-mask)
if [[ -n "${TMASK_DIR:-}" ]]; then
    TM=$TMASK_DIR/${stem}_mask.mrc; [[ -s $TM ]] || { echo "ERROR: tomogram mask $TM missing" >&2; exit 1; }
    TMFLAGS+=(--tomogram-mask "$TM")
fi
if [[ -f $job_json ]]; then
    echo "found $job_json, skipping matching"
else
    # shellcheck disable=SC2086
    pytom_match_template.py "${TMFLAGS[@]}" ${EXTRA_TM:-}
fi
EXFLAGS=(-j "$job_json" -n "$NCAND" --particle-diameter "$DIAMETER" --number-of-false-positives "$NFP")
[[ -n "${CUTOFF:-}" ]] && EXFLAGS+=(-c "$CUTOFF")
[[ -n "${TMASK_DIR:-}" ]] && EXFLAGS+=(--tomogram-mask "$TMASK_DIR/${stem}_mask.mrc")
# shellcheck disable=SC2086
pytom_extract_candidates.py "${EXFLAGS[@]}" ${EXTRA_EXTRACT:-}
ST=$RESULTSDIR/${stem}_particles.star
n=$(awk 'NF>5 && $1 ~ /^-?[0-9.]+$/' "$ST" | wc -l)
echo "extracted $n candidates for $series ($ST)"
