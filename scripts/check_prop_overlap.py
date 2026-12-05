#!/usr/bin/env python3
"""Prop-vs-prop intersection audit for AMC building actors.

Rotated-rectangle (OBB) intersection in X/Y, plus a Z overlap test, so a coffee
cup resting on a counter is fine but a chair buried inside a table is not.

Usage:
  python3 scripts/check_prop_overlap.py mods/amc-pyramid/building_entries.industry.json [--only ACTOR] [--tol 0.02]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BOUNDS = REPO / "data" / "mesh_envelope_bounds.json"

# Props whose bbox is mostly air or a thin frame: two of these may interpenetrate
# visually without looking wrong (parasols overlap table canopies by design).
AIRY = {
    "SM_Prop_Cafe_Parasol_02", "SM_Prop_Cafe_Parasol_03", "SM_GardenUmbrella_01",
    "SM_shopCanopy_01", "SM_Bld_Awning_01", "SM_Bld_Awning_03", "SM_Bld_Awning_05",
    "SM_Prop_Umbrella_Stand_01",
}
# Small dressing items are allowed to sit on / inside a surface prop's bbox.
DRESSING = {
    "SM_foodCoffee", "SM_foodSaltPepper", "SM_Prop_Takeaways_01",
    "SM_Prop_Pot_Plants_03", "SM_Prop_Sack_01",
}
# Flat ground plates / decals sit under everything else by design. Construction
# templates bind these to ordinary SMC exports (not Prop_NN), so they must be
# skipped or every placed prop would "overlap" the parcel slab.
GROUND = {
    "SM_24x24_ParcelDirt_01", "SM_Env_Dirt_Round_01",
    "SM_Env_Dirt_Square_01", "SM_Env_Dirt_Square_02", "SM_Env_Dirt_Slope_Corner_01",
    "SM_Env_Dirt_Slope_Straight_01", "SM_Bld_Concrete_Floor_01",
    "SM_Bld_Concrete_Floor_03", "SM_DirtBumps_01", "SM_DirtBumps_02",
}


def rot(x, y, deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return x * c - y * s, x * s + y * c


def corners(cx, cy, hx, hy, yaw):
    pts = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        dx, dy = rot(sx * hx, sy * hy, yaw)
        pts.append((cx + dx, cy + dy))
    return pts


def axes(poly):
    out = []
    for i in range(4):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % 4]
        ax, ay = -(y2 - y1), (x2 - x1)
        n = math.hypot(ax, ay)
        if n < 1e-9:
            continue
        out.append((ax / n, ay / n))
    return out


def sat_overlap(a, b):
    """Signed penetration depth (negative = gap) for two convex quads."""
    best = 1e30
    for ax in axes(a) + axes(b):
        amin = min(p[0] * ax[0] + p[1] * ax[1] for p in a)
        amax = max(p[0] * ax[0] + p[1] * ax[1] for p in a)
        bmin = min(p[0] * ax[0] + p[1] * ax[1] for p in b)
        bmax = max(p[0] * ax[0] + p[1] * ax[1] for p in b)
        overlap = min(amax, bmax) - max(amin, bmin)
        if overlap < best:
            best = overlap
        if best < 0:
            return best
    return best


def load_actor(path, only):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    actors = data.get("cloned_actors", [data])
    return [a for a in actors if not only or a.get("new_name") == only]


def vec(patch, default=0.0):
    v = patch.get("value", patch)
    if isinstance(v, dict):
        return [float(v.get(k, default)) for k in ("x", "y", "z")]
    if isinstance(v, (list, tuple)) and len(v) == 3:
        return [float(x) for x in v]
    return [float(patch.get(k, default)) for k in ("x", "y", "z")]


def prop_list(actor, bounds):
    mesh_map = {m.get("export_name"): m for m in actor.get("set_static_meshes") or []}
    out = []
    for exp in actor.get("exports") or []:
        name = exp.get("export_name", "")
        # Construction-site templates name SMCs after the vanilla component
        # (SM_Prop_Fence_Wire_06 etc.), not Prop_NN. Any export that carries a
        # static-mesh binding is a placed prop and must be audited.
        if not (name.endswith("_GEN_VARIABLE") and name in mesh_map):
            continue
        asset = (mesh_map.get(name) or {}).get("asset", "")
        if asset in GROUND or asset == "None":
            continue
        pos, yaw, scale = [0.0, 0.0, 0.0], 0.0, [1.0, 1.0, 1.0]
        for p in exp.get("patches") or []:
            sp = p.get("path")
            if sp == "RelativeLocation":
                pos = vec(p)
            elif sp == "RelativeRotation":
                v = p.get("value", p)
                yaw = float(v.get("yaw", 0.0)) if isinstance(v, dict) else float(v[1] if isinstance(v, (list, tuple)) else 0.0)
            elif sp == "RelativeScale3D":
                scale = vec(p, default=1.0)
        b = bounds.get(asset)
        if not b:
            out.append({"name": name, "asset": asset, "missing": True})
            continue
        hx = (b["max"][0] - b["min"][0]) * 0.5 * abs(scale[0]) / 100.0
        hy = (b["max"][1] - b["min"][1]) * 0.5 * abs(scale[1]) / 100.0
        # prop origin is usually the pivot, which may not be the bbox centre
        offx = (b["max"][0] + b["min"][0]) * 0.5 * abs(scale[0]) / 100.0
        offy = (b["max"][1] + b["min"][1]) * 0.5 * abs(scale[1]) / 100.0
        dx, dy = rot(offx, offy, yaw)
        cx, cy = pos[0] / 100.0 + dx, pos[1] / 100.0 + dy
        z0 = pos[2] / 100.0 + (b["min"][2] * abs(scale[2])) / 100.0
        z1 = pos[2] / 100.0 + (b["max"][2] * abs(scale[2])) / 100.0
        out.append({"name": name, "asset": asset, "poly": corners(cx, cy, hx, hy, yaw),
                    "cx": cx, "cy": cy, "z0": z0, "z1": z1})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--only", default="")
    ap.add_argument("--tol", type=float, default=0.02, help="allowed penetration in metres")
    ap.add_argument("--zmin", type=float, default=0.10, help="min vertical overlap to count")
    args = ap.parse_args()

    bounds = json.loads(BOUNDS.read_text())["meshes"]
    rc = 0
    for actor in load_actor(args.config, args.only):
        name = actor.get("new_name")
        props = prop_list(actor, bounds)
        missing = [p["name"] for p in props if p.get("missing")]
        hits = []
        for i in range(len(props)):
            a = props[i]
            if a.get("missing"):
                continue
            for j in range(i + 1, len(props)):
                b = props[j]
                if b.get("missing"):
                    continue
                if a["asset"] in AIRY or b["asset"] in AIRY:
                    continue
                if a["asset"] in DRESSING or b["asset"] in DRESSING:
                    continue
                zov = min(a["z1"], b["z1"]) - max(a["z0"], b["z0"])
                if zov < args.zmin:
                    continue
                pen = sat_overlap(a["poly"], b["poly"])
                if pen > args.tol:
                    hits.append((pen, a, b, zov))
        status = "PASS" if not hits else "FAIL"
        if hits:
            rc = 1
        print(f"{status} {name}: {len(props)} props, {len(hits)} overlap(s)")
        for pen, a, b, zov in sorted(hits, key=lambda h: -h[0])[:12]:
            print(f"    {pen*100:5.1f} cm  {a['asset']} @({a['cx']:.2f},{a['cy']:.2f})  <->  "
                  f"{b['asset']} @({b['cx']:.2f},{b['cy']:.2f})  dz={zov:.2f} m")
        if missing:
            print(f"    note: {len(missing)} prop(s) with no bounds entry: {', '.join(missing[:4])}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
