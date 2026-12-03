#!/bin/bash
# Rebuild ONLY the cargo/recipe pak of the AMC Missile mod.
set -uo pipefail
N=/opt/data/workspace/mt-pak-extract-wt-factorybase
REL=/opt/data/workspace/mt-pak-extract-wt-0720/target/release
export PATH="/opt/data/dotnet10:$REL:$PATH"
export DOTNET_ROOT=/opt/data/dotnet10
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
export DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1
export DOTNET_CLI_HOME=/opt/data/cache/dotnet-home
export DOTNET_ROLL_FORWARD=Major
export TZ=UTC
export HOME=/opt/data
export PYTHONUNBUFFERED=1
export PYTHONPATH="$N/scripts:${PYTHONPATH:-}"
export LD_LIBRARY_PATH="/nix/store/cf1a53iqg6ncnygl698c4v0l8qam5a2q-gcc-14.3.0-lib/lib:$REL:${LD_LIBRARY_PATH:-}"
cd "$N" || exit 1
OUT=mods/amc-missile/builds/zzz_AMC_MissileCargo_v0.1.0_0.7.20_DTFCompat_P.pak
python3 scripts/create_cargopack.py \
  --config mods/amc-missile/cargo_entries.json \
  --recipes mods/amc-missile/recipe_entries.json \
  --cargos-template /opt/data/cache/scratch/amc-missile-build/cargos_base/mod_out/MotorTown/Content/DataAsset/Cargos.uasset \
  --output "$OUT" || { echo "CARGOPACK FAILED"; exit 1; }
mv -f "$OUT" mods/amc-missile/builds/zzz_AMC_MissileCargo_v0.1.0_0.7.20_DTFCompat_101_P.pak
ls -la mods/amc-missile/builds/*_101_P.pak
echo "CARGO_OK"
