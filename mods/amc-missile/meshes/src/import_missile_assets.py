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
]

# slot name -> ordered keyword preference list (first asset whose name contains a
# keyword, case-insensitive, wins). Last entry is the guaranteed fallback.
SLOT_KEYWORDS = {
    "M_AMC_Concrete": ["MI_Road_Concrete", "Concrete", "MI_Road"],
    "M_AMC_Steel": ["Metal", "Steel", "Iron", "MI_Metal"],
    "M_AMC_PaintWhite": ["White", "Paint", "Concrete"],
    "M_AMC_HazardYellow": ["Yellow", "Hazard", "Warning", "Paint"],
    "M_AMC_HazardBlack": ["Black", "Dark", "Metal"],
    "M_AMC_MissileShell": ["White", "Paint", "Concrete"],
    "M_AMC_MissileCourse": ["Metal", "Dark", "Black", "Steel"],
    "M_AMC_Glass": ["Glass", "Window"],
    "M_AMC_Rust": ["Rust", "Metal", "Steel"],
    "M_AMC_Gravel": ["Gravel", "Dirt", "Ground", "Concrete"],
}

FALLBACK = "/Game/Env/Materials/Road/MI_Road_Concrete_01"

at = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary
log_lines = []


def log(msg):
    print(msg)
    log_lines.append(str(msg))


def scan_materials():
    """Return {asset_name_lower: path} for every MaterialInstanceConstant in /Game."""
    found = {}
    for root in ("/Game/Env/Materials", "/Game/Materials", "/Game/Models",
                 "/Game/AssetsvilleTown2", "/Game/PolygonConstruction"):
        if not eal.does_directory_exist(root):
            continue
        for p in eal.list_assets(root, recursive=True, include_folder=False):
            if "/MI_" not in p and not p.split("/")[-1].startswith("MI_"):
                continue
            found[p.split("/")[-1].lower()] = p
    log("scanned %d MI_* assets" % len(found))
    return found


def resolve_materials(index):
    resolved = {}
    for slot, keywords in SLOT_KEYWORDS.items():
        choice = None
        for kw in keywords:
            kwl = kw.lower()
            hits = sorted((n, p) for n, p in index.items() if kwl in n)
            if hits:
                choice = hits[0][1]
                break
        if choice is None:
            choice = FALLBACK if eal.does_asset_exist(FALLBACK) else None
        resolved[slot] = choice
        log("slot %-22s -> %s" % (slot, choice))
    return resolved


def import_and_bind(name, slot_map):
    obj = os.path.join(SRC_DIR, name + ".obj")
    if not os.path.exists(obj):
        raise RuntimeError("missing OBJ: " + obj)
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
    opts.static_mesh_import_data.auto_generate_collision = True
    opts.static_mesh_import_data.build_nanite = False
    task.options = opts
    at.import_asset_tasks([task])

    path = "%s/%s" % (DST_PATH, name)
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
        index = scan_materials()
        slot_map = resolve_materials(index)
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
