#!/usr/bin/env python3
"""Fit an external (EMDB) map onto an M species grid in both hands and write it as a cross-FSC guard map.

  fit_guard.py --ref emd.map --target half1.mrc [--target2 half2.mrc] --out guard.mrc [--sigma 2] [--nrot 3000]

ChimeraX-free stand-in for the m-refine recipe (volume gaussian, fitmap in both hands, resample onGrid):
  1. Gaussian-filter the reference (sigma in A), rescale it to the target pixel size, centre it in the target box.
  2. Global search at ~4x the target pixel (20 A low-pass): random rotations, FFT translation search per rotation.
  3. Local refinement (rotation, shift, isotropic scale) of the best candidates at ~2x the target pixel.
  4. Same for the mirrored reference; keep the clearly better hand; apply the transform at full sampling.
Prints CC per hand and the fitted scale (scale != 1 hints at a pixel-size calibration difference).
Needs numpy, scipy, mrcfile ($CRYOET_PYTHON). Runs as a job (minutes, a few GB for boxes ~200), not on a login node.

Judging the result:
  * Hand: keep it only if one hand is clearly better (e.g. a CC of 0.88 vs 0.76); otherwise the map is too featureless.
  * Scale: a few % is a pixel-size calibration hint (report it, do not act on it from one fit). A scale far from that
    of related maps (e.g. ~11% for a subunit map while the subunit fits the complex map at ~1.6%) means the EMDB map's
    own pixel size is off or it is a different state: REJECT it as a guard.
  * Subunit guard from a complex map: fit the complex map into the SUBUNIT's half-maps with --hand and --fix-scale
    taken from the complex-on-complex fit; the extra density outside the RELION soft mask does not enter the FSC.
"""
import argparse
import numpy as np
import mrcfile
from scipy import ndimage, optimize
from scipy.spatial.transform import Rotation


def load(p):
    with mrcfile.open(p, permissive=True) as f:
        return f.data.astype(np.float32), float(f.voxel_size.x)


def fit_box(a, n):
    s = a.shape[0]
    if s >= n:
        o = (s - n) // 2
        return a[o:o + n, o:o + n, o:o + n].copy()
    out = np.zeros((n,) * 3, np.float32); o = (n - s) // 2
    out[o:o + s, o:o + s, o:o + s] = a
    return out


def lowpass(m, apix, res):
    f = [np.fft.fftfreq(m.shape[0], d=apix)]
    k2 = f[0][:, None, None] ** 2 + f[0][None, :, None] ** 2 + f[0][None, None, :] ** 2
    return np.real(np.fft.ifftn(np.fft.fftn(m) * np.exp(-2 * k2 * res ** 2))).astype(np.float32)


def transform(vol, rotvec, shift, scale=1.0, order=1):
    """out(x) = vol( R^T (x - c - shift) / scale + c ), arrays indexed z,y,x."""
    n = vol.shape[0]; c = (n - 1) / 2.0
    Rt = Rotation.from_rotvec(rotvec).as_matrix().T / scale
    off = c - Rt @ (np.array([c, c, c]) + np.asarray(shift))
    return ndimage.affine_transform(vol, Rt, offset=off, order=order, mode="constant")


def norm(a):
    a = a - a.mean(); s = np.sqrt((a * a).sum()); return a / s if s > 0 else a


def cc(a, b):
    return float((norm(a) * norm(b)).sum())


def fft_best_shift(mov, tgt_f):
    c = np.real(np.fft.ifftn(np.fft.fftn(norm(mov)) * tgt_f))
    i = np.unravel_index(int(c.argmax()), c.shape); n = mov.shape[0]
    return float(c.max()), np.array([x if x <= n // 2 else x - n for x in i], float)


def search(ref_c, tgt_c, ref_m, tgt_m, nrot, rng, fix_scale=None):
    tgt_f = np.conj(np.fft.fftn(norm(tgt_c)))
    rots = Rotation.random(nrot, random_state=rng).as_rotvec()
    scores = []
    for rv in rots:
        s, sh = fft_best_shift(transform(ref_c, rv, (0, 0, 0)), tgt_f)
        scores.append((s, rv, sh))
    scores.sort(key=lambda t: -t[0])
    f = ref_m.shape[0] / float(ref_c.shape[0])            # coarse -> medium sampling
    best = None
    for s, rv, sh in scores[:2]:
        if fix_scale:
            fun = lambda x: -cc(transform(ref_m, x[:3], x[3:6], fix_scale), tgt_m)
            r = optimize.minimize(fun, np.concatenate([rv, -sh * f]), method="Powell",
                                  options={"xtol": 1e-3, "ftol": 1e-5, "maxfev": 500})
            r.x = np.concatenate([r.x, [fix_scale]])
        else:
            fun = lambda x: -cc(transform(ref_m, x[:3], x[3:6], x[6]), tgt_m)
            r = optimize.minimize(fun, np.concatenate([rv, -sh * f, [1.0]]), method="Powell",
                                  options={"xtol": 1e-3, "ftol": 1e-5, "maxfev": 500})
        if best is None or r.fun < best.fun:
            best = r
    return -best.fun, best.x, f


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ref", required=True); ap.add_argument("--target", required=True); ap.add_argument("--target2")
    ap.add_argument("--out", required=True); ap.add_argument("--sigma", type=float, default=2.0)
    ap.add_argument("--nrot", type=int, default=3000); ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--hand", choices=("original", "mirrored"), help="fit only this hand")
    ap.add_argument("--fix-scale", type=float, help="keep the isotropic scale fixed (e.g. from a better-determined fit)")
    a = ap.parse_args()
    tgt, tap = load(a.target)
    if a.target2:
        tgt = (tgt + load(a.target2)[0]) / 2
    n = tgt.shape[0]
    ref, rap = load(a.ref)
    ref = ndimage.gaussian_filter(ref, a.sigma / rap)
    ref = fit_box(ndimage.zoom(ref, rap / tap, order=1), n)       # onto the target pixel and box (unfitted)
    lp = 20.0
    tl = lowpass(tgt, tap, lp)
    rng = np.random.RandomState(a.seed)
    res = {}
    for hand, r in (("original", ref), ("mirrored", ref[::-1].copy())):
        if a.hand and hand != a.hand:
            continue
        rl = lowpass(r, tap, lp)
        coarse = lambda v: ndimage.zoom(v, 0.25, order=1)
        medium = lambda v: ndimage.zoom(v, 0.5, order=1)
        score, x, f = search(coarse(rl), coarse(tl), medium(rl), medium(tl), a.nrot, rng, a.fix_scale)
        res[hand] = (score, x, r)
        print("%-8s hand: CC %.3f (20 A, %.2f A/px)  rotation %.1f deg  scale %.4f"
              % (hand, score, tap * 2, np.degrees(np.linalg.norm(x[:3])), x[6]))
    hand = max(res, key=lambda h: res[h][0])
    other = ([h for h in res if h != hand] or [hand])[0]
    score, x, r = res[hand]
    full = transform(r, x[:3], x[3:6] * 2.0, x[6], order=3)        # medium -> full sampling: shift x2
    print("chosen: %s hand (CC %.3f vs %.3f); full-sampling CC at 20 A: %.3f"
          % (hand, score, res[other][0], cc(lowpass(full, tap, lp), tl)))
    with mrcfile.new(a.out, overwrite=True) as f:
        f.set_data(full.astype(np.float32)); f.voxel_size = tap
    print("wrote %s  box %d @ %.3f A/px  (sigma %.1f A Gaussian, fitted scale %.4f)" % (a.out, n, tap, a.sigma, x[6]))


if __name__ == "__main__":
    main()
