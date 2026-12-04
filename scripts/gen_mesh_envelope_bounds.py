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
    args = parser.parse_args()

    data = build_bounds(Path(args.catalog))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    print(f"wrote {out} — {data['mesh_count']} meshes (game {data['game_version']})")


if __name__ == "__main__":
    main()
