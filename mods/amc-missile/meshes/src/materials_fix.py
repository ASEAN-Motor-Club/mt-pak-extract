"""UE 5.5 editor script — bind all AMC missile material slots to real MICs.

Run inside the C1 project on the Windows cook host:
  UnrealEditor-Cmd.exe D:\\UEProjects\\C1\\C1.uproject -run=pythonscript \
      -script="D:\\AMC_Missile_Cook\\stage\\materials_fix.py" -unattended -nop4 -nosplash -nullrhi

Creates 10 MaterialInstanceConstants under /Game/AMC/Missile/Materials parented to a
real Material found anywhere in the AssetRegistry, colours them where the base exposes
parameters, rebinds every M_AMC_* slot on the 7 meshes, and writes material_report.json.
"""

import json
import os
import traceback

import unreal

REPORT = "D:/AMC_Missile_Cook/material_report.json"
LOG = "D:/AMC_Missile_Cook/materials_fix.log"
DST_PATH = "/Game/AMC/Missile"
MAT_DIR = DST_PATH + "/Materials"
MAP_PATH = DST_PATH + "/CookMap"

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

# name -> (linear RGB, roughness, metallic). Glass is left to its existing parent.
LOOKS = {
    "M_AMC_Concrete":     ((0.55, 0.55, 0.52), 0.85, 0.0),
    "M_AMC_Steel":        ((0.44, 0.46, 0.48), 0.45, 0.9),
    "M_AMC_PaintWhite":   ((0.88, 0.88, 0.86), 0.60, 0.0),
    "M_AMC_HazardYellow": ((0.85, 0.66, 0.05), 0.55, 0.0),
    "M_AMC_HazardBlack":  ((0.05, 0.05, 0.05), 0.60, 0.0),
    "M_AMC_MissileShell": ((0.91, 0.91, 0.89), 0.50, 0.1),
    "M_AMC_MissileCourse": ((0.18, 0.19, 0.21), 0.55, 0.5),
    "M_AMC_Glass":        (None, None, None),
    "M_AMC_Rust":         ((0.42, 0.23, 0.13), 0.80, 0.3),
    "M_AMC_Gravel":       ((0.38, 0.36, 0.32), 0.95, 0.0),
}

GLASS_PARENT = "/Game/Env/Materials/MI_FishingVil_Glass_01"

at = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary
reg = unreal.AssetRegistryHelpers.get_asset_registry()

_log_fh = open(LOG, "w")


def log(msg):
    line = str(msg)
    print(line)
    _log_fh.write(line + "\n")
    _log_fh.flush()


def get_assets_by_class(cls):
    """Return AssetData list for an Engine class, with a legacy fallback."""
    try:
        return list(reg.get_assets_by_class(
            unreal.TopLevelAssetPath("/Script/Engine", cls), True))
    except Exception as exc:  # noqa: BLE001
        log("TopLevelAssetPath query failed for %s: %s -- retrying by name" % (cls, exc))
        try:
            return list(reg.get_assets_by_class(cls, True))
        except Exception as exc2:  # noqa: BLE001
            log("legacy query also failed for %s: %s" % (cls, exc2))
            return []


def param_names(fn_name, obj):
    fn = getattr(mel, fn_name, None)
    if fn is None:
        return []
    try:
        return [str(n) for n in fn(obj)]
    except Exception as exc:  # noqa: BLE001
        log("%s(%s) failed: %s" % (fn_name, obj, exc))
        return []


def base_score(pkg):
    name = pkg.split("/")[-1].lower()
    score = 0
    if "master" in name:
        score += 100
    if "base" in name:
        score += 80
    if "opaque" in name:
        score += 70
    if name.startswith("m_default"):
        score += 60
    if pkg.startswith("/Game/"):
        score += 10
    # Glass/translucent/unlit families make poor opaque bases.
    for bad in ("glass", "translucent", "emissive", "water"):
        if bad in name:
            score -= 50
    return score


COLOR_KEYS = ("basecolor", "color", "colour", "diffuse", "albedo")


def param_score(vecs, scalars):
    """Prefer a base with an actual colour parameter and PBR scalars."""
    vlow = [v.lower() for v in vecs]
    sset = set(s.lower() for s in scalars)
    score = 0
    for i, v in enumerate(vlow):
        if any(k in v for k in COLOR_KEYS) and "emissive" not in v:
            score += 400 - i
            break
    if "roughness" in sset or "metallic" in sset:
        score += 50
    if vecs and all("emissive" in v for v in vlow):
        score -= 100
    return score


def choose_base(material_paths):
    """Pick a real Material with a usable colour parameter if one exists."""
    ranked = sorted(material_paths, key=lambda p: (-base_score(p), p))
    best = None
    best_info = None
    best_rank = -10 ** 9
    for pkg in ranked:
        obj = eal.load_asset(pkg)
        if not obj:
            continue
        vecs = param_names("get_vector_parameter_names", obj)
        scalars = param_names("get_scalar_parameter_names", obj)
        rank = param_score(vecs, scalars) * 1000 + base_score(pkg)
        if vecs or scalars:
            log("CANDIDATE %s score=%d paramscore=%d vec=%s scalar=%s" %
                (pkg, base_score(pkg), param_score(vecs, scalars),
                 vecs[:6], scalars[:6]))
        if rank > best_rank:
            best, best_info, best_rank = pkg, (vecs, scalars), rank
        if param_score(vecs, scalars) >= 400 and base_score(pkg) >= 100:
            break
    if best is None:
        raise RuntimeError("no loadable base Material found")
    return best, best_info


def make_material(name, base, glass_parent):
    path = "%s/%s" % (MAT_DIR, name)
    if not eal.does_directory_exist(MAT_DIR):
        eal.make_directory(MAT_DIR)
    if eal.does_asset_exist(path):
        mic = eal.load_asset(path)
    else:
        factory = unreal.MaterialInstanceConstantFactoryNew()
        try:
            factory.set_editor_property("initial_parent", base)
        except Exception as exc:  # noqa: BLE001
            log("factory.initial_parent failed: %s" % exc)
        mic = at.create_asset(name, MAT_DIR, unreal.MaterialInstanceConstant, factory)
    if not mic:
        raise RuntimeError("create_asset failed: " + path)
    # Parent explicitly (idempotent); the glass MIC keeps its known-good parent.
    target = glass_parent if name == "M_AMC_Glass" else base
    try:
        if mic.get_editor_property("parent") != target:
            mic.set_editor_property("parent", target)
    except Exception as exc:  # noqa: BLE001
        log("parent set failed for %s: %s" % (name, exc))
    eal.save_asset(path, only_if_is_dirty=False)
    return path, mic


def colour(mic, name, vecs, scalars):
    rgb, rough, metal = LOOKS[name]
    if rgb is None:
        return "left as-is"
    applied = []
    chosen = None
    for pname in ("BaseColor", "Color", "Diffuse", "Albedo"):
        if pname in vecs:
            chosen = pname
            break
    if chosen is None:
        for pname in vecs:
            low = pname.lower()
            if any(k in low for k in COLOR_KEYS) and "emissive" not in low:
                chosen = pname
                break
    if chosen:
        try:
            val = unreal.LinearColor(rgb[0], rgb[1], rgb[2], 1.0)
            mel.set_material_instance_vector_parameter_value(mic, chosen, val)
            applied.append(chosen)
        except Exception as exc:  # noqa: BLE001
            log("vector set %s/%s failed: %s" % (name, chosen, exc))
    scalar_set = set(scalars)
    for pname, value in (("Roughness", rough), ("Metallic", metal)):
        if pname in scalar_set:
            try:
                mel.set_material_instance_scalar_parameter_value(mic, pname, value)
                applied.append(pname)
            except Exception as exc:  # noqa: BLE001
                log("scalar set %s/%s failed: %s" % (name, pname, exc))
    eal.save_asset(mic.get_path_name(), only_if_is_dirty=False)
    return ",".join(applied) if applied else "NO_COLOR_PARAMS"


def main():
    report = {
        "base_materials_used": [],
        "vector_params_found": [],
        "per_mesh_slot_bindings": {},
        "unbound_count": 0,
        "material_paths": {},
        "colouring": {},
        "errors": [],
    }
    try:
        # ---- 1. enumerate EVERY Material / MaterialInstanceConstant in the project ----
        all_materials = {}
        for cls in ("Material", "MaterialInstanceConstant"):
            assets = get_assets_by_class(cls)
            paths = sorted(str(a.package_name) for a in assets)
            all_materials[cls] = paths
            log("=== %s: %d assets ===" % (cls, len(paths)))
            for p in paths[:40]:
                log("  " + p)
            if len(paths) > 40:
                log("  ... %d more" % (len(paths) - 40))
        material_paths = [p for p in all_materials.get("Material", [])
                          if not p.startswith("/Engine/")]

        # ---- 2. create the 10 MICs ----
        base, (vecs, scalars) = choose_base(material_paths)
        log("BASE SELECTED: %s" % base)
        report["base_materials_used"] = [base]
        report["vector_params_found"] = vecs
        report["scalar_params_found"] = scalars
        glass_parent_obj = eal.load_asset(GLASS_PARENT)
        if not glass_parent_obj:
            log("WARNING: glass parent %s missing; using base" % GLASS_PARENT)
            glass_parent_obj = eal.load_asset(base)

        for name in LOOKS:
            try:
                path, mic = make_material(name, eal.load_asset(base), glass_parent_obj)
                report["material_paths"][name] = path
                report["colouring"][name] = colour(mic, name, vecs, scalars)
                log("MAT %s -> %s (%s)" % (name, path, report["colouring"][name]))
            except Exception as exc:  # noqa: BLE001
                report["errors"].append("MAT %s: %s" % (name, exc))
                log("MAT FAIL %s: %s" % (name, exc))

        # ---- 3. rebind every M_AMC_* slot on every mod mesh (keep MESHES in sync with import_missile_assets.py) ----
        bindings = {}
        for name in MESHES:
            mesh_path = "%s/%s" % (DST_PATH, name)
            mesh = eal.load_asset(mesh_path)
            if not mesh:
                report["errors"].append("MESH missing: " + mesh_path)
                continue
            slots = list(mesh.get_editor_property("static_materials"))
            per_mesh = {}
            for i in range(len(slots)):
                sname = str(slots[i].get_editor_property("material_slot_name"))
                if sname.startswith("M_AMC_"):
                    target = report["material_paths"].get(sname)
                    obj = eal.load_asset(target) if target else None
                    if obj is None:
                        report["unbound_count"] += 1
                        log("UNBOUND %s slot[%d] %s" % (name, i, sname))
                    slots[i].set_editor_property("material_interface", obj)
                    per_mesh[sname] = target if obj else None
                    log("BOUND %s slot[%d] %s -> %s" % (name, i, sname, target))
                else:
                    slots[i].set_editor_property("material_interface", None)
                    per_mesh[sname] = None
                    log("CLEARED unrelated %s slot[%d] %s" % (name, i, sname))
            # Assign the whole array back: iterating yields copies, so this is required.
            mesh.set_editor_property("static_materials", slots)
            eal.save_asset(mesh_path, only_if_is_dirty=False)
            bindings[name] = per_mesh

            check = eal.load_asset(mesh_path)
            for i, entry in enumerate(check.get_editor_property("static_materials")):
                sname = str(entry.get_editor_property("material_slot_name"))
                if sname.startswith("M_AMC_"):
                    mi = entry.get_editor_property("material_interface")
                    if mi is None:
                        log("VERIFY UNBOUND %s[%d] %s" % (name, i, sname))
        report["per_mesh_slot_bindings"] = bindings

        # ---- 4. re-save the cook map ----
        try:
            les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
            les.load_level(MAP_PATH)
            les.save_current_level()
            log("CookMap re-saved: " + MAP_PATH)
        except Exception as exc:  # noqa: BLE001
            log("LevelEditorSubsystem save failed (%s); trying save_asset" % exc)
            try:
                eal.save_asset(MAP_PATH, only_if_is_dirty=False)
                log("CookMap saved via save_asset")
            except Exception as exc2:  # noqa: BLE001
                report["errors"].append("CookMap save: %s" % exc2)
    except Exception:  # noqa: BLE001
        report["errors"].append(traceback.format_exc())
        log(traceback.format_exc())
    finally:
        with open(REPORT, "w") as fh:
            json.dump(report, fh, indent=2)
        log("report: " + REPORT)
        log("unbound_count=%d" % report["unbound_count"])
        log("DONE")
        _log_fh.flush()
        _log_fh.close()


main()
