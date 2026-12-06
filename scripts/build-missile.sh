#!/bin/bash
# Standalone AMC Missile build (Option 1: child-tables-only + declarative composite hub).
# Zero sibling mod .pak dependencies (no amc-industry, no amc-pyramid).
set -euo pipefail

N=/opt/data/workspace/mt-pak-extract-wt-factorybase
REL=/opt/data/workspace/mt-pak-extract-wt-0720/target/release
DOTNET_BIN=$(ls -d /nix/store/*dotnet-sdk-wrapped-8.0*/bin 2>/dev/null | head -n 1)
export PATH="$DOTNET_BIN:$REL:$PATH"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
export DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1
export DOTNET_CLI_HOME=/opt/data/cache/dotnet-home
export TZ=UTC
export HOME=/opt/data
export PYTHONPATH="$N/scripts:${PYTHONPATH:-}"
export LD_LIBRARY_PATH="/nix/store/cf1a53iqg6ncnygl698c4v0l8qam5a2q-gcc-14.3.0-lib/lib:$REL:${LD_LIBRARY_PATH:-}"
cd "$N"

ENV_FILE=/opt/data/workspace/mt-pak-extract-wt-0720/.env
UATOOL="$N/csharp/UAssetTool/bin/Release/net8.0/UAssetTool.dll"
DTF_PAK="${DTF_PAK:-/var/lib/data/mod-releases/mods/AAAA_DataTableFramework_99_P.pak}"
export SKIP_PROVENANCE_CHECK=1

VER=$(python3 -c "import json; print(json.load(open(\"mods/amc-missile/mod.json\"))[\"version\"])")
echo "=== Building AMC_Missile v${VER} (standalone child-tables-only) ==="

echo "=== 1/4 material preflight (no mod-owned materials) ==="
python3 scripts/fix_missile_material_imports.py

echo "=== 2/4 building pack (CLIENT + SERVER, child-tables-only) ==="
python3 scripts/create_buildingpack.py \
  --config mods/amc-missile/building_entries.json \
  --mesh-dir mods/amc-missile/building_meshes \
  --env-file "$ENV_FILE" \
  --rust-bin-dir "$REL" \
  --uassettool-dll "$UATOOL"

echo "=== 3/4 cargo + recipe pack (child-tables-only) ==="
python3 scripts/create_cargopack.py \
  --config mods/amc-missile/cargo_entries.json \
  --recipes mods/amc-missile/recipe_entries.json \
  --output "mods/amc-missile/builds/zzz_AMC_MissileCargo_v${VER}_0.7.20_P.pak"

echo "=== 4/4 declarative composite hub pak ==="
python3 scripts/create_composite_hub.py \
  --manifest mods/amc-composites/hub_manifest.json \
  --dtf-pak "$DTF_PAK" \
  --rust-bin-dir "$REL" \
  --uassettool-dll "$UATOOL"

ls -la "mods/amc-missile/builds/zzz_AMC_Missile_v${VER}_0.7.20_"*.pak \
       "mods/amc-missile/builds/zzz_AMC_MissileCargo_v${VER}_0.7.20_P.pak" \
       mods/amc-composites/builds/zzzz_AMC_Composites_*.pak
echo "BUILD_OK"
