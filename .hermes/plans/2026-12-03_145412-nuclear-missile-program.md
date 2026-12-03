# Nuclear Missile Program — Implementation Plan

> **For Hermes:** plan-first deliverable. Execution starts only on freeman's go.
> Style rule from freeman: **lead does all design; subagents only execute mechanical
> steps** (proven on v0.9.2 where delegated layouts came back wrong).

**Goal:** Ship a standalone mod `AMC_Missile` containing (a) a player-built launch pad
with a 3-stage progression, (b) a missile assembly plant with 2 tiers that produces the
oversized `Missile` cargo, (c) the `Missile` cargo row + meshes, and (d) the recipe
chain that feeds the launch pad — where delivering **5 missiles** completes the pad and
the pad's final Delivery Point becomes a perpetual missile sink.

**Architecture:** Two PAKs built from one mod dir, mirroring the industry split:
- `zzz_AMC_Missile_v0.1.0_0.7.20_{CLIENT,SERVER}_P.pak` — building actors, custom
  building meshes, `Buildings_AMCMissile` / `Items_AMCMissile` child tables + composites.
- `zzz_AMC_MissileCargo_v0.1.0_0.7.20_DTFCompat_P.pak` — `Missile` cargo row, cargo
  mesh + materials, `Cargos_AMCMissile` child table, and the Delivery Point blueprints
  with recipes/sinks baked in.

**Tech stack:** existing `create_buildingpack.py` + `create_cargopack.py` + C# UAssetTool
+ Rust mod_pack/mod_explore; Blender/OBJ geometry → UE 5.5 editor import → cooked
`.uasset`; game 0.7.20 (B1171).

---

## 1. Load-order / composite rule (the one real constraint)

`Buildings.uasset` and `Cargos.uasset` are `UCompositeDataTable` parents whose
`ParentTables` array lists the child tables. Only **one** copy of each composite can win
at runtime, so the winning pack must reference **every** sibling child table.

Current chain: `AAAA_DataTableFramework_99_P` (DTF base) → `zzz_AMC_Industry_..._100_P`
(industry children).

**Rule:** the missile PAKs are built *on top of* the industry PAKs (`--dtf-pak
<industry pak>`) and mount at `_101_P`, so they win and carry
`[DTF…, Buildings_AMCIndustry, Buildings_AMCMissile]`.

**Consequence (must be honoured):** rebuilding the industry pack alone drops the missile
children. A single `scripts/build-missile-pack.sh` chains
`DTF → industry(buildings) → missile(buildings)` and `DTF → industry(cargo) → missile(cargo)`,
and is the only supported build path whenever either mod changes.

---

## 2. Progression design — launch pad `AMC_MissilePad_01`

Plot class: **45×45 m** (need a 30 m+ tower and a truck apron). Donor template:
`mods/amc-pyramid/templates/AMC_FactoryBase.uasset` (Prop_00..Prop_63 slots).

| Step | Actor (custom mesh) | Materials delivered to *upgrade* locator | DP state |
|---|---|---|---|
| 0 | `AMC_MissilePad_Site` | `Concrete 160, lHBeam_6m 60, SteelCoil_10t 24, BrickPallet 48` | none |
| 1 | `AMC_MissilePad_T1` (empty tower) | **`Missile 5`** | `AMC_MissilePad_T1_DP` — idle (no production, no sink) |
| 2 | `AMC_MissilePad_T2` (tower + missile) | `{}` (max tier) | `AMC_MissilePad_T2_DP` — **sink: `Missile` ×1 per 1800 s, max_storage 6** |

- `Steps[1].Materials = {"Missile": 5}` is the "final stage requires the shipment of 5
  missiles" gate — it is a construction-material drop, separate from the production DP.
- After the upgrade, `AMC_MissilePad_T2_DP` consumes missiles forever → the sink.
- Vanilla behaviour to warn players about: swapping `ActorClass` resets the old DP's
  storage, so 5 missiles delivered to the *pad DP* (not the upgrade locator) do **not**
  count toward the upgrade.

Locators (45×45 convention, cm):
- `AreaBoudingBox`: extent `[2250, 2250, 4200]`, centre `[0, 0, 4200]` — taller box so the
  tower is inside the plot volume.
- `ChildActor_GEN_VARIABLE` (production DP): `(0, -2300, 50)`.
- `DeliveryLocator` (upgrade drop): `(-850, -2300, 50)`.
- `InteractionLocator`: `(950, -2050, 50)`.

Items rows (Buildings shop):
- `Blueprint_AMC_MissilePad_01` — `Cost` 24,000,000, display "Missile Launch Complex".
- `Blueprint_AMC_MissileFactory_01` — `Cost` 6,000,000, display "Missile Assembly Plant".
(both tunable; staging plot rent is already 1% so testing is cheap)

---

## 3. Missile assembly plant `AMC_MissileFactory_01` (45×45 m)

| Step | Actor (custom mesh) | Materials |
|---|---|---|
| 0 | `AMC_MissileFactory_Site` | `Concrete 120, lHBeam_6m 40, SteelCoil_10t 16` |
| 1 | `AMC_MissileFactory_T1` | `SteelCoil_10t 6, CircuitBoardPallet 3, Concrete 20` |
| 2 | `AMC_MissileFactory_T2` | `{}` (max) |

Recipes (`recipe_entries.json`, transforms on the factory DP):

| Tier | Inputs | Output | Time |
|---|---|---|---|
| T1 | `SteelCoil_10t 4, lHBeam_6m 6, CircuitBoardPallet 2, Fuel 2` | `Missile 1` | 1200 s |
| T2 | `SteelCoil_10t 6, lHBeam_6m 8, CircuitBoardPallet 4, CopperRodCoil_2t 3, Fuel 3` | `Missile 1` | 900 s |

Storage: T1 `Missile max_storage 1`, T2 `Missile max_storage 2` (oversized — 1 per slot,
so the plant self-limits and the player must haul).

---

## 4. `Missile` cargo row (`cargo_entries.json`)

Modelled on `Transformer_20MVA` (already an oversized flatbed-only cargo):

```json
{
  "row_name": "Missile",
  "display_name": ["Ballistic", "Missile"],
  "cargo_type": "None",
  "cargo_space_types": ["Flatbed"],
  "weight_min": 32000,
  "weight_max": 36000,
  "mass_kg": 34000,
  "volume_size": 1,
  "payment_per_km": 3200,
  "payment_multiplier": 2.0,
  "spawn_probability": 0,
  "cargo_flags": 67,
  "num_cargo_min": 1,
  "num_cargo_max": 1,
  "allow_stacking": false,
  "blueprint_name": "Missile",
  "blueprint_template": "out/BoxPalletA.uasset",
  "clone_old_name": "BoxPalletA",
  "mesh_path": "/Game/AMC/Missile/SM_AMC_Missile",
  "mesh_scale": 0.45,
  "remove_merged_meshes": true
}
```
`cargo_type: None` is mandatory for modded cargo (wildcard demand leak — see gotchas).
`mesh_scale` is the tuning knob: authored 2400 cm long → 10.8 m on the bed.

---

## 5. Custom meshes — 100% authored, zero game props

All meshes are generated as merged OBJ (one mesh, several material slots) by a
`gen_meshes.py` in `mods/amc-missile/meshes/src/`, imported + cooked in UE 5.5.

**Material slots (created in-mod, self-contained — no `/InterchangeAssets` refs):**
`M_AMC_Concrete`, `M_AMC_Steel`, `M_AMC_PaintWhite`, `M_AMC_HazardYellow`,
`M_AMC_HazardBlack`, `M_AMC_MissileShell`, `M_AMC_MissileCourse`, `M_AMC_Glass`,
`M_AMC_Rust`, `M_AMC_Gravel`.

| Mesh | Footprint (cm) | Contents |
|---|---|---|
| `SM_AMC_MissilePad_Site` | 4400 × 4400 | gravel hardstand, chain-link fence + gate, 2 site containers, crawler crane base, rebar/plate stacks, spoil pile, lighting masts |
| `SM_AMC_MissilePad_T1` | 4400 × 4400, 4800 tall | concrete pad + flame trench, 4 hold-down clamps, lattice launch tower (T1 = 4400 tall), service gantry, 2 lightning masts, floodlight ring, fuel tank farm, blast wall |
| `SM_AMC_MissilePad_T2` | same + missile | T1 geometry + ICBM (3400 tall, Ø 300) on the pad, umbilical arms closed, fuel lines connected, frost venting |
| `SM_AMC_MissileFactory_Site` | 4400 × 4400 | fenced dirt pad, portable cabin, materials laydown |
| `SM_AMC_MissileFactory_T1` | 4400 × 4400 | assembly shed 34×20×14 m, roller line out front, gantry crane, parts racks |
| `SM_AMC_MissileFactory_T2` | 4400 × 4400 | T1 + clean-room wing, vertical integration bay (3600 tall), twin LOX/RP-1 tanks, test stand, apron markings |
| `SM_AMC_Missile` | 3400 × 460 × 300 | 3-stage ICBM at true scale: stage 1 Ø300 + fin skirt, interstage taper, stage 2, stage 3, ogive nose, cable raceway, transport cradle rails |

**Mesh pipeline (per mesh):**
1. `python3 mods/amc-missile/meshes/src/gen_meshes.py` → OBJ + material-slot manifest
   (watertight, outward normals asserted by signed volume, as in `gen_meshes.py` of
   `amc-pyramid`).
2. `win_put.sh` OBJ + `import_and_map.py` to `D:/UEProjects/C1/`.
3. `UnrealEditor-Cmd.exe C1.uproject -run=Cook -TargetPlatform=Windows` (same cook
   pattern as `run_cook2.ps1`), destination `/Game/AMC/Missile/`.
4. `win_get.sh` cooked `SM_*.uasset/.uexp` + `M_*.uasset/.uexp` → `mods/amc-missile/meshes/`.
5. Render-verify: reuse the OptiX quad renderer (`render_buildings.py`) against the OBJ
   before wiring into the pak — freeman's rule: **render before it ships**.

---

## 6. Files

Create:
- `mods/amc-missile/mod.json` (type `building`, configs: building/cargo/recipe)
- `mods/amc-missile/building_entries.json`
- `mods/amc-missile/cargo_entries.json`
- `mods/amc-missile/recipe_entries.json`
- `mods/amc-missile/meshes/src/{gen_meshes.py,import_and_map.py,*.obj}`
- `mods/amc-missile/meshes/*.uasset|*.uexp`
- `scripts/build-missile-pack.sh` (chained DTF → industry → missile)

Reuse unchanged: `scripts/create_buildingpack.py`, `scripts/create_cargopack.py`,
`mods/amc-pyramid/templates/AMC_FactoryBase.uasset`.

---

## 7. Tasks

1. Scaffold `mods/amc-missile/` + `mod.json`; free `Buildings_AMCMissile`/`Items_AMCMissile`/
   `Cargos_AMCMissile` names verified unused via `mod_explore --search` on installed paks.
2. Author + create the 10 `M_AMC_*` materials in UE; cook; pull.
3. `gen_meshes.py`: missile body first (smallest risk), then pad T1, pad T2, pad site,
   factory T1/T2, factory site.
4. Import + cook all meshes; pull cooked assets into `mods/amc-missile/meshes/`.
5. OBJ render-verify (quads) all 7 meshes; iterate until they read correctly.
6. `building_entries.json`: 2 buildings × (item row + build row with Steps) + 4 cloned
   actors (`AMC_MissilePad_Site/T1/T2`, `AMC_MissileFactory_Site/T1/T2`) + 3 DPs
   (`AMC_MissilePad_T1_DP`, `_T2_DP`, `AMC_MissileFactory_T1_DP`, `_T2_DP`) + `meshes` list.
7. `cargo_entries.json`: `Missile` row; build cargo pak; dump-verify `Cargos_AMCMissile`.
8. `recipe_entries.json`: factory transforms + storage + pad T2 sink; build; dump-verify
   each DP's `ProductionConfigs` / `StorageConfigs`.
9. `scripts/build-missile-pack.sh`; full chained build → 3 PAKs.
10. `mod_explore --extract-all` + `UAssetTool --dump` verification of every artifact
    (child-table row counts, mesh paths resolve, ParentTables include all children).
11. Install client (`_101_P`) + staging; restart staging only; live verify via UEBridge
    `probe_mounted` (tables + row counts) and server log.

---

## 8. Validation gates

- Row counts: `Buildings_AMCMissile` = 2, `Items_AMCMissile` = 2, `Cargos_AMCMissile` = 1.
- Composite `ParentTables` on both hosts includes DTF parents + industry + missile children.
- Every `mesh_path` in both configs exists in the built PAK (path-resolution check).
- No `/Game/Models/*`, `/Game/Env/*`, `/Game/Assetsville*` imports in missile building
  actors → proves 100% custom mesh (`grep` the dumped actor for `_GEN_VARIABLE` StaticMesh
  imports should show only `/Game/AMC/Missile/*`).
- Staging: `DedicatedServer is started` + 0 new crash dumps.
- In-game: build site → deliver materials → tower appears → deliver 5 missiles → final
  stage → pad DP accepts more missiles.

## 9. Risks / open questions

- **Composite ownership** (section 1) is the top operational risk; mitigated by the single
  chained build script.
- `AreaBoudingBox` height 4200 is a guess — too tall can break the build camera; verify in-game
  and dial back to 3200 if the plot camera misbehaves.
- Tower height vs `MaxBuildHeight`: the plot bounding box is what constrains placement; if the
  plot refuses the mesh, split the tower into a separate always-spawned `ChildActor` or shrink to 30 m.
- Missile at `mesh_scale 0.45` (~10.8 m) may still overhang the longest bed; if physics jitters,
  drop to 0.35.
- 5-missile gate uses the `Materials` FName map with a *modded* cargo — same mechanism as
  `BrickPallet 30`, but must be verified once in-game (first modded cargo used as build material).
- DTF `_101_P` vs industry `_100_P`: confirm the engine picks the higher suffix (it does for
  pak version numbers) during the client live-verify.
