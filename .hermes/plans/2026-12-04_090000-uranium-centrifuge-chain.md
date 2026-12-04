# Uranium chain — Uranium Enrichment Plant (AMC Missile mod) — rev 4 (current)

> Lead designs, subagents execute. Every build passes the PR #62 validators + `collider_errors()` + `material_errors()`. Earlier revisions: `*.rev1.md` (Schedule_I compat), `*.rev2.md` (standalone plant v1), `*.rev3.md` (centrifuge folded into the factory; superseded).

**Chain:** Dongsan Quarry #5 → `UraniumOre` → **Uranium Enrichment Plant** (new, upgradeable: T2 enriches 2× faster) → `EnrichedUranium` cask → **Missile Assembly Plant** (needs EnrichedUranium + copper coils) → `Missile` → **Launch Complex**.

**Decisions (freeman):** separate centrifuge building that only produces EnrichedUranium; EnrichedUranium is a missile-recipe input; upgrade = faster enrichment; Quarry #5 only; Schedule_I out of scope; no illicit hook; starting payments approved; minimal Concrete; Fuel scaled up. A DP never consumes its own output.

## Buildings (3)
- **Missile Launch Complex** `AMC_MissilePad_01` (24M)
  - Step 0: Cement 36, Limestone 20, Sand 12, lHBeam_6m 24, SteelCoil_10t 16, CopperRodCoil_2t 8, CircuitBoardPallet 4, Fuel 160
  - Step 1: Missile 5 · T2 sink: Missile 1 / 7200 s (unchanged)
- **Missile Assembly Plant** `AMC_MissileFactory_01` (6M) — meshes back to the approved pre-wing design
  - Step 0: Cement 18, Limestone 10, lHBeam_6m 8, SteelCoil_10t 4
  - Step 1: SteelCoil_10t 10, lHBeam_6m 16, WoodPlank_14ft_5t 12, PlasticPipes_6m 6, CircuitBoardPallet 4, GlassPanePallet 8, Fuel 80
  - T1: SteelCoil 3, lHBeam 4, CopperRodCoil 3, CircuitBoard 3, **EnrichedUranium 1**, Fuel 80 → Missile 1 / 1200 s
  - T2: SteelCoil 4, lHBeam 6, CopperRodCoil 4, CircuitBoard 4, GlassPane 4, **EnrichedUranium 1**, Fuel 80 → Missile 1 / 900 s
  - Storage now lists every input (it listed only Missile before, unlike every AMC Industry DP); EnrichedUranium 4, Fuel 240; MaxStorage 240
- **Uranium Enrichment Plant** `AMC_Centrifuge_01` (new, 8M; actors cloned from the factory set, Site idles on `AMC_MissilePad_T1_DP_C`)
  - Step 0 (site → T1): Cement 18, Limestone 10, lHBeam_6m 8, SteelCoil_10t 4, PlasticPipes_6m 8, Fuel 80
  - Step 1 (T1 → T2, "add cascades"): SteelCoil_10t 8, lHBeam_6m 8, PlasticPipes_6m 8, CopperRodCoil_2t 6, CircuitBoardPallet 8, Fuel 160
  - T1: UraniumOre 12 + Fuel 60 → EnrichedUranium 1 / **1800 s**
  - T2: UraniumOre 12 + Fuel 60 → EnrichedUranium 1 / **900 s** (2× faster, matches the T2 missile rate)
  - Storage: UraniumOre 48, Fuel 240, EnrichedUranium 4 (T1) / 6 (T2); MaxStorage 240; MissionPointName "Uranium Enrichment Plant"

## Source + cargos
- Quarry #5 (`Mine_LimestoneRockQuarry`, append): `sources` UraniumOre / 240 s; storage UraniumOre 40 (`replace_storage: false`). Template extracted from the 0.7.20 client pak into `out/`.
- `UraniumOre`: drums on a pallet, ~2 t, 400/km, Flatbed/Box, jobs of 4–12.
- `EnrichedUranium`: finned cask on a skid, ~12 t, 2,500/km, flags 67 (oversize, flatbed only), Fragile 0.8 + damage, timer (35 kph, tip 0.5–1.0).
- Builder fix: `create_cargopack.py` set `bTimer=False` unconditionally after the timer block, so every `"timer": true` cargo (incl. AMC Industry takeaways) shipped without a timer. Now only non-timer cargos get False.

## Throughput
- 1 cask = 12 ore = 48 min of Quarry #5 (15/h). 1 missile = 1 cask. Pad = 5 missiles = 60 ore ≈ 4 h of quarry output.
- T1 plant: 2 casks/h vs T1 factory 3 missiles/h → the plant is the bottleneck until upgraded. T2 plant 4/h = T2 factory 4/h.

## Meshes (`gen_meshes.py`, rendered + reviewed)
- `SM_AMC_Centrifuge_Site`: cascade-hall slab, rising walls + rebar, formwork with props, 3 precast columns, autoclave on cribbing, precast panels, tower crane, trailer, container.
- `SM_AMC_Centrifuge_T1`: 30 × 12 × 10 m windowless cascade hall (pilasters, louvres, 4 air handlers, header pipes, vent stack); drum dock with canopy/roll-up door/2.2 m trefoil (front-west); glazed control annex (front-east); 2 UF6 autoclaves piped into the hall (east yard); cask staging pad with yellow portal crane + cask; substation; guardhouse. Gate lane X ±620 clear.
- `SM_AMC_Centrifuge_T2`: + second cascade hall (front-west) with cooling fan cells and pipe bridge, rear dry-cooler bank, second vent stack, extra roof units.
- `SM_AMC_UraniumOreDrums`, `SM_AMC_UraniumCask`: cargo meshes (no Y-flip, simple collision).

## Progress (2026-12-04, 11:35 UTC)
- Cook + pull done: 12 meshes (`SM_AMC_Centrifuge_*`, pad/factory sets, `SM_AMC_Missile`,
  `SM_AMC_UraniumCask`, `SM_AMC_UraniumOreDrums`), materials bound 12/12
  (`MATERIAL_BINDINGS_OK`), composites re-extracted from the industry `_100_P` +
  pyramid paks.
- `scripts/build-missile.sh` → `BUILD_OK`:
  `zzz_AMC_Missile_v0.1.0_0.7.20_CLIENT_101_P.pak` (20.3 MB),
  `..._SERVER_101_P.pak` (20.4 MB),
  `zzz_AMC_MissileCargo_v0.1.0_0.7.20_DTFCompat_101_P.pak` (1.9 MB).
- Artifact checks (`/opt/data/cache/scratch/amc-missile-cook/verify-uranium.py`) →
  `ARTIFACT_CHECKS_OK`: 3 Buildings + 3 Items rows in both flavors, 9 cloned actors,
  3 cargo rows with `EnrichedUranium bTimer=true`, DP name maps carry every recipe
  cargo, quarry has `UraniumOre` + `LimestoneRock`, no `Concrete` in configs.
- Still open: Windows client install + `Jeju_World` probe + spawn both uranium
  cargos (task 4). Not started.

## Findings that change the spec
1. **Per-cargo `StorageConfigs` is dead on 0.7.20.** No cooked template ships a
   non-empty array (`Factory_Bottle`, `Factory_Toy` and the *shipped industry DPs*
   are all `Array[0]`). `--patch-cdo-arrays` clones `entry[0]` as the struct
   template, so with no donor it aborts (`Error: No StorageConfigs in template`)
   and, with a client-side donor, crashes the writer on server-flavor name maps
   (`NameMapOutOfRangeException: MTDeliveryStorageConfig`). `create_buildingpack.py`
   now skips the array with a NOTE; caps fall back to the DP `MaxStorage` int, the
   same mechanism every AMC Industry factory ships with. `recipe_entries.json`
   keeps its `storage` blocks, but they are write-only — do not treat the listed
   max_storage values as enforced.
2. **`UAssetTool --dump` cannot be trusted for DP CDOs on 0.7.20.** The
   `MTDelivery*` structs do not match our `Mappings.usmap`; parsing desyncs at
   `MTDeliveryPassiveSupply`, so `StorageConfigs` reads `Array[0]`, `MaxStorage`
   reads garbage, and bogus rows appear. That is also why cargopack's
   `StorageConfigs is Array[0]` dump-gate passes silently. Validate DPs against
   the asset **name map** (every patched cargo key is registered there) and
   DataTables against the `Rows (N):` header, not the parsed row list.
3. `Cargos_AMCMissile` also carries `Transformer_5MVA` inherited from the cloned
   industry child table. Harmless but it is not part of this mod's spec.

## Remaining tasks
1. Windows client: install the three paks, `Jeju_World` probe, spawn
   `UraniumOre` + `EnrichedUranium`.
2. Optional cleanup: prune `Transformer_5MVA` from the cargo child table.
3. Re-run `create_buildingpack.py` after the new envelope/DP-clearance gates
   (`90d3b1c`, `a53e945`) before any release build.

## Risks
- Schedule_I also patches `Mine_LimestoneRockQuarry`: keep this cargo pak off servers that run Schedule_I until merged.
- Prod game version (Schedule_I pins 0.7.19; these packs are 0.7.20).
- Pad Fuel 160 is sized for road trains (~8 single-tanker runs).
