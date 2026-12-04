#!/usr/bin/env python3
"""Clamp ExtendedBounds + FStaticMeshRenderData::Bounds on tall AMC Missile building meshes.

Motor Town checks 3D plot bounds (5000x5000x5000 plot -> +2500 cm ceiling).
Clamping Origin=(0,0,1100) and BoxExtent=(2000,2000,1100) (topZ=2200 cm) while
preserving SphereRadius keeps the 45.7 m launch site towers and 31.4 m VAB at
full visual height without frustum culling.
"""
import json
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BDIR = REPO / "mods" / "amc-missile" / "building_meshes"
DLL = REPO / "csharp" / "UAssetTool" / "bin" / "Release" / "net8.0" / "UAssetTool.dll"
TARGETS = [
    "SM_AMC_MissilePad_Site",
    "SM_AMC_MissilePad_T1",
    "SM_AMC_MissilePad_T2",
    "SM_AMC_MissileFactory_T2",
]


def main() -> None:
    env = os.environ.copy()
    env.setdefault("DOTNET_ROOT", "/opt/data/dotnet10")
    env.setdefault("DOTNET_CLI_TELEMETRY_OPTOUT", "1")
    env.setdefault("DOTNET_NOLOGO", "1")
    env.setdefault("DOTNET_SYSTEM_GLOBALIZATION_INVARIANT", "1")
    env.setdefault("DOTNET_CLI_HOME", "/opt/data/cache/dotnet-home")
    env.setdefault("DOTNET_ROLL_FORWARD", "Major")
    dotnet = str(Path(env["DOTNET_ROOT"]) / "dotnet")

    with tempfile.TemporaryDirectory(prefix="amc_clamp_") as td:
        tmp = Path(td)
        for name in TARGETS:
            uasset = BDIR / f"{name}.uasset"
            uexp = BDIR / f"{name}.uexp"
            cfg = {
                "output_filename": name,
                "exports": [
                    {
                        "export_name": name,
                        "patches": [
                            {"path": "ExtendedBounds.Origin", "op": "set_vector", "x": 0.0, "y": 0.0, "z": 1100.0},
                            {"path": "ExtendedBounds.BoxExtent", "op": "set_vector", "x": 2000.0, "y": 2000.0, "z": 1100.0},
                        ],
                    }
                ],
            }
            cfg_path = tmp / f"{name}.json"
            cfg_path.write_text(json.dumps(cfg, indent=2))
            out_dir = tmp / name
            out_dir.mkdir()
            r = subprocess.run(
                [dotnet, "--roll-forward", "Major", str(DLL),
                 "--patch-named-exports", str(cfg_path), str(uasset), str(out_dir)],
                cwd=str(REPO), env=env, capture_output=True, text=True,
            )
            if r.returncode != 0:
                raise RuntimeError(f"UAssetTool failed on {name}:\n{r.stdout}\n{r.stderr}")

            out_uexp = out_dir / f"{name}.uexp"
            data = bytearray(out_uexp.read_bytes())
            tail_start = max(0, len(data) - 2048)
            pat = struct.pack("<2d", 2000.0, 2000.0)
            pos = data.find(pat, tail_start)
            if pos == -1:
                raise RuntimeError(f"RenderData::Bounds not found in tail of {name}.uexp")
            orig_old = struct.unpack_from("<3d", data, pos - 24)
            ext_old = struct.unpack_from("<3d", data, pos)
            rad_old = struct.unpack_from("<d", data, pos + 24)[0]
            struct.pack_into("<3d", data, pos - 24, 0.0, 0.0, 1100.0)
            struct.pack_into("<3d", data, pos, 2000.0, 2000.0, 1100.0)
            out_uexp.write_bytes(data)

            shutil.copy2(out_dir / f"{name}.uasset", uasset)
            shutil.copy2(out_uexp, uexp)
            print(f"Clamped {name}: orig_z {orig_old[2]:.1f}->1100.0, ext_z {ext_old[2]:.1f}->1100.0 (rad={rad_old:.1f})")


if __name__ == "__main__":
    main()
