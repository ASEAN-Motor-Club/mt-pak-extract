"""
AMC Building Designer — 1-Click Blender Scene -> AMC_FactoryBase JSON Exporter.

Usage:
  - Inside Blender: open this script in the Scripting tab and click Run (Alt+P).
  - Or CLI: blender --background MyBuilding.blend --python export_amc_layout.py -- \
            --name AMC_Brickworks_T1 --plot-class 45x45 --dp AMC_Brickworks_T1_DP

Reads every mesh object in the `PROPS` collection (or all non-guide meshes with
`amc_ue_path`), converts Blender right-handed meters -> UE left-handed cm,
validates slot count (<= 64), banned meshes, and plot bounds, and writes
`<name>_layout.json` next to the .blend file.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy

# ==============================================================================
# QUICK SETTINGS (edit these when running via Blender's Run Script button)
# ==============================================================================
BUILDING_NAME = "AMC_Custom_T1"
PLOT_CLASS = "45x45"            # "25x25" (fits 30x30m plot) or "45x45" (heavy industry)
DP_NAME = "AMC_Brickworks_T1_DP"  # or "" / None if building has no DP
OUTPUT_PATH = ""                # leave blank to save <BUILDING_NAME>_layout.json next to .blend
# ==============================================================================

BANNED_MESHES = {
    "SM_FishBoxStack_01",
    "SM_FishBoxStack_02",
    "SM_FishBoxStack_03",
    "SM_FishBoxStack_04",
    "SM_crate_bottles",
}

PLOT_SPECS = {
    "25x25": {
        "half_cm": 1250.0,
        "box_extent": [1250.0, 1250.0, 1200.0],
        "box_center": [0.0, 0.0, 1200.0],
        "dp_pos": [0.0, -1350.0, 50.0],
        "upgrade_pos": [-700.0, -1350.0, 50.0],
        "interact_pos": [650.0, -1150.0, 50.0],
    },
    "45x45": {
        "half_cm": 2250.0,
        "box_extent": [2250.0, 2250.0, 1200.0],
        "box_center": [0.0, 0.0, 1200.0],
        "dp_pos": [0.0, -2300.0, 50.0],
        "upgrade_pos": [-850.0, -2300.0, 50.0],
        "interact_pos": [950.0, -2050.0, 50.0],
    },
}


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    p = argparse.ArgumentParser()
    p.add_argument("--name", default=BUILDING_NAME)
    p.add_argument("--plot-class", default=PLOT_CLASS, choices=sorted(PLOT_SPECS.keys()))
    p.add_argument("--dp", default=DP_NAME)
    p.add_argument("--output", default=OUTPUT_PATH)
    return p.parse_args(argv)


def bl_to_ue_transform(obj):
    """Convert Blender world transform (right-handed Z-up, meters) -> UE (left-handed Z-up, cm)."""
    mat = obj.matrix_world
    loc = mat.to_translation()
    rot = mat.to_euler("XYZ")
    scl = mat.to_scale()

    ue_pos = [round(loc.x * 100.0, 2), round(-loc.y * 100.0, 2), round(loc.z * 100.0, 2)]
    ue_rot = [
        round(-math.degrees(rot.y), 2),  # Pitch
        round(-math.degrees(rot.z), 2),  # Yaw
        round(math.degrees(rot.x), 2),   # Roll
    ]
    ue_scl = [round(scl.x, 4), round(scl.y, 4), round(scl.z, 4)]
    return ue_pos, ue_rot, ue_scl


def collect_prop_objects():
    props_col = bpy.data.collections.get("PROPS")
    if props_col is not None and len(props_col.all_objects) > 0:
        candidates = list(props_col.all_objects)
    else:
        candidates = list(bpy.context.scene.objects)

    result = []
    for obj in candidates:
        if obj.type != "MESH":
            continue
        if obj.get("amc_is_guide") or obj.name.startswith("_Guide"):
            continue
        if any(c.name.startswith("_GUIDES") for c in obj.users_collection):
            continue
        result.append(obj)
    return sorted(result, key=lambda o: o.name)


def build_export_payload(args):
    spec = PLOT_SPECS[args.plot_class]
    objs = collect_prop_objects()
    warnings = []
    props = []

    if len(objs) > 64:
        warnings.append(f"TOO MANY PROPS: {len(objs)} > 64 AMC_FactoryBase slots! Remove {len(objs)-64} props.")

    for obj in objs:
        ue_path = obj.get("amc_ue_path", "")
        if not ue_path:
            warnings.append(f"Object '{obj.name}' has no `amc_ue_path` custom property (not imported from FModel library).")
            ue_path = f"/Game/UNKNOWN/{obj.name.split('.')[0]}"

        mesh_name = ue_path.rsplit("/", 1)[-1]
        if mesh_name in BANNED_MESHES:
            warnings.append(f"BANNED MESH '{mesh_name}' on object '{obj.name}' — remove it!")

        pos, rot, scl = bl_to_ue_transform(obj)
        half = spec["half_cm"]
        if abs(pos[0]) > half or abs(pos[1]) > half:
            warnings.append(f"OUT OF BOUNDS ({args.plot_class}): '{obj.name}' at UE ({pos[0]}, {pos[1]}) exceeds +/-{half} cm")

        props.append(
            {
                "blender_name": obj.name,
                "mesh_path": ue_path,
                "mesh_name": mesh_name,
                "location": pos,
                "rotation": rot,
                "scale": scl,
            }
        )

    # Build ready-to-merge AMC_FactoryBase exports array (64 slots)
    exports = [
        {
            "export_name": "AreaBoudingBox",
            "patches": [
                {"path": "BoxExtent", "op": "set_vector", "value": spec["box_extent"]},
                {"path": "RelativeLocation", "op": "set_vector", "value": spec["box_center"]},
            ],
        },
        {
            "export_name": "InteractionLocator",
            "patches": [{"path": "RelativeLocation", "op": "set_vector", "value": spec["interact_pos"]}],
        },
        {
            "export_name": "MTInteractable_GEN_VARIABLE",
            "patches": [{"path": "RelativeLocation", "op": "set_vector", "value": spec["interact_pos"]}],
        },
        {
            "export_name": "DeliveryLocator",
            "patches": [{"path": "RelativeLocation", "op": "set_vector", "value": spec["upgrade_pos"]}],
        },
        {
            "export_name": "ChildActor_GEN_VARIABLE",
            "patches": [{"path": "RelativeLocation", "op": "set_vector", "value": spec["dp_pos"]}],
        },
    ]

    for idx in range(64):
        slot = f"Prop_{idx + 1:02d}_GEN_VARIABLE"
        if idx < len(props):
            pr = props[idx]
            patches = [
                {
                    "path": "StaticMesh",
                    "op": "set_import_ref",
                    "class_package": "/Script/Engine",
                    "class_name": "StaticMesh",
                    "package_path": pr["mesh_path"],
                    "asset_name": pr["mesh_name"],
                },
                {"path": "RelativeLocation", "op": "set_vector", "value": pr["location"]},
                {"path": "RelativeRotation", "op": "set_rotator", "value": pr["rotation"]},
            ]
            if pr["scale"] != [1.0, 1.0, 1.0]:
                patches.append({"path": "RelativeScale3D", "op": "set_vector", "value": pr["scale"]})
            exports.append({"export_name": slot, "patches": patches})
        else:
            exports.append(
                {
                    "export_name": slot,
                    "patches": [{"path": "StaticMesh", "op": "set_object_none"}],
                }
            )

    return {
        "new_name": args.name,
        "new_path": f"/Game/Objects/Housing/Building/{args.name}",
        "pak_dir": "MotorTown/Content/Objects/Housing/Building",
        "template_file": "mods/amc-pyramid/templates/AMC_FactoryBase.uasset",
        "old_name": "AMC_FactoryBase",
        "plot_class": args.plot_class,
        "prop_count": len(props),
        "warnings": warnings,
        "set_child_actor_class": (
            {
                "component_name": "ChildActor_GEN_VARIABLE",
                "class_path": f"/Game/Objects/Mission/Delivery/{args.dp}",
                "class_name": f"{args.dp}_C",
            }
            if args.dp
            else {"component_name": "ChildActor_GEN_VARIABLE", "class_path": "None", "class_name": "None"}
        ),
        "layout": {
            "footprint_half_cm": spec["half_cm"],
            "door": spec["dp_pos"],
            "upgrade_delivery": spec["upgrade_pos"],
            "interact": spec["interact_pos"],
        },
        "exports": exports,
    }


def main():
    args = parse_args()
    payload = build_export_payload(args)

    if args.output:
        out_path = Path(args.output)
    elif bpy.data.filepath:
        out_path = Path(bpy.data.filepath).resolve().parent / f"{args.name}_layout.json"
    else:
        out_path = Path.cwd() / f"{args.name}_layout.json"

    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[OK] Exported {payload['prop_count']} props -> {out_path}")
    if payload["warnings"]:
        print("=== WARNINGS ===")
        for w in payload["warnings"]:
            print("  !", w)
    else:
        print("[OK] 0 warnings (within slot cap, bounds, and banned-mesh rules)")


if __name__ == "__main__":
    main()
