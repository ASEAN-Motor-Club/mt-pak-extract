#!/usr/bin/env python3
"""Update mods/amc-pyramid/building_entries.json & mod.json to v0.4.0:
  - Clone Garage_01_Construction -> AMC_Pyramid_01_Construction (native 232 SMCs + 11 CACs)
  - Bind SM_AMC_Pyramid_01_Construction (matte MI_Mable_02/01 WIP pyramid + 35.6m tower crane)
    onto SM_Bld_Concrete_Floor_01_GEN_VARIABLE
  - Position ~65 curated vanilla PolygonConstruction props (office, portaloos, pallets, brick/concrete
    bags, rebar, planks, wire/metal-sheet fences, barriers, scaffolds, workers, spotlight, sound)
    around the 46m x 42m pad, keeping the 12m -Y truck gate & DeliveryLocator (-23.5m) wide open
  - Tuck unused Garage_01_Construction components at (0,0,-500) scale 0.0001
"""
import json, re

DUMP = "/opt/data/cache/scratch/g1c_dump.txt"
ENTRIES = "/opt/data/workspace/mt-pak-extract-wt-pyramid/mods/amc-pyramid/building_entries.json"
MOD_JSON = "/opt/data/workspace/mt-pak-extract-wt-pyramid/mods/amc-pyramid/mod.json"

txt = open(DUMP).read()
all_smcs = sorted(set(re.findall(r'Export\[\d+\]: Name=(\S+_GEN_VARIABLE), Class=StaticMeshComponent', txt)))
print(f"Found {len(all_smcs)} StaticMeshComponent *_GEN_VARIABLE exports in Garage_01_Construction")

def place(x, y, z=25.0, yaw=0.0, sx=1.0, sy=1.0, sz=1.0):
    return [
        {"path": "RelativeLocation", "op": "set_vector", "x": x, "y": y, "z": z},
        {"path": "RelativeRotation", "op": "set_rotator", "pitch": 0.0, "yaw": yaw, "roll": 0.0},
        {"path": "RelativeScale3D", "op": "set_vector", "x": sx, "y": sy, "z": sz},
    ]

# Curated layout on the 46m x 42m pad (X in [-2000, +2600], Y in [-2000, +2200], Z=25 top of pad)
# Pyramid core occupies roughly [-1750..+1750] x [-1750..+1750]; 12m truck gate at X in [-600..+600], Y=-2000.
layout = {
    # Root bounds & accessible DeliveryLocator (3.5m clear outside -20m -Y perimeter edge)
    "AreaBoudingBox": [
        {"path": "BoxExtent", "op": "set_vector", "x": 2300.0, "y": 2100.0, "z": 1800.0},
        {"path": "RelativeLocation", "op": "set_vector", "x": 300.0, "y": 100.0, "z": 1800.0},
        {"path": "RelativeScale3D", "op": "set_vector", "x": 1.0, "y": 1.0, "z": 1.0},
    ],
    "CollisionBox": [
        {"path": "BoxExtent", "op": "set_vector", "x": 2300.0, "y": 2100.0, "z": 1800.0},
        {"path": "RelativeLocation", "op": "set_vector", "x": 300.0, "y": 100.0, "z": 1800.0},
        {"path": "RelativeScale3D", "op": "set_vector", "x": 1.0, "y": 1.0, "z": 1.0},
    ],
    "DeliveryLocator": [
        {"path": "RelativeLocation", "op": "set_vector", "x": 0.0, "y": -2450.0, "z": 0.0},
    ],
    "InteractionLocator": [
        {"path": "RelativeLocation", "op": "set_vector", "x": -480.0, "y": -2180.0, "z": 0.0},
        {"path": "RelativeRotation", "op": "set_rotator", "pitch": 0.0, "yaw": -90.0, "roll": 0.0},
    ],

    # Main custom mesh: matte WIP 5-tier pyramid + 35.6m lattice tower crane + upper scaffolding
    "SM_Bld_Concrete_Floor_01_GEN_VARIABLE": place(0, 0, 0, yaw=0),

    # --- Site Office & Facilities (-X, -Y corner) ---
    "SM_Bld_Portable_Office_01_GEN_VARIABLE": place(-1550, -1620, 25, yaw=0),
    "SM_Bld_Portable_Office_Door_01_GEN_VARIABLE": place(-1550, -1620, 25, yaw=0),
    "SM_Bld_Portable_Office_Glass_01_GEN_VARIABLE": place(-1550, -1620, 25, yaw=0),
    "SM_Prop_Portaloo_01_GEN_VARIABLE": place(-1080, -1760, 25, yaw=90),
    "SM_Prop_Portaloo_01_Door_GEN_VARIABLE": place(-1080, -1760, 25, yaw=90),
    "SM_Prop_Skip_Large_02_GEN_VARIABLE": place(-1800, -1080, 25, yaw=90),
    "SM_Prop_Skip_Large_02_Insert_01_GEN_VARIABLE": place(-1800, -1080, 25, yaw=90),
    "SM_Prop_Generator_Large_01_GEN_VARIABLE": place(-1840, -1420, 25, yaw=0),
    "SM_Prop_Watertank_01_GEN_VARIABLE": place(-1840, -760, 25, yaw=0),
    "SM_Prop_Compressor_01_GEN_VARIABLE": place(-920, -1820, 25, yaw=45),

    # --- Material Laydown Yard (+X apron near crane) ---
    "SM_Prop_ConcreteBag_Stack_02_GEN_VARIABLE": place(1980, -1580, 25, yaw=0),
    "SM_Prop_ConcreteBag_Stack_03_GEN_VARIABLE": place(1980, -1340, 25, yaw=90),
    "SM_Prop_ConcreteBag_Stack_04_GEN_VARIABLE": place(2240, -1560, 25, yaw=15),
    "SM_Prop_ConcreteBag_Stack_05_GEN_VARIABLE": place(2240, -1320, 25, yaw=-10),
    "SM_Prop_ConcreteBag_Stack_06_GEN_VARIABLE": place(1980, -1100, 25, yaw=5),
    "SM_Prop_Brick_Stack_02_GEN_VARIABLE": place(2280, -960, 25, yaw=0),
    "SM_Prop_Construction_Blocks_01_GEN_VARIABLE": place(1980, -820, 25, yaw=90),
    "SM_Prop_Rebar_Stack_02_GEN_VARIABLE": place(2340, -560, 25, yaw=90),
    "SM_Prop_Plank_Stack_01_GEN_VARIABLE": place(2000, -520, 25, yaw=0),
    "SM_Prop_Plank_Stack_02_GEN_VARIABLE": place(2000, -240, 25, yaw=12),
    "SM_Prop_Plywood_Stack_01_GEN_VARIABLE": place(2340, -200, 25, yaw=0),
    "SM_Prop_Pallet_03_GEN_VARIABLE": place(1980, -1800, 25, yaw=20),
    "SM_Prop_Crate_02_GEN_VARIABLE": place(2320, -1780, 25, yaw=0),
    "SM_Prop_Crate_03_GEN_VARIABLE": place(2460, -1620, 25, yaw=30),
    "SM_Prop_Wirespool_01_GEN_VARIABLE": place(2020, 1280, 25, yaw=0),
    "SM_Prop_Wirespool_02_GEN_VARIABLE": place(2280, 1340, 25, yaw=40),
    "SM_Prop_Wirespool_03_GEN_VARIABLE": place(2420, 1120, 25, yaw=-25),
    "SM_Env_Dirt_Pile_01_GEN_VARIABLE": place(2850, 1650, 0, yaw=0, sx=1.5, sy=1.5, sz=1.4),
    "SM_Env_Dirt_Pile_02_GEN_VARIABLE": place(2800, 1050, 0, yaw=60, sx=1.3, sy=1.3, sz=1.2),

    # --- Vanilla PolygonConstruction Scaffolding along lower -Y & +X apron ---
    "SM_Prop_Scaffold_01_GEN_VARIABLE": place(-820, -1810, 25, yaw=0),
    "SM_Prop_Scaffold_02_GEN_VARIABLE": place(820, -1810, 25, yaw=0),
    "SM_Prop_Scaffold_03_GEN_VARIABLE": place(1830, 0, 25, yaw=90),
    "SM_Prop_Scaffold_Stackable_01_GEN_VARIABLE": place(-1180, -1810, 25, yaw=0),
    "SM_Prop_Scaffold_Stackable_02_GEN_VARIABLE": place(-1180, -1810, 265, yaw=0),
    "SM_Prop_Scaffold_Stackable_03_GEN_VARIABLE": place(1180, -1810, 25, yaw=0),
    "SM_Prop_Scaffold_Stackable_04_GEN_VARIABLE": place(1180, -1810, 265, yaw=0),
    "SM_Prop_Scaffold_Stackable_05_GEN_VARIABLE": place(1830, -900, 25, yaw=90),
    "SM_Prop_Scaffold_Stackable_06_GEN_VARIABLE": place(1830, -900, 265, yaw=90),
    "SM_Prop_Scaffold_Stackable_07_GEN_VARIABLE": place(1830, 900, 25, yaw=90),
    "SM_Prop_Scaffold_Stackable_08_GEN_VARIABLE": place(1830, 900, 265, yaw=90),
    "SM_Prop_Scaffold_Stackable_09_GEN_VARIABLE": place(0, 1860, 25, yaw=180),

    # --- Perimeter Fencing, Barriers & Signage (leaving 12m open truck gate at X in [-600..+600], Y=-2000) ---
    "SM_Prop_Fence_MetalSheet_01_GEN_VARIABLE": place(-1800, -1980, 25, yaw=0, sx=1.4, sy=1.0, sz=1.0),
    "SM_Prop_Fence_MetalSheet_02_GEN_VARIABLE": place(-1350, -1980, 25, yaw=0, sx=1.4, sy=1.0, sz=1.0),
    "SM_Prop_Fence_MetalSheet_03_GEN_VARIABLE": place(-900, -1980, 25, yaw=0, sx=1.4, sy=1.0, sz=1.0),
    "SM_Prop_Fence_MetalSheet_04_GEN_VARIABLE": place(900, -1980, 25, yaw=0, sx=1.4, sy=1.0, sz=1.0),
    "SM_Prop_Fence_MetalSheet_05_GEN_VARIABLE": place(1350, -1980, 25, yaw=0, sx=1.4, sy=1.0, sz=1.0),
    "SM_Prop_Fence_MetalSheet_06_GEN_VARIABLE": place(1800, -1980, 25, yaw=0, sx=1.4, sy=1.0, sz=1.0),
    "SM_Prop_Fence_MetalSheet_07_GEN_VARIABLE": place(2250, -1980, 25, yaw=0, sx=1.4, sy=1.0, sz=1.0),
    "SM_Prop_Fence_MetalSheet_08_GEN_VARIABLE": place(2580, -1550, 25, yaw=90, sx=1.4, sy=1.0, sz=1.0),

    "SM_Prop_Fence_Wire_01_GEN_VARIABLE": place(2580, -900, 25, yaw=90, sx=1.6, sy=1.0, sz=1.0),
    "SM_Prop_Fence_Wire_02_GEN_VARIABLE": place(2580, -150, 25, yaw=90, sx=1.6, sy=1.0, sz=1.0),
    "SM_Prop_Fence_Wire_03_GEN_VARIABLE": place(2580, 600, 25, yaw=90, sx=1.6, sy=1.0, sz=1.0),
    "SM_Prop_Fence_Wire_04_GEN_VARIABLE": place(2580, 1450, 25, yaw=90, sx=1.6, sy=1.0, sz=1.0),
    "SM_Prop_Fence_Wire_05_GEN_VARIABLE": place(-1980, -1100, 25, yaw=90, sx=1.6, sy=1.0, sz=1.0),
    "SM_Prop_Fence_Wire_06_GEN_VARIABLE": place(-1980, -200, 25, yaw=90, sx=1.6, sy=1.0, sz=1.0),
    "SM_Prop_Fence_Wire_07_GEN_VARIABLE": place(-1980, 700, 25, yaw=90, sx=1.6, sy=1.0, sz=1.0),
    "SM_Prop_Fence_Wire_08_GEN_VARIABLE": place(-1980, 1600, 25, yaw=90, sx=1.6, sy=1.0, sz=1.0),
    "SM_Prop_Fence_Wire_09_GEN_VARIABLE": place(0, 2180, 25, yaw=0, sx=2.0, sy=1.0, sz=1.0),

    "SM_Prop_Barrier_Long_01_GEN_VARIABLE": place(-780, -2030, 25, yaw=0),
    "SM_Prop_Barrier_Long_02_GEN_VARIABLE": place(780, -2030, 25, yaw=0),
    "SM_Prop_Barrier_Long_03_GEN_VARIABLE": place(2150, -2030, 25, yaw=0),
    "SM_Prop_Barrier_Plastic_01_GEN_VARIABLE": place(-740, -2100, 25, yaw=90),
    "SM_Prop_Barrier_Plastic_02_GEN_VARIABLE": place(740, -2100, 25, yaw=90),
    "SM_Prop_Barrier_Plastic_03_GEN_VARIABLE": place(1860, -1720, 25, yaw=45),
    "SM_Prop_Sign_01_GEN_VARIABLE": place(-720, -1980, 25, yaw=-90),
    "SM_Prop_Sign_02_GEN_VARIABLE": place(720, -1980, 25, yaw=-90),
    "SM_Prop_Sign_03_GEN_VARIABLE": place(1940, 180, 25, yaw=180),

    # --- Native ChildActorComponents (barriers, cones, animated workers, spotlight, sound) ---
    "Barrier_01_GEN_VARIABLE": place(-880, -2060, 25, yaw=0),
    "Barrier_02_GEN_VARIABLE": place(880, -2060, 25, yaw=0),
    "Barrier_03_GEN_VARIABLE": place(-1920, -1920, 25, yaw=45),
    "Barrier_04_GEN_VARIABLE": place(2520, -1920, 25, yaw=-45),
    "Cone_02_GEN_VARIABLE": place(-700, -2140, 25, yaw=0),
    "Cone_03_GEN_VARIABLE": place(700, -2140, 25, yaw=0),
    "Char_09_GEN_VARIABLE": place(-1250, -1580, 25, yaw=-45),
    "Char_010_GEN_VARIABLE": place(1920, -1420, 25, yaw=160),
    "Char_011_GEN_VARIABLE": place(680, -1860, 25, yaw=-110),
    "SpotLight_01_GEN_VARIABLE": place(1760, -1860, 25, yaw=-135),
    "ConstructionSound_GEN_VARIABLE": place(0, 0, 100, yaw=0),
}

# Only keep keys that actually exist in Garage_01_Construction, and hide all other SMCs!
existing_all = set(all_smcs) | {
    "AreaBoudingBox", "CollisionBox", "DeliveryLocator", "InteractionLocator",
    "Barrier_01_GEN_VARIABLE", "Barrier_02_GEN_VARIABLE", "Barrier_03_GEN_VARIABLE", "Barrier_04_GEN_VARIABLE",
    "Cone_02_GEN_VARIABLE", "Cone_03_GEN_VARIABLE",
    "Char_09_GEN_VARIABLE", "Char_010_GEN_VARIABLE", "Char_011_GEN_VARIABLE",
    "SpotLight_01_GEN_VARIABLE", "ConstructionSound_GEN_VARIABLE",
}
final_exports = {}
skipped = []
for k, v in layout.items():
    if k in existing_all:
        final_exports[k] = v
    else:
        skipped.append(k)

hidden_count = 0
for smc in all_smcs:
    if smc not in final_exports:
        final_exports[smc] = [
            {"path": "RelativeLocation", "op": "set_vector", "x": 0.0, "y": 0.0, "z": -500.0},
            {"path": "RelativeScale3D", "op": "set_vector", "x": 0.0001, "y": 0.0001, "z": 0.0001},
        ]
        hidden_count += 1

exports_list = [{"export_name": k, "patches": v} for k, v in final_exports.items()]
print(f"Placed {len(final_exports) - hidden_count} components (skipped {len(skipped)}: {skipped}), hidden {hidden_count} unused SMCs")

cfg = json.load(open(ENTRIES))
# Swap AMC_Pyramid_Sink template from Supermarket -> neutral Factory_Toy with MissionPointType=None (zero Food/town bonus, whitelisted by BreadPallet/CheesePallet), and replace GiftBox_01 -> ToyBoxes
for dp in cfg.get("delivery_points", []):
    if dp.get("new_name") == "AMC_Pyramid_Sink":
        dp["template_asset"] = "MotorTown/Content/Objects/Mission/Delivery/DeliveryPoint/Factory_Toy"
        dp["old_name"] = "Factory_Toy"
        for cp in dp.get("cdo_patches", []):
            if cp.get("path") == "MissionPointType":
                cp["value"] = "EDeliveryMissionPointType::None"
        for s in dp.get("sinks", []):
            if s.get("cargo") == "GiftBox_01":
                s["cargo"] = "ToyBoxes"

cfg["version"] = "0.4.5"

# Replace AMC_Pyramid_01_Construction cloned_actor entry
new_const_actor = {
    "template_asset": "MotorTown/Content/Objects/Housing/Building/Garage_01_Construction",
    "old_name": "Garage_01_Construction",
    "new_name": "AMC_Pyramid_01_Construction",
    "new_path": "/Game/Objects/Housing/Building/AMC_Pyramid_01_Construction",
    "pak_dir": "MotorTown/Content/Objects/Housing/Building",
    "set_static_mesh": {
        "export_name": "SM_Bld_Concrete_Floor_01_GEN_VARIABLE",
        "package": "/Game/AMC/Buildings/SM_AMC_Pyramid_01_Construction",
        "asset": "SM_AMC_Pyramid_01_Construction",
    },
    "exports": exports_list,
}

replaced = False
for i, ca in enumerate(cfg["cloned_actors"]):
    if ca.get("new_name") == "AMC_Pyramid_01_Construction":
        cfg["cloned_actors"][i] = new_const_actor
        replaced = True
        break
assert replaced, "AMC_Pyramid_01_Construction not found in cloned_actors!"

# Realistic modern-pyramid recipe (15 cargos, 4,987 units, all verified island-wide reachable)
REALISTIC_MATERIALS = {
    "LimestoneRock": 1400,
    "Limestone": 900,
    "Sand": 600,
    "Fuel": 500,
    "QuicklimePallet": 400,
    "WoodPlank_14ft_5t": 350,
    "Log_Oak_12ft": 300,
    "Cement": 250,
    "PlasticPallete": 140,
    "PlasticPipes_6m": 70,
    "Concrete": 25,
    "lHBeam_6m": 20,
    "CopperRodCoil_2t": 16,
    "SteelCoil_10t": 12,
    "Transformer_20MVA": 4,
}

# Update Steps[0].ActorClass, Steps[0].StaticMeshes, and Steps[0].Materials in Buildings_Houses
for b in cfg["buildings"]:
    if b.get("row_name") == "AMC_Pyramid_01":
        for p in b["patches"]:
            if p.get("path") == "Steps[0].ActorClass":
                p.pop("value", None)
                p["package"] = "/Game/Objects/Housing/Building/AMC_Pyramid_01_Construction"
                p["asset"] = "AMC_Pyramid_01_Construction_C"
            elif p.get("path") == "Steps[0].StaticMeshes":
                p["key"] = "SM_Bld_Concrete_Floor_01"
                p["package"] = "/Game/AMC/Buildings/SM_AMC_Pyramid_01_Construction"
                p["asset"] = "SM_AMC_Pyramid_01_Construction"
            elif p.get("path") == "Steps[0].Materials":
                p.pop("entries", None)
                p["value"] = REALISTIC_MATERIALS

import copy

with open(ENTRIES, "w") as f:
    json.dump(cfg, f, indent=2)

# Also generate the production release config (removes Dev variant, sets Cost = 50,000,000)
RELEASE_ENTRIES = ENTRIES.replace("building_entries.json", "building_entries.release.json")
rel_cfg = copy.deepcopy(cfg)
rel_cfg["buildings"] = [b for b in rel_cfg.get("buildings", []) if b.get("row_name") != "AMC_Pyramid_01_Dev"]
rel_cfg["items"] = [it for it in rel_cfg.get("items", []) if it.get("row_name") != "Blueprint_AMC_Pyramid_01_Dev"]
for it in rel_cfg["items"]:
    if it.get("row_name") == "Blueprint_AMC_Pyramid_01":
        for p in it.get("patches", []):
            if p.get("path") == "Cost":
                p["value"] = 50000000
with open(RELEASE_ENTRIES, "w") as f:
    json.dump(rel_cfg, f, indent=2)

mj = json.load(open(MOD_JSON))
mj["version"] = "0.4.5"
with open(MOD_JSON, "w") as f:
    json.dump(mj, f, indent=2)

print("Updated building_entries.json, building_entries.release.json, and mod.json to v0.4.5!")
