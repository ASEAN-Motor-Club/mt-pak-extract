"""UE 5.5 editor script — import the AMC missile mod meshes and bind materials.

Run inside the C1 project on the Windows cook host:
  UnrealEditor-Cmd.exe D:\\UEProjects\\C1\\C1.uproject -run=pythonscript \
      -script="D:\\AMC_Missile_Cook\\import_missile_assets.py" -unattended -nop4 -nosplash -nullrhi

Produces:
  /Game/AMC/Missile/SM_AMC_*            (7 static meshes, material slots bound)
  /Game/AMC/Missile/CookMap             (level holding one actor per mesh, for cooking)
  D:/AMC_Missile_Cook/import_report.json

Material slots are bound to existing Motor Town material instances resolved by name
keyword — no new material assets are created, so the pack stays self-contained.
"""

import json
import os
import traceback

import unreal

SRC_DIR = "D:/AMC_Missile_Cook/obj"
DST_PATH = "/Game/AMC/Missile"
REPORT = "D:/AMC_Missile_Cook/import_report.json"

MESHES = [
    "SM_AMC_Missile",
    "SM_AMC_MissilePad_Site",
    "SM_AMC_MissilePad_T1",
    "SM_AMC_MissilePad_T2",
    "SM_AMC_MissileFactory_Site",
    "SM_AMC_MissileFactory_T1",
    "SM_AMC_MissileFactory_T2",
    "SM_AMC_Centrifuge_Site",
    "SM_AMC_Centrifuge_T1",
    "SM_AMC_Centrifuge_T2",
    "SM_AMC_UraniumOreDrums",
    "SM_AMC_UraniumCask",
]

CARGO_MESHES = {"SM_AMC_Missile", "SM_AMC_UraniumOreDrums", "SM_AMC_UraniumCask"}

# Explicit simple box colliders (cx, cy, cz, sx, sy, sz) for building meshes.
# Motor Town's placement check rejects buildings with CTF_UseComplexAsSimple + 0
# simple shapes ("Cannot build here: Overlap" / "Not valid location"), while
# auto_generate_collision=True wraps the entire 40x40 m compound in one giant
# convex hull that seals the front gate and DP. Explicit BoxElems with
# CTF_USE_DEFAULT give valid simple collision while keeping the front gate
# (X=-560..+560), apron (Y=-1960..-1300), DeliveryLocator, DP, and
# InteractionLocator 100% open. All boxes sit at Z_min >= 10 cm (above ground).
_PERIMETER_BOXES = [
    # Back, left, right perimeter walls
    (0.0, 1940.0, 130.0, 3880.0, 40.0, 240.0),
    (-1940.0, 0.0, 130.0, 40.0, 3880.0, 240.0),
    (1940.0, 0.0, 130.0, 40.0, 3880.0, 240.0),
    # Front walls flanking the 11.2 m open gate (X=-560..+560)
    (-1260.0, -1940.0, 130.0, 1400.0, 40.0, 240.0),
    (1260.0, -1940.0, 130.0, 1400.0, 40.0, 240.0),
]

BUILDING_BOX_COLLIDERS = {
    "SM_AMC_MissilePad_Site": _PERIMETER_BOXES + [
        (0.0, 0.0, 90.0, 1240.0, 1240.0, 160.0),
        (-1180.0, 280.0, 1000.0, 260.0, 260.0, 1980.0),
    ],
    "SM_AMC_MissilePad_T1": _PERIMETER_BOXES + [
        (0.0, 0.0, 220.0, 1300.0, 1300.0, 420.0),
        (0.0, 820.0, 1080.0, 620.0, 620.0, 2140.0),
        (1420.0, -200.0, 200.0, 480.0, 720.0, 380.0),
        (-1420.0, 150.0, 240.0, 520.0, 1100.0, 460.0),
    ],
    "SM_AMC_MissilePad_T2": _PERIMETER_BOXES + [
        (0.0, 0.0, 220.0, 1300.0, 1300.0, 420.0),
        (0.0, 820.0, 1080.0, 620.0, 620.0, 2140.0),
        (1420.0, -200.0, 200.0, 480.0, 720.0, 380.0),
        (-1420.0, 150.0, 240.0, 520.0, 1100.0, 460.0),
    ],
    "SM_AMC_MissileFactory_Site": _PERIMETER_BOXES + [
        (0.0, 880.0, 90.0, 2800.0, 1400.0, 160.0),
    ],
    "SM_AMC_MissileFactory_T1": _PERIMETER_BOXES + [
        (0.0, 880.0, 620.0, 2800.0, 1400.0, 1220.0),
    ],
    "SM_AMC_MissileFactory_T2": _PERIMETER_BOXES + [
        (0.0, 880.0, 620.0, 2800.0, 1400.0, 1220.0),
        (-1100.0, -300.0, 1080.0, 900.0, 900.0, 2140.0),
    ],
    "SM_AMC_Centrifuge_Site": _PERIMETER_BOXES + [
        (0.0, 650.0, 90.0, 2600.0, 1500.0, 160.0),
    ],
    "SM_AMC_Centrifuge_T1": _PERIMETER_BOXES + [
        (0.0, 650.0, 550.0, 2600.0, 1400.0, 1080.0),
    ],
    "SM_AMC_Centrifuge_T2": _PERIMETER_BOXES + [
        (0.0, 650.0, 700.0, 3000.0, 1600.0, 1380.0),
    ],
}

# slot name -> existing vanilla Motor Town MaterialInstanceConstant.
# Mod-owned material assets cannot render: a UMaterial master cooked outside
# Motor Town ships without a shader map, and a MIC parented to it inherits that
# dead parent.  Bind the game's own MICs instead (the AMC Industry fix).
SLOT_MATERIALS = {
    "M_AMC_Concrete": "/Game/Env/Materials/Road/MI_Road_Concrete_01",
    "M_AMC_Steel": "/Game/Cars/Materials/Body/MI_Body_Metal",
    "M_AMC_PaintWhite": "/Game/Env/Materials/Color/MI_MatteWhite_01",
    "M_AMC_HazardYellow": "/Game/AssetsvilleTown2/Materials/MI_glossyYellow2",
    "M_AMC_HazardBlack": "/Game/Env/Materials/Color/MI_GlossyBlack_01",
    "M_AMC_MissileShell": "/Game/Env/Materials/MI_SteelCargo_01",
    "M_AMC_MissileCourse": "/Game/Env/Materials/Color/MI_GlossyBlack_01",
    "M_AMC_Glass": "/Game/Env/Materials/MI_FishingVil_Glass_01",
    "M_AMC_Rust": "/Game/Env/Materials/Color/MI_MatteDarkRed_01",
    "M_AMC_Gravel": "/Game/Env/Materials/Road/MI_Road_Concrete_02",
}

FALLBACK = "/Game/Env/Materials/Road/MI_Road_Concrete_01"

at = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary
log_lines = []


def log(msg):
    print(msg)
    log_lines.append(str(msg))


def resolve_materials():
    resolved = {}
    for slot, path in SLOT_MATERIALS.items():
        local_mic = "%s/Materials/%s" % (DST_PATH, slot)
        if eal.does_asset_exist(path):
            resolved[slot] = path
        elif eal.does_asset_exist(local_mic):
            resolved[slot] = local_mic
        else:
            resolved[slot] = FALLBACK if eal.does_asset_exist(FALLBACK) else None
        log("slot %-22s -> %s" % (slot, resolved[slot]))
    return resolved


def import_and_bind(name, slot_map):
    obj = os.path.join(SRC_DIR, name + ".obj")
    if not os.path.exists(obj):
        raise RuntimeError("missing OBJ: " + obj)
    path = "%s/%s" % (DST_PATH, name)
    # Delete any existing asset first so UE 5.5 never preserves a stale BodySetup.
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    task = unreal.AssetImportTask()
    task.filename = obj
    task.destination_path = DST_PATH
    task.destination_name = name
    task.replace_existing = True
    task.automated = True
    task.save = True
    opts = unreal.FbxImportUI()
    opts.import_mesh = True
    opts.import_textures = False
    opts.import_materials = False
    opts.import_as_skeletal = False
    opts.static_mesh_import_data.combine_meshes = True
    opts.static_mesh_import_data.auto_generate_collision = False
    opts.static_mesh_import_data.build_nanite = False
    task.options = opts
    at.import_asset_tasks([task])
    mesh = eal.load_asset(path)
    if not mesh:
        raise RuntimeError("import failed: " + path)

    mats = list(mesh.get_editor_property("static_materials"))
    for i in range(len(mats)):
        sname = str(mats[i].get_editor_property("material_slot_name"))
        target = slot_map.get(sname)
        if target and eal.does_asset_exist(target):
            mats[i].set_editor_property("material_interface", eal.load_asset(target))
            log("  %s slot[%d] %s -> %s" % (name, i, sname, target))
        else:
            mats[i].set_editor_property("material_interface", None)
            log("  %s slot[%d] %s -> UNBOUND" % (name, i, sname))
    mesh.set_editor_property("static_materials", mats)
    if name in CARGO_MESHES:
        bs = mesh.get_editor_property("body_setup")
        if bs:
            bs.set_editor_property(
                "collision_trace_flag",
                unreal.CollisionTraceFlag.CTF_USE_DEFAULT,
            )
            agg = bs.get_editor_property("agg_geom")
            if agg:
                bounds = mesh.get_bounds()
                bx = unreal.KBoxElem()
                bx.set_editor_property("center", bounds.origin)
                bx.set_editor_property("rotation", unreal.Rotator(0.0, 0.0, 0.0))
                bx.set_editor_property("x", float(bounds.box_extent.x) * 2.0)
                bx.set_editor_property("y", float(bounds.box_extent.y) * 2.0)
                bx.set_editor_property("z", float(bounds.box_extent.z) * 2.0)
                agg.set_editor_property("convex_elems", [])
                agg.set_editor_property("box_elems", [bx])
                agg.set_editor_property("sphere_elems", [])
                agg.set_editor_property("sphyl_elems", [])
                bs.set_editor_property("agg_geom", agg)
                log(
                    "  %s BodySetup -> CTF_USE_DEFAULT (1 BoxElem %.1fx%.1fx%.1f @ %.1f,%.1f,%.1f)"
                    % (
                        name,
                        bounds.box_extent.x * 2.0,
                        bounds.box_extent.y * 2.0,
                        bounds.box_extent.z * 2.0,
                        bounds.origin.x,
                        bounds.origin.y,
                        bounds.origin.z,
                    )
                )
    else:
        bs = mesh.get_editor_property("body_setup")
        if bs:
            bs.set_editor_property(
                "collision_trace_flag",
                unreal.CollisionTraceFlag.CTF_USE_DEFAULT,
            )
            agg = bs.get_editor_property("agg_geom")
            if agg:
                boxes = []
                for cx, cy, cz, sx, sy, sz in BUILDING_BOX_COLLIDERS.get(name, _PERIMETER_BOXES):
                    b = unreal.KBoxElem()
                    b.set_editor_property("center", unreal.Vector(cx, cy, cz))
                    b.set_editor_property("rotation", unreal.Rotator(0.0, 0.0, 0.0))
                    b.set_editor_property("x", sx)
                    b.set_editor_property("y", sy)
                    b.set_editor_property("z", sz)
                    boxes.append(b)
                agg.set_editor_property("convex_elems", [])
                agg.set_editor_property("box_elems", boxes)
                agg.set_editor_property("sphere_elems", [])
                agg.set_editor_property("sphyl_elems", [])
                bs.set_editor_property("agg_geom", agg)
            log("  %s BodySetup -> CTF_USE_DEFAULT (%d explicit BoxElems)" % (name, len(boxes)))
    eal.save_asset(path, only_if_is_dirty=False)

    b = mesh.get_bounds()
    return mesh, {
        "name": name,
        "path": path,
        "slots": len(mats),
        "bounds_origin": [b.origin.x, b.origin.y, b.origin.z],
        "bounds_extent": [b.box_extent.x, b.box_extent.y, b.box_extent.z],
    }


def main():
    report = {"meshes": [], "materials": {}, "errors": []}
    try:
        if not eal.does_directory_exist(DST_PATH):
            eal.make_directory(DST_PATH)
        slot_map = resolve_materials()
        report["materials"] = slot_map

        imported = []
        for name in MESHES:
            try:
                mesh, info = import_and_bind(name, slot_map)
                imported.append((mesh, info))
                report["meshes"].append(info)
            except Exception as exc:  # noqa: BLE001
                log("IMPORT FAIL %s: %s" % (name, exc))
                report["errors"].append("%s: %s" % (name, exc))

        # cook map: one actor per mesh so the cooker follows every reference
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        map_path = "%s/CookMap" % DST_PATH
        if eal.does_asset_exist(map_path):
            eal.delete_asset(map_path)
        les.new_level(map_path)
        actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        for i, (mesh, info) in enumerate(imported):
            a = actors.spawn_actor_from_class(
                unreal.StaticMeshActor, unreal.Vector(i * 6000.0, 0, 0))
            a.static_mesh_component.set_static_mesh(mesh)
        les.save_current_level()
        report["cook_map"] = map_path
        log("CookMap saved: " + map_path)
    except Exception:  # noqa: BLE001
        report["errors"].append(traceback.format_exc())
        log(traceback.format_exc())
    finally:
        os.makedirs(os.path.dirname(REPORT), exist_ok=True)
        with open(REPORT, "w") as fh:
            json.dump(report, fh, indent=2)
        log("report written: " + REPORT)
        log("DONE")


main()
