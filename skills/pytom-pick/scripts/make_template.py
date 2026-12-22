#!/usr/bin/env python3
"""Build a pytom template + soft spherical mask from your own map (or two half-maps) at the template-matching pixel.

  make_template.py --map half1.mrc [--map2 half2.mrc] --angpix-in <in-apix> --angpix <tm-apix> --box <N> \
      --mask-radius-px <R> --out-template tpl.mrc --out-mask mask.mrc [--lowpass A] [--no-invert] [--flip-hand]

Template = mean of the half-maps (or the one map), cosine low-pass (default: Nyquist of the TM pixel, 2 x --angpix),
resampled about the box centre (index N//2, RELION/M convention) to --angpix and --box, then INVERTED (dark protein,
as in non-inverted Warp tomograms; --no-invert for inverted tomograms). --flip-hand mirrors Z (for the hand test: make
both and match both on 3-4 tomograms). The voxel size is written into both headers. Prints the template's value range
and the mask's enclosed volume so the box/mask can be sanity-checked (mask radius ~ particle radius + a few px).
Needs numpy, scipy, mrcfile (CRYOET_PYTHON).
"""
import argparse
import numpy as np
import mrcfile
from scipy.ndimage import map_coordinates


def lowpass(v, apix, res, edge=5.0):
    n = v.shape[0]
    k = np.sqrt(sum(g ** 2 for g in np.meshgrid(*[np.fft.fftfreq(n, apix)] * 3, indexing="ij")))
    lo, hi = 1 / (res + edge), 1 / res
    w = np.clip((hi - k) / (hi - lo), 0, 1)
    w = 0.5 - 0.5 * np.cos(np.pi * w)
    return np.real(np.fft.ifftn(np.fft.fftn(v) * w)).astype(np.float32)


def resample(v, apix_in, apix_out, n_out):
    c_in, c_out = v.shape[0] // 2, n_out // 2
    g = (np.arange(n_out) - c_out) * apix_out / apix_in + c_in
    zz, yy, xx = np.meshgrid(g, g, g, indexing="ij")
    return map_coordinates(v, [zz, yy, xx], order=3, mode="constant", cval=0.0).astype(np.float32)


def sphere(n, r, sigma):
    c = n // 2
    z, y, x = np.mgrid[:n, :n, :n] - c
    d = np.sqrt(x * x + y * y + z * z)
    m = np.where(d <= r, 1.0, np.exp(-((d - r) ** 2) / (2 * sigma ** 2)))
    m[d > r + 3 * sigma] = 0
    return m.astype(np.float32)


def save(path, v, apix):
    with mrcfile.new(path, overwrite=True) as m:
        m.set_data(v.astype(np.float32))
        m.voxel_size = apix


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--map", required=True, help="map or half-map 1")
    ap.add_argument("--map2", help="half-map 2 (averaged with --map)")
    ap.add_argument("--angpix-in", type=float, help="pixel of the input map (default: its header)")
    ap.add_argument("--angpix", type=float, required=True, help="template-matching (tomogram) pixel, A")
    ap.add_argument("--box", type=int, required=True, help="template box at --angpix (~1.5-2x particle diameter)")
    ap.add_argument("--mask-radius-px", type=float, required=True, help="mask radius in TM pixels")
    ap.add_argument("--mask-sigma", type=float, default=None, help="soft edge sigma, px (default 1 at <=8 A/px box<64, else 2)")
    ap.add_argument("--lowpass", type=float, default=None, help="A (default 2 x --angpix = TM Nyquist)")
    ap.add_argument("--no-invert", action="store_true", help="keep protein bright (for inverted tomograms)")
    ap.add_argument("--flip-hand", action="store_true", help="mirror along Z (hand test arm)")
    ap.add_argument("--out-template", required=True)
    ap.add_argument("--out-mask", required=True)
    a = ap.parse_args()

    with mrcfile.open(a.map, permissive=True) as m:
        v = m.data.astype(np.float32)
        hdr = float(m.voxel_size.x)
    if a.map2:
        v = 0.5 * (v + mrcfile.read(a.map2).astype(np.float32))
    ain = a.angpix_in or hdr
    if not ain or ain <= 0:
        ap.error("input pixel size unknown: pass --angpix-in")
    if v.shape[0] != v.shape[1] or v.shape[1] != v.shape[2]:
        ap.error("input map must be a cube")
    lp = a.lowpass or 2 * a.angpix
    if lp < 2 * a.angpix:
        print("WARN: low-pass %.1f A finer than the TM Nyquist %.1f A" % (lp, 2 * a.angpix))
    t = resample(lowpass(v, ain, lp), ain, a.angpix, a.box)
    if a.flip_hand:
        t = t[::-1].copy()
    if not a.no_invert:
        t = -t
    sig = a.mask_sigma if a.mask_sigma is not None else (1.0 if a.box < 64 else 2.0)
    m = sphere(a.box, a.mask_radius_px, sig)
    save(a.out_template, t, a.angpix)
    save(a.out_mask, m, a.angpix)
    vol = float((m > 0.5).sum()) * a.angpix ** 3
    print("template %s: box %d @ %.3f A (%.0f A), low-pass %.1f A, %s%s, range %.3g..%.3g"
          % (a.out_template, a.box, a.angpix, a.box * a.angpix, lp, "inverted" if not a.no_invert else "not inverted",
             ", Z-flipped" if a.flip_hand else "", t.min(), t.max()))
    print("mask %s: radius %.1f px (%.0f A), sigma %.1f, enclosed %.3g A^3" % (a.out_mask, a.mask_radius_px,
          a.mask_radius_px * a.angpix, sig, vol))
    if 2 * a.mask_radius_px + 3 * sig > a.box:
        print("WARN: mask touches the box edge")


if __name__ == "__main__":
    main()
