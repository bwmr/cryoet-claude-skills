#!/usr/bin/env python3
"""Merge per-tomogram pytom-match-pick STARs into one coordinate STAR for Warp/Relay, with counts per tomogram.

  merge_picks.py --in 'results-<full>/*_particles.star' --angpix-tag <tag>Apx --out picks_<full>.star
  merge_picks.py --in 'results-<sub>/*_particles.star' --angpix-tag <tag>Apx --out picks_<sub>.star \
      --exclude-near picks_<full>.star --radius 50          # drop subunit picks within 50 A of a full-particle pick
  merge_picks.py ... --compare old_picks.star --radius 50  # new / kept / lost vs an existing set (per tomogram)

Tomogram names: pytom writes rlnMicrographName = the tomogram file stem (e.g. TS_01_<tag>Apx). The stem is cut back to
the series name (strip --angpix-tag, any --strip-prefix such as rec_) and written as <series><--name-suffix>
(default .tomostar, which Warp ts_export_particles and Relay "Import particle positions" (Relay) match). Coordinates stay in
TM pixels (rlnDetectorPixelSize, kept): give that pixel to the importer (COORDS_ANGPIX; Relay PixelSize).
Distances for --exclude-near / --compare are in Angstrom, using that file's rlnDetectorPixelSize unless an explicit pixel
is given (--angpix-exclude for --exclude-near, --angpix-other for --compare; it always wins; Angstrom coordinates -> 1).
The two are separate on purpose: excluding near the full-particle picks (TM pixel, column correct) while comparing with a
RELION set (stale column) is the usual combination. Give it for every RELION/Relay refinement STAR: their
per-particle rlnDetectorPixelSize is the STALE picking pixel while the coordinates are in the export pixel (optics
rlnImagePixelSize) - trusting the column turns every "kept" into "lost" + "new". Works with any STAR whose particle loop has
rlnCoordinateX/Y/Z and rlnMicrographName or rlnTomoName.
"""
import argparse
import glob
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_lib"))
import starlite  # noqa: E402


def loop_block(blocks):
    for b in blocks.values():
        if b.loop and "_rlnCoordinateX" in b.cols:
            return b
    raise SystemExit("no particle loop with _rlnCoordinateX")


def name_col(b):
    for c in ("_rlnTomoName", "_rlnMicrographName"):
        if c in b.cols:
            return c
    raise SystemExit("no _rlnTomoName / _rlnMicrographName column")


def series_of(name, tag, prefixes):
    s = os.path.basename(name)
    for ext in (".tomostar", ".mrc", ".star"):
        if s.endswith(ext):
            s = s[: -len(ext)]
    if tag and s.endswith("_" + tag):
        s = s[: -len(tag) - 1]
    for p in prefixes:
        if p and s.startswith(p):
            s = s[len(p):]
    return s


def points(path, tag, prefixes, angpix_default):
    b = loop_block(starlite.read(path))
    nc = name_col(b)
    pc = b.col("_rlnDetectorPixelSize") if "_rlnDetectorPixelSize" in b.cols else None
    ix, iy, iz, inn = b.col("_rlnCoordinateX"), b.col("_rlnCoordinateY"), b.col("_rlnCoordinateZ"), b.col(nc)
    out = defaultdict(list)
    for r in b.rows:
        # An explicit pixel wins: RELION/Relay outputs keep a STALE per-particle rlnDetectorPixelSize (the picking
        # pixel) while their coordinates are in the export pixel (optics rlnImagePixelSize).
        a = angpix_default if angpix_default is not None else (float(r[pc]) if pc is not None else None)
        if a is None:
            raise SystemExit("%s has no _rlnDetectorPixelSize: pass --angpix-other / --angpix-exclude" % path)
        out[series_of(r[inn], tag, prefixes)].append((float(r[ix]) * a, float(r[iy]) * a, float(r[iz]) * a))
    return out


def near(p, pts, r2):
    return any((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2 <= r2 for q in pts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="inp", required=True, nargs="+", help="per-tomogram STARs (globs ok)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--angpix-tag", default="", help="tomogram filename tag to strip, e.g. 11.33Apx")
    ap.add_argument("--strip-prefix", nargs="*", default=["rec_"])
    ap.add_argument("--name-suffix", default=".tomostar", help="appended to the series name ('' = bare name)")
    ap.add_argument("--exclude-near", help="STAR whose picks remove these picks within --radius A (e.g. the full-particle picks)")
    ap.add_argument("--compare", help="existing STAR: report new / kept / lost per tomogram within --radius A")
    ap.add_argument("--radius", type=float, default=50.0, help="A")
    ap.add_argument("--angpix-other", type=float, default=None, help="coordinate pixel of --compare (overrides its rlnDetectorPixelSize)")
    ap.add_argument("--angpix-exclude", type=float, default=None, help="coordinate pixel of --exclude-near (overrides its column)")
    a = ap.parse_args()

    files = sorted({f for g in a.inp for f in glob.glob(g)})
    if not files:
        raise SystemExit("no input STARs match %s" % a.inp)
    r2 = a.radius ** 2
    excl = points(a.exclude_near, a.angpix_tag, a.strip_prefix, a.angpix_exclude) if a.exclude_near else {}
    merged, cols, counts, dropped = None, None, Counter(), Counter()
    for f in files:
        b = loop_block(starlite.read(f))
        nc = name_col(b)
        rows = list(b.rows)
        if cols is None:
            cols, merged = list(b.cols), starlite.Block(b.name)
            merged.cols, merged.loop = list(b.cols), True
        elif b.cols != cols:
            raise SystemExit("%s: columns differ from %s" % (f, files[0]))
        a_px = b.col("_rlnDetectorPixelSize") if "_rlnDetectorPixelSize" in b.cols else None
        for r in rows:
            s = series_of(r[b.col(nc)], a.angpix_tag, a.strip_prefix)
            if excl:
                px = float(r[a_px]) if a_px is not None else 1.0
                p = tuple(float(r[b.col(c)]) * px for c in ("_rlnCoordinateX", "_rlnCoordinateY", "_rlnCoordinateZ"))
                if near(p, excl.get(s, ()), r2):
                    dropped[s] += 1
                    continue
            r = list(r)
            r[b.col(nc)] = s + a.name_suffix
            merged.rows.append(r)
            counts[s] += 1
    starlite.write(a.out, {merged.name: merged})
    print("wrote %s: %d picks in %d tomograms from %d files%s" % (a.out, sum(counts.values()), len(counts), len(files),
          (", %d dropped within %.0f A of %s" % (sum(dropped.values()), a.radius, a.exclude_near)) if excl else ""))
    old = points(a.compare, a.angpix_tag, a.strip_prefix, a.angpix_other) if a.compare else None
    new_pts = points(a.out, "", [], None) if old is not None else None
    print("%-40s %7s %7s" % ("tomogram", "picks", "dropped") + ("  %7s %7s %7s" % ("new", "kept", "lost") if old else ""))
    tot = Counter()
    for s in sorted(set(counts) | set(dropped)):
        line = "%-40s %7d %7d" % (s, counts[s], dropped[s])
        if old is not None:
            mine, theirs = new_pts.get(s, []), old.get(s, [])
            kept = sum(1 for q in theirs if near(q, mine, r2))
            new = sum(1 for p in mine if not near(p, theirs, r2))
            line += "  %7d %7d %7d" % (new, kept, len(theirs) - kept)
            tot.update(new=new, kept=kept, lost=len(theirs) - kept)
        print(line)
    if old is not None:
        skip = sorted(set(old) - set(counts) - set(dropped))
        print("TOTAL over these tomograms: new %d, kept %d, lost %d (radius %.0f A); %d tomograms only in the old set "
              "(%d picks) not compared" % (tot["new"], tot["kept"], tot["lost"], a.radius, len(skip),
                                           sum(len(old[s]) for s in skip)))


if __name__ == "__main__":
    main()
