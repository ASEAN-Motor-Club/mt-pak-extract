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

## Remaining tasks
1. Cook on Windows: upload OBJs (3 centrifuge + 2 cargo), `mm_run.ps1` → `mm_fix_run.ps1` → `mm_recook.ps1`, pull: building meshes → `building_meshes/`, cargo meshes → `meshes/`; `fix_missile_material_imports.py` (now globs all `meshes/SM_AMC_*`).
2. `extract-composites.sh` + `build-missile.sh` → BUILD_OK with all gates.
3. Artifact checks: `Buildings_AMCMissile` / `Items_AMCMissile` 3 rows; `Cargos_AMCMissile` Missile + UraniumOre + EnrichedUranium; quarry dump lists LimestoneRock + UraniumOre; EnrichedUranium row has bTimer=true; no Concrete; zero DP overlap.
4. Client install + Jeju_World probe + spawn both uranium cargos.

## Risks
- Schedule_I also patches `Mine_LimestoneRockQuarry`: keep this cargo pak off servers that run Schedule_I until merged.
- Prod game version (Schedule_I pins 0.7.19; these packs are 0.7.20).
- Pad Fuel 160 is sized for road trains (~8 single-tanker runs).
