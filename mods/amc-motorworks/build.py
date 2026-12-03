#!/usr/bin/env python3
"""Build AMC Motorworks Car Factory — CLIENT + SERVER (pure DTF, 100% native pak, _100_P.pak).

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


def _rust_env():
    env = dict(os.environ)
    libs = [str(p.parent) for p in Path("/nix/store").glob("*-gcc-*-lib/lib/libstdc++.so.6")]
    if libs:
        cur = env.get("LD_LIBRARY_PATH", "")
        env["LD_LIBRARY_PATH"] = f"{libs[0]}:{cur}" if cur else libs[0]
    return env


def run(cmd, cwd=None, env=None):
    res = subprocess.run(cmd, cwd=cwd or REPO_ROOT, env=env, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"Command failed ({res.returncode}): {' '.join(map(str, cmd))}\n{res.stdout}\n{res.stderr}"
        )
    return res.stdout


def extract_cargos_01(mt_pak_extract: Path, pak_path: Path, env_file: Path, work_dir: Path) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    pak_link = work_dir / "MotorTown-Windows.pak"
    if pak_link.exists() or pak_link.is_symlink():
        pak_link.unlink()
    pak_link.symlink_to(pak_path)
    env_link = work_dir / ".env"
    if env_link.exists() or env_link.is_symlink():
        env_link.unlink()
    env_link.symlink_to(env_file)
    cfg = work_dir / "extract_cargos.json"
    cfg.write_text(json.dumps({"assets": ["MotorTown/Content/DataAsset/Cargos_01"]}))
    out_log = run([str(mt_pak_extract), "--config", str(cfg)], cwd=work_dir, env=_rust_env())
    matches = list(work_dir.rglob("Cargos_01.uasset"))
    if not matches:
        raise FileNotFoundError(f"Failed to extract Cargos_01 from {pak_path}\n{out_log}")
    return matches[0]


def assemble_flavor(
    flavor: str,
    base_pak: Path,
    cargos_01: Path,
    dtf_cargos: Path,
    out_pak: Path,
    work_dir: Path,
    mod_explore: Path,
    mod_pack: Path,
    dotnet: Path,
    uassettool_dll: Path,
):
    stage = work_dir / f"stage_{flavor.lower()}"
    stage.mkdir(parents=True, exist_ok=True)
    run([str(mod_explore), str(base_pak), "--extract-all", str(stage)], cwd=stage)
    pak_root = stage / "mod_out"

    # Build Cargos_AMCMotorworks (single row Vulcan cloned from vanilla Raven)
    clone_cfg = work_dir / f"clone_cargos_{flavor.lower()}.json"
    clone_cfg.write_text(json.dumps({
        "new_name": "Cargos_AMCMotorworks",
        "new_path": "/Game/DataAsset/Cargos_AMCMotorworks",
        "old_name": "Cargos_01",
    }, indent=2))
    tmp_c = work_dir / f"tmp_cargos_{flavor.lower()}"
    tmp_c.mkdir(parents=True, exist_ok=True)
    run([str(dotnet), str(uassettool_dll), "--clone-asset", str(clone_cfg), str(cargos_01), str(tmp_c)])

    add_cfg = work_dir / f"add_vulcan_{flavor.lower()}.json"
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

    # Derive DTF Cargos.uasset composite with Cargos_AMCMotorworks appended
    comp_cfg = work_dir / f"patch_cargos_parent_{flavor.lower()}.json"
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

    # Stage cooked self-binding dealer Blueprint
    inter_dir = pak_root / "MotorTown" / "Content" / "Objects" / "Interaction"
    inter_dir.mkdir(parents=True, exist_ok=True)
    for ext in (".uasset", ".uexp"):
        shutil.copy2(MOD_DIR / "assets" / f"AMC_CarFactory_Dealer{ext}", inter_dir / f"AMC_CarFactory_Dealer{ext}")

    # Pack final _100_P.pak
    out_pak.parent.mkdir(parents=True, exist_ok=True)
    run([str(mod_pack), str(pak_root), str(out_pak)])
    print(f"[{flavor}] Built {out_pak} ({out_pak.stat().st_size} bytes)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dtf-pak", required=True, help="Path to AAAA_DataTableFramework_99_P.pak")
    ap.add_argument("--client-pak", default="/opt/data/cache/paks-0720b1167/MotorTown-Windows.pak")
    ap.add_argument("--server-pak", default="/opt/data/cache/paks-0720b1167/MotorTown-WindowsServer.pak")
    ap.add_argument("--env-file", default="/opt/data/workspace/mt-pak-extract-wt-0720/.env")
    ap.add_argument("--output-dir", default=str(MOD_DIR / "builds"))
    args = ap.parse_args()

    cfg = json.loads((MOD_DIR / "building_entries.json").read_text())
    prefix = cfg.get("prefix", "zzz_")
    mod_name = cfg["mod_name"]
    version = cfg["version"]
    game_ver = cfg["game_version"]

    mt_pak_extract = REPO_ROOT / "target" / "release" / "mt-pak-extract"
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
    dotnet = Path(dotnet)

    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    dtf_pak = Path(args.dtf_pak).resolve()
    env_file = Path(args.env_file).resolve()

    with tempfile.TemporaryDirectory(prefix="amc_motorworks_") as tmp:
        tmp_path = Path(tmp)
        base_out_dir = tmp_path / "base_builds"
        base_out_dir.mkdir()

        # 1. Build both CLIENT and SERVER base paks via create_buildingpack.py
        run([
            "python3", str(REPO_ROOT / "scripts" / "create_buildingpack.py"),
            "--config", str(MOD_DIR / "building_entries.json"),
            "--client-pak", str(Path(args.client_pak).resolve()),
            "--server-pak", str(Path(args.server_pak).resolve()),
            "--env-file", str(env_file),
            "--dtf-pak", str(dtf_pak),
            "--output-dir", str(base_out_dir),
        ])

        # 2. Extract DTF Cargos.uasset once (shared composite template)
        dtf_ext = tmp_path / "dtf_ext"
        dtf_ext.mkdir()
        run([str(mod_explore), str(dtf_pak), "--extract", "MotorTown/Content/DataAsset/Cargos.uasset"], cwd=dtf_ext)
        run([str(mod_explore), str(dtf_pak), "--extract", "MotorTown/Content/DataAsset/Cargos.uexp"], cwd=dtf_ext)
        dtf_cargos = next(dtf_ext.rglob("Cargos.uasset"))

        # 3. Assemble both CLIENT and SERVER _100_P.paks
        for flavor, game_pak_str in [("CLIENT", args.client_pak), ("SERVER", args.server_pak)]:
            base_pak = next(base_out_dir.glob(f"*_{flavor}_P.pak"))
            cargos_01 = extract_cargos_01(
                mt_pak_extract,
                Path(game_pak_str).resolve(),
                env_file,
                tmp_path / f"cargos_extract_{flavor.lower()}",
            )
            out_pak = out_dir / f"{prefix}{mod_name}_v{version}_{game_ver}_{flavor}_100_P.pak"
            assemble_flavor(
                flavor=flavor,
                base_pak=base_pak,
                cargos_01=cargos_01,
                dtf_cargos=dtf_cargos,
                out_pak=out_pak,
                work_dir=tmp_path,
                mod_explore=mod_explore,
                mod_pack=mod_pack,
                dotnet=dotnet,
                uassettool_dll=uassettool_dll,
            )


if __name__ == "__main__":
    main()
