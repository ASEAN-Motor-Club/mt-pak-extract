# Uranium + Centrifuge Facility (AMC Missile mod) — Implementation Plan (rev 2)

> **For Hermes:** lead owns all design below; subagents execute tasks mechanically. Build-gate every change with the PR #62 validators + `collider_errors()`. Rev 1 (with Schedule_I compat work) is kept at `*.rev1.md`.

**Goal:** Dongsan Quarry #5 produces `UraniumOre`; a new constructible **Centrifuge Plant** turns it into `EnrichedUranium`; missiles require `EnrichedUranium` and copper coils. At the same time, take Concrete out of every missile-mod recipe and make Fuel the high-volume line.

**Architecture:** Everything ships in the existing `mods/amc-missile` packs (`_101_P`, DTF-appended). Cargo rows go to `Cargos_AMCMissile`. The quarry source is a class-level append on `Mine_LimestoneRockQuarry`. The Centrifuge Plant is a third constructible (Site → T1 → T2), built like the Missile Factory: 100% custom meshes, vanilla MICs, `CTF_UseComplexAsSimple`, 40×40 m.

**Decisions (freeman):**
- Quarry #5 only.
- Ignore Schedule_I for now; it gets fixed separately.
- Missiles need EnrichedUranium and copper coils (no trim).
- Starting payments approved.
- Minimise Concrete.
- Scale Fuel up.

---

## 1. Facts this rests on
- Dongsan Quarries #1–#5 are the only `Mine_LimestoneRockQuarry_C` instances on the map. A class patch reaches **#5 only**, because #1–4 carry per-instance overrides in `Jeju_World.umap`.
- **Concrete:** only the Mixi carries it, at about 6 per load. On prod, 657 of 759 Concrete runs carried exactly 6.
- **Median load per run on prod:**
  - Cement 18
  - WoodPlank 6
  - QuicklimePallet 6
  - Limestone 5
  - Sand 4
  - CopperRodCoil 4
  - PlasticPipes 3
  - CircuitBoardPallet 3
  - lHBeam 2
  - SteelCoil 2
  - Fuel 20 (p90 40)
- **Fuel scales past its history.** Tankers link into road trains.
- **Quarry rule:** only add an *output* recipe. Inputs or demand on a source-only DP crash on interact.
- **Deferred by freeman:** prod's Schedule_I pak also patches `Mine_LimestoneRockQuarry` (Phosphorus at #5), and our `zzz_` pak would replace it. The two must be merged before the missile cargo pak goes on a server that runs Schedule_I.
- **Before any prod deploy:** confirm prod's game version. Prod pins Schedule_I for 0.7.19; our packs are 0.7.20.

## 2. Cargos (`cargo_entries.json`)
- **`UraniumOre`**
  - Sealed drums on a pallet.
  - Base `BoxPalleteC`, custom mesh `SM_AMC_UraniumOreDrums`.
  - ~2,000 kg, **400/km**.
- **`EnrichedUranium`**
  - One shielded cask on a skid.
  - Custom mesh `SM_AMC_UraniumCask`.
  - ~8,000 kg, **2,500/km**, Fragile 0.5.
  - Flatbed only, same flags as `Missile`.

## 3. Source: Dongsan Quarry #5 (`recipe_entries.json`)
- Append on `Mine_LimestoneRockQuarry` with `replace_production_configs: false`: **UraniumOre ×1 every 240 s**.
- Storage **40**, with `replace_storage: false`.

## 4. Recipes: Concrete removed, Fuel scaled
Trip counts use the prod median loads above. Fuel trips assume twin-tanker runs of 40; road trains need fewer.

### Missile Launch Complex `AMC_MissilePad_01`
- **Step 0 (site → launch tower), today:** Concrete 36, Sand 12, lHBeam 24, SteelCoil 16, CopperRodCoil 8, CircuitBoard 4, Fuel 40
- **Step 0, proposed:** **Cement 36, Limestone 20, Sand 12**, lHBeam 24, SteelCoil 16, CopperRodCoil 8, CircuitBoard 4, **Fuel 160**
  - The 6 Concrete mixer trips become 2 Cement runs plus 4 dump runs.
  - The launch tower carries the propellant farm, so Fuel goes from 1 run to 4 twin-tanker runs (1–2 road-train runs).
- **Step 1:** Missile 5 (unchanged).
- **T2 sink:** unchanged.

### Missile Assembly Plant `AMC_MissileFactory_01`
- **Step 0, today:** Concrete 18, lHBeam 8, SteelCoil 4
- **Step 0, proposed:** **Cement 18, Limestone 10**, lHBeam 8, SteelCoil 4
- **Step 1, today:** SteelCoil 10, lHBeam 16, Concrete 18, CircuitBoard 4, GlassPane 8, Fuel 20
- **Step 1, proposed:** SteelCoil 10, lHBeam 16, **WoodPlank_14ft_5t 12, PlasticPipes_6m 6**, CircuitBoard 4, GlassPane 8, **Fuel 80**

### Missile recipes
- **T1 → 1 Missile / 1200 s:** SteelCoil 3, lHBeam 4, **CopperRodCoil 3**, CircuitBoard 3, **EnrichedUranium 1**, **Fuel 80**
- **T2 → 1 Missile / 900 s:** SteelCoil 4, lHBeam 6, **CopperRodCoil 4**, CircuitBoard 4, GlassPane 4, **EnrichedUranium 1**, **Fuel 80**
- **Factory storage:** add EnrichedUranium 4; raise Fuel to 240 (3 batches).

### Uranium Centrifuge Plant `AMC_CentrifugePlant_01` (new, 40×40 m, item cost 8,000,000)
- **Step 0 → `_Site` (idle DP):** Cement 18, Limestone 10, lHBeam 8, SteelCoil 4
- **Step 1 → `_T1` + `_T1_DP`:** SteelCoil 8, lHBeam 12, PlasticPipes_6m 8, CopperRodCoil 4, CircuitBoardPallet 6, **Fuel 120**
- **Step 2 → `_T2` + `_T2_DP`:** `{}` (final tier)
- **T1 recipe:** UraniumOre 12 + **Fuel 60** → EnrichedUranium 1 / 1800 s
- **T2 recipe:** UraniumOre 12 + **Fuel 60** → EnrichedUranium 2 / 1800 s
- **Storage:** UraniumOre 48, Fuel 240, EnrichedUranium 6.
- **`cdo_patches`:** `MissionPointType=Factory`, `PaymentMultiplier=1.0`, `MaxStorage`.

### Optional
- Where AMC Industry is installed, swap part of the Cement for **`BrickPallet`**. That gives the Brickworks a consumer.

## 5. Centrifuge meshes (`gen_meshes.py`, 100% custom)
- **`SM_AMC_CentrifugePlant_Site`:** slab, half-erected steel frame, tower crane, site trailer, open front gate.
- **`SM_AMC_CentrifugePlant_T1`:**
  - Long windowless reinforced cascade hall (~32×14×11 m).
  - Rooftop HVAC stacks and a glazed control annex.
  - Drum-receiving dock on the front apron.
  - Fence with an open gate.
- **`SM_AMC_CentrifugePlant_T2`:** adds a second parallel cascade hall, cooling units, and a cask-loading bay with an overhead gantry.
- **Constraints for all three:**
  - X/Y within ±2000 cm.
  - `AreaBoudingBox` top ≤ 2200 cm.
  - Vanilla MICs only.
  - `CTF_UseComplexAsSimple`.
- **Locators:** ChildActor (0,-1880,50), DeliveryLocator (-400,-1880,50), InteractionLocator (480,-1940,50).

## 6. Tasks

### Phase A: Recipes (config only)
- **A1:** Apply §4 to `building_entries.json` (pad and factory steps) and `recipe_entries.json` (missile recipes and storage).
- **A2:** Run `validate_config()` and `_validate_recipes_config()`.
- **Commit:** `missile: replace Concrete with Cement/Limestone/planks/pipes, scale Fuel, add EnrichedUranium input`

### Phase B: Uranium cargos + quarry source
- **B1:** In `gen_meshes.py`, add `build_uranium_drums()` and `build_uranium_cask()`. Register both in `BUILDERS` (no Y flip).
- **B2:** In `import_missile_assets.py`, add both meshes to `MESHES`. Make `is_cargo` a set: {SM_AMC_Missile, SM_AMC_UraniumOreDrums, SM_AMC_UraniumCask}.
- **B3:** In `cargo_entries.json`, add the two rows from §2.
- **B4:** In `recipe_entries.json`, add the Quarry #5 append from §3.
- **B5:** Render both props and run a vision review; iterate until clean.
- **Commit:** `missile: add UraniumOre/EnrichedUranium cargos + Dongsan Quarry #5 uranium source`

### Phase C: Centrifuge Plant
- **C1:** In `gen_meshes.py`, add `build_centrifuge_site()`, `build_centrifuge_t1()` and `build_centrifuge_t2()`. Assert all three stay within ±2000 cm.
- **C2:** Render and run a vision review; iterate until there is no clipping or floating geometry.
- **C3:** In `import_missile_assets.py`, add the three meshes.
- **C4:** In `building_entries.json`, add:
  - 3 `cloned_actors`, cloned from the Missile Factory actors, with `_C` suffixes. The Site points at the idle `AMC_MissilePad_T1_DP_C`.
  - 1 buildings row (`Depot_01` template, `Buildings_Houses`).
  - 1 items row.
  - The `meshes` entries.
- **C5:** In `recipe_entries.json`, add `transforms`, `storage` and `cdo_patches` for `AMC_CentrifugePlant_T1_DP` and `_T2_DP`. Template `Factory_Bottle.uasset`; `output_cargos` in dict form.
- **C6:** Run the validators.
- **Commit:** `missile: add Uranium Centrifuge Plant constructible`

### Phase D: Cook, build, verify, install on the client (delegated, mechanical)
- **D1:** Upload the OBJs. Run `mm_run.ps1`, then `mm_fix_run.ps1`, then `mm_recook.ps1`. Pull the cooked assets and run `fix_missile_material_imports.py`.
- **D2:** Run `extract-composites.sh` and `build-missile.sh`. Expect `BUILD_OK` with all gates passing.
- **D3:** Check the built artifacts:
  - `Cargos_AMCMissile` has 3 rows.
  - `Buildings_AMCMissile` and `Items_AMCMissile` each have 3 rows.
  - The quarry dump lists LimestoneRock and UraniumOre.
  - No Concrete appears in any missile-mod step or recipe.
  - The building and cargo paks have zero DP overlap.
- **D4:** Install on the client:
  - Close MT, push both paks and update the CustomPak.ini fingerprints.
  - Relaunch, load Jeju_World and run the UEBridge probe.
  - Spawn `UraniumOre` and `EnrichedUranium` near the player.
- **D5:** Staging only on go. Check `/delivery/sites` to confirm Quarry #5 lists UraniumOre.

## 7. Risks
- **Schedule_I quarry collision (deferred).** Do not put the missile cargo pak on a server that runs Schedule_I until the two are merged.
- **Fuel 160 on the pad is sized for road trains.** A single tanker needs about 8 runs.
- **Quarry #5 auto-shipping.** It is a Factory-type sender, so it may auto-ship UraniumOre to the Centrifuge DP. That is fine.
