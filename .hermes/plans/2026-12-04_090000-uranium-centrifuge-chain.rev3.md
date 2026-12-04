# Uranium chain inside the Missile Factory (AMC Missile mod) — Implementation Plan (rev 3)

> **For Hermes:** lead owns the design; subagents execute mechanically. Every build passes the PR #62 validators + `collider_errors()`. Superseded: rev 1 (Schedule_I compat) at `*.rev1.md`, rev 2 (separate Centrifuge Plant) at `*.rev2.md`.

**Goal:** Dongsan Quarry #5 produces `UraniumOre`. The **Missile Assembly Plant** gets an on-site centrifuge that enriches it, and missiles need enriched uranium plus copper coils. The mod stays at **2 buildings** (Launch Complex + Assembly Plant). Concrete comes out of every recipe and Fuel becomes the high-volume line.

**Decisions (freeman):**
- Centrifuge is part of the Missile Factory (no third building).
- A DP's output cannot feed itself → the cask is consumed at the Launch Complex.
- Quarry #5 only.
- Schedule_I is out of scope for now.
- Missiles need enriched uranium **and** copper coils.
- Starting payments approved.
- Minimise Concrete; scale Fuel up.

---

## 1. Facts this rests on
- Quarries #1–#5 are the only `Mine_LimestoneRockQuarry_C` instances. A class patch reaches **#5 only** (#1–4 have per-instance overrides in `Jeju_World.umap`).
- Only add an *output* recipe to the quarry. Inputs or demand on a source-only DP crash on interact.
- **Concrete:** Mixi-only, about 6 per load (657 of 759 prod runs carried exactly 6).
- **Prod median load per run:** Cement 18, WoodPlank 6, Limestone 5, Sand 4, CopperRodCoil 4, PlasticPipes 3, CircuitBoardPallet 3, lHBeam 2, SteelCoil 2, Fuel 20 (p90 40; road trains scale well past that).
- **Deferred:** prod's Schedule_I also patches `Mine_LimestoneRockQuarry`. Do not put the missile cargo pak on a server running Schedule_I until the two are merged.
- **Before any prod deploy:** confirm prod's game version (Schedule_I pins 0.7.19; our packs are 0.7.20).

## 2. Rule: a DP's output never feeds its own recipes (freeman, confirmed)
Output inventory and input inventory are separate; nothing a DP produces can be consumed by that same DP. So the factory runs **two independent recipes** (missile assembly, enrichment), and the cask is consumed **at the Launch Complex**, where the warhead is mated. Every cask makes a real factory → pad trip. No spike needed.

## 3. Cargos (`cargo_entries.json`)
- **`UraniumOre`:** sealed drums on a pallet. Base `BoxPalleteC`, custom mesh `SM_AMC_UraniumOreDrums`, ~2,000 kg, **400/km**.
- **`EnrichedUranium`** (freeman: keep it, and it must be an interesting haul). Shielded UF6 cask on a steel skid, custom mesh `SM_AMC_UraniumCask`, **2,500/km**. All row knobs below exist on vanilla `FCargoRow` today (checked against the 0.7.20 Cargos table):
  - **Oversize, heavy:** `CargoFlags` 67 (CustomSupply + Shared + Oversize, same as the transformers), ~12 t, heavy flatbed / lowboy only.
  - **Handle with care:** `Fragile` 0.8, `bUseDamage` true, `MaxDamagePaymentMultiplier` 0.1. A wrecked cask pays 10%. Transformers use 0.5 / 0.5.
  - **On the clock:** `bTimer` true, `TimerBySpeedKPH` 35, `InTimeTipRange` (0.5, 1). An on-time bonus like pizza and airline meals, sized for a slow heavy truck.
  - **Backend hook, optional, separate amc-backend PR:** add `EnrichedUranium` to `ILLICIT_CARGO_KEYS` (`special_cargo.py`). Each delivery then rolls the wanted trigger, raises criminal score and appears in the Daily Crime Report. It only fires with cops on duty (dormant rule).
  - **Destination:** the Launch Complex, where the warhead is mated (see §5). A DP cannot consume its own output, so every cask is a real factory → pad trip.

## 4. Source: Dongsan Quarry #5
- Append on `Mine_LimestoneRockQuarry` (`replace_production_configs: false`): **UraniumOre ×1 / 240 s**, storage **40** (`replace_storage: false`).

## 5. Recipes and costs

### Missile Launch Complex `AMC_MissilePad_01` (Concrete removed)
- **Step 0:** **Cement 36, Limestone 20, Sand 12**, lHBeam 24, SteelCoil 16, CopperRodCoil 8, CircuitBoard 4, **Fuel 160**
- **Step 1:** Missile 5 (unchanged). **T2:** unchanged.

### Missile Assembly Plant + Centrifuge `AMC_MissileFactory_01`
- **Item:** rename to **"Missile Assembly & Enrichment Plant"**, cost **6M → 10M** (absorbs the dropped standalone plant).
- **Step 0 (site):** **Cement 18, Limestone 10**, lHBeam 8, SteelCoil 4
- **Step 1 (assembly hall + centrifuge cascade):** SteelCoil 10, lHBeam 16, **WoodPlank_14ft_5t 12, PlasticPipes_6m 14**, CopperRodCoil 4, CircuitBoard 10, GlassPane 8, **Fuel 160**
  - The centrifuge's share, carried over from the dropped plant: PlasticPipes +8, CopperRodCoil +4, CircuitBoard +6, Fuel +40.
- **Step 2:** `{}` (final tier, unchanged)

**Production (two independent recipes per tier)**
- **T1:**
  - Assemble: SteelCoil 3, lHBeam 4, CopperRodCoil 3, CircuitBoard 3, Fuel 80 → Missile 1 / 1200 s
  - Enrich: UraniumOre 12 + Fuel 60 → EnrichedUranium 1 / 1800 s
- **T2:**
  - Assemble: SteelCoil 4, lHBeam 6, CopperRodCoil 4, CircuitBoard 4, GlassPane 4, Fuel 80 → Missile 1 / 900 s
  - Enrich: UraniumOre 12 + Fuel 60 → EnrichedUranium 2 / 1800 s

**Factory storage:** UraniumOre 48, Fuel 420, other inputs unchanged; output EnrichedUranium 4.

### Launch Complex consumes the cask (warhead mating)
- **Step 1:** Missile 5 → **Missile 5 + EnrichedUranium 5**
- **T2 sink (`AMC_MissilePad_T2_DP`):** Missile 1 → **Missile 1 + EnrichedUranium 1** per 7200 s; storage EnrichedUranium 4. The cask stays a recurring haul after the pad is built, not a one-off.

**Supply check:** one cask = 12 ore = 48 min of Quarry #5 output (15/hour, stores 40). The pad build needs 5 casks = 60 ore (≈4 h of quarry output; half that once the factory is T2). Each launch afterwards needs 1 cask per 2 h, well inside quarry output.

## 6. Meshes (designed + rendered, `gen_meshes.py`)
All inside the 40×40 m envelope, vanilla MICs, `CTF_UseComplexAsSimple`, locators unchanged; the gate lane (X ±620) stays clear.
- **Assembly hall** shrinks to 24 m (X -1400..1000, door centred at X -200); gantry crane narrowed to X -1100..700 to match.
- **`SM_AMC_MissileFactory_Site`:** 5-frame steel portal for the hall + a separate centrifuge-wing slab with rising concrete walls, rebar starters, propped formwork, and a stack of precast wall panels on dunnage.
- **`SM_AMC_MissileFactory_T1`:** windowless concrete **centrifuge wing** (X 1080..1800, 7.2 × 14 × 9.5 m) with pilasters, coping, parapet, louvres, 3 rooftop air handlers, header pipes, a 16.5 m vent stack; front has a personnel airlock, a 1.2 m **drum receiving dock** with canopy, bumpers, rail, roll-up door, 2 drum pallets, and a 2.2 m **radiation trefoil**. Process-pipe bridges + cable tray into the hall. **Power substation** (2 transformers) in the front-east yard. Storage racks/cabinets removed.
- **`SM_AMC_MissileFactory_T2`:** keeps the VAB; adds a **second cascade hall** front-east (X 1080..1800, Y -1100..-330) with trefoil, door, louvres and 2 rooftop **cooling fan cells**, plus an overhead pipe bridge over the dock into the first wing. **Cryo spheres moved to the front-west yard** with a supported feed main into the hall front wall. Engine test cell removed.
- **`SM_AMC_UraniumOreDrums`** (cargo): 4 hooped 200 L drums strapped on a timber pallet, small trefoils front/back. 1.2 × 1.3 × 1.0 m.
- **`SM_AMC_UraniumCask`** (cargo): finned transport cask on a steel skid, orange impact limiters with bolt circles, 4 trunnions, 2 tie-down straps, valve guard (+X), trefoil on the -X end and the skid sides. 5.4 × 2.1 × 2.15 m.

## 7. Tasks

### Phase A: Recipes + cargos (config only)
- **A1** `building_entries.json`: pad and factory steps per §5; factory item name and cost.
- **A2** `cargo_entries.json`: UraniumOre + EnrichedUranium.
- **A3** `recipe_entries.json`: Quarry #5 append; factory enrich + assemble recipes; factory storage; pad step 1 and T2 sink add EnrichedUranium.
- **A4** Run `validate_config()` and `_validate_recipes_config()`.
- Commit: `missile: uranium chain in the assembly plant; Concrete out, Fuel up`

### Phase B: Meshes
- **B1** `gen_meshes.py`: `build_uranium_drums()` + `build_uranium_cask()`; factory Site/T1/T2 changes per §6.
- **B2** `import_missile_assets.py`: add the cargo meshes to `MESHES` and to the cargo-collision set.
- **B3** Render all changed meshes, vision-review, iterate.
- Commit: `missile: centrifuge wing on the assembly plant + uranium cargo meshes`

### Phase C: Cook, build, verify, install (delegated)
- **C1** Upload OBJs → `mm_run.ps1` → `mm_fix_run.ps1` → `mm_recook.ps1` → pull → `fix_missile_material_imports.py`.
- **C2** `extract-composites.sh` + `build-missile.sh` → `BUILD_OK`, all gates.
- **C3** Artifact checks: `Buildings_AMCMissile` and `Items_AMCMissile` still **2** rows each; `Cargos_AMCMissile` has Missile + UraniumOre + EnrichedUranium; pad DP dump lists EnrichedUranium as an input; the quarry dump lists LimestoneRock + UraniumOre; no Concrete in any step or recipe; zero DP overlap.
- **C4** Client: install, Jeju_World, UEBridge probe, spawn the uranium cargo(s) next to the player.
- **C5** Staging only on go: `/delivery/sites` shows Quarry #5 with UraniumOre.

## 8. Risks
- **Schedule_I quarry collision (deferred).** Keep the cargo pak off servers that run Schedule_I until merged.
- **Fuel 160 steps** are sized for road trains; a single tanker needs about 8 runs.
- **More building in the same 40×40 m.** If the cascade wing crowds the drive-in apron, shrink the wing rather than the envelope.
