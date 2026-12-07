#!/usr/bin/env python3
"""Build custom constructible building mod PAKs (client + server) for Motor Town."""

import argparse
import glob
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from material_validation import material_errors
from uassettool_client import get_server
from create_cargopack import check_dp_name_gate, expected_name_patches
from dp_gates import (
    check_actor_child_actor_gate,
    check_building_rotation_gate,
    check_dp_guid_gate,
    check_dp_passive_supplies_gate,
    check_dp_storage_demand_gate,
    dp_cdo_guid,
    validate_building_dp_configs,
)


# Local actor templates (`template_file`) are resolved relative to the repo root.
REPO_ROOT = Path(__file__).resolve().parent.parent

# Measured per-mesh bounds (ExtendedBounds, cm) for every shipped static mesh.
# Generated from the mt-mesh-catalog index so the envelope gate has no runtime
# dependency on the 830 MB pak cache: scripts/gen_mesh_envelope_bounds.py.
MESH_BOUNDS_PATH = REPO_ROOT / "data" / "mesh_envelope_bounds.json"

# Clear apron between the loading content and the delivery-point marker.
APRON_MIN_CM = 300.0   # a truck must be able to pull up between content and DP
APRON_MAX_CM = 600.0   # further than this and the DP parks in the next field,
                       # stretching the actor's occupied footprint past the plot
ENVELOPE_TOLERANCE_CM = 5.0


def find_gcc_lib() -> str:
    hits = sorted(glob.glob("/nix/store/*-gcc-*-lib/lib"))
    return hits[0] if hits else ""


class SharedBuildCache:
    """Cache work that is identical for the CLIENT and SERVER build flavors.

    Actors backed by a local ``template_file`` and local ``SM_`` mesh dump
    validation never read the flavor-specific game PAK, so their outputs are
    byte-identical. Build/validate them once and copy into both stages.
    """

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.actors: dict[str, dict[str, Path]] = {}
        self.mesh_dumps: dict[tuple[str, int, int], str] = {}


def run_uassettool(uassettool_dll: Path, args: list[str]) -> str:
    """Run one UAssetTool command through a persistent --serve worker.

    One worker per DLL is reused for the whole build; mappings are loaded once.
    Error detection (including UAssetTool's "exit 0 with Error: on stdout"
    behaviour) lives in uassettool_client.UAssetToolServer.
    """
    return get_server(uassettool_dll).run(args)


def run_rust_tool(cmd: list[str], cwd: Path) -> str:
    env = os.environ.copy()
    gcc_lib = find_gcc_lib()
    if gcc_lib:
        env["LD_LIBRARY_PATH"] = gcc_lib + (
            f":{env['LD_LIBRARY_PATH']}" if env.get("LD_LIBRARY_PATH") else ""
        )
    res = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"Command failed ({res.returncode}): {' '.join(cmd)}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res.stdout


def extract_assets(
    pak_path: Path,
    env_file: Path,
    mt_pak_extract: Path,
    asset_paths: list[str],
    work_dir: Path,
) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    link_pak = work_dir / "MotorTown-Windows.pak"
    if link_pak.exists() or link_pak.is_symlink():
        link_pak.unlink()
    link_pak.symlink_to(pak_path)
    shutil.copy2(env_file, work_dir / ".env")
    cfg_path = work_dir / "extract_cfg.json"
    cfg_path.write_text(json.dumps({"assets": asset_paths}, indent=2))
    run_rust_tool([str(mt_pak_extract), "--config", str(cfg_path)], cwd=work_dir)
    return work_dir / "out"


def build_add_rows_config(
    entries: list[dict], output_filename: str, template_row: str
) -> dict:
    rows = []
    for entry in entries:
        rows.append(
            {
                "row_name": entry["row_name"],
                "patches": entry["patches"],
            }
        )
    return {
        "output_filename": output_filename,
        "template_row_match": {"RowName": template_row},
        "rows": rows,
    }


def build_flavor(
    flavor: str,
    pak_path: Path,
    cfg: dict,
    mesh_dir: Path | None,
    env_file: Path,
    mt_pak_extract: Path,
    mod_pack: Path,
    uassettool_dll: Path,
    out_pak: Path,
    work_root: Path,
    dtf_pak: Path | None = None,
    mod_explore: Path | None = None,
    shared: SharedBuildCache | None = None,
) -> Path:
    flavor_dir = work_root / flavor.lower()
    extract_dir = flavor_dir / "extract"
    stage_dir = flavor_dir / "stage"
    stage_dir.mkdir(parents=True, exist_ok=True)

    # Group building and item rows by target table
    tables: dict[str, list[dict]] = {}
    for entry in cfg.get("buildings", []) + cfg.get("items", []):
        tables.setdefault(entry["target_table"], []).append(entry)

    # Optional: ship our rows in NEW standalone child tables (a clone of the
    # vanilla child table with only our rows) instead of patching the vanilla
    # child table wholesale. Keyed by the *vanilla* target_table path, because
    # that is the template we clone from.
    standalone_tables = cfg.get("standalone_tables", {})
    # Do NOT ship patched parent composites by default: under the DataTable
    # Framework those paths are owned by another mod. The test flavor opts in
    # with "skip_parent_composite": false in its config.
    skip_parent_composite = cfg.get("skip_parent_composite", True)
    parent_composites = cfg.get("parent_composites", {})

    # Collect all assets to extract (tables + parent composites when enabled +
    # pak-backed actor templates + DP templates).
    # An actor with `template_file` supplies its own cooked .uasset/.uexp pair and is never
    # looked up in the game pak.
    cloned_actors = cfg.get("cloned_actors", [])
    delivery_points = cfg.get("delivery_points", [])
    extract_list = sorted(
        set(tables.keys())
        | {
            a["template_asset"]
            for a in cloned_actors
            if not a.get("template_file") and a.get("template_asset")
        }
        | {dp["template_asset"] for dp in delivery_points}
        | (
            {"MotorTown/Content/Objects/Mission/Delivery/DeliveryPoint/Factory_Toy"}
            if any(dp.get("storage") or dp.get("sinks") for dp in delivery_points)
            else set()
        )
        | (set(parent_composites.keys()) if not skip_parent_composite else set())
    )

    extracted_out = extract_dir / "out"
    if extract_list:
        extracted_out = extract_assets(
            pak_path=pak_path,
            env_file=env_file,
            mt_pak_extract=mt_pak_extract,
            asset_paths=extract_list,
            work_dir=extract_dir,
        )
    else:
        extracted_out.mkdir(parents=True, exist_ok=True)

    for table_path, entries in tables.items():
        asset_name = Path(table_path).name
        rel_dir = Path(table_path).parent
        template_uasset = extracted_out / f"{asset_name}.uasset"
        if not template_uasset.exists():
            raise FileNotFoundError(f"Extracted template missing: {template_uasset}")

        # Group entries by template_row and chain passes if multiple templates are used
        by_template: dict[str, list[dict]] = {}
        for entry in entries:
            by_template.setdefault(entry["template_row"], []).append(entry)

        out_name = asset_name
        stage_rel = rel_dir
        current_in = template_uasset
        standalone = table_path in standalone_tables
        if standalone:
            spec = standalone_tables[table_path]
            out_name = spec["new_name"]
            # Clone the vanilla child table: keeps its RowStruct, property
            # schema and import table; then rename to our own asset path.
            clone_dir = flavor_dir / f"child_clone_{out_name}"
            clone_dir.mkdir(parents=True, exist_ok=True)
            clone_cfg = flavor_dir / f"child_clone_{out_name}.json"
            clone_cfg.write_text(
                json.dumps(
                    {
                        "assets": [
                            {
                                "new_name": out_name,
                                "old_name": asset_name,
                                "new_path": spec["new_path"],
                                "rename_exports": True,
                                "rename_imports": True,
                            }
                        ]
                    },
                    indent=2,
                )
            )
            out = run_uassettool(
                uassettool_dll,
                ["--clone-asset", str(clone_cfg), str(template_uasset), str(clone_dir)],
            )
            print(f"[{flavor}] Cloned child table {asset_name} -> {out_name}:\n{out.strip()}")
            current_in = clone_dir / out_name / f"{out_name}.uasset"
            if not current_in.exists():
                raise FileNotFoundError(f"Cloned child table missing: {current_in}")
            game_rel = spec["new_path"].lstrip("/")
            if game_rel.startswith("Game/"):
                game_rel = game_rel[len("Game/") :]
            stage_rel = spec.get("pak_dir") or str(Path("MotorTown/Content") / Path(game_rel).parent)

        target_stage_dir = stage_dir / stage_rel
        target_stage_dir.mkdir(parents=True, exist_ok=True)
        for idx, (tpl_row, tpl_entries) in enumerate(by_template.items()):
            step_cfg = flavor_dir / f"add_{out_name}_{idx}.json"
            row_cfg = build_add_rows_config(tpl_entries, out_name, tpl_row)
            if standalone and idx == len(by_template) - 1:
                # Drop every vanilla row from the cloned table; only our rows
                # survive, with the vanilla RowStruct/properties intact.
                row_cfg["keep_only_rows"] = [e["row_name"] for e in entries]
            step_cfg.write_text(json.dumps(row_cfg, indent=2))
            step_out_dir = (
                target_stage_dir
                if idx == len(by_template) - 1
                else flavor_dir / f"inter_{out_name}_{idx}"
            )
            step_out_dir.mkdir(parents=True, exist_ok=True)
            out = run_uassettool(
                uassettool_dll,
                [
                    "--add-rows",
                    str(step_cfg),
                    str(current_in),
                    str(step_out_dir),
                ],
            )
            print(f"[{flavor}] Patched {out_name} (template={tpl_row}):\n{out.strip()}")
            current_in = step_out_dir / f"{out_name}.uasset"

    # Optional: patch parent CompositeDataTables to append our new child tables
    # to ParentTables (create_cargopack.py step-2c pattern). When --dtf-pak is
    # supplied, extract parent composites from DataTable Framework first so all
    # third-party DTF child tables are preserved alongside ours.
    if not skip_parent_composite:
        dtf_extract_dir = None
        if dtf_pak and mod_explore and parent_composites:
            dtf_extract_dir = flavor_dir / "dtf_extract"
            dtf_extract_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [str(mod_explore), str(dtf_pak), "--extract-all", "."],
                cwd=str(dtf_extract_dir),
                check=True,
                capture_output=True,
                text=True,
            )
        for parent_path, parent_spec in parent_composites.items():
            parent_name = Path(parent_path).name
            parent_uasset = None
            if dtf_extract_dir is not None:
                cand = dtf_extract_dir / "mod_out" / f"{parent_path}.uasset"
                if not cand.exists():
                    cand = dtf_extract_dir / f"{parent_path}.uasset"
                if cand.exists():
                    parent_uasset = cand
                    print(f"[{flavor}] Using DTF parent composite: {parent_uasset}")
            if parent_uasset is None:
                parent_uasset = extracted_out / f"{parent_name}.uasset"
            if not parent_uasset.exists():
                raise FileNotFoundError(f"Extracted parent composite missing: {parent_uasset}")
            patches = [
                {
                    "path": "ParentTables",
                    "op": "append_import_to_array",
                    "class_package": "/Script/Engine",
                    "class_name": "DataTable",
                    "package_path": child["new_path"],
                    "asset_name": child["new_name"],
                }
                for child in parent_spec["children"]
            ]
            parent_cfg = flavor_dir / f"parent_{parent_name}.json"
            parent_cfg.write_text(json.dumps({"patches": patches}, indent=2))
            parent_stage = stage_dir / Path(parent_path).parent
            parent_stage.mkdir(parents=True, exist_ok=True)
            out = run_uassettool(
                uassettool_dll,
                ["--patch-export-props", str(parent_cfg), str(parent_uasset), str(parent_stage)],
            )
            print(f"[{flavor}] Patched parent composite {parent_name}:\n{out.strip()}")

    # Clone and patch Blueprint actors
    for idx, actor in enumerate(cloned_actors):
        if actor.get("template_file"):
            # Local cooked template: resolves relative to the repo root (or absolute).
            tpl_uasset = Path(actor["template_file"])
            if not tpl_uasset.is_absolute():
                tpl_uasset = REPO_ROOT / tpl_uasset
            tpl_name = tpl_uasset.stem
            if not tpl_uasset.with_suffix(".uexp").exists():
                raise FileNotFoundError(f"Actor template .uexp missing: {tpl_uasset.with_suffix('.uexp')}")
        else:
            # Existing path: extract the pak-backed `template_asset` as before.
            tpl_name = Path(actor["template_asset"]).name
            tpl_uasset = extracted_out / f"{tpl_name}.uasset"
        if not tpl_uasset.exists():
            raise FileNotFoundError(f"Actor template missing: {tpl_uasset}")

        clone_cfg = flavor_dir / f"clone_actor_{idx}.json"
        clone_cfg.write_text(
            json.dumps(
                {
                    "new_name": actor["new_name"],
                    "new_path": actor["new_path"],
                    "old_name": actor.get("old_name", tpl_name),
                    "rename_exports": True,
                    "rename_imports": False,
                },
                indent=2,
            )
        )
        clone_out_dir = flavor_dir / f"cloned_actor_{idx}"
        clone_out_dir.mkdir(parents=True, exist_ok=True)
        out = run_uassettool(
            uassettool_dll,
            ["--clone-asset", str(clone_cfg), str(tpl_uasset), str(clone_out_dir)],
        )
        print(f"[{flavor}] Cloned {actor['new_name']}:\n{out.strip()}")

        cloned_uasset = clone_out_dir / actor["new_name"] / f"{actor['new_name']}.uasset"
        dst_dir = stage_dir / actor["pak_dir"]
        dst_dir.mkdir(parents=True, exist_ok=True)

        # A locally templated actor is flavor-independent: the CLIENT and
        # SERVER passes read the same .uasset/.uexp and apply the same config.
        # The first pass builds/validates it; the second copies the result.
        shared_key = None
        if shared is not None and actor.get("template_file"):
            shared_key = json.dumps(
                [idx, actor, str(uassettool_dll)], sort_keys=True
            )
            cached = shared.actors.get(shared_key)
            if cached is not None:
                for ext, src in cached.items():
                    shutil.copy2(src, dst_dir / f"{actor['new_name']}{ext}")
                print(f"[{flavor}] Reused shared actor {actor['new_name']}")
                continue

        if actor.get("exports"):
            patch_cfg = flavor_dir / f"patch_actor_{idx}.json"
            patch_cfg.write_text(
                json.dumps(
                    {
                        "output_filename": actor["new_name"],
                        "exports": actor["exports"],
                    },
                    indent=2,
                )
            )
            out2 = run_uassettool(
                uassettool_dll,
                [
                    "--patch-named-exports",
                    str(patch_cfg),
                    str(cloned_uasset),
                    str(dst_dir),
                ],
            )
            print(f"[{flavor}] Patched {actor['new_name']}:\n{out2.strip()}")
        else:
            for ext in (".uasset", ".uexp"):
                shutil.copy2(
                    cloned_uasset.with_suffix(ext),
                    dst_dir / f"{actor['new_name']}{ext}",
                )

        # `set_static_mesh` (single) and `set_static_meshes` (list) both bind meshes onto
        # components of the cloned actor. Binding here is what actually renders: the row's
        # Steps[i].StaticMeshes map only overwrites keys that already exist, so new props
        # added through the table silently vanish.
        ssm_list = []
        if actor.get("set_static_mesh"):
            ssm_list.append(actor["set_static_mesh"])
        ssm_list.extend(actor.get("set_static_meshes") or [])
        # Convenience: empty unused slots by export name only.
        for export_name in actor.get("clear_static_meshes") or []:
            ssm_list.append(
                {"export_name": export_name, "package": "None", "asset": "None"}
            )
        if ssm_list:
            # One --set-static-meshes call per actor: the C# tool opens the
            # asset once, applies all entries in order and writes it once.
            ops_path = flavor_dir / f"ssm_ops_{idx}.json"
            ops_path.write_text(json.dumps(ssm_list, indent=2))
            final_uasset = dst_dir / f"{actor['new_name']}.uasset"
            out = run_uassettool(
                uassettool_dll,
                ["--set-static-meshes", str(final_uasset), str(ops_path)],
            )
            for line in out.splitlines():
                if line.strip():
                    print(f"    {line}")

        if actor.get("set_child_actor_class"):
            sacs = actor["set_child_actor_class"]
            if isinstance(sacs, dict):
                sacs = [sacs]
            final_uasset = dst_dir / f"{actor['new_name']}.uasset"
            for sac in sacs:
                out = run_uassettool(
                    uassettool_dll,
                    [
                        "--set-child-actor-class",
                        str(final_uasset),
                        sac["package"],
                        sac["asset"],
                        sac.get("export_name", "ChildActor_GEN_VARIABLE"),
                    ],
                )
                for line in out.splitlines():
                    if line.strip():
                        print(f"    {line}")

        # DEPRECATED / BROKEN PATH — kept only so old configs fail loudly instead of silently.
        #
        # `add_child_actor_comp` synthesizes a MTServerSpawnedChildActorComponent export +
        # FObjectProperty + SCS_Node into a cooked Blueprint. UE 5.5's UClass::Serialize
        # rejects that: missing EDL deps crash FAsyncLoadingThread at boot, and refreshing
        # Mappings.Schemas afterwards only moves the failure to a misaligned CDO (build
        # boots, mesh missing, child actor alone renders).
        #
        # Use `set_child_actor_class` against a vanilla UE-cooked Blueprint that already
        # owns a ChildActorComponent — proven donor: ParkingSpace_Small.
        if actor.get("add_child_actor_comp"):
            print(
                "    WARNING: add_child_actor_comp is deprecated and produces a "
                "boot-crashing asset; use set_child_actor_class on a template that "
                "already has a ChildActorComponent (e.g. ParkingSpace_Small)."
            )
            cac = actor["add_child_actor_comp"]
            final_uasset = dst_dir / f"{actor['new_name']}.uasset"
            out = run_uassettool(
                uassettool_dll,
                [
                    "--add-child-actor-comp",
                    str(final_uasset),
                    str(cac.get("x", 0.0)),
                    str(cac.get("y", 0.0)),
                    str(cac.get("z", 0.0)),
                ],
            )
            for line in out.splitlines():
                if line.strip():
                    print(f"    {line}")

        uses_factory_base = (
            "AMC_FactoryBase" in str(actor.get("template_file", ""))
            or actor.get("old_name") == "AMC_FactoryBase"
        )
        expected_rotations = {}
        for exp_spec in actor.get("exports") or []:
            ename = exp_spec.get("export_name")
            for p_item in exp_spec.get("patches") or []:
                if p_item.get("op") == "set_rotator" and p_item.get("path") == "RelativeRotation" and ename:
                    expected_rotations[ename] = (
                        float(p_item["pitch"]),
                        float(p_item["yaw"]),
                        float(p_item["roll"]),
                    )
        if actor.get("set_child_actor_class") or uses_factory_base or expected_rotations:
            final_uasset = dst_dir / f"{actor['new_name']}.uasset"
            dump = run_uassettool(uassettool_dll, ["--dump", str(final_uasset)])
            warns = [l for l in dump.splitlines() if "WARNING:" in l]
            if warns:
                raise RuntimeError(
                    f"[{flavor}] Dump-gate failed for {actor['new_name']}: "
                    f"{len(warns)} UAssetTool warning(s): {warns[0]}"
                )
            gate_errs = check_actor_child_actor_gate(
                actor["new_name"], dump, actor.get("set_child_actor_class")
            )
            gate_errs.extend(
                check_building_rotation_gate(
                    actor["new_name"], dump, expected_rotations or None
                )
            )
            if gate_errs:
                raise RuntimeError(
                    f"[{flavor}] Dump-gate failed for {actor['new_name']}:\n  - "
                    + "\n  - ".join(gate_errs)
                )

        if shared_key and shared is not None:
            for ext in (".uasset", ".uexp"):
                src = dst_dir / f"{actor['new_name']}{ext}"
                if src.exists():
                    cached_path = shared.cache_dir / f"shared_actor_{idx}{ext}"
                    shutil.copy2(src, cached_path)
                    shared.actors.setdefault(shared_key, {})[ext] = cached_path

    # Clone and configure custom DeliveryPoint sink actors
    seen_dp_guids: dict[str, str] = {}
    for idx, dp in enumerate(delivery_points):
        tpl_name = Path(dp["template_asset"]).name
        tpl_uasset = extracted_out / f"{tpl_name}.uasset"
        if not tpl_uasset.exists():
            raise FileNotFoundError(f"Extracted delivery point template missing: {tpl_uasset}")

        clone_cfg = flavor_dir / f"clone_dp_{idx}.json"
        clone_cfg.write_text(
            json.dumps(
                {
                    "assets": [
                        {
                            "new_name": dp["new_name"],
                            "old_name": dp.get("old_name", tpl_name),
                            "new_path": dp["new_path"],
                            "rename_exports": True,
                            "rename_imports": True,
                            "patch_namemap_0": True,
                        }
                    ]
                },
                indent=2,
            )
        )
        clone_out_dir = flavor_dir / f"cloned_dp_{idx}"
        clone_out_dir.mkdir(parents=True, exist_ok=True)
        out = run_uassettool(
            uassettool_dll,
            ["--clone-asset", str(clone_cfg), str(tpl_uasset), str(clone_out_dir)],
        )
        print(f"[{flavor}] Cloned DP {dp['new_name']}:\n{out.strip()}")

        cloned_uasset = clone_out_dir / dp["new_name"] / f"{dp['new_name']}.uasset"
        dst_dir = stage_dir / dp["pak_dir"]
        dst_dir.mkdir(parents=True, exist_ok=True)

        # Build --patch-cdo-arrays config for sink ProductionConfigs + StorageConfigs + CDO props
        prod_entries = []
        storage_entries = []
        for s in dp.get("sinks", []):
            prod_entries.append(
                {
                    "patches": [
                        {
                            "path": "InputCargos",
                            "op": "set_fname_int_map",
                            "value": {s["cargo"]: s.get("consume_count", 1)},
                        },
                        {
                            "path": "OutputCargos",
                            "op": "set_fname_int_map",
                            "value": (
                                {s["output_cargo"]: s.get("output_count", 1)}
                                if s.get("output_cargo")
                                else {}
                            ),
                        },
                        {"path": "InputCargoTypes", "op": "clear_map"},
                        {"path": "OutputCargoTypes", "op": "clear_map"},
                        {"path": "InputCargoGameplayTagQuery", "op": "clear_tag_query"},
                        {"path": "OutputCargoRowGameplayTagQuery", "op": "clear_tag_query"},
                        {"path": "bStoreInputCargo", "op": "set", "value": False},
                        {
                            "path": "ProductionTimeSeconds",
                            "op": "set",
                            "value": s.get("production_time", 120),
                        },
                        {"path": "ProductionSpeedMultiplier", "op": "set", "value": 1},
                        {"path": "LocalFoodSupply", "op": "set", "value": 0},
                        {"path": "bHidden", "op": "set", "value": False},
                    ]
                }
            )
            storage_entries.append(
                {
                    "patches": [
                        {"path": "CargoType", "op": "set_enum", "value": s.get("cargo_type", "None")},
                        {"path": "CargoKey", "op": "set_name", "value": s["cargo"]},
                        {
                            "path": "MaxStorage",
                            "op": "set",
                            "value": s.get("max_storage", 50),
                        },
                        {"path": "MaxStorageRandomRange.X", "op": "set", "value": 0},
                        {"path": "MaxStorageRandomRange.Y", "op": "set", "value": 0},
                    ]
                }
            )

        # An explicit `storage` list on the delivery point overrides the
        # input-only storage derived from `sinks`, so a producing DP can also
        # declare storage for its output cargo (e.g. Vulcan) or explicitly clear it ([]).
        if "storage" in dp:
            storage_entries = [
                {
                    "patches": [
                        {"path": "CargoType", "op": "set_enum", "value": e.get("cargo_type", "None")},
                        {"path": "CargoKey", "op": "set_name", "value": e.get("cargo") or e["cargo_key"]},
                        {"path": "MaxStorage", "op": "set", "value": e.get("max_storage", 50)},
                        {"path": "MaxStorageRandomRange.X", "op": "set", "value": 0},
                        {"path": "MaxStorageRandomRange.Y", "op": "set", "value": 0},
                    ]
                }
                for e in dp["storage"]
            ]

        arrays = [
            {
                "property_name": "ProductionConfigs",
                "template_source": str(tpl_uasset),
                "replace": True,
                "entries": prod_entries,
            }
        ]
        if storage_entries:
            factory_toy_uasset = extracted_out / "Factory_Toy.uasset"
            if not factory_toy_uasset.exists():
                raise FileNotFoundError(
                    f"StorageConfigs donor Factory_Toy.uasset missing: {factory_toy_uasset}"
                )
            arrays.append(
                {
                    "property_name": "StorageConfigs",
                    "template_source": str(factory_toy_uasset),
                    "replace": True,
                    "entries": storage_entries,
                }
            )


        if "demand_configs" in dp:
            demand_entries = []
            for d_ent in dp["demand_configs"]:
                ck = d_ent.get("cargo_key", d_ent.get("cargo"))
                d_patches = [
                    {"path": "CargoType", "op": "set_enum", "value": d_ent.get("cargo_type", "None")},
                ]
                if ck is not None:
                    d_patches.append({"path": "CargoKey", "op": "set_name", "value": ck})
                else:
                    d_patches.append({"path": "CargoKey", "op": "null_ref"})
                d_patches.extend(
                    [
                        {"path": "PaymentMultiplier", "op": "set", "value": d_ent.get("payment_multiplier", 1.0)},
                        {"path": "MaxStorage", "op": "set", "value": d_ent.get("max_storage", 0)},
                    ]
                )
                demand_entries.append({"patches": d_patches})
            arrays.append(
                {
                    "property_name": "DemandConfigs",
                    "template_source": str(tpl_uasset),
                    "replace": True,
                    "entries": demand_entries,
                }
            )

        # Factory_Bottle ships PassiveSupplies=[GlassBottleBox] (bottled water/bottles).
        # Clear it on cloned sink/idle DPs so they don't keep spawning bottle jobs.
        if tpl_uasset.stem == "Factory_Bottle":
            arrays.append(
                {
                    "property_name": "PassiveSupplies",
                    "template_source": str(tpl_uasset),
                    "replace": True,
                    "entries": [],
                }
            )
        cdo_patches = list(dp.get("cdo_patches") or [])
        is_custom_dp = tpl_uasset.stem != dp["new_name"]
        if is_custom_dp and not any(
            p.get("path") == "DeliveryPointGuid" for p in cdo_patches
        ):
            cdo_patches.append({
                "path": "DeliveryPointGuid",
                "op": "set_or_create_guid",
                "value": dp.get("delivery_point_guid") or dp_cdo_guid(dp["new_name"]),
            })
        cdo_arrays_cfg = {
            "output_filename": dp["new_name"],
            "arrays": arrays,
        }
        if cdo_patches:
            cdo_arrays_cfg["cdo_patches"] = cdo_patches

        cdo_cfg_path = flavor_dir / f"dp_cdo_{idx}.json"
        cdo_cfg_path.write_text(json.dumps(cdo_arrays_cfg, indent=2))
        cdo_out_dir = flavor_dir / f"dp_cdo_out_{idx}" if dp.get("exports") else dst_dir
        cdo_out_dir.mkdir(parents=True, exist_ok=True)
        out2 = run_uassettool(
            uassettool_dll,
            ["--patch-cdo-arrays", str(cdo_cfg_path), str(cloned_uasset), str(cdo_out_dir)],
        )
        print(f"[{flavor}] Patched DP CDO arrays {dp['new_name']}:\n{out2.strip()}")

        if dp.get("exports"):
            exp_cfg_path = flavor_dir / f"dp_exp_{idx}.json"
            exp_cfg_path.write_text(
                json.dumps(
                    {"output_filename": dp["new_name"], "exports": dp["exports"]},
                    indent=2,
                )
            )
            out3 = run_uassettool(
                uassettool_dll,
                [
                    "--patch-named-exports",
                    str(exp_cfg_path),
                    str(cdo_out_dir / f"{dp['new_name']}.uasset"),
                    str(dst_dir),
                ],
            )
            print(f"[{flavor}] Patched DP exports {dp['new_name']}:\n{out3.strip()}")

        # Post-build DP dump-gate: verify MissionPointName (Flags=2), StorageConfigs, DemandConfigs
        final_dp_uasset = dst_dir / f"{dp['new_name']}.uasset"
        final_dp_uexp = dst_dir / f"{dp['new_name']}.uexp"
        dp_dump = run_uassettool(uassettool_dll, ["--dump", str(final_dp_uasset)])
        uexp_bytes = final_dp_uexp.read_bytes() if final_dp_uexp.exists() else b""
        dp_errs = check_dp_name_gate(
            dp["new_name"], dp_dump, uexp_bytes, expected_name_patches(dp.get("cdo_patches"))
        )
        sink_inputs = {
            s["cargo"]: int(s.get("consume_count", 1))
            for s in dp.get("sinks", [])
            if s.get("cargo")
        }
        eff_storage = (
            dp["storage"]
            if "storage" in dp
            else [{"cargo": s["cargo"], "max_storage": s.get("max_storage", 50)} for s in dp.get("sinks", [])]
        )
        dp_errs.extend(
            check_dp_storage_demand_gate(
                dp["new_name"],
                dp_dump,
                sink_inputs,
                is_custom_dp=is_custom_dp,
                expected_storage=eff_storage if eff_storage else None,
                expected_demand=dp.get("demand_configs"),
            )
        )
        dp_errs.extend(
            check_dp_passive_supplies_gate(
                dp["new_name"],
                dp_dump,
                sink_inputs,
                is_custom_dp=is_custom_dp,
                expected_passive=dp.get("passive_supplies", []) if tpl_uasset.stem == "Factory_Bottle" else None,
                allow_passive_on_converter=bool(dp.get("allow_passive_on_converter", False)),
                template_stem=tpl_uasset.stem,
            )
        )
        dp_errs.extend(
            check_dp_guid_gate(
                dp["new_name"],
                dp_dump,
                is_custom_dp=is_custom_dp,
                seen_guids=seen_dp_guids,
            )
        )
        if dp_errs:
            raise SystemExit(
                f"[{flavor}] DP dump-gate failed for {dp['new_name']}:\n  - "
                + "\n  - ".join(dp_errs)
            )

    # Bundle cooked meshes
    if mesh_dir is not None:
        for mesh in cfg.get("meshes", []):
            src_base = mesh["source_name"]
            # Validate StaticMesh slot bindings only. MIC assets in this list
            # legitimately import their base UMaterial and must not be checked.
            if src_base.startswith("SM_"):
                mesh_uasset = mesh_dir / f"{src_base}.uasset"
                stat = mesh_uasset.stat()
                mesh_key = (src_base, stat.st_size, stat.st_mtime_ns)
                if shared is not None and mesh_key in shared.mesh_dumps:
                    # Same local cooked mesh as the other flavor: dump already
                    # validated; reuse the captured output verbatim.
                    dump = shared.mesh_dumps[mesh_key]
                else:
                    dump = run_uassettool(uassettool_dll, ["--dump", str(mesh_uasset)])
                    if shared is not None:
                        shared.mesh_dumps[mesh_key] = dump
                errs = (
                    material_errors(dump, src_base)
                    + collider_errors(dump, src_base)
                    + mesh_bounds_errors(dump, src_base)
                )
                if errs:
                    raise SystemExit(
                        "Mesh validation failed:\n  - " + "\n  - ".join(errs)
                    )
            dst_dir = stage_dir / mesh["pak_dir"]
            dst_dir.mkdir(parents=True, exist_ok=True)
            for ext in (".uasset", ".uexp"):
                src = mesh_dir / f"{src_base}{ext}"
                if not src.exists():
                    raise FileNotFoundError(f"Cooked mesh file missing: {src}")
                shutil.copy2(src, dst_dir / f"{src_base}{ext}")

    out_pak.parent.mkdir(parents=True, exist_ok=True)
    pack_out = run_rust_tool(
        [str(mod_pack), str(stage_dir), str(out_pak)], cwd=flavor_dir
    )
    print(f"[{flavor}] Packed {out_pak}:\n{pack_out.strip()}")
    return out_pak


def load_mesh_bounds(path: Path | None = None) -> dict:
    """Load the measured mesh bounds table ({asset name: {min, max}} in cm)."""
    p = Path(path) if path else MESH_BOUNDS_PATH
    if not p.is_file():
        raise FileNotFoundError(
            f"mesh bounds table missing: {p} — regenerate with "
            f"scripts/gen_mesh_envelope_bounds.py (the envelope gate must not "
            f"silently skip)"
        )
    return json.loads(p.read_text())["meshes"]


def _rot_xy(x: float, y: float, yaw_deg: float) -> tuple[float, float]:
    a = math.radians(yaw_deg)
    c, s = math.cos(a), math.sin(a)
    return (x * c - y * s, x * s + y * c)


def _patch_vector(exports: list[dict], export_name: str, prop: str) -> tuple[float, float, float] | None:
    for ex in exports:
        if ex.get("export_name") != export_name:
            continue
        for pt in ex.get("patches", []):
            if pt.get("path") == prop and pt.get("op") == "set_vector":
                return (float(pt.get("x", 0.0)), float(pt.get("y", 0.0)), float(pt.get("z", 0.0)))
    return None


def _patch_yaw(exports: list[dict], export_name: str) -> float:
    for ex in exports:
        if ex.get("export_name") != export_name:
            continue
        for pt in ex.get("patches", []):
            if pt.get("path") == "RelativeRotation" and pt.get("op") == "set_rotator":
                return float(pt.get("yaw", 0.0))
    return 0.0


def _mesh_aabb(loc, yaw, mn, mx) -> tuple[float, float, float, float]:
    """World XY AABB of a mesh placed at `loc` with yaw rotation."""
    corners = [(mn[0], mn[1]), (mx[0], mn[1]), (mx[0], mx[1]), (mn[0], mx[1])]
    pts = [_rot_xy(cx, cy, yaw) for cx, cy in corners]
    xs = [loc[0] + p[0] for p in pts]
    ys = [loc[1] + p[1] for p in pts]
    return min(xs), max(xs), min(ys), max(ys)


def envelope_errors(actor: dict, bounds: dict) -> list[str]:
    """Fail if the actor's real occupied envelope escapes its plot footprint.

    Three failure modes, all seen in the tiered industry set:

    1. A prop's measured bounds stick out of `AreaBoudingBox` — the box then
       under-reports the footprint and the vendor size is a lie.
    2. A locator (`ChildActor`, `DeliveryLocator`, `InteractionLocator`) sits
       outside the box, so the delivery point lands outside the plot.
    3. The delivery point is parked far from the loading content, inflating the
       actor's occupied footprint far beyond the building itself.
    """
    name = actor.get("new_name") or actor.get("name") or "<unnamed>"
    if actor.get("allow_envelope_overflow"):
        return []

    exports = actor.get("exports", []) + actor.get("export_patches", [])
    ext = _patch_vector(exports, "AreaBoudingBox", "BoxExtent")
    if ext is None:
        return []  # no declared box to check against
    box_loc = _patch_vector(exports, "AreaBoudingBox", "RelativeLocation") or (0.0, 0.0, 0.0)
    scale = _patch_vector(exports, "AreaBoudingBox", "RelativeScale3D") or (1.0, 1.0, 1.0)
    half_x = abs(ext[0] * scale[0])
    half_y = abs(ext[1] * scale[1])
    if half_x <= 0 or half_y <= 0:
        return []
    x_lo, x_hi = box_loc[0] - half_x, box_loc[0] + half_x
    y_lo, y_hi = box_loc[1] - half_y, box_loc[1] + half_y

    errors: list[str] = []

    # 1. Props must fit inside the box.
    cleared = set(actor.get("clear_static_meshes") or [])
    prop_boxes = []
    for sm in actor.get("set_static_meshes", []):
        comp = sm.get("export_name")
        if not comp or comp in cleared:
            continue
        asset = sm.get("asset") or (sm.get("package") or "").rsplit("/", 1)[-1]
        b = bounds.get(asset)
        if b is None:
            errors.append(
                f"cloned_actors[{name}]: {comp} uses mesh {asset!r} with no entry in "
                f"data/mesh_envelope_bounds.json — cannot verify the envelope. "
                f"Regenerate with scripts/gen_mesh_envelope_bounds.py"
            )
            continue
        loc = _patch_vector(exports, comp, "RelativeLocation")
        if loc is None:
            errors.append(
                f"cloned_actors[{name}]: {comp} has a StaticMesh binding but no "
                f"RelativeLocation in exports[] — envelope unverifiable"
            )
            continue
        a = _mesh_aabb(loc, _patch_yaw(exports, comp), b["min"], b["max"])
        prop_boxes.append(a)
        over = []
        if a[0] < x_lo - ENVELOPE_TOLERANCE_CM:
            over.append(f"X min {a[0]/100:.2f} m < {x_lo/100:.2f} m")
        if a[1] > x_hi + ENVELOPE_TOLERANCE_CM:
            over.append(f"X max {a[1]/100:.2f} m > {x_hi/100:.2f} m")
        if a[2] < y_lo - ENVELOPE_TOLERANCE_CM:
            over.append(f"Y min {a[2]/100:.2f} m < {y_lo/100:.2f} m")
        if a[3] > y_hi + ENVELOPE_TOLERANCE_CM:
            over.append(f"Y max {a[3]/100:.2f} m > {y_hi/100:.2f} m")
        if over:
            errors.append(
                f"cloned_actors[{name}]: {comp} ({asset}) sticks out of "
                f"AreaBoudingBox {2*half_x/100:.1f}x{2*half_y/100:.1f} m — "
                + "; ".join(over)
                + " (the box under-reports the real footprint)"
            )

    # 2. Locators must be inside the box.
    locators = {}
    for comp in ("DeliveryLocator", "ChildActor_GEN_VARIABLE", "InteractionLocator"):
        loc = _patch_vector(exports, comp, "RelativeLocation")
        if loc is not None:
            locators[comp] = loc
    for comp, loc in locators.items():
        out = []
        if not (x_lo - ENVELOPE_TOLERANCE_CM <= loc[0] <= x_hi + ENVELOPE_TOLERANCE_CM):
            out.append(f"X {loc[0]/100:.2f} m outside [{x_lo/100:.2f}, {x_hi/100:.2f}]")
        if not (y_lo - ENVELOPE_TOLERANCE_CM <= loc[1] <= y_hi + ENVELOPE_TOLERANCE_CM):
            out.append(f"Y {loc[1]/100:.2f} m outside [{y_lo/100:.2f}, {y_hi/100:.2f}]")
        if out:
            errors.append(
                f"cloned_actors[{name}]: {comp} at ({loc[0]/100:.2f}, {loc[1]/100:.2f}) "
                f"sits outside AreaBoudingBox — " + "; ".join(out)
                + ". The delivery point lands off the plot; pull it inside the box."
            )

    # 3. DP must sit a short, truck-sized distance from the loading content.
    dp = locators.get("ChildActor_GEN_VARIABLE") or locators.get("DeliveryLocator")
    if dp is not None and prop_boxes:
        content_y_lo = min(b[2] for b in prop_boxes)
        content_y_hi = max(b[3] for b in prop_boxes)
        content_x_lo = min(b[0] for b in prop_boxes)
        content_x_hi = max(b[1] for b in prop_boxes)
        # Separation, not centre distance: a DP whose X lies inside the content's
        # X span is only `dy` away from it, however wide the building is.
        gap_x = 0.0 if content_x_lo <= dp[0] <= content_x_hi else min(
            abs(dp[0] - content_x_lo), abs(dp[0] - content_x_hi))
        gap_y = 0.0 if content_y_lo <= dp[1] <= content_y_hi else min(
            abs(dp[1] - content_y_lo), abs(dp[1] - content_y_hi))
        gap = max(gap_x, gap_y)
        if gap > APRON_MAX_CM:
            errors.append(
                f"cloned_actors[{name}]: delivery point is {gap/100:.1f} m from the "
                f"nearest content (limit {APRON_MAX_CM/100:.1f} m). A distant DP "
                f"stretches the building's occupied footprint past the plot even "
                f"when the box looks fine."
            )
        elif gap < APRON_MIN_CM:
            errors.append(
                f"cloned_actors[{name}]: delivery point is only {gap/100:.1f} m from "
                f"the nearest content (need {APRON_MIN_CM/100:.1f} m clear apron) — "
                f"the loading ramp will overlap the DP."
            )

    return errors


def _actor_mesh_bindings(actor: dict) -> list[dict]:
    """Every StaticMesh assignment an actor makes, singular or plural."""
    out = []
    single = actor.get("set_static_mesh")
    if isinstance(single, dict):
        out.append(single)
    out.extend(actor.get("set_static_meshes") or [])
    return out


def dp_obscured_errors(actor: dict, bounds: dict, clear_cm: float = 50.0) -> list[str]:
    """Fail when a delivery/interaction point lands inside a mesh footprint.

    A DP inside a wall or under a building is unreachable: players see the marker
    through geometry, drive into it, and nothing happens. The box gate cannot see
    this because both the box and the DP can be legal while the *mesh* is bigger
    than either.
    """
    name = actor.get("new_name") or actor.get("name") or "<unnamed>"
    exports = actor.get("exports", []) + actor.get("export_patches", [])
    cleared = set(actor.get("clear_static_meshes") or [])

    # Ground plates, pads and decals cannot obscure anything: a DP standing on a
    # 20 cm concrete slab is normal. Only volumes tall enough to hide a player
    # count as obscuring geometry.
    MIN_OBSCURING_HEIGHT_CM = 150.0
    exempt = set(actor.get("dp_mesh_exempt") or [])

    meshes = []
    for sm in _actor_mesh_bindings(actor):
        comp = sm.get("export_name")
        if not comp or comp in cleared:
            continue
        asset = sm.get("asset") or (sm.get("package") or "").rsplit("/", 1)[-1]
        if asset in exempt:
            continue
        b = bounds.get(asset)
        loc = _patch_vector(exports, comp, "RelativeLocation")
        if b is None or loc is None:
            continue  # ref-less bindings are covered by the envelope gate
        if (b["max"][2] - b["min"][2]) < MIN_OBSCURING_HEIGHT_CM:
            continue
        meshes.append((comp, asset, _mesh_aabb(loc, _patch_yaw(exports, comp),
                                               b["min"], b["max"]), b))

    tests = {}
    dp = _patch_vector(exports, "ChildActor_GEN_VARIABLE", "RelativeLocation")
    if dp:
        tests["ChildActor_GEN_VARIABLE"] = dp
    dl = _patch_vector(exports, "DeliveryLocator", "RelativeLocation")
    if dl:
        tests["DeliveryLocator"] = dl
    il = _patch_vector(exports, "InteractionLocator", "RelativeLocation")
    if il:
        tests["InteractionLocator"] = il

    errors: list[str] = []
    for comp, loc in tests.items():
        for mcomp, asset, box, b in meshes:
            x_lo, x_hi, y_lo, y_hi = box
            inside_x = x_lo - clear_cm < loc[0] < x_hi + clear_cm
            inside_y = y_lo - clear_cm < loc[1] < y_hi + clear_cm
            if inside_x and inside_y:
                depth = min(loc[0] - x_lo, x_hi - loc[0], loc[1] - y_lo, y_hi - loc[1])
                where = "INSIDE" if depth > 0 else f"only {(-depth)/100:.2f} m clear"
                errors.append(
                    f"cloned_actors[{name}]: {comp} at ({loc[0]/100:.2f}, {loc[1]/100:.2f}) "
                    f"is {where} mesh {asset} ({mcomp}) whose footprint spans "
                    f"X[{x_lo/100:.2f},{x_hi/100:.2f}] Y[{y_lo/100:.2f},{y_hi/100:.2f}] m. "
                    f"The marker is unreachable from inside geometry."
                )
    return errors


def collider_errors(dump_text: str, label: str) -> list[str]:
    """Fail if a building StaticMesh ships an auto-generated ConvexElem hull or lacks explicit BoxElems.

    Motor Town's placement check rejects buildings with CTF_UseComplexAsSimple +
    empty AggGeom ("Cannot build here: Overlap" / "Not valid location"), while
    auto_generate_collision=True wraps the compound in one giant convex hull
    that seals open gates and DPs. Require explicit non-blocking BoxElems with
    no ConvexElems.
    """
    errors: list[str] = []
    if "ConvexElems (Array[" in dump_text and "ConvexElems (Array[0])" not in dump_text:
        errors.append(
            f"{label}: BodySetup has non-empty ConvexElems (auto_generate_collision=True "
            f"wraps the entire building in a giant hull and seals open gates). "
            f"Re-import with auto_generate_collision=False and explicit non-blocking "
            f"BoxElems (CTF_UseDefault)."
        )
    has_box = "BoxElems (Array[" in dump_text and "BoxElems (Array[0])" not in dump_text
    if not has_box:
        errors.append(
            f"{label}: BodySetup has no explicit BoxElems (empty AggGeom / "
            f"CTF_UseComplexAsSimple triggers placement rejection in Motor Town). "
            f"Author explicit non-blocking BoxElems with CTF_UseDefault."
        )
    return errors


_VEC_RE = re.compile(r"\(\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*\)")


def mesh_bounds_errors(dump_text: str, label: str, max_top_z: float = 2500.0) -> list[str]:
    """Fail if a building StaticMesh's ExtendedBounds top Z exceeds the 50m plot ceiling (2500 cm)."""
    in_eb = False
    orig_z: float | None = None
    ext_z: float | None = None
    for line in dump_text.splitlines():
        s = line.strip()
        if s.startswith("ExtendedBounds (StructProperty):"):
            in_eb = True
            continue
        if in_eb:
            if s.startswith("Origin (Vector) ="):
                m = _VEC_RE.search(s)
                if m:
                    orig_z = float(m.group(3))
            elif s.startswith("BoxExtent (Vector) ="):
                m = _VEC_RE.search(s)
                if m:
                    ext_z = float(m.group(3))
            elif s.startswith("SphereRadius"):
                break
    if orig_z is not None and ext_z is not None and (orig_z + ext_z) > max_top_z:
        return [
            f"{label}: ExtendedBounds top Z={orig_z + ext_z:.1f} cm exceeds "
            f"{max_top_z:.0f} cm plot ceiling (AMTHouse AreaSize.Z*0.5). "
            f"Clamp ExtendedBounds + RenderData::Bounds (preserving SphereRadius) "
            f"or shorten the mesh."
        ]
    return []


def floating_buffer_errors(cfg: dict) -> list[str]:
    """Fail if a large building row (>= 30x30 m) omits FloatingBufferDistanceOverride >= 200 cm,
    or references nonexistent MTBuildingRow properties like bSkipFloatingCheckOnBuild."""
    errors: list[str] = []
    actor_xy: dict[str, tuple[float, float]] = {}
    for actor in cfg.get("cloned_actors", []):
        name = actor.get("new_name") or actor.get("name") or ""
        for ex in actor.get("exports", []) + actor.get("export_patches", []):
            if ex.get("export_name") == "AreaBoudingBox":
                ext = None
                scl = (1.0, 1.0, 1.0)
                for pt in ex.get("patches", []):
                    if pt.get("op") == "set_vector":
                        vec = (float(pt.get("x", 0.0)), float(pt.get("y", 0.0)), float(pt.get("z", 0.0)))
                        if pt.get("path") == "BoxExtent":
                            ext = vec
                        elif pt.get("path") == "RelativeScale3D":
                            scl = vec
                if ext is not None:
                    actor_xy[name] = (abs(ext[0] * scl[0]), abs(ext[1] * scl[1]))

    for row in cfg.get("buildings", []):
        rname = row.get("row_name", "<unnamed>")
        actor_name = None
        fb: float | None = None
        for pt in row.get("patches", []):
            path = pt.get("path", "")
            if path == "bSkipFloatingCheckOnBuild":
                errors.append(
                    f"buildings[{rname}]: 'bSkipFloatingCheckOnBuild' is not a valid "
                    f"MTBuildingRow property in 0.7.20 — use 'FloatingBufferDistanceOverride' instead."
                )
            elif path == "Steps[0].ActorClass":
                actor_name = (pt.get("asset") or "").removesuffix("_C")
            elif path == "FloatingBufferDistanceOverride":
                fb = float(pt.get("value", 0.0))
        if not row.get("allow_zero_floating_buffer") and actor_name in actor_xy:
            sx, sy = actor_xy[actor_name]
            if max(sx, sy) >= 1500.0 and (fb is None or fb < 200.0):
                errors.append(
                    f"buildings[{rname}] ({actor_name}, {2*sx/100:.0f}x{2*sy/100:.0f} m): "
                    f"large footprint requires FloatingBufferDistanceOverride >= 200.0 "
                    f"(got {fb}) to pass Motor Town's 4-corner ground-support check "
                    f"('Cannot build here: Not valid location')."
                )
    return errors


def validate_config(cfg: dict, dtf_pak: Path | None) -> None:
    """Fail fast on schema mistakes that silently break built actors/tables."""
    errors: list[str] = []
    for actor in cfg.get("cloned_actors", []):
        name = actor.get("new_name") or actor.get("name") or "<unnamed>"
        sac_raw = actor.get("set_child_actor_class")
        if sac_raw:
            sacs = [sac_raw] if isinstance(sac_raw, dict) else sac_raw
            for sac in sacs:
                asset = sac.get("asset", "")
                pkg = sac.get("package", "")
                if pkg.lower() == "none" and asset.lower() == "none":
                    continue
                if not asset.endswith("_C"):
                    errors.append(
                        f"cloned_actors[{name}].set_child_actor_class.asset={asset!r} "
                        f"must end with '_C' (BlueprintGeneratedClass) or be 'None', "
                        f"otherwise UE5 silently falls back to bare MTDeliveryPoint (produces Water)"
                    )
                if not pkg.startswith("/Game/"):
                    errors.append(
                        f"cloned_actors[{name}].set_child_actor_class.package={pkg!r} "
                        f"must start with '/Game/' or be 'None'"
                    )
        for i, ep in enumerate(actor.get("export_patches", [])):
            if "export" in ep and "export_name" not in ep:
                errors.append(
                    f"cloned_actors[{name}].export_patches[{i}] uses 'export' "
                    f"instead of required 'export_name'"
                )
        if not actor.get("allow_oversize_bounds"):
            for ex in actor.get("exports", []) + actor.get("export_patches", []):
                if ex.get("export_name") == "AreaBoudingBox":
                    ext = None
                    loc = None
                    scl = (1.0, 1.0, 1.0)
                    for pt in ex.get("patches", []):
                        if pt.get("op") == "set_vector":
                            vec = (float(pt.get("x", 0.0)), float(pt.get("y", 0.0)), float(pt.get("z", 0.0)))
                            if pt.get("path") == "BoxExtent":
                                ext = vec
                            elif pt.get("path") == "RelativeLocation":
                                loc = vec
                            elif pt.get("path") == "RelativeScale3D":
                                scl = vec
                    if ext is not None:
                        sx, sy, sz = abs(ext[0] * scl[0]), abs(ext[1] * scl[1]), abs(ext[2] * scl[2])
                        lz = loc[2] if loc is not None else 0.0
                        if sx > 2000.0 or sy > 2000.0:
                            errors.append(
                                f"cloned_actors[{name}].AreaBoudingBox scaled XY=({sx}, {sy}) exceeds "
                                f"2000 cm half-extent (won't fit standard 4500/5000 cm plots)"
                            )
                        if lz + sz > 2200.0:
                            errors.append(
                                f"cloned_actors[{name}].AreaBoudingBox top Z={lz + sz:.1f} cm exceeds "
                                f"2200 cm safe ceiling (AMTHouse AreaSize.Z*0.5 is 2500 cm)"
                            )
    # Envelope gate: the box must actually contain the props and the locators, and
    # the delivery point must sit a truck-sized apron from the content. Without
    # this, a DP parked 8 m past the last prop silently stretches the building's
    # occupied footprint past the plot while AreaBoudingBox still looks legal.
    try:
        bounds = load_mesh_bounds(cfg.get("mesh_bounds_path"))
    except FileNotFoundError as exc:
        errors.append(str(exc))
        bounds = {}
    for actor in cfg.get("cloned_actors", []):
        errors.extend(envelope_errors(actor, bounds))
        errors.extend(dp_obscured_errors(actor, bounds))
    errors.extend(floating_buffer_errors(cfg))
    errors.extend(validate_building_dp_configs(cfg))
    if dtf_pak or cfg.get("parent_composites"):
        for section in ("buildings", "items"):
            for i, row in enumerate(cfg.get(section, [])):
                if not row.get("target_table"):
                    errors.append(
                        f"{section}[{i}] ({row.get('row_name', '?')}) missing "
                        f"required 'target_table' for DTF composite build"
                    )
    if errors:
        msg = "Building config validation failed:\n  - " + "\n  - ".join(errors)
        raise SystemExit(msg)


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="Path to building_entries.json")
    parser.add_argument(
        "--mesh-dir",
        default=None,
        help="Directory holding cooked mesh .uasset/.uexp files",
    )
    parser.add_argument(
        "--client-pak",
        default="/opt/data/cache/paks-0720b1167/MotorTown-Windows.pak",
    )
    parser.add_argument(
        "--server-pak",
        default="/opt/data/cache/paks-0720b1167/MotorTown-WindowsServer.pak",
    )
    parser.add_argument(
        "--env-file",
        default="/opt/data/workspace/mt-pak-extract-wt-0720/.env",
    )
    parser.add_argument(
        "--rust-bin-dir",
        default="/opt/data/workspace/mt-pak-extract-wt-0720/target/release",
    )
    parser.add_argument(
        "--uassettool-dll",
        default=str(
            repo_root / "csharp/UAssetTool/bin/Release/net8.0/UAssetTool.dll"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory for built _P.pak files (defaults to <config_dir>/builds)",
    )
    parser.add_argument(
        "--dtf-pak",
        default=None,
        help="Optional DataTable Framework _P.pak to use as base for parent_composites",
    )
    args = parser.parse_args()

    cfg_path = Path(args.config).resolve()
    cfg = json.loads(cfg_path.read_text())
    dtf_pak = Path(args.dtf_pak).resolve() if args.dtf_pak else None
    validate_config(cfg, dtf_pak)
    out_dir = Path(args.output_dir).resolve() if args.output_dir else cfg_path.parent / "builds"
    mesh_dir = Path(args.mesh_dir).resolve() if args.mesh_dir else None
    rust_dir = Path(args.rust_bin_dir).resolve()
    mt_pak_extract = rust_dir / "mt-pak-extract"
    mod_pack = rust_dir / "mod_pack"
    mod_explore = rust_dir / "mod_explore"
    uassettool_dll = Path(args.uassettool_dll).resolve()

    prefix = cfg.get("prefix", "zzz_")
    mod_name = cfg["mod_name"]
    version = cfg["version"]
    game_version = cfg["game_version"]

    with tempfile.TemporaryDirectory(prefix="mt_bldg_") as tmp:
        work_root = Path(tmp)
        shared = SharedBuildCache(work_root / "shared")
        for flavor, pak_arg in (
            ("CLIENT", Path(args.client_pak)),
            ("SERVER", Path(args.server_pak)),
        ):
            out_pak = out_dir / f"{prefix}{mod_name}_v{version}_{game_version}_{flavor}_P.pak"
            build_flavor(
                flavor=flavor,
                pak_path=pak_arg,
                cfg=cfg,
                mesh_dir=mesh_dir,
                env_file=Path(args.env_file),
                mt_pak_extract=mt_pak_extract,
                mod_pack=mod_pack,
                uassettool_dll=uassettool_dll,
                out_pak=out_pak,
                work_root=work_root,
                dtf_pak=dtf_pak,
                mod_explore=mod_explore,
                shared=shared,
            )


if __name__ == "__main__":
    main()
