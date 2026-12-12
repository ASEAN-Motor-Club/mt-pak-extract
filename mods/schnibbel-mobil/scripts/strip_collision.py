#!/usr/bin/env python3
"""Strip simple collision from the variant body mesh.

Must run inside a FULL editor session:

    UnrealEditor <uproject> -nullrhi -unattended -nosplash \
        -ExecutePythonScript=strip_collision.py

Under `-run=pythonscript` (a commandlet) `unreal.get_editor_subsystem` returns None
and every call silently no-ops. That is what made the first two strip attempts look
successful while changing the package by two kilobytes.

Result on the Schnibbelmobil body: zero hulls before and after — the body never had
simple collision, so this script is a no-op there. It is kept because it is the
correct way to strip collision when a mesh actually has some.
"""
import unreal

MESH_PATH = "/Game/Cars/Models/Atlas/Schnibbel_Body"

mesh = unreal.load_asset(MESH_PATH)
subsystem = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
if subsystem is None:
    raise SystemExit("no editor subsystem - run this from a full editor session")

print("hulls before:", subsystem.get_simple_collision_count(mesh))
print("remove_collisions:", subsystem.remove_collisions(mesh))
print("hulls after:", subsystem.get_simple_collision_count(mesh))
unreal.EditorAssetLibrary.save_loaded_asset(mesh)
