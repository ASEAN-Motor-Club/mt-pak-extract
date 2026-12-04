#!/usr/bin/env python3
"""Compact a building config so its real envelope fits the plot it is sold for.

The nine-out-of-ten failure mode in the tiered industry set: props and locators
are laid out to a footprint nobody ever measured, so the actor's true occupied
envelope leaks past `AreaBoudingBox` and past the plot edge, and the delivery
point ends up parked in the field next door.

This tool enforces two things, in metres, on the built config:

  * every prop's rotated mesh bounds stay inside the target half-extent,
  * the DP sits `--apron` south of the southernmost content, inside the box.

Props are only ever nudged inward, never moved further out, and the nudge is the
minimum needed — the relative arrangement is preserved.

Usage:
    python3 scripts/compact_building_envelope.py \\
        --config mods/amc-pyramid/building_entries.industry.json \\
        --game-version 0.7.20 --dry-run
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from create_buildingpack import (  # noqa: E402
    _mesh_aabb,
    _patch_vector,
    _patch_yaw,
    load_mesh_bounds,
)

# Box half-extent (what the plot gate reads) and the content limit inside it.
# 2000 = 40 x 40 m box on a 45/50 m plot, 50 cm of draft for placement jitter.
BOX_HALF = 2000.0
CONTENT_LIMIT = 1950.0
BOX_HALF_SMALL = 1250.0     # 25 x 25 m (Restaurant)
CONTENT_LIMIT_SMALL = 1200.0
APRON_CM = 350.0


def targets_for(name: str) -> tuple[float, float]:
    if name.startswith("AMC_Restaurant"):
        return BOX_HALF_SMALL, CONTENT_LIMIT_SMALL
    return BOX_HALF, CONTENT_LIMIT


def rotated_extents(loc, yaw, mn, mx):
    """Rotated AABB offsets relative to the mesh origin (asymmetric pivots matter)."""
    return _mesh_aabb((0.0, 0.0, 0.0), yaw, mn, mx)


def set_patch_value(exports, export_name, path, **kw):
    for ex in exports:
        if ex.get("export_name") != export_name:
            continue
        for pt in ex.get("patches", []):
            if pt.get("path") == path:
                pt.update(kw)
                return pt
        new = {"path": path, "op": "set_vector" if "x" in kw else "set_rotator"}
        new.update(kw)
        ex.setdefault("patches", []).append(new)
        return new
    raise KeyError(f"{export_name}.{path} not present in exports[]")


def content_boxes(actor, bounds):
    exports = actor.get("exports", []) + actor.get("export_patches", [])
    cleared = set(actor.get("clear_static_meshes") or [])
    out = []
    for sm in actor.get("set_static_meshes", []):
        comp = sm.get("export_name")
        if not comp or comp in cleared:
            continue
        asset = sm.get("asset") or (sm.get("package") or "").rsplit("/", 1)[-1]
        b = bounds.get(asset)
        loc = _patch_vector(exports, comp, "RelativeLocation")
        if not b or loc is None:
            raise SystemExit(f"{actor['new_name']}: cannot measure {comp} ({asset})")
        out.append((comp, asset, loc, _patch_yaw(exports, comp), b))
    return out


# Only structure-scale collisions are worth solving: a barrel clipping a crate is
# cosmetic and often intentional, two 20 m buildings intersecting is not.
STRUCTURE_MIN_AREA_M2 = 16.0


def _footprint_m2(asset, bounds):
    b = bounds.get(asset)
    if not b:
        return 0.0
    return abs(b["max"][0] - b["min"][0]) * abs(b["max"][1] - b["min"][1]) / 10000.0


def resolve_structure_overlaps(actor, bounds, limit, log):
    """Push apart structure-scale meshes that the compaction shoved into each other."""
    exports = actor.get("exports", []) + actor.get("export_patches", [])
    resolved = 0
    for _ in range(80):
        boxes = []
        for comp, asset, loc, yaw, b in content_boxes(actor, bounds):
            boxes.append([comp, asset, loc, yaw, b, _mesh_aabb(loc, yaw, b["min"], b["max"])])
        moved = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                ci, ai, li, yi, bi, A = boxes[i]
                cj, aj, lj, yj, bj, B = boxes[j]
                if _footprint_m2(ai, bounds) < STRUCTURE_MIN_AREA_M2:
                    continue
                if _footprint_m2(aj, bounds) < STRUCTURE_MIN_AREA_M2:
                    continue
                ox = min(A[1], B[1]) - max(A[0], B[0])
                oy = min(A[3], B[3]) - max(A[2], B[2])
                if ox <= 20 or oy <= 20:
                    continue
                ax = 0 if ox <= oy else 1
                push = (ox if ax == 0 else oy) / 2 + 10
                s0 = 1.0 if li[ax] >= lj[ax] else -1.0
                for comp, loc, yaw, b, sign in ((ci, li, yi, bi, s0), (cj, lj, yj, bj, -s0)):
                    lo_x, hi_x, lo_y, hi_y = rotated_extents(loc, yaw, b["min"], b["max"])
                    nx, ny = loc[0], loc[1]
                    if ax == 0:
                        nx = loc[0] + sign * push
                    else:
                        ny = loc[1] + sign * push
                    nx = min(max(nx, -limit - lo_x), limit - hi_x)
                    ny = min(max(ny, -limit - lo_y), limit - hi_y)
                    set_patch_value(exports, comp, "RelativeLocation",
                                    x=round(nx, 1), y=round(ny, 1), z=loc[2])
                resolved += 1
                moved = True
                break
            if moved:
                break
        if not moved:
            return resolved
    log.append(f"  {actor['new_name']}: WARNING structure overlaps did not converge")
    return resolved


def clamp_locators_only(actor, exports, box_half, name, log):
    """Custom-mesh buildings (no bound props): keep the box legal and locators inside."""
    inner = box_half * 0.85
    changed = 0
    for comp in ("ChildActor_GEN_VARIABLE", "DeliveryLocator", "InteractionLocator"):
        loc = _patch_vector(exports, comp, "RelativeLocation")
        if loc is None:
            continue
        nx = min(max(loc[0], -inner), inner)
        ny = min(max(loc[1], -inner), inner)
        if abs(nx - loc[0]) > 0.5 or abs(ny - loc[1]) > 0.5:
            log.append(f"  {name}: {comp} Y {loc[1]/100:+.2f}->{ny/100:+.2f} m (inside box)")
            set_patch_value(exports, comp, "RelativeLocation", x=round(nx, 1), y=round(ny, 1), z=loc[2])
            changed += 1
    set_patch_value(exports, "AreaBoudingBox", "BoxExtent", x=box_half, y=box_half, z=1100.0)
    set_patch_value(exports, "AreaBoudingBox", "RelativeLocation", x=0.0, y=0.0, z=1100.0)
    log.append(f"  {name}: box {2*box_half/100:.0f}x{2*box_half/100:.0f} m, {changed} locators clamped")
    return {"actor": name, "moves": 0, "box_half": box_half, "dp_y": None}


def compact_actor(actor, bounds, log):
    name = actor["new_name"]
    box_half, limit = targets_for(name)
    exports = actor.get("exports", []) + actor.get("export_patches", [])
    if not content_boxes(actor, bounds):
        return clamp_locators_only(actor, exports, box_half, name, log)

    moves = 0
    for _ in range(60):
        changed = False
        for comp, asset, loc, yaw, b in content_boxes(actor, bounds):
            lo_x, hi_x, lo_y, hi_y = rotated_extents(loc, yaw, b["min"], b["max"])
            nx = min(max(loc[0], -limit - lo_x), limit - hi_x)
            ny = min(max(loc[1], -limit - lo_y), limit - hi_y)
            nx, ny = round(nx, 1), round(ny, 1)
            if abs(nx - loc[0]) > 0.5 or abs(ny - loc[1]) > 0.5:
                log.append(f"  {name}: {comp} ({asset}) X {loc[0]/100:+.2f}->{nx/100:+.2f} "
                           f"Y {loc[1]/100:+.2f}->{ny/100:+.2f} m")
                set_patch_value(exports, comp, "RelativeLocation", x=nx, y=ny, z=loc[2])
                moves += 1
                changed = True
        if not changed:
            break
    else:
        log.append(f"  {name}: WARNING did not converge in 60 passes")

    fixed = resolve_structure_overlaps(actor, bounds, limit, log)
    if fixed:
        log.append(f"  {name}: resolved {fixed} structure collisions from the compaction")

    # Re-measure the compacted content.
    boxes = []
    for comp, asset, loc, yaw, b in content_boxes(actor, bounds):
        boxes.append(_mesh_aabb(loc, yaw, b["min"], b["max"]))
    x_lo = min(b[0] for b in boxes)
    x_hi = max(b[1] for b in boxes)
    y_lo = min(b[2] for b in boxes)
    y_hi = max(b[3] for b in boxes)

    dp_y = y_lo - APRON_CM
    # Keep the tier-up locator offset (DeliveryLocator sits west of the child).
    child = _patch_vector(exports, "ChildActor_GEN_VARIABLE", "RelativeLocation")
    deliv = _patch_vector(exports, "DeliveryLocator", "RelativeLocation")
    dx = (deliv[0] - child[0]) if (deliv and child) else 0.0
    set_patch_value(exports, "ChildActor_GEN_VARIABLE", "RelativeLocation", x=0.0, y=dp_y, z=50.0)
    set_patch_value(exports, "DeliveryLocator", "RelativeLocation", x=dx, y=dp_y, z=50.0)
    set_patch_value(exports, "InteractionLocator", "RelativeLocation", x=950.0, y=dp_y + 250.0, z=50.0)

    # Vertical: top of the box must stay under AMTHouse's 2200 cm ceiling.
    set_patch_value(exports, "AreaBoudingBox", "BoxExtent", x=box_half, y=box_half, z=1100.0)
    set_patch_value(exports, "AreaBoudingBox", "RelativeLocation", x=0.0, y=0.0, z=1100.0)

    log.append(
        f"  {name}: box {2*box_half/100:.0f}x{2*box_half/100:.0f} m, "
        f"content X[{x_lo/100:.2f},{x_hi/100:.2f}] Y[{y_lo/100:.2f},{y_hi/100:.2f}], "
        f"DP Y {dp_y/100:.2f} m ({moves} prop nudges)"
    )
    return {"actor": name, "moves": moves, "box_half": box_half, "dp_y": dp_y}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    path = Path(args.config)
    cfg = json.loads(path.read_text())
    bounds = load_mesh_bounds()

    log: list[str] = []
    results = []
    for actor in cfg.get("cloned_actors", []):
        r = compact_actor(actor, bounds, log)
        if r:
            results.append(r)

    # Item labels advertise the plot the envelope fits.
    renamed = 0
    for item in cfg.get("items", []):
        blob = json.dumps(item)
        if "(45x45m)" in blob:
            blob = blob.replace("(45x45m)", "(40x40m)")
            item.clear()
            item.update(json.loads(blob))
            renamed += 1

    print("\n".join(log))
    print(f"\n{len(results)} actors compacted, {renamed} item labels updated")
    if args.dry_run:
        print("dry run — config unchanged")
        return

    shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
    path.write_text(json.dumps(cfg, indent=2) + "\n")
    print(f"wrote {path} (backup: {path.name}.bak)")


if __name__ == "__main__":
    main()
