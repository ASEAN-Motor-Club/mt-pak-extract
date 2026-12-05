#!/usr/bin/env python3
"""Push overlapping props apart so check_prop_overlap.py reports zero.

Moves the SMALLER prop of each overlapping pair along the axis of minimum
penetration until the pair has a `gap` clearance. Big structures (sheds, barns,
warehouses, the shell) and the parcel/ground plates are anchors: they never move.

Usage:
  python3 scripts/fix_prop_overlaps.py <config.json> --only ACTOR [--gap 0.10] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_prop_overlap import AIRY, DRESSING, GROUND, BOUNDS, prop_list, sat_overlap  # noqa: E402

ANCHOR_PREFIX = ("SM_Shed_", "SM_Barn_", "SM_Bld_", "SM_ShopBig", "SM_OldWarehouse",
                 "SM_Garage_", "SM_Factory", "SM_Bld_Cafe", "SM_Refinery_")


def is_anchor(asset: str) -> bool:
    return asset.startswith(ANCHOR_PREFIX)


def prop_centre(p):
    xs = [c[0] for c in p["poly"]]
    ys = [c[1] for c in p["poly"]]
    return (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0


def prop_half(p):
    xs = [c[0] for c in p["poly"]]
    ys = [c[1] for c in p["poly"]]
    return (max(xs) - min(xs)) / 2.0, (max(ys) - min(ys)) / 2.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--only", default="")
    ap.add_argument("--gap", type=float, default=0.10)
    ap.add_argument("--max-iter", type=int, default=200)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg_path = Path(args.config)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    bounds = json.loads(BOUNDS.read_text())["meshes"]
    moved_total = 0

    for actor in cfg.get("cloned_actors", []):
        name = actor.get("new_name")
        if args.only and name != args.only:
            continue
        if not actor.get("set_static_meshes"):
            continue
        # map export -> RelativeLocation patch entry so we can write offsets back
        exp_patch = {}
        for exp in actor.get("exports", []):
            for pt in exp.get("patches", []):
                if pt.get("path") == "RelativeLocation":
                    exp_patch[exp.get("export_name")] = (exp, pt)
        moved = 0
        for _ in range(args.max_iter):
            props = [p for p in prop_list(actor, bounds) if not p.get("missing")]
            live = [p for p in props if p["asset"] not in AIRY | DRESSING | GROUND]
            fixed_this_round = 0
            for i in range(len(live)):
                for j in range(i + 1, len(live)):
                    a, b = live[i], live[j]
                    zov = min(a["z1"], b["z1"]) - max(a["z0"], b["z0"])
                    if zov < 0.10:
                        continue
                    pen = sat_overlap(a["poly"], b["poly"])
                    if pen <= 0.02:
                        continue
                    if is_anchor(a["asset"]) and is_anchor(b["asset"]):
                        continue
                    # move the smaller one; if it is an anchor move the other
                    if is_anchor(b["asset"]):
                        mover, fixed = a, b
                    elif is_anchor(a["asset"]):
                        mover, fixed = b, a
                    else:
                        ha, hb = prop_half(a), prop_half(b)
                        mover, fixed = (a, b) if ha[0] * ha[1] <= hb[0] * hb[1] else (b, a)
                    mc, fc = prop_centre(mover), prop_centre(fixed)
                    dx, dy = mc[0] - fc[0], mc[1] - fc[1]
                    dist = math.hypot(dx, dy)
                    if dist < 1e-6:
                        dx, dy, dist = 1.0, 0.0, 1.0
                    need = (pen + args.gap)
                    step_x = dx / dist * need
                    step_y = dy / dist * need
                    # prefer the axis that needs the smaller move
                    if abs(step_x) <= abs(step_y):
                        step_y, step_x = 0.0, math.copysign(need, dx if dx else 1.0)
                    else:
                        step_x, step_y = 0.0, math.copysign(need, dy if dy else 1.0)
                    exp, pt = exp_patch[mover["name"]]
                    old = (float(pt.get("x", 0)), float(pt.get("y", 0)))
                    pt["x"] = old[0] + step_x * 100.0
                    pt["y"] = old[1] + step_y * 100.0
                    if not args.dry_run:
                        mover["poly"] = None
                    fixed_this_round += 1
                    moved += 1
                    break
                if fixed_this_round:
                    break
            if not fixed_this_round:
                break
        # verify
        props = [p for p in prop_list(actor, bounds) if not p.get("missing")]
        live = [p for p in props if p["asset"] not in AIRY | DRESSING | GROUND]
        left = 0
        for i in range(len(live)):
            for j in range(i + 1, len(live)):
                a, b = live[i], live[j]
                if min(a["z1"], b["z1"]) - max(a["z0"], b["z0"]) < 0.10:
                    continue
                if sat_overlap(a["poly"], b["poly"]) > 0.02:
                    left += 1
        print(f"{name}: moved {moved} prop(s), {left} overlap(s) remaining")
        moved_total += moved

    if not args.dry_run and moved_total:
        cfg_path.write_text(json.dumps(cfg, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
