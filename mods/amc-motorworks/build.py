#!/usr/bin/env python3
"""Build AMC Motorworks Car Factory (pure DTF, 100% native pak, _100_P.pak).

Usage:
  python3 mods/amc-motorworks/build.py --dtf-pak /path/to/AAAA_DataTableFramework_99_P.pak
"""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MOD_DIR = Path(__file__).resolve().parent


def run(cmd, cwd=None):
    res = subprocess.run(cmd, cwd=cwd or REPO_ROOT, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(map(str, cmd))}\n{res.stdout}\n{res.stderr}")
    return res.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dtf-pak", required=True, help="Path to AAAA_DataTableFramework_99_P.pak")
    ap.add_argument("--client-pak", default=None, help="Optional override for MotorTown-Windows.pak")
    ap.add_argument("--cargos-template", default=str(REPO_ROOT / "out" / "Cargos_01.uasset"))
    ap.add_argument("--output", default=str(MOD_DIR / "builds" / "zzz_AMC_Motorworks_v0.2.11_0.7.20_CLIENT_100_P.pak"))
    args = ap.parse_args()

    mod_explore = REPO_ROOT / "target" / "release" / "mod_explore"
    mod_pack = REPO_ROOT / "target" / "release" / "mod_pack"
    uassettool_dll = REPO_ROOT / "csharp" / "UAssetTool" / "bin" / "Release" / "net8.0" / "UAssetTool.dll"
    dotnet = (
        shutil.which("dotnet")
        or next(Path("/nix/store").glob("*-dotnet-sdk-wrapped-8.*/bin/dotnet"), None)
        or next(Path("/nix/store").glob("*-dotnet-sdk-wrapped-*/bin/dotnet"), None)
    )
    if not dotnet:
        raise RuntimeError("dotnet not found in PATH or /nix/store")

    out_pak = Path(args.output).resolve()
    out_pak.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="amc_motorworks_") as tmp:
        tmp_path = Path(tmp)
        base_pak = tmp_path / "base_client.pak"

        # 1. Build buildings + items + DP + Garage_01 building with DP/Dealer child actors
        base_out_dir = tmp_path / "base_builds"
        base_out_dir.mkdir()
        bp_cmd = [
            "python3", str(REPO_ROOT / "scripts" / "create_buildingpack.py"),
            "--config", str(MOD_DIR / "building_entries.json"),
            "--dtf-pak", str(Path(args.dtf_pak).resolve()),
            "--output-dir", str(base_out_dir),
        ]
        if args.client_pak:
            bp_cmd += ["--client-pak", str(Path(args.client_pak).resolve())]
        run(bp_cmd)
        base_pak = next(base_out_dir.glob("*_CLIENT_P.pak"))

        # 2. Extract base build
        stage = tmp_path / "stage"
        stage.mkdir()
        run([str(mod_explore), str(base_pak), "--extract-all", str(stage)], cwd=stage)
        pak_root = stage / "mod_out"

        # 3. Build Cargos_AMCMotorworks (single row Vulcan cloned from vanilla Raven)
        clone_cfg = tmp_path / "clone_cargos.json"
        clone_cfg.write_text(json.dumps({
            "new_name": "Cargos_AMCMotorworks",
            "new_path": "/Game/DataAsset/Cargos_AMCMotorworks",
            "old_name": "Cargos_01",
        }, indent=2))
        tmp_c = tmp_path / "tmp_cargos"
        tmp_c.mkdir()
        run([str(dotnet), str(uassettool_dll), "--clone-asset", str(clone_cfg), args.cargos_template, str(tmp_c)])

        add_cfg = tmp_path / "add_vulcan.json"
        add_cfg.write_text(json.dumps({
            "keep_only_rows": ["Vulcan"],
            "rows": [{
                "row_name": "Vulcan",
                "template_row": "Raven",
                "patches": [
                    {"path": "Name2", "op": "set_display_name", "value": ["Vulcan"]},
                ],
            }],
        }, indent=2))
        da_dir = pak_root / "MotorTown" / "Content" / "DataAsset"
        da_dir.mkdir(parents=True, exist_ok=True)
        run([
            str(dotnet), str(uassettool_dll), "--add-rows", str(add_cfg),
            str(tmp_c / "Cargos_AMCMotorworks" / "Cargos_AMCMotorworks.uasset"),
            str(da_dir),
        ])

        # 4. Derive DTF Cargos.uasset composite with Cargos_AMCMotorworks appended
        dtf_ext = tmp_path / "dtf_ext"
        dtf_ext.mkdir()
        run([str(mod_explore), str(Path(args.dtf_pak).resolve()), "--extract", "MotorTown/Content/DataAsset/Cargos.uasset"], cwd=dtf_ext)
        run([str(mod_explore), str(Path(args.dtf_pak).resolve()), "--extract", "MotorTown/Content/DataAsset/Cargos.uexp"], cwd=dtf_ext)
        dtf_cargos = dtf_ext / "mod_out" / "MotorTown" / "Content" / "DataAsset" / "Cargos.uasset"
        if not dtf_cargos.exists():
            dtf_cargos = next(dtf_ext.rglob("Cargos.uasset"))

        comp_cfg = tmp_path / "patch_cargos_parent.json"
        comp_cfg.write_text(json.dumps({
            "output_filename": "Cargos",
            "patches": [{
                "path": "ParentTables",
                "op": "append_import_to_array",
                "package_path": "/Game/DataAsset/Cargos_AMCMotorworks",
                "asset_name": "Cargos_AMCMotorworks",
                "class_package": "/Script/Engine",
                "class_name": "DataTable",
            }],
        }, indent=2))
        run([str(dotnet), str(uassettool_dll), "--patch-export-props", str(comp_cfg), str(dtf_cargos), str(da_dir)])

        # 5. Stage cooked self-binding dealer Blueprint
        inter_dir = pak_root / "MotorTown" / "Content" / "Objects" / "Interaction"
        inter_dir.mkdir(parents=True, exist_ok=True)
        for ext in (".uasset", ".uexp"):
            shutil.copy2(MOD_DIR / "assets" / f"AMC_CarFactory_Dealer{ext}", inter_dir / f"AMC_CarFactory_Dealer{ext}")

        # 6. Pack final _100_P.pak
        run([str(mod_pack), str(pak_root), str(out_pak)])
        print(f"Built {out_pak} ({out_pak.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
