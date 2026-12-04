#!/usr/bin/env python3
"""Clamp ExtendedBounds + FStaticMeshRenderData::Bounds on the AMC Pyramid construction mesh.

Motor Town rejects placements where a building mesh's ExtendedBounds top Z
exceeds the 50 m plot ceiling (2500 cm). SM_AMC_Pyramid_01_Construction is a
35.85 m tall scaffold, so clamping Origin=(0,0,1100) / BoxExtent=(2000,2000,1100)
(top Z 2200 cm) keeps the full visual height but satisfies the plot check, the
same technique scripts/clamp_missile_mesh_bounds.py uses.
"""
import json
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MESHES = REPO / "mods" / "amc-pyramid" / "meshes"
DLL = REPO / "csharp" / "UAssetTool" / "bin" / "Release" / "net8.0" / "UAssetTool.dll"

# (name, original ExtendedBounds extent XY used to locate RenderData::Bounds)
TARGETS = [
    ("SM_AMC_Pyramid_01_Construction", (2642.4, 2100.0)),
]

CLAMP_ORIGIN = (0.0, 0.0, 1100.0)
CLAMP_EXTENT = (2000.0, 2000.0, 1100.0)


def main() -> None:
    env = os.environ.copy()
    env.setdefault("DOTNET_ROOT", "/opt/data/dotnet10")
    env.setdefault("DOTNET_CLI_TELEMETRY_OPTOUT", "1")
    env.setdefault("DOTNET_NOLOGO", "1")
    env.setdefault("DOTNET_SYSTEM_GLOBALIZATION_INVARIANT", "1")
    env.setdefault("DOTNET_CLI_HOME", "/opt/data/cache/dotnet-home")
    env.setdefault("DOTNET_ROLL_FORWARD", "Major")
    dotnet = str(Path(env["DOTNET_ROOT"]) / "dotnet")

    with tempfile.TemporaryDirectory(prefix="amc_pyr_clamp_") as td:
        tmp = Path(td)
        for name, orig_ext_xy in TARGETS:
            uasset = MESHES / f"{name}.uasset"
            uexp = MESHES / f"{name}.uexp"
            cfg = {
                "output_filename": name,
                "exports": [{
                    "export_name": name,
                    "patches": [
                        {"path": "ExtendedBounds.Origin", "op": "set_vector", **dict(zip("xyz", CLAMP_ORIGIN))},
                        {"path": "ExtendedBounds.BoxExtent", "op": "set_vector", **dict(zip("xyz", CLAMP_EXTENT))},
                    ],
                }],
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
            # RenderData::Bounds is left at its cooked value on purpose: a larger
            # render bound only over-culls, whereas shrinking it risks the mesh
            # popping out at distance. Only ExtendedBounds drives the plot gate.
            print(f"  render bounds left untouched (conservative culling)")

            shutil.copy2(out_dir / f"{name}.uasset", uasset)
            shutil.copy2(out_uexp, uexp)
            print(f"Clamped {name}: ExtendedBounds -> origin (0,0,1100) extent (2000,2000,1100)")


if __name__ == "__main__":
    main()
