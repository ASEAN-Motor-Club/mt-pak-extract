#!/usr/bin/env python3
"""Declarative placement for AMC constructible buildings.

Positions live once, in the `layout` block of a cloned-actor entry, and both the
build (exports[]) and the verification are derived from it.  Nothing is hand
written twice, so a rebuild is byte-for-byte reproducible and a wrong value is
detected by reading the numbers back out of the cooked .uexp.

Layout schema (centimetres, UE convention: X forward, Y right, Z up):

  "layout": {
    "door":  {"export": "BaseDoor_01_GEN_VARIABLE",
               "offset": [0, -1200, 50], "scale": [1, 1, 1]},
    "area":  {"export": "AreaBoudingBox",
               "extent": [1500, 1200, 800], "center": [0, 0, 800]},
    "delivery_locator":    {"export": "DeliveryLocator",    "offset": [0, -1200, 50]},
    "interaction_locator": {"export": "InteractionLocator", "offset": [500, -900, 50]}
  }

Commands:
  apply  --config <building_entries.json>            rewrite exports[] from layout
  verify --config <building_entries.json> --pak <pak>  read doubles back from the pak
"""
import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile

VEC_EXPORTS = ("door", "area", "delivery_locator", "interaction_locator")


def _vec(raw, where):
    if not isinstance(raw, list) or len(raw) != 3:
        raise SystemExit(f"{where}: expected [x, y, z], got {raw!r}")
    if not all(isinstance(v, (int, float)) for v in raw):
        raise SystemExit(f"{where}: non-numeric component in {raw!r}")
    return [float(v) for v in raw]


def layout_exports(layout):
    """Deterministically expand a layout block into UAssetTool exports[] patches."""
    out = []
    unknown = set(layout) - set(VEC_EXPORTS) - {"units", "notes"}
    if unknown:
        raise SystemExit(f"layout: unknown keys {sorted(unknown)}")

    area = layout.get("area")
    if area:
        out.append({
            "export_name": area["export"],
            "patches": [
                {"path": "BoxExtent", "op": "set_vector",
                 "x": _vec(area["extent"], "area.extent")[0],
                 "y": _vec(area["extent"], "area.extent")[1],
                 "z": _vec(area["extent"], "area.extent")[2]},
                {"path": "RelativeLocation", "op": "set_vector",
                 "x": _vec(area["center"], "area.center")[0],
                 "y": _vec(area["center"], "area.center")[1],
                 "z": _vec(area["center"], "area.center")[2]},
            ],
        })

    for key, prop in (("delivery_locator", "DeliveryLocator"),
                      ("interaction_locator", "InteractionLocator")):
        loc = layout.get(key)
        if not loc:
            continue
        off = _vec(loc["offset"], f"{key}.offset")
        out.append({
            "export_name": loc["export"],
            "patches": [{"path": "RelativeLocation", "op": "set_vector",
                         "x": off[0], "y": off[1], "z": off[2]}],
        })

    door = layout.get("door")
    if door:
        off = _vec(door["offset"], "door.offset")
        scl = _vec(door.get("scale", [1, 1, 1]), "door.scale")
        out.append({
            "export_name": door["export"],
            "patches": [
                {"path": "RelativeLocation", "op": "set_vector",
                 "x": off[0], "y": off[1], "z": off[2]},
                {"path": "RelativeScale3D", "op": "set_vector",
                 "x": scl[0], "y": scl[1], "z": scl[2]},
            ],
        })
    return out


def cmd_apply(args):
    """Rewrite ONLY the exports owned by the layout, preserving every other entry
    (prop hiding, clutter, class patches) in its original position."""
    cfg = json.load(open(args.config))
    changed = 0
    for actor in cfg.get("cloned_actors", []):
        layout = actor.get("layout")
        if not layout:
            continue
        generated = layout_exports(layout)
        owned = {e["export_name"] for e in generated}
        current = actor.get("exports") or []
        merged, placed = [], False
        for entry in current:
            if entry["export_name"] in owned:
                if not placed:
                    merged.extend(generated)
                    placed = True
                continue
            merged.append(entry)
        if not placed:
            merged = generated + merged
        if actor.get("exports") != merged:
            actor["exports"] = merged
            changed += 1
            print(f"  {actor['new_name']}: {len(generated)} layout export(s) written")
        else:
            print(f"  {actor['new_name']}: exports[] already matches layout")
    json.dump(cfg, open(args.config, "w"), indent=2)
    print(f"apply: {changed} actor(s) updated in {args.config}")


def _extract(pak, entry, outdir):
    for suffix in (".uasset", ".uexp"):
        subprocess.run([os.environ.get("MOD_EXPLORE", "mod_explore"), pak,
                        "--extract", entry + suffix],
                       cwd=outdir, check=True, stdout=subprocess.DEVNULL)
        src = os.path.join(outdir, "mod_out", os.path.basename(entry) + suffix)
        if os.path.exists(src):
            os.replace(src, os.path.join(outdir, os.path.basename(entry) + suffix))


def _doubles_present(blob, triple):
    pat = struct.pack("<3d", *triple)
    return pat in blob


def cmd_verify(args):
    args.pak = os.path.abspath(args.pak)
    cfg = json.load(open(args.config))
    failures = 0
    for actor in cfg.get("cloned_actors", []):
        layout = actor.get("layout")
        if not layout:
            continue
        name = actor["new_name"]
        entry = f"{actor['pak_dir'].rstrip('/')}/{name}"
        with tempfile.TemporaryDirectory() as tmp:
            try:
                _extract(args.pak, entry, tmp)
            except subprocess.CalledProcessError:
                print(f"  {name}: FAIL - not in pak ({entry})")
                failures += 1
                continue
            blob = open(os.path.join(tmp, name + ".uexp"), "rb").read()

        checks = []
        if layout.get("area"):
            checks.append(("area.extent", _vec(layout["area"]["extent"], "x")))
            checks.append(("area.center", _vec(layout["area"]["center"], "x")))
        for key in ("delivery_locator", "interaction_locator", "door"):
            if layout.get(key):
                checks.append((f"{key}.offset", _vec(layout[key]["offset"], "x")))
        if layout.get("door") and layout["door"].get("scale"):
            checks.append(("door.scale", _vec(layout["door"]["scale"], "x")))

        bad = [label for label, triple in checks if not _doubles_present(blob, triple)]
        if bad:
            print(f"  {name}: FAIL - missing {', '.join(bad)}")
            failures += 1
        else:
            print(f"  {name}: OK - {len(checks)} declared vector(s) present in .uexp")

    print(f"verify: {'PASS' if failures == 0 else str(failures) + ' failure(s)'}")
    return 0 if failures == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("apply")
    a.add_argument("--config", required=True)
    a.set_defaults(func=cmd_apply)
    v = sub.add_parser("verify")
    v.add_argument("--config", required=True)
    v.add_argument("--pak", required=True)
    v.set_defaults(func=cmd_verify)
    args = ap.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
