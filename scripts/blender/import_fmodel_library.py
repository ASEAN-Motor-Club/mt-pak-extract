"""
AMC Building Designer — FModel glTF -> Blender Asset Library + Plot Templates.

Usage (inside Blender Scripting tab OR headless CLI):
    blender --background --python import_fmodel_library.py -- \
        --fmodel-dir "D:/FModel/Output/Exports/MotorTown/Content" \
        --out-dir "D:/AMC_Designer"

Outputs in --out-dir:
  1. AMC_PropLibrary.blend     — Asset Browser library with every exported FModel
                                 .gltf/.glb tagged with `amc_ue_path` ("/Game/...")
                                 and marked as a Blender Asset with previews.
  2. AMC_BuildingDesigner.blend — Clean starter workspace with 25x25m and 45x45m
                                 plot guides, DP drop zones, Upgrade DeliveryLocator,
                                 InteractionLocator, and an empty `PROPS` collection.
"""

import argparse
import math
import os
import sys
from pathlib import Path

import bpy


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    p = argparse.ArgumentParser()
    p.add_argument(
        "--fmodel-dir",
        default=os.environ.get("AMC_FMODEL_DIR", ""),
        help="Path to FModel Exports/MotorTown/Content directory (optional; skips library build if omitted)",
    )
    p.add_argument(
        "--out-dir",
        default=str(Path(__file__).resolve().parent),
        help="Directory to write AMC_BuildingDesigner.blend and AMC_PropLibrary.blend",
    )
    p.add_argument(
        "--max-assets",
        type=int,
        default=0,
        help="Optional cap on number of glTF files to import (0 = all)",
    )
    return p.parse_args(argv)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_material(name: str, rgba: tuple[float, float, float, float]):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.8
        if "Alpha" in bsdf.inputs and rgba[3] < 1.0:
            bsdf.inputs["Alpha"].default_value = rgba[3]
    mat.diffuse_color = rgba
    return mat


def ue_to_bl_pos(ue_x_cm: float, ue_y_cm: float, ue_z_cm: float):
    """UE left-handed Z-up (cm) -> Blender right-handed Z-up (m)."""
    return (ue_x_cm / 100.0, -ue_y_cm / 100.0, ue_z_cm / 100.0)


def add_guide_box(
    col,
    name: str,
    ue_pos_cm: tuple[float, float, float],
    size_m: tuple[float, float, float],
    mat,
    wire: bool = False,
):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=ue_to_bl_pos(*ue_pos_cm))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = size_m
    obj.data.materials.append(mat)
    if wire:
        obj.display_type = "WIRE"
    obj.hide_render = True
    obj["amc_is_guide"] = True
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)
    return obj


def build_plot_guides(col, label: str, half_m: float, plot_m: float, dp_y_cm: float, upg_x_cm: float, inter_xy_cm: tuple[float, float]):
    m_floor = make_material(f"AMC_Guide_Floor_{label}", (0.14, 0.28, 0.16, 1.0) if half_m <= 13 else (0.15, 0.20, 0.30, 1.0))
    m_plot = make_material(f"AMC_Guide_Plot_{label}", (0.35, 0.35, 0.35, 1.0))
    m_dp = make_material("AMC_Guide_DP_Operational", (0.95, 0.78, 0.10, 0.45))
    m_upg = make_material("AMC_Guide_DP_Upgrade", (0.95, 0.42, 0.10, 0.45))
    m_int = make_material("AMC_Guide_Interact", (0.10, 0.85, 0.95, 0.65))

    # Active building footprint (Z = -0.02m slab so Z=0 is clean ground)
    add_guide_box(col, f"Floor_{label}_{int(half_m*2)}x{int(half_m*2)}m", (0, 0, -2), (half_m * 2, half_m * 2, 0.04), m_floor)
    # Outer plot reference border (wireframe)
    add_guide_box(col, f"PlotBorder_{label}_{int(plot_m)}x{int(plot_m)}m", (0, 0, 50), (plot_m, plot_m, 1.0), m_plot, wire=True)
    # Operational DP zone (yellow, 6m x 4m x 2m)
    add_guide_box(col, f"DP_Operational_{label}", (0, dp_y_cm, 100), (6.0, 4.0, 2.0), m_dp)
    # Upgrade Construction DeliveryLocator zone (orange, 5m x 4m x 2m)
    add_guide_box(col, f"DP_Upgrade_{label}", (upg_x_cm, dp_y_cm, 100), (5.0, 4.0, 2.0), m_upg)
    # InteractionLocator / MTInteractable kiosk (cyan, 1.5m x 1.5m x 2m)
    add_guide_box(col, f"Interact_{label}", (inter_xy_cm[0], inter_xy_cm[1], 100), (1.5, 1.5, 2.0), m_int)


def create_designer_template(out_dir: Path):
    clear_scene()
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene["amc_plot_class"] = "45x45"  # switch to "25x25" for compact plots

    # Collections
    props_col = bpy.data.collections.new("PROPS")
    scene.collection.children.link(props_col)

    g25 = bpy.data.collections.new("_GUIDES_25x25")
    scene.collection.children.link(g25)
    build_plot_guides(g25, "25x25", half_m=12.5, plot_m=30.0, dp_y_cm=-1350, upg_x_cm=-700, inter_xy_cm=(650, -1150))
    # Hide 25x25 by default; user toggles whichever plot class they are designing
    layer_g25 = scene.view_layers[0].layer_collection.children.get("_GUIDES_25x25")
    if layer_g25:
        layer_g25.exclude = True

    g45 = bpy.data.collections.new("_GUIDES_45x45")
    scene.collection.children.link(g45)
    build_plot_guides(g45, "45x45", half_m=22.5, plot_m=50.0, dp_y_cm=-2300, upg_x_cm=-850, inter_xy_cm=(950, -2050))

    # Add a sun light so textured props look clear in Material Preview / Solid
    bpy.ops.object.light_add(type="SUN", location=(20, -20, 40))
    sun = bpy.context.active_object
    sun.name = "_Guide_Sun"
    sun.rotation_euler = (math.radians(45), 0, math.radians(30))
    sun["amc_is_guide"] = True

    # Embed export_amc_layout.py and auto-registering amc_designer_panel.py (N-panel UI)
    export_script = Path(__file__).resolve().parent / "export_amc_layout.py"
    if export_script.exists():
        txt = bpy.data.texts.load(str(export_script))
        txt.name = "export_amc_layout.py"
    panel_script = Path(__file__).resolve().parent / "amc_designer_panel.py"
    if panel_script.exists():
        ptxt = bpy.data.texts.load(str(panel_script))
        ptxt.name = "amc_designer_panel.py"
        ptxt.use_module = True  # Auto-runs on .blend open to show 'AMC Designer' N-panel!

    out_blend = out_dir / "AMC_BuildingDesigner.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    print(f"[OK] Saved designer template: {out_blend}")


def derive_ue_path(gltf_path: Path, content_root: Path) -> str:
    rel = gltf_path.relative_to(content_root).with_suffix("")
    return "/Game/" + rel.as_posix()


def build_prop_library(fmodel_dir: Path, out_dir: Path, max_assets: int = 0):
    if not fmodel_dir.exists():
        print(f"[WARN] FModel dir not found: {fmodel_dir} (skipping library build)")
        return

    # Auto-descend if user pointed at Exports/ or Exports/MotorTown/
    content_root = fmodel_dir
    for suffix in ("MotorTown/Content", "Content"):
        cand = fmodel_dir / suffix
        if cand.is_dir():
            content_root = cand
            break

    files = sorted(list(content_root.rglob("*.gltf")) + list(content_root.rglob("*.glb")))
    if max_assets > 0:
        files = files[:max_assets]
    print(f"[INFO] Found {len(files)} glTF/glb files under {content_root}")
    if not files:
        return

    clear_scene()
    lib_col = bpy.data.collections.new("AMC_PropLibrary")
    bpy.context.scene.collection.children.link(lib_col)

    imported = 0
    failed = 0
    for idx, fpath in enumerate(files):
        ue_path = derive_ue_path(fpath, content_root)
        mesh_name = fpath.stem
        before = set(bpy.data.objects)
        try:
            bpy.ops.import_scene.gltf(filepath=str(fpath))
        except Exception as e:
            failed += 1
            print(f"  [SKIP] {ue_path}: {e}")
            continue

        new_objs = [o for o in bpy.data.objects if o not in before]
        mesh_objs = [o for o in new_objs if o.type == "MESH"]
        if not mesh_objs:
            for o in new_objs:
                bpy.data.objects.remove(o, do_unlink=True)
            continue

        # Join multi-mesh glTF imports into one clean asset preserving world origin (0,0,0)
        bpy.ops.object.select_all(action="DESELECT")
        for o in mesh_objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = mesh_objs[0]
        if len(mesh_objs) > 1:
            bpy.ops.object.join()
        obj = bpy.context.active_object

        # Remove leftover empty parent nodes from glTF
        for o in new_objs:
            if o != obj and o.name in bpy.data.objects:
                bpy.data.objects.remove(o, do_unlink=True)

        # Clear parent & bake glTF root transform while keeping UE pivot at (0,0,0)
        obj.parent = None
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        obj.location = (0.0, 0.0, 0.0)
        obj.name = mesh_name
        obj["amc_ue_path"] = ue_path

        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        lib_col.objects.link(obj)

        obj.asset_mark()
        if obj.asset_data:
            obj.asset_data.description = ue_path
            obj.asset_data.tags.new(ue_path.split("/")[2] if len(ue_path.split("/")) > 2 else "AMC")
        imported += 1
        if imported % 25 == 0:
            print(f"  ... imported {imported}/{len(files)}")

    out_lib = out_dir / "AMC_PropLibrary.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(out_lib))
    print(f"[OK] Saved Asset Library: {out_lib} ({imported} props, {failed} skipped)")


def main():
    args = parse_args()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    create_designer_template(out_dir)
    if args.fmodel_dir:
        build_prop_library(Path(args.fmodel_dir).resolve(), out_dir, max_assets=args.max_assets)


if __name__ == "__main__":
    main()
