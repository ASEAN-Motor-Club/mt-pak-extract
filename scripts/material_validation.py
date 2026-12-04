"""Shared material-binding validator for mod PAK builders.

Catches the AMC Industry v0.5.1 / AMC Missile failure mode: shipping a
mod-owned material asset whose master was cooked outside Motor Town.  Such a
master has no shader map in the host's global shader library and renders as the
checkerboard, even when the asset is a MaterialInstanceConstant parented to it.

Rule: every StaticMesh material slot must reference a MaterialInstanceConstant
that the host game already cooks.  No material asset may be shipped from
/Game/AMC/**, and no slot may reference a raw UMaterial (Class=Material).
"""
from __future__ import annotations

import re

MAT_IMPORT = re.compile(
    r"Import\[\d+\]: ClassPkg=/Script/Engine, Class=(MaterialInstanceConstant|Material), "
    r"Outer=(-?\d+), Name=(\S+)"
)
PKG_IMPORT = re.compile(
    r"Import\[(\d+)\]: ClassPkg=/Script/CoreUObject, Class=Package, Outer=0, Name=(\S+)"
)

# Exact material assets proven to exist in Motor Town 0.7.20 and used by
# shipped, working AMC paks.  Anything outside this set is a guess: UAssetTool
# will happily write a package path that the game never cooks, which renders as
# the missing/checkerboard material.
PROVEN_VANILLA_MATERIALS = {
    "/Game/Env/Materials/Road/MI_Road_Concrete_01",
    "/Game/Env/Materials/MI_Mable_01",
    "/Game/Env/Materials/MI_Mable_02",
    "/Game/Env/Materials/MI_FishingVil_Glass_01",
    "/Game/Cars/Materials/Body/MI_Body_Metal",
    "/Game/Models/PolygonShops/Materials/MI_PolygonShops_Wood_01",
    "/Game/AssetsvilleTown/Materials/MI_glossyOrange",
    "/Game/AssetsvilleTown2/Materials/MI_matteRed",
    "/Game/AssetsvilleTown2/Materials/CustomizableMaterials/MI_Planks_04",
    "/Game/Materials/M_CargoStrap",
}


def material_imports(dump_text: str) -> list[tuple[str, str, str]]:
    """Return (class, name, package_path) for every material import."""
    pkgs = {int(i): name for i, name in PKG_IMPORT.findall(dump_text)}
    out: list[tuple[str, str, str]] = []
    for cls, outer, name in MAT_IMPORT.findall(dump_text):
        pkg = ""
        o = int(outer)
        if o < 0:
            pkg = pkgs.get(-o - 1, "")
        out.append((cls, name, pkg))
    return out


def material_errors(dump_text: str, label: str) -> list[str]:
    errors: list[str] = []
    mats = material_imports(dump_text)
    if not mats:
        errors.append(f"{label}: no material imports found")
    for cls, name, pkg in mats:
        if cls == "Material":
            errors.append(f"{label}: raw UMaterial import {name} has no host shader map")
        # A cooked material import's Outer must be the material's own package,
        # e.g. /Game/Env/Materials/Road/MI_Road_Concrete_01.  A folder-only
        # Package (e.g. /Game/Env/Materials) resolves to a package that does not
        # exist and renders every slot as the default checkerboard, even though
        # the material name itself looks correct.
        if not pkg.endswith("/" + name):
            errors.append(
                f"{label}: package import {pkg!r} is a folder, not the asset "
                f"package; expected .../{name}"
            )
        full = pkg if pkg.endswith("/" + name) else f"{pkg}/{name}"
        if pkg.startswith("/Game/AMC/"):
            errors.append(
                f"{label}: mod-owned material {full}; bind a vanilla MIC instead"
            )
        elif name.startswith("M_AMC_"):
            errors.append(
                f"{label}: mod-owned material name {name}; bind a vanilla MIC instead"
            )
        elif full not in PROVEN_VANILLA_MATERIALS:
            errors.append(
                f"{label}: unproven material {full}; only use a MIC proven to exist "
                f"in Motor Town 0.7.20"
            )
    return errors
