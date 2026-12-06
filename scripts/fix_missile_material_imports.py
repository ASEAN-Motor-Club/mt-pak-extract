#!/usr/bin/env python3
"""Retarget AMC Missile mesh material imports onto vanilla Motor Town MICs.

A mod-owned material asset can be cooked, but a mod-owned UMaterial master can
never render (no shader map in the host's global shader library).  The proven
fix used by AMC Industry v0.5.2+ is to ship NO material assets and point every
StaticMesh material slot at a MIC the game already cooks.

This script:
  1. patches every missile mesh import through `UAssetTool --patch-imports`
     using `material_map.json` (M_AMC_* -> vanilla MI_*);
  2. re-dumps the meshes and FAILS if any material import is still mod-owned
     (`/Game/AMC/...`) or is a raw UMaterial (Class=Material).

Idempotent: already-clean meshes are left untouched.
"""
from __future__ import annotations
import os
import shutil

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from material_validation import material_errors

REPO = Path(__file__).resolve().parent.parent
MOD = REPO / "mods" / "amc-missile"
MAP = MOD / "material_map.json"
UATOOL = REPO / "csharp" / "UAssetTool" / "bin" / "Release" / "net8.0" / "UAssetTool.dll"
DOTNET = shutil.which("dotnet") or "/opt/data/dotnet10/dotnet"
ENV = {
    "DOTNET_ROOT": os.environ.get("DOTNET_ROOT", "/opt/data/dotnet10"),
    "DOTNET_ROLL_FORWARD": "Major",
    "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1",
    "DOTNET_CLI_HOME": "/opt/data/cache/dotnet-home",
}

MESHES = sorted((MOD / "building_meshes").glob("SM_AMC_*.uasset")) + [
    p for p in sorted((MOD / "meshes").glob("SM_AMC_*.uasset"))
]

MAT_IMPORT = re.compile(
    r"Import\[\d+\]: ClassPkg=/Script/Engine, Class=(MaterialInstanceConstant|Material), "
    r"Outer=(-?\d+), Name=(\S+)"
)
PKG_IMPORT = re.compile(
    r"Import\[(\d+)\]: ClassPkg=/Script/CoreUObject, Class=Package, Outer=0, Name=(\S+)"
)


def run(cmd: list[str], cwd: Path) -> str:
    p = subprocess.run(cmd, cwd=cwd, env={**__import__("os").environ, **ENV},
                       text=True, capture_output=True)
    if p.returncode != 0:
        raise SystemExit(f"command failed ({p.returncode}): {' '.join(cmd)}\n{p.stdout}\n{p.stderr}")
    return p.stdout


def dump(asset: Path) -> str:
    return run([
        DOTNET, "--roll-forward", "Major", str(UATOOL), "--dump", str(asset)
    ], cwd=REPO)


def material_imports(dump_text: str) -> list[tuple[str, str, str]]:
    """Return (class, name, package_path) for every material import."""
    pkgs = {int(i): name for i, name in PKG_IMPORT.findall(dump_text)}
    out = []
    for cls, outer, name in MAT_IMPORT.findall(dump_text):
        pkg = ""
        o = int(outer)
        if o < 0:
            pkg = pkgs.get(-o - 1, "")
        out.append((cls, name, pkg))
    return out


def validate(asset: Path, dump_text: str) -> list[str]:
    return material_errors(dump_text, asset.name)


def main() -> int:
    if not MAP.exists():
        raise SystemExit(f"missing material map: {MAP}")
    json.loads(MAP.read_text())  # fail fast on bad JSON
    map_cfg = json.loads(MAP.read_text())
    repls = list(map_cfg.get("import_replacements", []))
    # Meshes rebuilt before this fix carry the vanilla names already but with a
    # folder-only Package import.  Add a second pass matching those names so the
    # build preflight repairs them instead of failing them.
    for r in list(repls):
        if r.get("new_name") and r.get("new_package_path"):
            repls.append({
                "match_class": r.get("match_class", "MaterialInstanceConstant"),
                "match_name": r["new_name"],
                "new_package_path": r["new_package_path"],
                "new_name": r["new_name"],
            })
    map_cfg["import_replacements"] = repls

    todo = []
    for mesh in MESHES:
        if not mesh.exists():
            raise SystemExit(f"missing mesh: {mesh}")
        errs = validate(mesh, dump(mesh))
        if errs:
            todo.append((mesh, errs))

    print(f"meshes={len(MESHES)} needing material retarget={len(todo)}")
    if todo:
        with tempfile.TemporaryDirectory(prefix="mt_mic_") as td:
            tmp = Path(td)
            cfg_path = tmp / "material_map_merged.json"
            cfg_path.write_text(json.dumps(map_cfg, indent=2))
            for mesh, _ in todo:
                out = tmp / mesh.stem
                out.mkdir(parents=True, exist_ok=True)
                run([
                    DOTNET, "--roll-forward", "Major", str(UATOOL),
                    "--patch-imports", str(cfg_path), str(mesh), str(out),
                ], cwd=REPO)
                for ext in (".uasset", ".uexp"):
                    src = out / f"{mesh.stem}{ext}"
                    if not src.exists():
                        raise SystemExit(f"patch output missing {src}")
                    shutil.copy2(src, mesh.with_suffix(ext))

    failures = []
    for mesh in MESHES:
        failures += validate(mesh, dump(mesh))
    if failures:
        print("MATERIAL VALIDATION FAILED", file=sys.stderr)
        for f in failures:
            print("  - " + f, file=sys.stderr)
        return 1

    print("MATERIAL_BINDINGS_OK")
    for mesh in MESHES:
        mats = material_imports(dump(mesh))
        print(f"  {mesh.name}: " + ", ".join(f"{n} <- {p}" for _, n, p in mats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
