#!/usr/bin/env python3
"""Regenerate data/mesh_envelope_bounds.json from the mt-mesh-catalog index.

The building envelope gate (create_buildingpack.envelope_errors) needs measured
per-mesh bounds to prove a prop actually fits inside its AreaBoudingBox. Reading
the 830 MB pak cache at build time is not acceptable (CI, clean clones), so the
bounds are compiled into a small sidecar committed to the repo.

Source of truth: mt-mesh-catalog's catalog_index.json, which stores ExtendedBounds
min/max in cm per mesh for the shipped game version.

Usage:
    python3 scripts/gen_mesh_envelope_bounds.py \\
        [--catalog /opt/data/cache/mt-mesh-catalog/0.7.20/catalog_index.json] \\
        [--out data/mesh_envelope_bounds.json]
"""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG = "/opt/data/cache/mt-mesh-catalog/0.7.20/catalog_index.json"
DEFAULT_OUT = REPO_ROOT / "data" / "mesh_envelope_bounds.json"


def measure_cooked(uasset_dir: Path, uassettool: Path) -> dict:
    """Measure ExtendedBounds for cooked .uasset meshes shipped by a mod."""
    import os
    import re
    import subprocess

    pat = re.compile(
        r"ExtendedBounds.*?Origin \(Vector\) = \(([^)]*)\).*?"
        r"BoxExtent \(Vector\) = \(([^)]*)\)", re.S)
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    try:
        from uassettool_client import find_dotnet
    except ImportError:  # older trees kept it in create_buildingpack
        from create_buildingpack import find_dotnet

    dotnet = find_dotnet()
    env = dict(os.environ)
    env.setdefault("DOTNET_ROLL_FORWARD", "Major")
    env.setdefault("DOTNET_SYSTEM_GLOBALIZATION_INVARIANT", "1")
    out: dict[str, dict] = {}
    for f in sorted(uasset_dir.glob("*.uasset")):
        # Mappings.usmap lives beside the C# project, not beside the built DLL.
        r = subprocess.run([dotnet, str(uassettool), "--dump", str(f)],
                           cwd=str(REPO_ROOT / "csharp" / "UAssetTool"),
                           capture_output=True, text=True, env=env)
        m = pat.search(r.stdout + r.stderr)
        if not m:
            print(f"  WARNING: no ExtendedBounds in {f.name}", file=sys.stderr)
            continue
        o = [float(v) for v in m.group(1).split(",")]
        e = [float(v) for v in m.group(2).split(",")]
        out[f.stem] = {"min": [round(o[i] - e[i], 1) for i in range(3)],
                       "max": [round(o[i] + e[i], 1) for i in range(3)]}
    return out


def build_bounds(catalog_path: Path) -> dict:
    catalog = json.loads(Path(catalog_path).read_text())
    meshes = catalog.get("meshes") or []
    if not meshes:
        sys.exit(f"catalog has no meshes: {catalog_path}")

    out: dict[str, dict] = {}
    skipped = 0
    for m in meshes:
        name = m.get("name")
        mn, mx = m.get("min_cm"), m.get("max_cm")
        if not name or not mn or not mx or len(mn) < 3 or len(mx) < 3:
            skipped += 1
            continue
        # First occurrence wins; duplicate names across packages are rare and the
        # gate only needs one trustworthy bound set per asset name.
        out.setdefault(name, {
            "min": [round(float(v), 1) for v in mn[:3]],
            "max": [round(float(v), 1) for v in mx[:3]],
        })

    return {
        "game_version": catalog.get("game_version"),
        "source": "mt-mesh-catalog catalog_index.json (ExtendedBounds)",
        "units": "cm",
        "mesh_count": len(out),
        "meshes": out,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default=DEFAULT_CATALOG)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument(
        "--uasset-dir", action="append", default=[],
        help="Directory of cooked mod meshes to measure and merge (repeatable)")
    parser.add_argument(
        "--uassettool",
        default=str(REPO_ROOT / "csharp" / "UAssetTool" / "bin" / "Release" / "net8.0" / "UAssetTool.dll"))
    args = parser.parse_args()

    data = build_bounds(Path(args.catalog))
    for d in args.uasset_dir:
        extra = measure_cooked(Path(d), Path(args.uassettool))
        data["meshes"].update(extra)
        data["mesh_count"] = len(data["meshes"])
        print(f"merged {len(extra)} mod meshes from {d}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    print(f"wrote {out} — {data['mesh_count']} meshes (game {data['game_version']})")


if __name__ == "__main__":
    main()
