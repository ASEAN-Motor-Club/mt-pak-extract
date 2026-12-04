# Uranium + Centrifuge Facility (AMC Missile mod) — Implementation Plan

> **For Hermes:** lead owns all design below; subagents execute tasks mechanically. Build-gate every change with the PR #62 validators + `collider_errors()`.

**Goal:** Add a two-cargo uranium chain to the AMC Missile mod — `UraniumOre` sourced at the Dongsan quarry, refined at a new constructible **Centrifuge Plant** into `EnrichedUranium`, which becomes a required input for missile production.

**Architecture:** Everything stays in the existing `mods/amc-missile` packs (`_101_P`, DTF-appended). Cargo rows go to `Cargos_AMCMissile`, the quarry source is a class-level append on `Mine_LimestoneRockQuarry`, and the Centrifuge Plant is a third constructible (Site → T1 → T2) built exactly like the Missile Factory (100 % custom meshes, vanilla MICs, `CTF_UseComplexAsSimple`, 40×40 m).

**Tech stack:** `gen_meshes.py` → UE 5.5 import/cook (Windows) → `create_buildingpack.py` / `create_cargopack.py` → UEBridge in-game probes.

---

## 1. Findings that shape the design (verified this session)

- **Dongsan quarries = all 5 instances of `Mine_LimestoneRockQuarry_C`** (`out_delivery_point.json`: #1 (-460863, 637876), #2 (-455213, 656943), #3 (-471690, 586539), #4 (-390141, 656273), #5 (-442193, 677015)). No other map DP uses that class, so a class patch touches nothing outside Dongsan.
- **A class-level patch only reaches Quarry #5.** Quarries #1–4 carry per-instance `ProductionConfigs`/`StorageConfigs` in `Jeju_World.umap` that replace the CDO array (proven by Schedule_I: Phosphorus only appeared at #5; the umap-patch route was cancelled as too costly — `schedule-i-server-pak-build/references/map-instance-patching.md`). → **Uranium can realistically come from Quarry #5 only.**
- **Asset collision with Schedule_I (production-critical).** Prod runs `Schedule_I_v0.7.8_0.7.19_SERVER_P`, which already ships a patched `Mine_LimestoneRockQuarry.uasset` (Phosphorus source). `zzz_AMC_MissileCargo_…_101_P` sorts after `Schedule_I_…` and would **replace** that asset → Phosphorus disappears → meth chain breaks. The missile copy must be built **on top of Schedule_I's patched quarry** (`--compat-mod`), so the final asset carries both recipes.
- **Source-only DP rule:** add only an *output* recipe to the quarry. Adding inputs/demand to a source-only DP crashes on interact (`motortown-constructible-buildings/references/tiered-buildings-and-dtf.md`).
- **Production haul baselines (prod `amc_delivery`):** Coal median 4/run (n=20,589), IronOre 4 (n=8,325), LimestoneRock 6 (n=2,960), Phosphorus 12/run (n=25 — Quarry #5's existing special cargo, palletized drums), Fuel 20/run.
- **Game version flag:** prod pins Schedule_I for **0.7.19**; our missile packs are built for **0.7.20**. Before any *prod* deploy, confirm the prod server's game version — a mismatched pak crashes the server. (Client/staging work is unaffected.)

## 2. Design

### Cargos (`cargo_entries.json`, child table `Cargos_AMCMissile`)
- **`UraniumOre`** — sealed ore drums on a pallet. Base `BoxPalleteC` (single-mesh, proven for Schedule_I barrels), custom mesh `SM_AMC_UraniumOreDrums` (4 yellow-black drums + pallet, ~1.2 × 1.2 × 1.1 m). ~2,000 kg/pallet. Payment start **400/km** (Phosphorus tier). Flatbed/pallet trucks.
- **`EnrichedUranium`** — single shielded transport cask on a skid. Custom mesh `SM_AMC_UraniumCask` (~2.4 × 1.4 × 1.6 m steel cask, ribbed, yellow hazard bands). ~8,000 kg. Payment start **2,500/km**, Fragile 0.5. Flatbed only (same flags as `Missile`).

### Source — Dongsan Quarry #5 (`recipe_entries.json`)
- Append (not replace) a source recipe on `Mine_LimestoneRockQuarry`: `UraniumOre` ×1 every **240 s**, output storage **40**. Existing LimestoneRock + Schedule_I Phosphorus recipes must survive.

### Centrifuge Plant — `AMC_CentrifugePlant_01` (new constructible, 40×40 m)
- **Steps** (mirrors the Missile Factory shape):
  - Step 0 → `AMC_CentrifugePlant_Site` (idle DP): **Concrete 18, lHBeam_6m 8, SteelCoil_10t 4** (≈9 hauls)
  - Step 1 → `AMC_CentrifugePlant_T1` + `AMC_CentrifugePlant_T1_DP`: **SteelCoil_10t 8, lHBeam_6m 12, Concrete 12, CopperRodCoil_2t 4, CircuitBoardPallet 6, Fuel 20** (≈12 hauls)
  - Step 2 → `AMC_CentrifugePlant_T2` + `AMC_CentrifugePlant_T2_DP`: `{}` (final tier)
- **Recipes:**
  - T1: `UraniumOre 12 + Fuel 20 → EnrichedUranium 1`, **1800 s** (= 1 ore truckload + 1 tanker)
  - T2: `UraniumOre 12 + Fuel 20 → EnrichedUranium 2`, **1800 s** (upgrade doubles yield)
- **Storage:** UraniumOre 48, Fuel 60, EnrichedUranium 6. `cdo_patches`: `MissionPointType=Factory`, `PaymentMultiplier=1.0`, `MaxStorage` (the 10-prop-DP-pays-0 bug).
- **Item:** `Blueprint_AMC_CentrifugePlant_01`, "Uranium Centrifuge Plant", Cost **8,000,000**, `bNotForSale=false`.
- **Meshes (100 % custom, `gen_meshes.py`):**
  - `SM_AMC_CentrifugePlant_Site` — poured slab, steel frame half-up, crane, trailer, open gate.
  - `SM_AMC_CentrifugePlant_T1` — long windowless reinforced cascade hall (~32 × 14 × 11 m) with rooftop HVAC stacks, a glazed control annex, perimeter fence with open front gate, drum-receiving dock on the front apron.
  - `SM_AMC_CentrifugePlant_T2` — adds a second parallel cascade hall, cooling units, and a cask-loading bay with an overhead gantry.
  - All within `X/Y ±2000 cm`, `AreaBoudingBox` top Z ≤ 2200 cm, vanilla MICs only, `CTF_UseComplexAsSimple`; locators at the front gate apron (`ChildActor (0,-1880,50)`, `DeliveryLocator (-400,-1880,50)`, `InteractionLocator (480,-1940,50)`).

### Missile recipes (warhead input)
- Add **`EnrichedUranium 1`** to both Missile Factory recipes (T1 and T2). Proposal to hold total haul count roughly flat: drop T1 `CopperRodCoil_2t` 3 → 2 and T2 4 → 3. *(Open question 2.)*

## 3. Tasks

### Phase 0 — Spike (do first, ~20 min)
**Task 0.1:** Extract Schedule_I's server pak `Mine_LimestoneRockQuarry.uasset`, `UAssetTool --dump`, record its `ProductionConfigs`/`StorageConfigs` (expect LimestoneRock + Phosphorus). Verdict: the compat template exists and dumps cleanly → PROCEED; otherwise fall back to putting the Uranium recipe into the Schedule_I mod instead.
**Task 0.2:** Confirm `create_cargopack.py --compat-mod <schedule-i pak>` sources the quarry template from that pak (read `add_common_args` / compat handling). Record the exact flag usage in this plan.

### Phase A — Cargos + quarry source
- **A1** `mods/amc-missile/meshes/src/gen_meshes.py`: add `build_uranium_drums()` and `build_uranium_cask()`; register `SM_AMC_UraniumOreDrums`, `SM_AMC_UraniumCask` in `BUILDERS` (no Y flip, cargo meshes keep simple convex collision).
- **A2** `meshes/src/import_missile_assets.py`: add both names to `MESHES`; extend the `is_cargo` check to a set `{SM_AMC_Missile, SM_AMC_UraniumOreDrums, SM_AMC_UraniumCask}`.
- **A3** `mods/amc-missile/cargo_entries.json`: add the two rows (base `BoxPalleteC` for drums; `Transformer_20MVA`-style single item for the cask, mirroring the existing `Missile` row's flags/flatbed restriction).
- **A4** `mods/amc-missile/recipe_entries.json`: add `transforms` entry `delivery_point: Mine_LimestoneRockQuarry`, `replace_production_configs: false`, recipe `{output_cargos: {UraniumOre: 1}, production_time: 240}`; `storage` entry `replace_storage: false`, `UraniumOre max_storage 40`.
- **A5** `scripts/build-missile-cargo.sh`: pass `--compat-mod` with the Schedule_I SERVER pak path (from Task 0.2).
- **A6** Validation gate in `scripts/create_cargopack.py` `_verify_dp_dump`: when the DP is a vanilla class patched with `replace_*: false`, assert every cargo key present in the template dump is still present after patching (catches the Phosphorus wipe). Run `bash scripts/build-missile-cargo.sh`; dump `Mine_LimestoneRockQuarry` → expect `LimestoneRock`, `Phosphorus`, `UraniumOre`.
- **Commit:** `missile: add UraniumOre/EnrichedUranium cargos + Dongsan Quarry #5 uranium source (schedule-i compat)`

### Phase B — Centrifuge Plant
- **B1** `gen_meshes.py`: `build_centrifuge_site()`, `build_centrifuge_t1()`, `build_centrifuge_t2()` (reuse `_apron_with_curb`, `_security_fence`, `_tower_crane`, `_site_trailer`). Run the generator; assert all three report `x/y = [-2000, 2000]`.
- **B2** Render the three meshes with `do_render_missile_all.ps1` (add entries to `missile_preview_all.json`); vision-review; iterate until no clipping/floating.
- **B3** `import_missile_assets.py`: add the 3 meshes to `MESHES`.
- **B4** `building_entries.json`: 3 `cloned_actors` (template = Missile Factory actors; same AreaBoudingBox/locator patches; `set_child_actor_class` `_C` suffixes; Site → idle `AMC_MissilePad_T1_DP_C`), 1 `buildings` row (`template_row: Depot_01`, `target_table …/Buildings_Houses`, steps per §2), 1 `items` row, `meshes` entries.
- **B5** `recipe_entries.json`: `transforms`, `storage`, `cdo_patches` for `AMC_CentrifugePlant_T1_DP` / `_T2_DP` (template `Factory_Bottle.uasset`, `output_cargos` dict form).
- **B6** Run `validate_config()` + `_validate_recipes_config()` locally (no build) → PASS.
- **Commit:** `missile: add Uranium Centrifuge Plant constructible (site/T1/T2)`

### Phase C — Missile recipe hook
- **C1** `recipe_entries.json`: add `EnrichedUranium: 1` to `AMC_MissileFactory_T1_DP` and `_T2_DP` inputs; apply the CopperRodCoil reduction if approved; add `EnrichedUranium max_storage 4` to both factory storages.
- **Commit:** `missile: missiles require EnrichedUranium`

### Phase D — Cook, build, verify, install (delegated, mechanical)
- **D1** Upload OBJs, `mm_run.ps1` → `mm_fix_run.ps1` → `mm_recook.ps1`, pull cooked assets, `scripts/fix_missile_material_imports.py`.
- **D2** `extract-composites.sh` + `build-missile.sh` → `BUILD_OK` with all gates (material, collider, `_C`, recipe schema, DP dump, new compat-preservation gate).
- **D3** Artifact checks: `Cargos_AMCMissile` rows `Missile`, `UraniumOre`, `EnrichedUranium`; `Buildings_AMCMissile` 3 rows; `Items_AMCMissile` 3 rows; quarry dump has 3 outputs; zero DP overlap between building and cargo paks.
- **D4** Client install (close MT → push 2 client paks → CustomPak.ini fingerprints → launch → Jeju_World) and UEBridge probe: composites contain the AMCMissile children; spawn `UraniumOre` and `EnrichedUranium` props near the player for inspection.
- **D5** Staging (on go): server pak + check `/delivery/sites` that **Dongsan Quarry #5 lists UraniumOre and still lists Phosphorus**.

## 4. Risks
- Only Quarry #5 produces uranium (instance overrides on #1–4). Reaching all five needs the cancelled map-instance patch route — large, separate project.
- If the Schedule_I compat build fails, the quarry asset collision would silently break the meth chain on any server running both — the A6 gate is the guard; do not ship the cargo pak without it passing.
- Prod game-version mismatch (0.7.19 Schedule_I vs 0.7.20 missile) blocks any prod rollout until resolved.
- Quarry #5 NPC auto-flow: as a Factory-type sender it may auto-ship `UraniumOre` to the Centrifuge DP (no demand config needed). That is fine/desirable; note it when tuning.

## 5. Open questions
1. Quarry **#5 only** acceptable, or is all-five worth the map-instance-patch project?
2. Missile recipe: add `EnrichedUranium 1` and trim CopperRodCoil by 1 (keeps haul count flat), or just add it on top?
3. Payments: UraniumOre 400/km, EnrichedUranium 2,500/km Fragile 0.5 as a starting point — OK?
