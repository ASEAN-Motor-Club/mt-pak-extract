#!/usr/bin/env python3
"""Verify from a BUILT pak that no delivery point sits inside a mesh.

The config-level gate trusts the config. This reads the cooked actors back out of
the shipped PAK — every StaticMeshComponent with its real RelativeLocation and
mesh — and asks the same question of the bytes that ship.

Exit code 1 when any locator is obscured, or when a locator exists but no meshes
could be resolved (a clean bill of health on zero evidence is worse than a fail).

Usage:
    LD_LIBRARY_PATH=<mod_explore dir> python3 scripts/verify_dp_clearance.py \\
        --pak mods/amc-pyramid/builds/zzz_AMC_IndustryBuildings_v0.9.4_0.7.20_CLIENT_100_P.pak
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from create_buildingpack import _mesh_aabb, load_mesh_bounds  # noqa: E402
from uassettool_client import find_dotnet, run_uassettool  # noqa: E402

EXPLORE = "/opt/data/workspace/mt-pak-extract-wt-0720/target/release/mod_explore"
DLL = REPO_ROOT / "csharp" / "UAssetTool" / "bin" / "Release" / "net8.0" / "UAssetTool.dll"
BUILDING_DIR = "MotorTown/Content/Objects/Housing/Building"
LOCATOR_COMPS = ("ChildActor_GEN_VARIABLE", "DeliveryLocator", "InteractionLocator")
CLEAR_CM = 50.0
MIN_HEIGHT_CM = 150.0

IMPORT_RE = re.compile(
    r"Import\[(\d+)\]: ClassPkg=[^,]+, Class=(\w+), Outer=-?\d+, Name=(\S+)")
EXPORT_RE = re.compile(
    r"Export\[(\d+)\]: Name=(\w+), Class=StaticMeshComponent.*?(?=\n  Export\[|\Z)", re.S)
MESH_REF_RE = re.compile(r"StaticMesh \(Object\): Index=(-?\d+)")
VEC_RE = re.compile(r"RelativeLocation \(Vector\) = \(([^)]*)\)")


def dump_actor(workdir: Path, pak: Path, name: str) -> str:
    for ext in ("uasset", "uexp"):
        subprocess.run([EXPLORE, str(pak), "--extract", f"{BUILDING_DIR}/{name}.{ext}"],
                       cwd=str(workdir), capture_output=True)
    ua = workdir / "mod_out" / f"{name}.uasset"
    if not ua.is_file():
        return ""
    env = dict(os.environ)
    env.setdefault("DOTNET_ROLL_FORWARD", "Major")
    env.setdefault("DOTNET_SYSTEM_GLOBALIZATION_INVARIANT", "1")
    try:
        return run_uassettool(DLL, ["--dump", str(ua)])
    except Exception as exc:      # server died: fall back to a one-shot call
        print(f"  (dump via server failed: {exc})")
        r = subprocess.run([find_dotnet(), str(DLL), "--dump", str(ua)],
                           cwd=str(REPO_ROOT / "csharp" / "UAssetTool"),
                           capture_output=True, text=True, env=env)
        return r.stdout + r.stderr


def export_block(text: str, comp: str) -> str:
    m = re.search(r"Export\[\d+\]: Name=" + re.escape(comp) + r".*?(?=\n  Export\[|\Z)", text, re.S)
    return m.group(0) if m else ""


def vec(text: str, prop: str = "RelativeLocation"):
    m = VEC_RE.search(text) if prop == "RelativeLocation" else None
    return tuple(float(v) for v in m.group(1).split(",")) if m else None


def import_names(text: str) -> dict:
    """Map import index -> asset leaf name from the cooked Import table."""
    return {int(m.group(1)): m.group(3) for m in IMPORT_RE.finditer(text)}


def collect_meshes(text: str, bounds: dict):
    """(component, mesh, world AABB) for every mesh tall enough to obscure a DP."""
    imps = import_names(text)
    meshes, unresolved = [], 0
    for m in EXPORT_RE.finditer(text):
        comp, seg = m.group(2), m.group(0)
        ref = MESH_REF_RE.search(seg)
        if not ref:
            continue
        idx = int(ref.group(1))
        if idx >= 0:
            continue                     # empty slot, or an export reference
        mesh_name = imps.get(-idx)
        if not mesh_name:
            unresolved += 1
            continue
        mesh_name = mesh_name.rsplit("/", 1)[-1]   # imports carry the full package path
        b = bounds.get(mesh_name)
        if not b:
            unresolved += 1
            continue
        if (b["max"][2] - b["min"][2]) < MIN_HEIGHT_CM:
            continue                     # slab / pad / decal
        vm = VEC_RE.search(seg)
        loc = tuple(float(v) for v in vm.group(1).split(",")) if vm else (0.0, 0.0, 0.0)
        meshes.append((comp, mesh_name, _mesh_aabb(loc, 0.0, b["min"], b["max"])))
    return meshes, unresolved


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pak", required=True)
    ap.add_argument("--actors", nargs="*", default=None)
    args = ap.parse_args()

    pak = Path(args.pak).resolve()
    bounds = load_mesh_bounds()
    work = Path("/opt/data/cache/scratch/amc-dpverify")
    work.mkdir(parents=True, exist_ok=True)

    actors = args.actors
    if not actors:
        listing = subprocess.run([EXPLORE, str(pak), "--list"], capture_output=True, text=True)
        actors = sorted({m for m in re.findall(
            re.escape(BUILDING_DIR) + r"/(\w+)\.uasset", listing.stdout + listing.stderr)})
    if not actors:
        sys.exit("no actors found in pak")

    failures, checked = 0, 0
    for name in actors:
        text = dump_actor(work, pak, name)
        if not text:
            print(f"SKIP {name}: not in pak")
            continue
        locs = {}
        for comp in LOCATOR_COMPS:
            v = vec(export_block(text, comp))
            if v:
                locs[comp] = v
        if not locs:
            continue

        meshes, unresolved = collect_meshes(text, bounds)
        if not meshes:
            print(f"FAIL {name}: {len(locs)} locator(s), 0 resolvable meshes "
                  f"({unresolved} unresolved) — cannot verify")
            failures += 1
            continue

        checked += 1
        for lname, loc in locs.items():
            for comp, mesh_name, a in meshes:
                if (a[0] - CLEAR_CM < loc[0] < a[1] + CLEAR_CM) and \
                   (a[2] - CLEAR_CM < loc[1] < a[3] + CLEAR_CM):
                    depth = min(loc[0] - a[0], a[1] - loc[0], loc[1] - a[2], a[3] - loc[1])
                    tag = "INSIDE" if depth > 0 else f"{(-depth)/100:.2f} m clear"
                    print(f"FAIL {name}: {lname} ({loc[0]/100:.2f}, {loc[1]/100:.2f}) "
                          f"{tag} {mesh_name} @ {comp}")
                    failures += 1

    print(f"\nchecked {checked} actors in {pak.name}: {failures} obscured locators "
          f"({len(actors)} in pak)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
