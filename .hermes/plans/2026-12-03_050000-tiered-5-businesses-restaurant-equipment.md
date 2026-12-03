# AMC Industry Mod — Tiered 5-Business Plan (v0.9.0: Restaurant + Equipment Workshop)

## 1. Lineup & Plot-Size Classes

Five distinct player-built businesses, each progressing across **4 native `FMTBuildingRow.Steps`** (`Step 0` vanilla construction site → `Step 1` Small T1 → `Step 2` Medium T2 → `Step 3` Large T3):

- **AMC Brickworks** (`45×45 m`, 50×50 m+ plot): 16×16 → 30×30 → 45×45 m — construction backbone (`BrickPallet`, `QuicklimePallet`)
- **AMC Glassworks** (`45×45 m`, 50×50 m+ plot): **2-step only** (Construction → final `45×45 m` `AMC_Glassworks_T3`, no upgrade tiers) — extra-fragile glass (`GlassPanePallet`, `GlassBottleBox`, `BottlePallete`)
- **AMC Glasshouse** (`45×45 m`, 50×50 m+ plot): 16×16 → 30×30 → 45×45 m — year-round farm produce (`OrangeBoxes`, `ChilliPallet`, `PumpkinPallet`, `HempPallet`) → feeds Restaurant
- **AMC Restaurant** (`25×25 m`, fits 30×30 m town plot): 12×12 → 19×19 → ≤25×25 m — accepts farm produce, meat/cheese, live fish → timed takeaway food to **residents** (`CargoType=Food`, `bTimer=True`)
- **AMC Equipment Workshop** (`45×45 m`, 50×50 m+ plot): 16×16 → 30×30 → 45×45 m — accepts metal products → pumps, refrigerators, generators, oversized construction & mining equipment to industries

Removed: **Fish Sauce Plant** (`AMC_FishSauce_*`) and **Commodity Exchange** (`AMC_Exchange_*`).

### Shared Envelope Constants
- **Compact `25×25 m` (Restaurant)**: `AreaBoudingBox = (1250, 1250, 1200) @ (0, 0, 1200)`, Operational DP `(0, -1350, 50)`, Upgrade `DeliveryLocator` `(-700, -1350, 50)`, `InteractionLocator` + `MTInteractable` `(650, -1150, 50)`.
- **Heavy `45×45 m` (Brickworks, Glassworks, Glasshouse, Equipment Workshop)**: `AreaBoudingBox = (2250, 2250, 1200) @ (0, 0, 1200)`, Operational DP `(0, -2300, 50)`, Upgrade `DeliveryLocator` `(-850, -2300, 50)`, `InteractionLocator` + `MTInteractable` `(950, -2050, 50)`.

---

## 2. New Custom Cargos

### Restaurant Takeaway Cargos (`CargoType = Food`, `bTimer = True`, `CargoFlags = 1`)
Because vanilla **Residential Houses** demand `CargoType = Food`, these automatically generate timed resident deliveries with tips across the map (identical engine mechanic to `Pizza_01` / `Burger_01_Signature`):

- **`Takeaway_StreetFood`** (T1): `PaymentPer1Km = 240`, `BasePayment = 120`, `BaseTimeSeconds = 30`, `TimerBySpeedKPH = 40`, `InTimeTipRange = [1, 3]`, non-fragile
- **`Takeaway_BistroMeal`** (T2): `PaymentPer1Km = 380`, `BasePayment = 200`, `BaseTimeSeconds = 30`, `TimerBySpeedKPH = 45`, `InTimeTipRange = [1, 4]`, non-fragile
- **`Takeaway_FineDining`** (T3): `PaymentPer1Km = 550`, `BasePayment = 350`, `BaseTimeSeconds = 30`, `TimerBySpeedKPH = 50`, `InTimeTipRange = [2, 6]`, `bUseDamage = True, Fragile = 0.4`

### Equipment Workshop Machinery Cargos (`CargoType = None`)
- **`IndPump`** (T1): 1,800 kg, `CargoFlags = 11`, Flatbed/Box, `550/km + 200` → Farms, Oil/Water facilities, AMC Glasshouse
- **`IndRefrigerator`** (T1): 2,200 kg, `CargoFlags = 11`, Flatbed/Box, `600/km + 250`, `Fragile = 0.3` → Supermarkets, Meat/Fish/Dairy DPs, Restaurant T3 upgrade
- **`IndGenerator`** (T2): 5,500 kg, `CargoFlags = 11`, Flatbed, `950/km + 500`, `Fragile = 0.2` → Construction sites, Quarries, Lumber, AMC Brickworks/Glassworks
- **`ConstructionEquip`** (T3, **Oversized**): 28,000 kg, `CargoFlags = 67`, Flatbed only, `3,000/km + 2,500` → Construction sites, Concrete/Asphalt plants, Harbor/Port
- **`MiningEquip`** (T3, **Oversized**): 42,000 kg, `CargoFlags = 67`, Flatbed only, `3,800/km + 4,500` → Iron/Coal/Copper/Limestone Mines & Quarries

---

## 3. Tiered Recipes & Upgrade Costs (New Businesses)

*(Brickworks, Glassworks, and Glasshouse keep their existing T1–T3 recipes.)*

### AMC Restaurant (`AMC_Restaurant_01`, Compact 25×25 m)
- **T1 — Street Food Shack**
  - Build (`Steps[0]`): `WoodPlank_14ft_5t: 10, Concrete: 8, PlasticPipes_6m: 6, Sand: 8`
  - Recipe 1 (*Rice & Veg Bowl*): `Rice 4 + CabbagePallet 2 + Fuel 1 → 6× Takeaway_StreetFood` (8 min)
  - Recipe 2 (*Grilled Corn & Meat*): `CornBox 4 + MeatBox 2 + Fuel 1 → 6× Takeaway_StreetFood` (8 min)
  - Output cap: `Takeaway_StreetFood: 18`
- **T2 — Neighborhood Bistro**
  - Upgrade (`Steps[1]`): `BrickPallet: 24, GlassPanePallet: 12, Concrete: 16, WoodPlank_14ft_5t: 12`
  - Keeps T1 + adds:
  - Recipe 3 (*Cheesy Pumpkin Roast*): `PumpkinPallet 2 + CheeseBox 3 + MeatBox 2 + Fuel 1 → 6× Takeaway_BistroMeal` (9 min)
  - Recipe 4 (*Spicy Fish Platter*): `LiveFish_01 4 + ChilliPallet 2 + Rice 2 + Fuel 1 → 6× Takeaway_BistroMeal` (9 min)
  - Output caps: `StreetFood: 24, BistroMeal: 24`
- **T3 — Fine Dining Restaurant**
  - Upgrade (`Steps[2]`): `BrickPallet: 45, GlassPanePallet: 28, Concrete: 24, lHBeam_6m: 12, IndRefrigerator: 2`
  - Keeps T1/T2 + adds:
  - Recipe 5 (*Chef's Tasting Catering*): `LiveFish_01 4 + MeatBox 3 + CheeseBox 3 + OrangeBoxes 2 + Fuel 1 → 6× Takeaway_FineDining` (10 min)
  - Recipe 6 (*Banquet Feast*): `PumpkinPallet 2 + CabbagePallet 2 + ChilliPallet 2 + MeatBox 4 + Fuel 1 → 8× Takeaway_FineDining` (11 min)
  - Output caps: `StreetFood: 30, BistroMeal: 30, FineDining: 30`

### AMC Equipment Workshop (`AMC_EquipmentWorkshop_01`, Heavy 45×45 m)
- **T1 — Small Machine Shop**
  - Build (`Steps[0]`): `Concrete: 16, lHBeam_6m: 12, SteelCoil_10t: 4, WoodPlank_14ft_5t: 8`
  - Recipe 1 (*Industrial Pump*): `SteelCoil_10t 1 + PlasticPipes_6m 3 + CopperRodCoil_2t 1 + Fuel 1 → 3× IndPump` (12 min)
  - Recipe 2 (*Commercial Refrigerator*): `SteelCoil_10t 1 + CopperRodCoil_2t 2 + GlassPanePallet 2 + Fuel 1 → 3× IndRefrigerator` (12 min)
  - Output caps: `IndPump: 12, IndRefrigerator: 12`
- **T2 — Heavy Fabrication Shop**
  - Upgrade (`Steps[1]`): `BrickPallet: 36, SteelCoil_10t: 10, lHBeam_6m: 20, Concrete: 24, CopperRodCoil_2t: 6`
  - Keeps T1 + adds:
  - Recipe 3 (*Diesel Generator*): `SteelCoil_10t 2 + CopperRodCoil_2t 3 + CircuitBoardPallet 2 + GlassPanePallet 1 + Fuel 1 → 2× IndGenerator` (14 min)
  - Output caps: `IndPump: 24, IndRefrigerator: 24, IndGenerator: 16`
- **T3 — Heavy Machinery Works**
  - Upgrade (`Steps[2]`): `BrickPallet: 70, SteelCoil_10t: 18, lHBeam_6m: 36, Concrete: 40, CircuitBoardPallet: 8, GlassPanePallet: 16`
  - Keeps T1/T2 + adds:
  - Recipe 4 (*Construction Equipment*, oversized): `SteelCoil_10t 4 + lHBeam_6m 6 + CopperRodCoil_2t 3 + CircuitBoardPallet 2 + GlassPanePallet 2 + Fuel 2 → 1× ConstructionEquip` (16 min)
  - Recipe 5 (*Mining Equipment*, oversized): `SteelCoil_10t 6 + lHBeam_6m 8 + CopperRodCoil_2t 4 + CircuitBoardPallet 3 + GlassPanePallet 2 + Fuel 2 → 1× MiningEquip` (18 min)
  - Output caps: `IndPump: 36, IndRefrigerator: 36, IndGenerator: 24, ConstructionEquip: 8, MiningEquip: 8`

---

## 4. Visual Designs Per Tier

### AMC Restaurant (Compact 25×25 m)
- **T1 — Street Food Shack (~12×12 m, 12–16 props)**: humble open-air food stall (`SM_Bld_Shelter_01` / `SM_Shed_01`), gas cylinders, folding tables & crates, menu sign, trash bin, small curb pickup lane (`UnloadingBay` Z=0).
- **T2 — Neighborhood Bistro (~19×19 m, 24–30 props)**: full shopfront (`SM_ShopBig_01`), timber patio deck with outdoor seating, planter boxes, kitchen supply barrels/crates in rear alley, illuminated signage, takeaway pickup bay.
- **T3 — Fine Dining Restaurant (≤25×25 m, 36–42 props)**: upscale dining hall (`SM_ShopBig_01` + glazed conservatory dining wing `SM_Bld_Greenhouse_01`), landscaped front courtyard (hedges, ornamental trees, warm lanterns), service kitchen annex with cold-storage containers, clean valet/catering pickup apron.

### AMC Equipment Workshop (Heavy 45×45 m)
- **T1 — Small Machine Shop (~16×16 m, 14–18 props)**: single garage workshop (`SM_Shed_01`), welding cylinders, tool bench & parts pallets, small steel-pipe rack, forklift, compact front apron.
- **T2 — Heavy Fabrication Shop (~30×30 m, 28–34 props)**: large industrial barn/hangar (`SM_Barn_02`), scaffolding/hoist frame, steel coil & beam laydown racks, generator test pad, crate/parts stacks, mid-size flatbed yard.
- **T3 — Heavy Machinery Works (≤45×45 m, 44–54 props)**: twin-bay heavy factory complex (`SM_Barn_02` + secondary workshop hall), gantry/scaffolding assembly bay, oversized machinery staging pads, steel/copper stockyards, shipping container parts depot, floodlight towers, wide lowboy apron (`UnloadingBay` Z=0).

---

## 5. Execution Steps (After Approval)
1. Remove `AMC_FishSauce_*` and `AMC_Exchange_*` from `building_entries.industry.json`, `recipe_entries.json`, and `cargo_entries.json`.
2. Add the 3 timed `Takeaway_*` (`CargoType=Food`, `bTimer=True`) cargos + 5 `Ind*`/`*Equip` machinery cargos to `cargo_entries.json` (plus `bTimer` / `BaseTimeSeconds` / `TimerBySpeedKPH` / `InTimeTipRange` support in `create_cargopack.py`).
3. Wire vanilla DP demand sinks (Mines, Quarries, Construction, Supermarkets, Farms, Port) + AMC DP demands in `recipe_entries.json` so every Equipment Workshop output has active map-wide buyers.
4. Delegate 2 parallel subagents to design AABB-verified `AMC_Restaurant_T1/T2/T3` (25×25 m) and `AMC_EquipmentWorkshop_T1/T2/T3` (45×45 m) + export their layout JSONs for Blender touch-ups.
5. Build & dump-verify `zzz_AMC_Industry_v0.4.0` + `zzz_AMC_Pyramid_v0.9.0` (DTF CLIENT + SERVER).
