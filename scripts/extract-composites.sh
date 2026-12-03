#!/bin/bash
# Step 1 of the AMC Missile build: pull the sibling composite DataTables out of the
# mod paks we stack on top of (industry cargo pak + pyramid building pak).
# Output: /opt/data/cache/scratch/amc-missile-build/{cargos_base,buildings_base}/mod_out
set -uo pipefail
N=/opt/data/workspace/mt-pak-extract-wt-factorybase
REL=/opt/data/workspace/mt-pak-extract-wt-0720/target/release
export LD_LIBRARY_PATH="/nix/store/cf1a53iqg6ncnygl698c4v0l8qam5a2q-gcc-14.3.0-lib/lib:$REL:${LD_LIBRARY_PATH:-}"
WORK=/opt/data/cache/scratch/amc-missile-build
IND_CLIENT="mods/amc-industry/builds/zzz_AMC_Industry_v0.5.0_0.7.20_DTFCompat_P.pak"
IND_BUILDCLIENT="mods/amc-pyramid/builds/zzz_AMC_Pyramid_v0.9.2_0.7.20_CLIENT_P.pak"
mkdir -p "$WORK/cargos_base" "$WORK/buildings_base"
cd "$WORK/cargos_base" || exit 1
"$REL/mod_explore" "$N/$IND_CLIENT" --extract-all . > /dev/null 2>&1
cd "$WORK/buildings_base" || exit 1
"$REL/mod_explore" "$N/$IND_BUILDCLIENT" --extract-all . > /dev/null 2>&1
echo "cargos files:    $(ls "$WORK/cargos_base/mod_out/MotorTown/Content/DataAsset/" 2>/dev/null | wc -l)"
echo "buildings files: $(ls "$WORK/buildings_base/mod_out/MotorTown/Content/DataAsset/" 2>/dev/null | wc -l)"
ls -la "$WORK/buildings_base/mod_out/MotorTown/Content/DataAsset/Buildings/" 2>&1 | tail -4
