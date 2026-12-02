"""
AMC Building Designer — Load an existing AMC_FactoryBase actor layout JSON into Blender
so you can inspect and hand-tweak every prop visually, then re-export with export_amc_layout.py.

Usage:
  - Inside Blender Scripting tab (with AMC_BuildingDesigner.blend open):
      Set JSON_PATH (and optionally ACTOR_NAME if loading building_entries.industry.json)
      and click Run Script (Alt+P).
  - Or CLI:
      blender AMC_BuildingDesigner.blend --python import_amc_layout.py -- \
          --json D:/AMC_Designer/AMC_Brickworks_T3_layout.json \
          --library D:/AMC_Designer/AMC_PropLibrary.blend

Props found in AMC_PropLibrary.blend (matched by `amc_ue_path`) are linked with their
real FModel meshes & textures; any mesh not yet exported from FModel appears as a
labeled wireframe placeholder cube tagged with its `amc_ue_path` so nothing is lost on re-export!
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy

# ==============================================================================
# QUICK SETTINGS (edit when running via Blender's Run Script button)
# ==============================================================================
JSON_PATH = "D:/AMC_Designer/AMC_Brickworks_T3_layout.json"
ACTOR_NAME = ""  # Optional: if JSON_PATH is building_entries.industry.json, pick actor new_name
LIBRARY_BLEND = "D:/AMC_Designer/AMC_PropLibrary.blend"
CLEAR_EXISTING_PROPS = True
# ==============================================================================


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    p = argparse.ArgumentParser()
    p.add_argument("--json", default=JSON_PATH)
    p.add_argument("--actor", default=ACTOR_NAME)
    p.add_argument("--library", default=LIBRARY_BLEND)
    p.add_argument("--keep-existing", action="store_true")
    return p.parse_args(argv)


def ue_to_bl_transform(pos_cm, rot_deg, scl):
    loc = (pos_cm[0] / 100.0, -pos_cm[1] / 100.0, pos_cm[2] / 100.0)
    # UE [Pitch, Yaw, Roll] -> Blender XYZ Euler (Roll, -Pitch, -Yaw)
    rot = (
        math.radians(rot_deg[2]),
        math.radians(-rot_deg[0]),
        math.radians(-rot_deg[1]),
    )
    return loc, rot, tuple(scl)


def load_library_index(lib_path: Path) -> dict[str, str]:
    """Map amc_ue_path -> object name inside AMC_PropLibrary.blend (or already in file)."""
    index = {}
    for o in bpy.data.objects:
        p = o.get("amc_ue_path")
        if p and o.type == "MESH":
            index[p] = o.name
    if lib_path.exists():
        with bpy.data.libraries.load(str(lib_path), link=False) as (data_from, data_to):
            data_to.objects = list(data_from.objects)
        for o in list(bpy.data.objects):
            p = o.get("amc_ue_path")
            if p and o.type == "MESH" and p not in index:
                index[p] = o.name
    return index


def extract_actor_dict(data: dict, actor_name: str) -> dict:
    if "cloned_actors" in data:
        actors = data["cloned_actors"]
        if actor_name:
            for a in actors:
                if a.get("new_name") == actor_name:
                    return a
            raise ValueError(f"Actor '{actor_name}' not found in cloned_actors")
        return actors[0]
    return data


def main():
    args = parse_args()
    data = json.loads(Path(args.json).read_text(encoding="utf-8"))
    actor = extract_actor_dict(data, args.actor)

    props_col = bpy.data.collections.get("PROPS")
    if props_col is None:
        props_col = bpy.data.collections.new("PROPS")
        bpy.context.scene.collection.children.link(props_col)

    if CLEAR_EXISTING_PROPS and not args.keep_existing:
        for o in list(props_col.objects):
            bpy.data.objects.remove(o, do_unlink=True)

    lib_index = load_library_index(Path(args.library))

    # Build mesh map from set_static_meshes (native AMC_FactoryBase schema)
    mesh_map = {}
    for m in actor.get("set_static_meshes", []):
        mesh_map[m["export_name"]] = (m["package"], m["asset"])

    placed = 0
    placeholders = 0
    for exp in actor.get("exports", []):
        ename = exp.get("export_name", "")
        if not (ename.startswith("Prop_") and ename.endswith("_GEN_VARIABLE")):
            continue
        mesh_path, mesh_name = mesh_map.get(ename, (None, None))
        pos = [0.0, 0.0, 0.0]
        rot = [0.0, 0.0, 0.0]
        scl = [1.0, 1.0, 1.0]
        for p in exp.get("patches", []):
            op = p.get("op")
            path = p.get("path")
            if path == "StaticMesh" and op == "set_import_ref":
                mesh_path = p.get("package_path")
                mesh_name = p.get("asset_name")
            elif path == "RelativeLocation":
                pos = p.get("value", pos)
            elif path == "RelativeRotation":
                rot = p.get("value", rot)
            elif path == "RelativeScale3D":
                scl = p.get("value", scl)
        if not mesh_path:
            continue

        loc, erot, eslc = ue_to_bl_transform(pos, rot, scl)
        src_name = lib_index.get(mesh_path)
        if src_name and src_name in bpy.data.objects:
            src = bpy.data.objects[src_name]
            obj = src.copy()
            obj.data = src.data
        else:
            bpy.ops.mesh.primitive_cube_add(size=1.5)
            obj = bpy.context.active_object
            obj.display_type = "WIRE"
            placeholders += 1

        obj.name = f"{ename[:7]}_{mesh_name}"
        obj.location = loc
        obj.rotation_euler = erot
        obj.scale = eslc
        obj["amc_ue_path"] = mesh_path
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        props_col.objects.link(obj)
        placed += 1

    print(f"[OK] Loaded {actor.get('new_name')} ({placed} props, {placeholders} placeholders for un-exported FModel meshes)")


if __name__ == "__main__":
    main()
