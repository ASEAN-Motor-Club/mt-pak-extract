#!/bin/bash
# AMC Missile mod — build the building PAKs (CLIENT + SERVER) and the cargo/recipe PAK.
#
# The composite DataTables must carry every sibling child table, so the missile
# packs are built ON TOP of the industry packs and mount at _101_P:
#   AAAA_DataTableFramework_99_P  <  zzz_AMC_Industry_..._100_P  <  zzz_AMC_Missile_..._101_P
# Re-run this script (not the individual tools) whenever either mod changes.
set -uo pipefail

N=/opt/data/workspace/mt-pak-extract-wt-factorybase
REL=/opt/data/workspace/mt-pak-extract-wt-0720/target/release
export PATH="/opt/data/dotnet10:$REL:$PATH"
export DOTNET_ROOT=/opt/data/dotnet10
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
export DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1
export DOTNET_CLI_HOME=/opt/data/cache/dotnet-home
export TZ=UTC
export DOTNET_ROLL_FORWARD=Major
export HOME=/opt/data
export PYTHONPATH="$N/scripts:${PYTHONPATH:-}"
export LD_LIBRARY_PATH="/nix/store/cf1a53iqg6ncnygl698c4v0l8qam5a2q-gcc-14.3.0-lib/lib:$REL:${LD_LIBRARY_PATH:-}"
cd "$N" || exit 1

ENV_FILE=/opt/data/workspace/mt-pak-extract-wt-0720/.env
UATOOL="$N/csharp/UAssetTool/bin/Release/net8.0/UAssetTool.dll"
# This build does not use the flavor-bootstrapped out/ tree (it assembles its
# composites from explicit extracted templates under $WORK), so the template
# provenance gate has nothing to verify — opt out explicitly rather than
# bootstrapping a tree the missile build never reads.
export SKIP_PROVENANCE_CHECK=1
IND_CLIENT="mods/amc-industry/builds/zzz_AMC_Industry_v0.5.0_0.7.20_DTFCompat_P.pak"
IND_BUILDCLIENT="mods/amc-pyramid/builds/zzz_AMC_Pyramid_v0.9.2_0.7.20_CLIENT_P.pak"
WORK=/opt/data/cache/scratch/amc-missile-build
mkdir -p "$WORK"

CARGOS_TPL="$WORK/cargos_base/mod_out/MotorTown/Content/DataAsset/Cargos.uasset"
BUILDINGS_TPL="$WORK/buildings_base/mod_out/MotorTown/Content/DataAsset/Buildings/Buildings.uasset"
ITEMS_TPL="$WORK/buildings_base/mod_out/MotorTown/Content/DataAsset/Items/Items.uasset"
# Composites are prepared by scripts/extract-composites.sh (run that first).
ls -la "$WORK/buildings_base/mod_out/MotorTown/Content/DataAsset/Buildings/" 2>&1 | tail -4
for f in "$CARGOS_TPL" "$BUILDINGS_TPL" "$ITEMS_TPL"; do
  [ -e "$f" ] || { echo "MISSING composite: $f"; exit 1; }
done
echo "OK composites: Cargos / Buildings / Items"

echo "=== 1/3 material preflight (no mod-owned materials) ==="
python3 scripts/fix_missile_material_imports.py || { echo "MATERIAL PREFLIGHT FAILED"; exit 1; }

echo "=== 2/3 building pack (CLIENT + SERVER) ==="
python3 scripts/create_buildingpack.py \
  --config mods/amc-missile/building_entries.json \
  --mesh-dir mods/amc-missile/building_meshes \
  --env-file "$ENV_FILE" \
  --rust-bin-dir "$REL" \
  --uassettool-dll "$UATOOL" \
  --dtf-pak "$N/$IND_BUILDCLIENT" || { echo "BUILDINGPACK FAILED"; exit 1; }

echo "=== 3/3 cargo + recipe pack ==="
python3 scripts/create_cargopack.py \
  --config mods/amc-missile/cargo_entries.json \
  --recipes mods/amc-missile/recipe_entries.json \
  --cargos-template "$CARGOS_TPL" \
  --output mods/amc-missile/builds/zzz_AMC_MissileCargo_v0.1.3_0.7.20_DTFCompat_P.pak || { echo "CARGOPACK FAILED"; exit 1; }

echo "=== install-order names (_101_P outranks industry _100_P) ==="
for flavor in CLIENT SERVER; do
  src="mods/amc-missile/builds/zzz_AMC_Missile_v0.1.3_0.7.20_${flavor}_P.pak"
  if [ -f "$src" ]; then
    mv -f "$src" "mods/amc-missile/builds/zzz_AMC_Missile_v0.1.3_0.7.20_${flavor}_101_P.pak"
  fi
done
mv -f mods/amc-missile/builds/zzz_AMC_MissileCargo_v0.1.3_0.7.20_DTFCompat_P.pak \
      mods/amc-missile/builds/zzz_AMC_MissileCargo_v0.1.3_0.7.20_DTFCompat_101_P.pak
ls -la mods/amc-missile/builds/*_101_P.pak
echo "BUILD_OK"
