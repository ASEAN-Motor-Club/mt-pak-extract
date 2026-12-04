#!/usr/bin/env python3
"""Z-buffered software renders of AMC Missile meshes, styled for the dark site.

Produces transparent-background PNGs at 2x supersample then downscales.

Usage: render_site_assets.py OUTDIR
"""
import math
import os
import sys

import numpy as np
from PIL import Image

SRC = "/opt/data/workspace/mt-pak-extract-wt-factorybase/mods/amc-missile/meshes/src"

# palette tuned for a near-black olive page
PALETTE = {
    "M_AMC_Concrete":       (0.44, 0.45, 0.42),
    "M_AMC_Steel":          (0.47, 0.50, 0.53),
    "M_AMC_PaintWhite":     (0.74, 0.76, 0.72),
    "M_AMC_HazardYellow":   (0.85, 0.62, 0.13),
    "M_AMC_HazardBlack":    (0.15, 0.15, 0.15),
    "M_AMC_Glass":          (0.17, 0.27, 0.33),
    "M_AMC_Rust":           (0.39, 0.25, 0.16),
    "M_AMC_Gravel":         (0.27, 0.27, 0.26),
    "M_AMC_MissileShell":   (0.63, 0.64, 0.61),
    "M_AMC_MissileCourse":  (0.52, 0.36, 0.31),
}
DEFAULT = (0.45, 0.45, 0.45)

LIGHT = np.array([-0.42, 0.78, 0.46])
LIGHT /= np.linalg.norm(LIGHT)
FILL = np.array([0.62, 0.22, -0.75])
FILL /= np.linalg.norm(FILL)


def load_obj(path):
    verts, tris, mat = [], [], None
    mats = []
    with open(path) as fh:
        for line in fh:
            if line.startswith("v "):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("usemtl "):
                mat = line.split(None, 1)[1].strip()
            elif line.startswith("f "):
                idx = [int(t.split("/")[0]) - 1 for t in line.split()[1:]]
                for k in range(1, len(idx) - 1):
                    tris.append((idx[0], idx[k], idx[k + 1]))
                    mats.append(mat)
    v = np.array(verts, dtype=np.float64)
    v = np.stack([v[:, 0], v[:, 2], -v[:, 1]], axis=1)   # UE Z-up -> render Y-up
    faces = v[np.array(tris, dtype=np.int64)]
    return faces, mats


def basis(pitch_deg, yaw_deg):
    p, y = math.radians(pitch_deg), math.radians(yaw_deg)
    d = np.array([math.cos(p) * math.cos(y), math.sin(p), math.cos(p) * math.sin(y)])
    view = -d
    right = np.cross(view, np.array([0.0, 1.0, 0.0]))
    right /= np.linalg.norm(right)
    up = np.cross(right, view)
    return d, right, up


def render(faces, mats, pitch, yaw, width, height, fill=0.90, ss=2, lift=0.0):
    W, H = width * ss, height * ss
    d, right, up = basis(pitch, yaw)
    sx = faces @ right
    sy = faces @ up
    depth = (faces @ d).mean(axis=1)

    allx, ally = sx.ravel(), sy.ravel()
    cx = (allx.min() + allx.max()) / 2
    cy = (ally.min() + ally.max()) / 2
    span = max(allx.max() - allx.min(), ally.max() - ally.min())
    scale = (min(W, H) * fill) / span
    px = (sx - cx) * scale + W / 2
    py = H / 2 - (sy - cy) * scale

    img = np.zeros((H, W, 4), dtype=np.float32)
    zbuf = np.full((H, W), -1e18)

    n = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    ln = np.linalg.norm(n, axis=1)
    ln[ln == 0] = 1.0
    n = n / ln[:, None]
    lam = 0.40 + 0.54 * np.abs(n @ LIGHT) + 0.20 * np.clip(n @ FILL, 0, 1)
    lam *= 0.86 + 0.14 * np.clip(n[:, 1], 0, 1)
    # rim term: grazing faces lift off a dark background instead of silhouetting
    lam += 0.22 * (1.0 - np.abs(n @ d)) ** 1.6
    lam = np.clip(lam * (1.0 + lift), 0, 1)

    for i in np.argsort(depth):
        base = np.array(PALETTE.get(mats[i], DEFAULT), dtype=np.float32)
        col = np.clip(base * lam[i], 0, 1)
        minx = max(int(np.floor(px[i].min())), 0)
        maxx = min(int(np.ceil(px[i].max())), W - 1)
        miny = max(int(np.floor(py[i].min())), 0)
        maxy = min(int(np.ceil(py[i].max())), H - 1)
        if minx > maxx or miny > maxy:
            continue
        X, Y = np.meshgrid(np.arange(minx, maxx + 1) + 0.5,
                           np.arange(miny, maxy + 1) + 0.5)
        ax, ay = px[i][0], py[i][0]
        bx, by = px[i][1], py[i][1]
        qx, qy = px[i][2], py[i][2]
        den = (by - qy) * (ax - qx) + (qx - bx) * (ay - qy)
        if abs(den) < 1e-12:
            continue
        w0 = ((by - qy) * (X - qx) + (qx - bx) * (Y - qy)) / den
        w1 = ((qy - ay) * (X - qx) + (ax - qx) * (Y - qy)) / den
        w2 = 1.0 - w0 - w1
        m = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
        if not m.any():
            continue
        zt = zbuf[miny:maxy + 1, minx:maxx + 1]
        upd = m & (depth[i] > zt)
        if not upd.any():
            continue
        zt[upd] = depth[i]
        sub = img[miny:maxy + 1, minx:maxx + 1]
        sub[upd, 0] = col[0]
        sub[upd, 1] = col[1]
        sub[upd, 2] = col[2]
        sub[upd, 3] = 1.0

    out = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), mode="RGBA")
    return out.resize((width, height), Image.LANCZOS)


JOBS = [
    # name,           mesh,                      pitch, yaw,   w,    h,   lift
    ("missile",       "SM_AMC_Missile.obj",      16.0, -58.0, 1100, 560, 0.30),
    ("cask",          "SM_AMC_UraniumCask.obj",  18.0, -52.0, 760,  520, 0.06),
    ("drums",         "SM_AMC_UraniumOreDrums.obj", 20.0, -48.0, 700, 520, 0.02),
    ("launch",        "SM_AMC_MissilePad_T2.obj", 22.0, -46.0, 1200, 860, 0.04),
    ("assembly",      "SM_AMC_MissileFactory_T2.obj", 22.0, -46.0, 1200, 860, 0.04),
    ("enrichment",    "SM_AMC_Centrifuge_T2.obj", 22.0, -46.0, 1200, 860, 0.16),
]

if __name__ == "__main__":
    outdir = sys.argv[1]
    os.makedirs(outdir, exist_ok=True)
    for name, mesh, pitch, yaw, w, h, lift in JOBS:
        faces, mats = load_obj(os.path.join(SRC, mesh))
        im = render(faces, mats, pitch, yaw, w, h, lift=lift)
        p = os.path.join(outdir, name + ".png")
        im.save(p)
        alpha = np.asarray(im)[:, :, 3]
        print(f"{name:12s} {im.size} tris={len(faces):6d} "
              f"coverage={(alpha > 0).mean()*100:5.1f}%")
