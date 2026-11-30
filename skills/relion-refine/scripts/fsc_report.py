#!/usr/bin/env python3
"""Honest FSC readout from a relion_postprocess `postprocess.star` (stdlib, Python 3.6+). Read-only.

    python3 fsc_report.py <job_dir>/postprocess.star [--fscrand-res 12]

Prints the FSC 0.143 resolution (RELION's _rlnFinalResolution), the B-factor if present, and fscrand_hi = the largest
|phase-randomised masked FSC| at resolutions finer than --fscrand-res (default 12 A). fscrand_hi <= 0.05 means the mask
is not leaking signal into the FSC; above that the mask is too tight or has sharp edges. Exit 0 if it is OK, 1 if not,
2 if the file cannot be read. It cannot see cross-half duplicate particles (run dedup_audit.py before refining for that).
This is the same test postprocess.sbatch applies, usable on the postprocess.star that Relay's Post-processing job writes.
"""
import argparse, sys


def parse(path):
    """Return ({general key: value}, [fsc row dicts]) from the data_general and data_fsc blocks."""
    general, rows, cols, block = {}, [], [], None
    for raw in open(path):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("data_"):
            block, cols = line[5:], []
            continue
        if block == "general" and line.startswith("_rln"):
            parts = line.split()
            if len(parts) >= 2:
                general[parts[0]] = parts[1]
        elif block == "fsc":
            if line.startswith("loop_"):
                cols = []
            elif line.startswith("_rln"):
                cols.append(line.split()[0])
            elif cols:
                vals = line.split()
                if len(vals) >= len(cols):
                    rows.append(dict(zip(cols, vals)))
    return general, rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("star")
    ap.add_argument("--fscrand-res", type=float, default=12.0, help="only resolutions finer than this (A) count")
    a = ap.parse_args()
    try:
        general, rows = parse(a.star)
    except OSError as e:
        print("cannot read %s: %s" % (a.star, e), file=sys.stderr)
        return 2
    rand = "_rlnCorrectedFourierShellCorrelationPhaseRandomizedMaskedMaps"
    if not rows or rand not in rows[0] or "_rlnAngstromResolution" not in rows[0]:
        print("no phase-randomised FSC column in %s (was a mask given to relion_postprocess?)" % a.star, file=sys.stderr)
        return 2
    hi = 0.0
    for r in rows:
        try:
            res, x = float(r["_rlnAngstromResolution"]), abs(float(r[rand]))
        except ValueError:
            continue
        if res < a.fscrand_res and x > hi:
            hi = x
    ok = hi <= 0.05
    print("FSC 0.143: %s A   B-factor: %s   fscrand_hi: %.3f (res < %g A)   -> %s" % (
        general.get("_rlnFinalResolution", "?"), general.get("_rlnBfactorUsedForSharpening", "n/a"), hi,
        a.fscrand_res, "mask OK" if ok else "MASK TOO TIGHT - dilate and re-run"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
