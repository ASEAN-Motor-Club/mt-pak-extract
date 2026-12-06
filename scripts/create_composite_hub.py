#!/usr/bin/env python3
"""Build a standalone declarative CompositeDataTable hub PAK from a manifest.

Instead of stacking sibling content mod PAKs to preserve ParentTables entries,
each content mod ships ONLY its own child tables (skip_parent_composite: true)
and this script builds a single lightweight hub PAK that owns Cargos.uasset,
Buildings.uasset, and Items.uasset on top of DataTableFramework (or vanilla).

Usage:
    python3 scripts/create_composite_hub.py \
      --manifest mods/amc-composites/hub_manifest.json \
      --dtf-pak /var/lib/data/mod-releases/mods/AAAA_DataTableFramework_99_P.pak \
      --rust-bin-dir target/release \
      --uassettool-dll csharp/UAssetTool/bin/Release/net8.0/UAssetTool.dll
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))


def find_dotnet() -> str:
    dotnet = shutil.which("dotnet")
    if dotnet:
        return dotnet
    for cand in sorted(Path("/nix/store").glob("*dotnet-sdk-wrapped-8.0*/bin/dotnet")):
        if cand.is_file():
            return str(cand)
    return "dotnet"


def run_uassettool(uassettool_dll: Path, args: list[str]) -> str:
    dotnet = find_dotnet()
    res = subprocess.run(
        [dotnet, str(uassettool_dll), *args],
        cwd=str(REPO_ROOT / "csharp" / "UAssetTool"),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0 or "\nError:" in ("\n" + res.stdout):
        raise RuntimeError(
            f"UAssetTool {args[0]} failed (rc={res.returncode}):\n{res.stdout}\n{res.stderr}"
        )
    return res.stdout


def validate_manifest(manifest: dict) -> list[str]:
    errors: list[str] = []
    composites = manifest.get("composites")
    if not isinstance(composites, dict) or not composites:
        errors.append("Manifest must define a non-empty composites dict")
        return errors
    for parent_path, spec in composites.items():
        if not parent_path.startswith("MotorTown/Content/"):
            errors.append(f"Composite path {parent_path!r} must start with MotorTown/Content/")
        children = spec.get("children", [])
        if not isinstance(children, list) or not children:
            errors.append(f"Composite {parent_path!r} must list at least one child")
            continue
        seen = set()
        for i, child in enumerate(children):
            name = child.get("new_name", "")
            path = child.get("new_path", "")
            if not name or not path.startswith("/Game/"):
                errors.append(
                    f"Composite {parent_path}[{i}] needs valid new_name and /Game/... new_path"
                )
            if name in seen:
                errors.append(f"Duplicate child table {name!r} in {parent_path}")
            seen.add(name)
    return errors


def build_composite_hub(
    manifest_path: Path,
    *,
    dtf_pak: Path | None,
    vanilla_pak: Path | None,
    env_file: Path | None,
    rust_bin_dir: Path,
    uassettool_dll: Path,
    output_pak: Path | None = None,
) -> Path:
    manifest = json.loads(manifest_path.read_text())
    errs = validate_manifest(manifest)
    if errs:
        raise SystemExit("Invalid hub manifest:\n  - " + "\n  - ".join(errs))

    mod_explore = rust_bin_dir / "mod_explore"
    mod_pack = rust_bin_dir / "mod_pack"
    mt_pak_extract = rust_bin_dir / "mt-pak-extract"

    if output_pak is None:
        prefix = manifest.get("prefix", "zzzz_")
        name = manifest.get("mod_name", "AMC_Composites")
        ver = manifest.get("version", "0.1.0")
        gver = manifest.get("game_version", "0.7.20")
        suffix = manifest.get("priority_suffix", "_999_P")
        output_pak = manifest_path.parent / "builds" / f"{prefix}{name}_v{ver}_{gver}{suffix}.pak"

    composites = manifest["composites"]

    with tempfile.TemporaryDirectory(prefix="amc_composite_hub_") as tmp:
        work_dir = Path(tmp)
        stage_dir = work_dir / "stage"
        stage_dir.mkdir(parents=True, exist_ok=True)

        dtf_extract_dir = None
        if dtf_pak is not None:
            dtf_extract_dir = work_dir / "dtf_extract"
            dtf_extract_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [str(mod_explore), str(dtf_pak), "--extract-all", "."],
                cwd=str(dtf_extract_dir),
                check=True,
                capture_output=True,
                text=True,
            )

        vanilla_out_dir = None
        if vanilla_pak is not None:
            vwork = work_dir / "vanilla_extract"
            vwork.mkdir(parents=True, exist_ok=True)
            (vwork / "MotorTown-Windows.pak").symlink_to(vanilla_pak)
            if env_file and env_file.exists():
                shutil.copy2(env_file, vwork / ".env")
            cfg_path = vwork / "assets.json"
            cfg_path.write_text(json.dumps({"assets": sorted(composites.keys())}, indent=2))
            subprocess.run(
                [str(mt_pak_extract), "--config", str(cfg_path)],
                cwd=str(vwork),
                check=True,
                capture_output=True,
                text=True,
            )
            vanilla_out_dir = vwork / "out"

        for parent_path, spec in composites.items():
            parent_name = Path(parent_path).name
            parent_uasset = None
            if dtf_extract_dir is not None:
                for cand in (
                    dtf_extract_dir / "mod_out" / f"{parent_path}.uasset",
                    dtf_extract_dir / f"{parent_path}.uasset",
                ):
                    if cand.exists():
                        parent_uasset = cand
                        break
            if parent_uasset is None and vanilla_out_dir is not None:
                cand = vanilla_out_dir / f"{parent_name}.uasset"
                if cand.exists():
                    parent_uasset = cand
            if parent_uasset is None:
                cand = REPO_ROOT / "out" / f"{parent_name}.uasset"
                if cand.exists():
                    parent_uasset = cand
            if parent_uasset is None or not parent_uasset.exists():
                raise FileNotFoundError(
                    f"Base composite {parent_path}.uasset not found in DTF, vanilla pak, or out/"
                )

            patches = [
                {
                    "path": "ParentTables",
                    "op": "append_import_to_array",
                    "class_package": "/Script/Engine",
                    "class_name": child.get("class_name", "DataTable"),
                    "package_path": child["new_path"],
                    "asset_name": child["new_name"],
                }
                for child in spec["children"]
            ]
            patch_cfg = work_dir / f"patch_{parent_name}.json"
            patch_cfg.write_text(json.dumps({"patches": patches}, indent=2))
            out_dir = stage_dir / Path(parent_path).parent
            out_dir.mkdir(parents=True, exist_ok=True)
            out = run_uassettool(
                uassettool_dll,
                ["--patch-export-props", str(patch_cfg), str(parent_uasset), str(out_dir)],
            )
            print(f"[hub] Patched {parent_name} (from {parent_uasset.name}):\n{out.strip()}")

            # Round-trip dump verification: every declared child must appear in imports
            built_uasset = out_dir / f"{parent_name}.uasset"
            dump = run_uassettool(uassettool_dll, ["--dump", str(built_uasset)])
            missing = [
                child["new_name"]
                for child in spec["children"]
                if child["new_path"] not in dump or f"Name={child['new_name']}" not in dump
            ]
            if missing:
                raise SystemExit(
                    f"[hub] Round-trip verification failed for {parent_name}: missing {missing}"
                )
            print(f"[hub] Verified {parent_name}: all {len(spec['children'])} child table(s) present")

        output_pak = output_pak.resolve()
        output_pak.parent.mkdir(parents=True, exist_ok=True)
        res = subprocess.run(
            [str(mod_pack), str(stage_dir), str(output_pak)],
            cwd=str(work_dir),
            check=True,
            capture_output=True,
            text=True,
        )
        print(f"[hub] Packed {output_pak}:\n{res.stdout.strip()}")

    return output_pak


def main() -> None:
    ap = argparse.ArgumentParser(description="Build declarative AMC composite hub PAK")
    ap.add_argument("--manifest", type=Path, default=REPO_ROOT / "mods/amc-composites/hub_manifest.json")
    ap.add_argument("--dtf-pak", type=Path, default=None, help="Optional DataTableFramework _P.pak base")
    ap.add_argument("--vanilla-pak", type=Path, default=None, help="Optional vanilla game pak base")
    ap.add_argument("--env-file", type=Path, default=None, help="AES .env file for vanilla pak extraction")
    ap.add_argument("--rust-bin-dir", type=Path, default=REPO_ROOT / "target/release")
    ap.add_argument(
        "--uassettool-dll",
        type=Path,
        default=REPO_ROOT / "csharp/UAssetTool/bin/Release/net8.0/UAssetTool.dll",
    )
    ap.add_argument("--output", "-o", type=Path, default=None)
    args = ap.parse_args()
    build_composite_hub(
        args.manifest,
        dtf_pak=args.dtf_pak,
        vanilla_pak=args.vanilla_pak,
        env_file=args.env_file,
        rust_bin_dir=args.rust_bin_dir,
        uassettool_dll=args.uassettool_dll,
        output_pak=args.output,
    )


if __name__ == "__main__":
    main()
