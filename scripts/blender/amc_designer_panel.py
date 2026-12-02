"""
AMC Building Designer — Blender 3D Viewport N-Panel (press N -> 'AMC Designer').
Auto-registers when AMC_BuildingDesigner.blend is opened.
"""

import json
import math
from pathlib import Path

import bpy
from mathutils import Vector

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


def _collect_props():
    col = bpy.data.collections.get("PROPS")
    cands = list(col.all_objects) if (col and len(col.all_objects) > 0) else list(bpy.context.scene.objects)
    out = []
    for o in cands:
        if o.type != "MESH":
            continue
        if o.get("amc_is_guide") or o.name.startswith("_Guide"):
            continue
        if any(c.name.startswith("_GUIDES") for c in o.users_collection):
            continue
        out.append(o)
    return sorted(out, key=lambda o: o.name)


def _update_plot_class(self, context):
    vl = context.view_layer
    g25 = vl.layer_collection.children.get("_GUIDES_25x25")
    g45 = vl.layer_collection.children.get("_GUIDES_45x45")
    if g25:
        g25.exclude = self.plot_class != "25x25"
    if g45:
        g45.exclude = self.plot_class != "45x45"


class AMCDesignerProps(bpy.types.PropertyGroup):
    building_name: bpy.props.StringProperty(name="Building", default="AMC_Brickworks_T1")
    dp_name: bpy.props.StringProperty(name="DP Name", default="AMC_Brickworks_T1_DP")
    plot_class: bpy.props.EnumProperty(
        name="Plot Size",
        items=[
            ("25x25", "25x25m (30m plot)", "Compact class (FishSauce, Exchange)"),
            ("45x45", "45x45m (50m+ plot)", "Heavy industrial (Brickworks, Glassworks, Glasshouse)"),
        ],
        default="45x45",
        update=_update_plot_class,
    )
    layout_json: bpy.props.StringProperty(
        name="Layout JSON",
        subtype="FILE_PATH",
        default="D:\\AMC_Designer\\layouts\\",
    )


class AMC_OT_SnapToFloor(bpy.types.Operator):
    bl_idname = "amc.snap_to_floor"
    bl_label = "Snap Selected to Floor (Z=0)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        count = 0
        for obj in context.selected_objects:
            if obj.type != "MESH":
                continue
            ue_path = obj.get("amc_ue_path", "")
            if ue_path.endswith("/SM_UnloadingBay_01"):
                obj.location.z = 0.0
                count += 1
                continue
            corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
            min_z = min(v.z for v in corners)
            obj.location.z -= min_z
            count += 1
        self.report({"INFO"}, f"Snapped {count} object(s) to Z=0")
        return {"FINISHED"}


class AMC_OT_MoveToPropsCollection(bpy.types.Operator):
    bl_idname = "amc.move_to_props"
    bl_label = "Move Selected to PROPS"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        col = bpy.data.collections.get("PROPS") or bpy.data.collections.new("PROPS")
        if col.name not in context.scene.collection.children:
            context.scene.collection.children.link(col)
        n = 0
        for obj in context.selected_objects:
            if obj.type != "MESH" or obj.get("amc_is_guide"):
                continue
            for c in list(obj.users_collection):
                c.objects.unlink(obj)
            col.objects.link(obj)
            n += 1
        self.report({"INFO"}, f"Moved {n} prop(s) into PROPS collection")
        return {"FINISHED"}


class AMC_OT_LoadLayout(bpy.types.Operator):
    bl_idname = "amc.load_layout"
    bl_label = "Load Tier Layout JSON"

    def execute(self, context):
        props = context.scene.amc_designer
        p = Path(bpy.path.abspath(props.layout_json))
        if not p.is_file():
            self.report({"ERROR"}, f"Pick a .json file first (not found: {p})")
            return {"CANCELLED"}
        data = json.loads(p.read_text(encoding="utf-8"))
        actor = data["cloned_actors"][0] if "cloned_actors" in data else data
        props.building_name = actor.get("new_name", p.stem)
        dp_info = actor.get("set_child_actor_class", {})
        if dp_info.get("asset") and dp_info["asset"] != "None":
            props.dp_name = dp_info["asset"]
        half = actor.get("layout", {}).get("footprint_half_cm", 2250)
        props.plot_class = "25x25" if half <= 1300 else "45x45"

        # Reuse import_amc_layout helper
        import importlib.util
        mod_path = Path("D:/AMC_Designer/import_amc_layout.py")
        if not mod_path.exists() and bpy.data.filepath:
            mod_path = Path(bpy.data.filepath).resolve().parent / "import_amc_layout.py"
        spec = importlib.util.spec_from_file_location("import_amc_layout", str(mod_path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        col = bpy.data.collections.get("PROPS") or bpy.data.collections.new("PROPS")
        if col.name not in context.scene.collection.children:
            context.scene.collection.children.link(col)
        for o in list(col.objects):
            bpy.data.objects.remove(o, do_unlink=True)

        lib_path = mod_path.parent / "AMC_PropLibrary.blend"
        lib_index = mod.load_library_index(lib_path)
        mesh_map = {m["export_name"]: (m["package"], m["asset"]) for m in actor.get("set_static_meshes", [])}
        placed = placeholders = 0
        for exp in actor.get("exports", []):
            ename = exp.get("export_name", "")
            if not (ename.startswith("Prop_") and ename.endswith("_GEN_VARIABLE")):
                continue
            mesh_path, mesh_name = mesh_map.get(ename, (None, None))
            pos, rot, scl = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [1.0, 1.0, 1.0]
            for pt in exp.get("patches", []):
                if pt.get("path") == "RelativeLocation":
                    pos = pt.get("value", pos)
                elif pt.get("path") == "RelativeRotation":
                    rot = pt.get("value", rot)
                elif pt.get("path") == "RelativeScale3D":
                    scl = pt.get("value", scl)
            if not mesh_path:
                continue
            loc, erot, eslc = mod.ue_to_bl_transform(pos, rot, scl)
            src_name = lib_index.get(mesh_path)
            if src_name and src_name in bpy.data.objects:
                src = bpy.data.objects[src_name]
                obj = src.copy()
                obj.data = src.data
            else:
                bpy.ops.mesh.primitive_cube_add(size=1.5)
                obj = context.active_object
                obj.display_type = "WIRE"
                placeholders += 1
            obj.name = f"{ename[:7]}_{mesh_name}"
            obj.location = loc
            obj.rotation_euler = erot
            obj.scale = eslc
            obj["amc_ue_path"] = mesh_path
            for c in list(obj.users_collection):
                c.objects.unlink(obj)
            col.objects.link(obj)
            placed += 1

        self.report({"INFO"}, f"Loaded {props.building_name}: {placed} props ({placeholders} placeholders)")
        return {"FINISHED"}


class AMC_OT_ExportLayout(bpy.types.Operator):
    bl_idname = "amc.export_layout"
    bl_label = "Export Layout JSON"

    def execute(self, context):
        props = context.scene.amc_designer
        spec = PLOT_SPECS[props.plot_class]
        objs = _collect_props()
        warnings = []
        items = []
        if len(objs) > 64:
            warnings.append(f"TOO MANY PROPS ({len(objs)} > 64)")
        for obj in objs:
            ue_path = obj.get("amc_ue_path", "")
            if not ue_path:
                warnings.append(f"Missing amc_ue_path on {obj.name}")
                ue_path = f"/Game/UNKNOWN/{obj.name.split('.')[0]}"
            mname = ue_path.rsplit("/", 1)[-1]
            if mname in BANNED_MESHES:
                warnings.append(f"BANNED mesh {mname}")
            mat = obj.matrix_world
            loc, rot, scl = mat.to_translation(), mat.to_euler("XYZ"), mat.to_scale()
            ue_pos = [round(loc.x * 100.0, 2), round(-loc.y * 100.0, 2), round(loc.z * 100.0, 2)]
            ue_rot = [round(-math.degrees(rot.y), 2), round(-math.degrees(rot.z), 2), round(math.degrees(rot.x), 2)]
            ue_scl = [round(scl.x, 4), round(scl.y, 4), round(scl.z, 4)]
            if abs(ue_pos[0]) > spec["half_cm"] or abs(ue_pos[1]) > spec["half_cm"]:
                warnings.append(f"OOB: {obj.name} at {ue_pos[:2]}")
            items.append((ue_path, mname, ue_pos, ue_rot, ue_scl))

        exports = [
            {"export_name": "AreaBoudingBox", "patches": [
                {"path": "BoxExtent", "op": "set_vector", "value": spec["box_extent"]},
                {"path": "RelativeLocation", "op": "set_vector", "value": spec["box_center"]},
            ]},
            {"export_name": "InteractionLocator", "patches": [{"path": "RelativeLocation", "op": "set_vector", "value": spec["interact_pos"]}]},
            {"export_name": "MTInteractable_GEN_VARIABLE", "patches": [{"path": "RelativeLocation", "op": "set_vector", "value": spec["interact_pos"]}]},
            {"export_name": "DeliveryLocator", "patches": [{"path": "RelativeLocation", "op": "set_vector", "value": spec["upgrade_pos"]}]},
            {"export_name": "ChildActor_GEN_VARIABLE", "patches": [{"path": "RelativeLocation", "op": "set_vector", "value": spec["dp_pos"]}]},
        ]
        set_static_meshes = []
        clear_static_meshes = []
        for idx in range(64):
            slot = f"Prop_{idx:02d}_GEN_VARIABLE"
            if idx < len(items):
                ue_path, mname, ue_pos, ue_rot, ue_scl = items[idx]
                set_static_meshes.append({"export_name": slot, "package": ue_path, "asset": mname})
                patches = [
                    {"path": "RelativeLocation", "op": "set_vector", "value": ue_pos},
                    {"path": "RelativeRotation", "op": "set_rotator", "value": ue_rot},
                ]
                if ue_scl != [1.0, 1.0, 1.0]:
                    patches.append({"path": "RelativeScale3D", "op": "set_vector", "value": ue_scl})
                exports.append({"export_name": slot, "patches": patches})
            else:
                clear_static_meshes.append(slot)

        payload = {
            "new_name": props.building_name,
            "new_path": f"/Game/Objects/Housing/Building/{props.building_name}",
            "pak_dir": "MotorTown/Content/Objects/Housing/Building",
            "template_file": "mods/amc-pyramid/templates/AMC_FactoryBase.uasset",
            "old_name": "AMC_FactoryBase",
            "plot_class": props.plot_class,
            "prop_count": len(items),
            "warnings": warnings,
            "set_child_actor_class": (
                {"export_name": "ChildActor_GEN_VARIABLE", "package": f"/Game/Objects/Mission/Delivery/DeliveryPoint/{props.dp_name}", "asset": props.dp_name}
                if props.dp_name.strip()
                else {"export_name": "ChildActor_GEN_VARIABLE", "package": "None", "asset": "None"}
            ),
            "layout": {"footprint_half_cm": spec["half_cm"], "door": spec["dp_pos"], "upgrade_delivery": spec["upgrade_pos"], "interact": spec["interact_pos"]},
            "set_static_meshes": set_static_meshes,
            "clear_static_meshes": clear_static_meshes,
            "exports": exports,
        }
        base_dir = Path(bpy.data.filepath).resolve().parent if bpy.data.filepath else Path("D:/AMC_Designer")
        out_dir = base_dir / "exports"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{props.building_name}_layout.json"
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        if warnings:
            self.report({"WARNING"}, f"Exported {len(items)} props with {len(warnings)} warning(s) -> {out_path.name}")
        else:
            self.report({"INFO"}, f"Exported {len(items)} props (0 warnings) -> {out_path}")
        return {"FINISHED"}


class AMC_PT_DesignerPanel(bpy.types.Panel):
    bl_label = "AMC Building Designer"
    bl_idname = "AMC_PT_designer_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AMC Designer"

    def draw(self, context):
        layout = self.layout
        props = context.scene.amc_designer
        objs = _collect_props()

        box = layout.box()
        box.label(text=f"Props: {len(objs)} / 64", icon="ERROR" if len(objs) > 64 else "CHECKMARK")
        box.prop(props, "plot_class")
        box.prop(props, "building_name")
        box.prop(props, "dp_name")

        col = layout.column(align=True)
        col.operator("amc.snap_to_floor", icon="SNAP_ON")
        col.operator("amc.move_to_props", icon="OUTLINER_COLLECTION")

        layout.separator()
        box2 = layout.box()
        box2.label(text="Load / Export Tier Layout")
        box2.prop(props, "layout_json", text="")
        box2.operator("amc.load_layout", icon="IMPORT")
        box2.operator("amc.export_layout", icon="EXPORT")


CLASSES = (
    AMCDesignerProps,
    AMC_OT_SnapToFloor,
    AMC_OT_MoveToPropsCollection,
    AMC_OT_LoadLayout,
    AMC_OT_ExportLayout,
    AMC_PT_DesignerPanel,
)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.amc_designer = bpy.props.PointerProperty(type=AMCDesignerProps)


def unregister():
    del bpy.types.Scene.amc_designer
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
