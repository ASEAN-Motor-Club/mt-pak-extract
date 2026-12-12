#!/usr/bin/env python3
"""Decimate an OBJ with Blender, preserving material assignment.

Used to separate "the mesh is too heavy" from "the mesh data is wrong": cooking the
same variant body at a fraction of its triangle count either loads or it doesn't.

    blender --background --python decimate_probe.py -- in.obj out.obj 0.22

Requires Blender 4.x (bpy.ops.wm.obj_import / obj_export).
"""
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
src, out, ratio = argv[0], argv[1], float(argv[2])

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.obj_import(filepath=src, forward_axis="NEGATIVE_Z", up_axis="Y")
objs = [o for o in bpy.data.objects if o.type == "MESH"]
print("imported objects:", [o.name for o in objs])

for o in objs:
    o.data.calc_loop_triangles()
print("triangles before:", sum(len(o.data.loop_triangles) for o in objs))

for o in objs:
    mod = o.modifiers.new("dec", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    mod.use_collapse_triangulate = True

for o in objs:
    bpy.context.view_layer.objects.active = o
    for mod in list(o.modifiers):
        bpy.ops.object.modifier_apply(modifier=mod.name)
    o.data.calc_loop_triangles()
print("triangles after:", sum(len(o.data.loop_triangles) for o in objs))

bpy.ops.wm.obj_export(
    filepath=out,
    export_materials=True,
    export_triangulated_mesh=True,
    export_uv=True,
    export_normals=True,
    apply_modifiers=True,
)
print("wrote", out)
