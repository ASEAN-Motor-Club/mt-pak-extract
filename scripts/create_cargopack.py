#!/usr/bin/env python3
"""
Create a MotorTown cargo mod PAK.

Pipeline:
  1. Patch SmallBox.uasset into new cargo blueprints (--clone-asset)
  2. Add cargo rows to Cargos.uasset (--add-rows)
  3. Add production config recipes to delivery points (--patch-cdo-arrays)
  4. Assemble PAK directory structure
  5. Build mod PAK via mod_pack

Usage:
  python3 scripts/create_cargopack.py \\
    --config cargo_entries.json \\
    --recipes recipe_entries.json \\
    --output CarPartsImport_P.pak
"""

import argparse
import json
import re
import shutil
import subprocess
import os

from modbase import ModBuilder, add_common_args, load_mod_config, compute_output_path, resolve_game_version
from material_validation import material_errors
from uassettool_client import get_server
from dp_gates import (
    check_cargo_bp_collision_gate,
    check_cargo_mesh_collision_gate,
    check_dp_guid_gate,
    check_dp_passive_supplies_gate,
    check_dp_spawn_and_exports_gate,
    check_dp_storage_demand_gate,
    check_oversize_dp_parity,
    dp_cdo_guid,
    parse_dp_cdo_dump,
    validate_recipe_storage_demand_config,
)


# Text patches that targeted a property missing from the cooked CDO print this.
# It means the write was a no-op: the property equalled its parent default and was
# never serialised, so the game renders a blank label. Build gates fail on it.
SKIPPED_PATCH_MARKER = "WARNING: property absent, patch skipped"

# Properties whose value ends up visible to the player as a name.
NAME_PROPERTIES = ("MissionPointName", "PointName", "DeliveryPointName")


def expected_name_patches(cdo_patches):
    """Map {property path: expected string} for every localisation-guid patch.

    Only ``set_localization_guid`` / ``set_or_create_localization_guid`` ops with a
    literal ``value`` produce a name we can assert on; GUID-only rotations are skipped.
    """
    expected = {}
    for patch in cdo_patches or []:
        if patch.get("op") not in (
            "set_localization_guid",
            "set_or_create_localization_guid",
        ):
            continue
        value = patch.get("value")
        if isinstance(value, str) and value:
            expected[patch.get("path", "")] = value
    return expected


RE_PROD_ENTRY = re.compile(r"^\s*\[(\d+)\]\s+\d+ \(StructProperty\):\s*$")
RE_PROD_PAIR = re.compile(r"^\s*(?:\[\d+\]\s+)?([A-Za-z_][\w]*) = (-?\d+(?:\.\d+)?)\s*$")
RE_PROD_TIME = re.compile(r"ProductionTimeSeconds \(Float\): ([\d.]+)")
RE_PROD_HIDDEN = re.compile(r"bHidden \(Bool\): (True|False)")


def parse_production_configs(dump_text):
    """Read the cooked ProductionConfigs array back out of a DP dump.

    Returns a list of {"inputs": {cargo: n}, "outputs": {cargo: n},
    "time": seconds, "hidden": bool} in serialised order. This is the ground
    truth: what the shipped asset actually produces, not what the spec asked for.
    """
    lines = dump_text.splitlines()
    # Scope to the ProductionConfigs block: everything nested deeper than the
    # property line itself. StorageConfigs/DemandConfigs further down reuse the
    # same "[n] n (StructProperty):" shape and would otherwise be parsed as recipes.
    start, indent = None, 0
    for i, line in enumerate(lines):
        if "ProductionConfigs (Array[" in line:
            start = i
            indent = len(line) - len(line.lstrip())
            break
    if start is None:
        return []
    body = []
    for line in lines[start + 1:]:
        if not line.strip():
            continue
        if (len(line) - len(line.lstrip())) <= indent:
            break
        body.append(line)

    entries, cur, mode = [], None, None
    for line in body:
        if "[" in line and "(StructProperty):" in line and "ProductionConfigs" not in line:
            m = RE_PROD_ENTRY.match(line)
            if m:
                cur = {"inputs": {}, "outputs": {}, "time": None, "hidden": False}
                entries.append(cur)
                mode = None
                continue
        if cur is None:
            continue
        if "InputCargos (Map):" in line:
            mode = "inputs"
            continue
        if "OutputCargos (Map):" in line:
            mode = "outputs"
            continue
        mt = RE_PROD_TIME.search(line)
        if mt:
            cur["time"] = float(mt.group(1))
            mode = None
            continue
        mh = RE_PROD_HIDDEN.search(line)
        if mh:
            cur["hidden"] = mh.group(1) == "True"
            mode = None
            continue
        if mode:
            mp = RE_PROD_PAIR.match(line)
            if mp:
                cur[mode][mp.group(1)] = float(mp.group(2))
            elif "(Map):" in line or "(StructProperty):" in line or "(Array[" in line:
                mode = None
    return entries


def _norm_cargo_map(m):
    return {str(k): float(v) for k, v in (m or {}).items()}


def expected_production_configs(recipes):
    """Normalise a spec's recipe list into the same shape parse_production_configs emits."""
    out = []
    for item in recipes or []:
        rec = item[1] if isinstance(item, tuple) else item
        outs = rec.get("output_cargos")
        if outs is None:
            cargo_key = rec.get("output_cargo") or rec.get("cargo")
            outs = {cargo_key: rec.get("output_count", 1)} if cargo_key else {}
        out.append({
            "inputs": _norm_cargo_map(rec.get("input_cargos")),
            "outputs": _norm_cargo_map(outs),
            "time": float(rec["production_time"]) if rec.get("production_time") is not None else None,
            "hidden": bool(rec.get("hidden", False)),
        })
    return out


def _recipe_key(rec):
    return (tuple(sorted(rec["inputs"].items())), tuple(sorted(rec["outputs"].items())))


def check_recipe_gate(dp_name, dump_text, expected, exact=True):
    """Assert the built DP produces the recipes the spec declares.

    When exact=True (replace_production_configs=True), the cooked array must match
    expected 1-for-1 (catches leftover vanilla recipes like BottlePallete). When
    exact=False (append mode on a vanilla DP such as Mine_LimestoneRockQuarry),
    every expected recipe must be present while vanilla entries are allowed.
    """
    if not expected:
        return []
    built = parse_production_configs(dump_text)
    if not built:
        return [f"{dp_name}: ProductionConfigs could not be parsed from the dump "
                f"(expected {len(expected)} recipe(s))"]
    errors = []
    if exact and len(built) != len(expected):
        errors.append(
            f"{dp_name}: cooked ProductionConfigs has {len(built)} entr(y/ies) but the "
            f"spec declares {len(expected)}"
        )

    def fmt(rec):
        ins = ", ".join(f"{k}x{v:g}" for k, v in sorted(rec["inputs"].items())) or "-"
        outs = ", ".join(f"{k}x{v:g}" for k, v in sorted(rec["outputs"].items())) or "-"
        return f"{ins} -> {outs} ({rec['time']}s)"

    remaining = list(built)
    for exp in expected:
        match = next((b for b in remaining if _recipe_key(b) == _recipe_key(exp)), None)
        if match is None:
            errors.append(
                f"{dp_name}: missing recipe {fmt(exp)} — cooked array has "
                + ("; ".join(fmt(b) for b in remaining) if remaining else "nothing matching")
            )
            continue
        remaining.remove(match)
        if exp["time"] is not None and match["time"] is not None \
                and abs(match["time"] - exp["time"]) > 0.01:
            errors.append(
                f"{dp_name}: recipe {fmt(exp)} cooked with ProductionTimeSeconds "
                f"{match['time']:g}, spec says {exp['time']:g}"
            )
        if match["hidden"] != exp["hidden"]:
            errors.append(
                f"{dp_name}: recipe {fmt(exp)} bHidden={match['hidden']}, spec says {exp['hidden']}"
            )
    if exact:
        for extra in remaining:
            errors.append(
                f"{dp_name}: UNEXPECTED recipe {fmt(extra)} — the spec does not declare it. "
                f"A factory must not produce cargos its recipe list never mentions."
            )
    return errors


def check_dp_name_gate(dp_name, dump_text, uexp_bytes, expected):
    """Return failure messages proving a delivery point really carries its name.

    Three independent assertions, because this bug failed silently three ways:
    the patch ran against an absent property, the property never got serialised,
    and the string never reached the .uexp. Any one alone can pass on a broken build.
    """
    failures = []

    if SKIPPED_PATCH_MARKER in dump_text:
        skipped = [
            line.strip()
            for line in dump_text.splitlines()
            if SKIPPED_PATCH_MARKER in line
        ]
        failures.append(
            f"{dp_name}: {len(skipped)} text patch(es) silently skipped because the "
            f"property is absent from the cooked CDO — first: {skipped[0]}"
        )

    for path, value in expected.items():
        if path not in NAME_PROPERTIES:
            continue
        if f"{path} (TextProperty) IsZero=False" not in dump_text:
            failures.append(
                f"{dp_name}: {path} is not serialised in the cooked CDO "
                f"(expected {value!r})"
            )
        if value.encode("utf-8") not in uexp_bytes:
            failures.append(
                f"{dp_name}: {path} value {value!r} is missing from the cooked .uexp"
            )
        text_info = parse_dp_cdo_dump(dump_text)["text_props"].get(path)
        if text_info is not None:
            if text_info["flags"] != 2:
                failures.append(
                    f"{dp_name}: {path} TextProperty Flags={text_info['flags']} "
                    f"({text_info['flags_name']}), expected 2 (CultureInvariant)"
                )
            if text_info["hist"] != "None":
                failures.append(
                    f"{dp_name}: {path} TextProperty Hist={text_info['hist']!r}, expected 'None'"
                )

    return failures


class CargoModBuilder(ModBuilder):
    """Builds cargo mod PAKs with new cargo types and delivery routes."""

    CARGOS_PAK_PATH = "MotorTown/Content/DataAsset/Cargos.uasset"
    # Name for the child DataTable added to the CompositeDataTable.
    # Override per mod via mod.json "child_table_name" so two cargo mods
    # (schedule-i + amc-industry) can coexist without clobbering each other.
    CHILD_TABLE_NAME = "Cargos_ScheduleI"

    def _child_table_name(self):
        return (self.config or {}).get("child_table_name") or self.CHILD_TABLE_NAME

    def _dump_uasset(self, asset_path: str, label: str = "UAssetTool") -> tuple[str, str]:
        """Dump an asset via the persistent --serve worker when a DLL exists."""
        dll = os.path.join(self.csharp_dir, "bin", "Release", "net8.0", "UAssetTool.dll")
        if os.path.isfile(dll):
            return get_server(dll).run(["--dump", asset_path], label=label), ""
        prebuilt = os.path.join(self.csharp_dir, "bin", "Release", "net8.0", "UAssetTool")
        cmd = (
            [prebuilt, "--dump", asset_path]
            if os.path.isfile(prebuilt)
            else ["dotnet", "run", "--configuration", "Debug", "--verbosity", "quiet", "--", "--dump", asset_path]
        )
        res = subprocess.run(cmd, cwd=self.csharp_dir, capture_output=True, text=True)
        if res.returncode != 0 or "\nError:" in ("\n" + (res.stdout or "")):
            raise RuntimeError(f"{label} --dump failed for {asset_path}: {res.stderr[:400]}")
        return res.stdout or "", res.stderr or ""

    def __init__(self, config_path, output_path, recipes_path,
                 compat_mods=None, cargos_template=None,
                 blueprint_template=None, items_path=None,
                 template_root=None, flavor=None):
        super().__init__("cargo mod", config_path, output_path, compat_mods)
        self.recipes_path = os.path.abspath(recipes_path)
        # Template root: directory (relative to repo root) holding the game
        # templates to build against. Use "out/client" for player-facing builds
        # and "out/server" for server-facing builds (client and server builds
        # ship DIFFERENT vanilla assets for delivery points / cargo tables).
        self.template_root = template_root or "out"
        # Build flavor: 'client' or 'server'. Drives the provenance gate and
        # the post-build flavor canary. Default template root per flavor so
        # --flavor alone picks the right tree.
        self.build_flavor = flavor
        if flavor and not template_root:
            self.template_root = os.path.join("out", flavor)
        # Per-mod child table name (from cargo_entries.json "child_table_name")
        self.CHILD_TABLE_NAME = self._child_table_name()
        self.cargos_template = cargos_template or os.path.join(
            self.repo_root, self.template_root, "Cargos.uasset")
        self.child_table_template = os.path.join(
            self.repo_root, self.template_root, "Cargos_Deprecated.uasset")
        self.blueprint_template = blueprint_template or os.path.join(
            self.repo_root, self.template_root, "SmallBox.uasset")

        if not os.path.exists(self.recipes_path):
            self.fail(f"Recipes not found: {self.recipes_path}")

        with open(self.recipes_path) as f:
            self.recipe_config = json.load(f)
        self._validate_recipes_config()

        # Optional custom-item rows (--items / mod.json configs[2])
        self.items_path = os.path.abspath(items_path) if items_path else None
        self.items_furnitures_template = os.path.join(
            self.repo_root, self.template_root, "Items_Furnitures.uasset")
        self.buildings_furnitures_template = os.path.join(
            self.repo_root, self.template_root, "Buildings_Furnitures.uasset")

        # Fail hard on missing templates: a silently-skipped template drops
        # content from the shipped pak (Items/Buildings tables vanished once
        # because out/<root> was incomplete). Build against a COMPLETE set.
        for tp in (self.cargos_template, self.child_table_template,
                   self.blueprint_template, self.items_furnitures_template,
                   self.buildings_furnitures_template):
            if not os.path.exists(tp):
                self.fail(f"Template not found: {tp} (template_root="
                          f"{self.template_root!r}) — re-extract it from the "
                          "matching game pak")
        self.items_output_dir: str | None = None
        self.buildings_output_dir: str | None = None
        self.item_entries: list = []
        self.item_names: list[str] = []
        self.item_template_row = "Costume_ScareCrow_01"
        if self.items_path:
            if not os.path.exists(self.items_path):
                self.fail(f"Items config not found: {self.items_path}")
            with open(self.items_path) as f:
                items_config = json.load(f)
            self.item_entries = items_config.get("entries", [])
            self.item_template_row = items_config.get(
                "template_row", "Costume_ScareCrow_01")
            self.item_names = [e["row_name"] for e in self.item_entries]
            self.log(f"  Items: {', '.join(self.item_names)}")

        self.cargo_names = [e.get("blueprint_name", e["row_name"])
                            for e in self.config["entries"]
                            if not e.get("no_blueprint")]

        # Outputs
        self.cargos_output_dir: str | None = None
        self.child_table_output_dir: str | None = None
        self.blueprints_output_dir: str | None = None
        self.recipes_output_dir: str | None = None

        self.log(f"\n=== Cargo Mod ===")
        self.log(f"  Cargos: {', '.join(self.cargo_names)}")
        self.log(f"  Sources: {[s['delivery_point'] for s in self.recipe_config.get('sources', [])]}")
        self.log(f"  Sinks: {[s['delivery_point'] for s in self.recipe_config.get('sinks', [])]}")
        self.log(f"  Catalysts: {[s['delivery_point'] for s in self.recipe_config.get('catalysts', [])]}")

        self._check_template_pollution()

    def _check_template_pollution(self):
        """Abort if any out/ template already contains mod cargo names.

        A vanilla template cannot know mod cargo names. A hit means a prior
        build's patched output overwrote the template, and this build would
        silently APPEND onto the previous entries (doubled production rates).
        See references/out-template-pollution.md.
        """
        names = sorted({e["row_name"] for e in self.config["entries"]}
                       | set(self.cargo_names))
        templates = {self.cargos_template, self.child_table_template,
                     self.blueprint_template}
        for section in ("sources", "sinks", "transforms", "catalysts",
                        "storage", "demand_configs"):
            for dp in self.recipe_config.get(section, []):
                tp = dp.get("template_path")
                if tp:
                    for prefix in ("out/client/", "out/server/", "out/"):
                        if tp.startswith(prefix):
                            tp = tp[len(prefix):]
                            break
                    templates.add(os.path.join(self.repo_root, self.template_root, tp))
        polluted = []
        for tp in sorted(templates):
            if not os.path.exists(tp):
                continue  # missing templates fail later with their own error
            with open(tp, "rb") as f:
                data = f.read()
            hits = [n for n in names if n.encode() in data]
            if hits:
                polluted.append((tp, hits))
        if polluted:
            for tp, hits in polluted:
                self.log(f"  POLLUTED TEMPLATE: {tp} contains mod cargo names: {hits}")
            self.fail("out/ templates polluted with mod cargo names — "
                      "re-extract them vanilla from the game PAK before "
                      "building (references/out-template-pollution.md)")
        self.log(f"  Template pollution check: {len(templates)} templates clean")

        # The Items_Furnitures child ships as a FULL replacement (vanilla 441
        # rows + our collectibles) — its template must be vanilla too.
        if self.item_names and os.path.exists(self.items_furnitures_template):
            with open(self.items_furnitures_template, "rb") as f:
                items_data = f.read()
            item_hits = [n for n in self.item_names if n.encode() in items_data]
            if item_hits:
                self.log(f"  POLLUTED TEMPLATE: {self.items_furnitures_template} "
                         f"contains mod item names: {item_hits}")
                self.fail("out/Items_Furnitures.uasset polluted with mod item "
                          "names — re-extract vanilla before building")
            self.log("  Items template pollution check: clean")

        # Buildings_Furnitures ships as a FULL replacement too (vanilla 441
        # + our furniture rows) — same pollution discipline.
        if self.item_names and os.path.exists(self.buildings_furnitures_template):
            with open(self.buildings_furnitures_template, "rb") as f:
                buildings_data = f.read()
            b_hits = [n for n in self.item_names if n.encode() in buildings_data]
            if b_hits:
                self.log(f"  POLLUTED TEMPLATE: {self.buildings_furnitures_template} "
                         f"contains mod item names: {b_hits}")
                self.fail("out/Buildings_Furnitures.uasset polluted with mod "
                          "item names — re-extract vanilla before building")
            self.log("  Buildings template pollution check: clean")

    # ── Config generation ──────────────────────────────────────────────

    def _blueprint_clone_configs(self):
        """Generate per-template --clone-asset configs for all cargo blueprints.

        Returns dict mapping template_path -> {"assets": [...]} config.
        Entries with a "blueprint_template" field use that template;
        all others use self.blueprint_template (SmallBox).
        """
        from collections import defaultdict
        groups = defaultdict(list)

        for entry in self.config["entries"]:
            if entry.get("no_blueprint"):
                # Vehicle-stub cargo (vanilla Raven/FormulaSCM/Terra pattern):
                # a row with ActorClass = None; the key resolves to a Vehicles
                # row, so there is no cargo blueprint to clone.
                continue
            bp_name = entry["blueprint_name"]
            mesh_path = entry.get("mesh_path")
            mass_kg = entry["mass_kg"]

            template = entry.get("blueprint_template",
                                 self.blueprint_template)
            template = self.tpl(template)
            template_name = os.path.splitext(os.path.basename(template))[0]

            asset_spec = {
                "new_name": bp_name,
                "old_name": entry.get("clone_old_name", template_name),
                "new_path": f"/Game/Objects/Mission/Delivery/{bp_name}",
                "rename_exports": True,
                "rename_imports": True,
                "export_patches": [{
                    "match_export": "Mesh",
                    "patches": [
                        {"path": "BodyInstance.MassInKgOverride",
                         "op": "set", "value": mass_kg},
                    ],
                }],
            }

            cargo_flags = entry.get("cargo_flags", 0)
            is_loadable = bool(cargo_flags & (1 | 2 | 8))
            # Only SmallBox needs an explicit BodyInstance collision profile patch;
            # native BoxPalleteC / MTCargo templates already inherit the Cargo
            # collision profile cleanly from Default__MTCargo.Mesh.
            is_smallbox = entry.get("clone_old_name", template_name) == "SmallBox"
            if is_loadable and is_smallbox and "server" not in str(self.template_root):
                asset_spec["export_patches"][0]["patches"].append({
                    "path": "BodyInstance",
                    "op": "set_collision_profile",
                    "profile_name": "Cargo",
                    "channels": [
                        {"channel": "Camera", "response": "ECR_Ignore"},
                        {"channel": "GameTraceChannel3", "response": "ECR_Overlap"},
                    ],
                })

            # Only replace mesh if mesh_path is provided
            if "import_replacements" in entry:
                # Use explicit import_replacements from entry (supports import_index)
                asset_spec["import_replacements"] = entry["import_replacements"]
            elif mesh_path:
                imp_repl = {
                    "match_class": "StaticMesh",
                    "new_package_path": mesh_path,
                    "new_name": mesh_path.split("/")[-1],
                }
                if entry.get("replace_all_meshes"):
                    imp_repl["replace_all"] = True
                asset_spec["import_replacements"] = [imp_repl]

            # Merged-component removal: BoxPalletA-style templates carry several
            # SM_MERGED_StaticMeshActor_* render components (the template's own
            # stacked boxes). A mesh_path swap re-targets the ROOT component only,
            # so the old boxes keep rendering and clip with the new mesh. This
            # patch strips StaticMesh from the merged components so ONLY the
            # swapped root mesh renders.
            if entry.get("remove_merged_meshes"):
                asset_spec["export_patches"].append({
                    "match_export": "SM_MERGED_*",
                    "patches": [
                        {"path": "StaticMesh", "op": "remove"},
                    ],
                })

            # Pass through extra export patches (e.g. position adjustments)
            if "extra_export_patches" in entry:
                asset_spec["export_patches"].extend(entry["extra_export_patches"])

            groups[template].append(asset_spec)

        return {tpl: {"assets": assets} for tpl, assets in groups.items()}

    def _cargo_rows_config(self):
        """Generate --add-rows config for child DataTable.

        Rows are added to a standalone child DataTable (not the parent
        CompositeDataTable), which gets registered via ParentTables.
        """
        rows = []
        composite_rows = []
        # Optional: host hard-ref dump rows in OUR OWN child table instead of a
        # replacement vanilla Cargos_01. Required when another DTF mod already
        # ships Cargos_01 (Schedule_I ships a 148 KB Cargos_01 carrying CocaPaste
        # and friends): our pak sorts later, so shipping Cargos_01 would shadow
        # their rows. Setting "dump_rows_to_child_table": true makes the child
        # table a clone of vanilla Cargos_01, so its import table already holds
        # Ore/M_IronOre and no Cargos_01 needs to ship.
        own_dump = bool(self.config.get("dump_rows_to_child_table"))
        # Dump-surface ref mode:
        #   default / SI_DUMP_HARD -> hard import refs into REPLACEMENT Cargos_01
        #     with use_existing_import (vanilla child already imports Coal/M_Coal;
        #     zero import-table delta = vanilla merge behavior, refs render)
        #   SI_DUMP_SOFT=1  -> child row, soft surface refs (boots, invisible)
        #   default         -> child row, null refs + DumpPileActorClass soft ref
        hard_c01 = not os.environ.get("SI_DUMP_SOFT") and not own_dump
        ref_op = ("set_soft_object" if os.environ.get("SI_DUMP_SOFT")
                  else "set_import_ref")
        for entry in self.config["entries"]:
            patches = [
                {"path": "bDepcreated", "op": "set", "value": False},
                # NOTE: do NOT patch "Name" (string-table GUID FText). Client
                # template rows have no Name property; creating one with a GUID
                # absent from the client's StringTables/Cargo crashes the game
                # during text resolution. Names display via Name2 (MTTextByTexts).
                {"path": "Name2", "op": "set_display_name",
                 "value": entry["display_name"]},
                {"path": "CargoType", "op": "set_enum",
                 "value": entry["cargo_type"]},
                {"path": "WeightRange", "op": "set_vector2d",
                 "x": entry["weight_min"], "y": entry["weight_max"]},
                {"path": "VolumeSize", "op": "set", "value": 1},
                {"path": "SpawnProbability", "op": "set",
                 "value": entry["spawn_probability"]},
                {"path": "NumCargoMin", "op": "set",
                 "value": entry.get("num_cargo_min", 0)},
                {"path": "NumCargoMax", "op": "set",
                 "value": entry.get("num_cargo_max", 1)},
                {"path": "PaymentPer1Km", "op": "set",
                 "value": entry["payment_per_km"]},
                {"path": "PaymentPer1KmMultiplierByMaxWeight",
                 "op": "set", "value": entry.get("payment_multiplier", 2.0)},
                {"path": "PaymentSqrtRatio", "op": "set", "value": entry.get("payment_sqrt_ratio", 1.0)},
                # 0.7.19+: ActorClass is a SoftObjectPropertyData (FSoftObjectPath
                # with PackageName+AssetName), NOT an import reference — writing an
                # ObjectPropertyData here silently breaks class resolution and every
                # cargo renders as the default cube (v0.4.6/v0.4.7 bug, fixed in
                # v0.4.8 via set_soft_object). Keep the full package+asset form.
                ({"path": "ActorClass", "op": "set_soft_object",
                  "package": "None", "asset": "None"}
                 if entry.get("no_blueprint") else
                 {"path": "ActorClass", "op": "set_soft_object",
                  "package": f"/Game/Objects/Mission/Delivery/{entry['blueprint_name']}",
                  "asset": f"{entry['blueprint_name']}_C"}),
                {"path": "DumpPileActorClass", "op": "set_soft_object",
                 "package": "None", "asset": "None"},
                {"path": "BasePayment", "op": "set",
                 "value": entry.get("base_payment", 0)},
                {"path": "GameplayTags", "op": "clear_tags"},
                # Optional gameplay tags (Cargo.* / DeliveryPoint.*): needed
                # when a destination DP's DestinationCargoLimits queries a
                # cargo tag - e.g. Warehouse accepts ANY(Cargo.WarehouseStore);
                # Money shipped nowhere until it carried that tag (0.7.7
                # furniture-store money fix).
                *(([{"path": "GameplayTags", "op": "add_gameplay_tags",
                     "tags": entry["gameplay_tags"]}]
                   if entry.get("gameplay_tags") else [])),
                {"path": "bAllowStacking", "op": "set",
                 "value": entry.get("allow_stacking", False)},
                {"path": "bUseDamage", "op": "set",
                 "value": entry.get("use_damage", bool(entry.get("fragile", 0)))},
                {"path": "Fragile", "op": "set", "value": entry.get("fragile", 0)},
                {"path": "CargoFlags", "op": "set",
                 "value": entry.get("cargo_flags", 11)},
                *(
                    [
                        {"path": "bTimer", "op": "set", "value": True},
                        {"path": "BaseTimeSeconds", "op": "set",
                         "value": entry.get("base_time_seconds", 30)},
                        {"path": "TimerBySpeedKPH", "op": "set",
                         "value": entry.get("timer_by_speed_kph", 40)},
                        {"path": "InTimeTipRange", "op": "set_vector2d",
                         "x": entry.get("tip_min", 1.0),
                         "y": entry.get("tip_max", 3.0)},
                    ]
                    if entry.get("timer")
                    else []
                ),
                # Dump surface mesh/material: only meaningful for Dump-space
                # cargos — the game projects this mesh+material over the dump
                # bed volume (vanilla Coal/Sand/Limestone pattern). Leaving
                # them null renders the cargo invisible in dump beds.
                # Dump-surface refs: see ref_op note above the loop.
                *((
                        ([dict({"path": "DumpCargoSurfaceMesh", "op": ref_op,
                                "package_path": entry["dump_mesh_path"].rsplit("/", 1)[0],
                                "asset_name": entry["dump_mesh_path"].rsplit("/", 1)[1],
                                "use_existing_import": hard_c01,
                                "dedupe_imports": True},
                               **({"class_package": "/Script/Engine", "class_name": "StaticMesh"}
                                  if ref_op == "set_import_ref" else {})),
                          dict({"path": "DumpCargoSurfaceMaterial", "op": ref_op,
                                "package_path": entry["dump_material_path"].rsplit("/", 1)[0],
                                "asset_name": entry["dump_material_path"].rsplit("/", 1)[1],
                                "use_existing_import": hard_c01,
                                "dedupe_imports": True},
                               **({"class_package": "/Script/Engine", "class_name": "MaterialInstanceConstant"}
                                  if ref_op == "set_import_ref" else {}))])
                      + ([{"path": "DumpPileActorClass", "op": "set_soft_object",
                           "package": entry.get("dump_pile_package",
                                                "/Game/Objects/Mission/Delivery/DumpPile/Limestone"),
                           "asset": entry.get("dump_pile_asset", "Limestone_C")}]
                         if ref_op != "set_import_ref" else [])
                    )
                    if entry.get("dump_mesh_path") and entry.get("dump_material_path")
                    else [
                        {"path": "DumpCargoSurfaceMesh", "op": "null_ref"},
                        {"path": "DumpCargoSurfaceMaterial", "op": "null_ref"},
                    ]
                ),
                # Only force bTimer off for non-timer cargos: an unconditional
                # False here overwrote the timer block above, so every
                # "timer": true cargo shipped without a timer.
                *([] if entry.get("timer") else
                  [{"path": "bTimer", "op": "set", "value": False}]),
                {"path": "bHoldingOffsetUsingItemBounds", "op": "set",
                 "value": False},
                {"path": "Colors", "op": "clear_array"},
            ]

            if "cargo_space_types" in entry:
                patches.append({
                    "path": "CargoSpaceTypes", "op": "set_enum_array",
                    "enum_type": "EMTCargoSpaceType",
                    "values": entry["cargo_space_types"],
                })
            elif entry.get("no_blueprint"):
                # Vehicle-only placeholder: no cargo space accepts it.
                patches.append({"path": "CargoSpaceTypes", "op": "clear_array"})

            row = {
                "row_name": entry["row_name"],
                "patches": patches,
            }
            # NOTE: rows must live in a CHILD table — the engine ignores
            # composite inline rows. Rows with hard dump refs go into a
            # REPLACEMENT vanilla Cargos_01 (step 2b1): its cook-native import
            # table already holds Coal/M_Coal, and use_existing_import reuses
            # those slots — zero import-table delta, vanilla merge behavior.
            # Other rows stay in our Cargos_ScheduleI child (soft refs only).
            has_hard_dump = any(
                p.get("op") == "set_import_ref" for p in patches)
            if own_dump:
                # Imports come from the vanilla Cargos_01 clone below.
                rows.append(row)
            else:
                (composite_rows if has_hard_dump else rows).append(row)

        return {
            "output_filename": self.CHILD_TABLE_NAME,
            "rows": rows,
            "composite_rows": composite_rows,
        }

    def _item_rows_config(self):
        """Generate --add-rows config for the Items_Furnitures child table.

        The master /Game/DataAsset/Items/Items is a CompositeDataTable: the
        engine delegates FindRow to the child category tables and IGNORES the
        composite's own inline rows (v0.4.13 bug). The collectibles therefore
        live in the Items_Furnitures child directly (vanilla 441 rows + our
        8), which the composite already includes — no new child table, no
        master patch (v0.4.14 pattern).

        Template row: any furniture row (row-driven mesh + IT_Common_Cargo_C
        placeholder). Furniture rows carry InteractionType::Build + a per-row
        BuildingKey — both neutralized so collectibles don't trigger the
        Build placement flow.
        """
        rows = []
        for entry in self.item_entries:
            mesh = entry["mesh_path"].rstrip("/")
            asset_name = mesh.split("/")[-1]
            display = entry["display_name"]
            patches = [
                {"path": "ItemName", "op": "set_localization_guid",
                 "value": display},
                {"path": "ItemNameTexts", "op": "set_display_name",
                 "value": [display]},
                {"path": "ItemNameAndNumber.Name", "op": "set_localization_guid",
                 "value": display},
                # Per-entry behavior type:
                #   furniture (default): ItemType::Furniture +
                #     InteractionType::Build + a UNIQUE per-row BuildingKey
                #     (vanilla pattern = key == row name) so placement writes
                #     fresh housing-save entries, no collisions.
                #   item: vanilla carryable (Flashlight pattern) —
                #     ItemType::None, InteractionType::None, BuildingKey
                #     None; sellable when not_for_sale is false.
                #   Pocketability flags (vanilla pocketable ground truth:
                #   Flashlight/Cone/Jerrycan/Snowball all identical):
                #     bHoldOnlyItem=false — THE stash-into-inventory flag;
                #       furniture template inherits true = hold-only, the
                #       v0.4.17 "can't put it in my inventory" bug.
                #     bIsPersistence=false — carryables don't persist as
                #       world actors (furniture true = housing-save).
                #     HoldableSocketName=Hand_R_Hold — hand socket, not the
                #       cargo socket (HoldingCargo).
                #     bUseCargoHoldingPose=false,
                #     bHoldingOffsetUsingItemBounds=false,
                #     bTrashByInteraction=false.
                #   bDropable/bSpawnActorOnDrop stay template-true: dropping
                #   still spawns the world actor.
                *(
                    [
                        {"path": "ItemType", "op": "set_enum", "value": "None"},
                        {"path": "BuildingKey", "op": "set_name",
                         "value": "None"},
                        {"path": "InteractionType", "op": "set_enum",
                         "value": "None"},
                        {"path": "bHoldOnlyItem", "op": "set", "value": False},
                        {"path": "bIsPersistence", "op": "set", "value": False},
                        {"path": "HoldableSocketName", "op": "set_name",
                         "value": "Hand_R_Hold"},
                        {"path": "bUseCargoHoldingPose", "op": "set",
                         "value": False},
                        {"path": "bHoldingOffsetUsingItemBounds", "op": "set",
                         "value": False},
                        {"path": "bTrashByInteraction", "op": "set",
                         "value": False},
                    ]
                    if entry.get("type", "furniture") == "item"
                    else [
                        {"path": "ItemType", "op": "set_enum",
                         "value": "Furniture"},
                        {"path": "BuildingKey", "op": "set_name",
                         "value": entry["row_name"]},
                        {"path": "InteractionType", "op": "set_enum",
                         "value": "Build"},
                        # pocketable: opt-in per-entry override — furniture
                        # that can ALSO be stashed into the inventory.
                        # bHoldOnlyItem=False is the stash flag; Build flow,
                        # BuildingKey and bIsPersistence (housing-save) stay
                        # vanilla-furniture. NOTE: no vanilla Furniture row
                        # has bHoldOnlyItem=false (all 441 are true), so this
                        # combo is unproven upstream — fallback is converting
                        # the row to the full item pattern (loses Build).
                        *(
                            [{"path": "bHoldOnlyItem", "op": "set",
                              "value": False}]
                            if entry.get("pocketable") else []
                        ),
                    ]
                ),
                {"path": "StaticMesh", "op": "set_soft_object",
                 "package": mesh, "asset": asset_name},
                {"path": "StaticMeshScale", "op": "set_vector",
                 "x": 1.0, "y": 1.0, "z": 1.0},
                {"path": "MassKg", "op": "set", "value": entry["mass_kg"]},
                {"path": "Cost", "op": "set", "value": entry["cost"]},
                {"path": "MaxStack", "op": "set",
                 "value": entry.get("max_stack", 1)},
                {"path": "bNotForSale", "op": "set",
                 "value": entry.get("not_for_sale", True)},
                {"path": "IconTexture", "op": "set_soft_object",
                 "package": f"/Game/UI/Icons/Item/{entry['icon']}",
                 "asset": entry["icon"]},
            ]
            rows.append({"row_name": entry["row_name"], "patches": patches})

        return {
            "output_filename": "Items_Furnitures",
            "template_row_match": {"ItemType": "EMTItemType::Furniture"},
            "rows": rows,
        }

    def _building_rows_config(self):
        """Generate --add-rows config for the Buildings_Furnitures table.

        The Build-placement flow is a two-table join: the Items row's
        BuildingKey selects a row of the SAME name in
        /Game/DataAsset/Buildings/Buildings_Furnitures, whose
        Steps[0].StaticMeshes map supplies the placed mesh (the generic
        _Common_InventoryProp_C actor has no mesh of its own). A missing
        Buildings row = invisible furniture (v0.4.18 bug: Items rows only).

        Template: Furniture_Drawer_02 (generic InventoryProp pattern). Each
        furniture-type collectible gets a row keyed by its Items row name;
        the cloned StaticMeshes entry is repointed to the collectible mesh.
        NumSlots zeroed (drawer template carries 4 inventory slots).
        """
        rows = []
        for entry in self.item_entries:
            if entry.get("type", "furniture") == "item":
                continue  # pure carryables have no BuildingKey → no Buildings row
            mesh = entry["mesh_path"].rstrip("/")
            asset_name = mesh.split("/")[-1]
            rows.append({
                "row_name": entry["row_name"],
                "patches": [
                    {"path": "Steps[0].StaticMeshes",
                     "op": "set_map_entry_soft_object",
                     "key": "StaticMesh",
                     "package": mesh, "asset": asset_name},
                    {"path": "ItemInventory.NumSlots", "op": "set", "value": 0},
                ],
            })
        return {
            "output_filename": "Buildings_Furnitures",
            "template_row_match": {"RowName": "Furniture_Drawer_02"},
            "rows": rows,
        }

    def _composite_parent_config(self):
        """Generate --patch-export-props config for the parent CompositeDataTable.

        Appends our child DataTable to the ParentTables array so the engine
        discovers and merges our cargo rows at runtime.
        """
        patches = [
            {
                "path": "ParentTables",
                "op": "append_import_to_array",
                "class_package": "/Script/Engine",
                "class_name": "DataTable",
                "package_path": f"/Game/DataAsset/{self.CHILD_TABLE_NAME}",
                "asset_name": self.CHILD_TABLE_NAME,
            },
        ]
        # Import-only children: tables another installed pak owns (e.g. the
        # host's Schedule_I Cargos_ScheduleI). Registration keeps their rows
        # visible while we own the composite.
        for child in self.config.get("compat_extra_children", []):
            patches.append({
                "path": "ParentTables",
                "op": "append_import_to_array",
                "class_package": "/Script/Engine",
                "class_name": "DataTable",
                "package_path": child["new_path"],
                "asset_name": child["new_name"],
            })
        return {"patches": patches}

    def tpl(self, path: str) -> str:
        """Resolve a template path against the template trees.

        Config entries may carry legacy repo-root-relative paths like
        "out/Bed_01.uasset" or "out/server/Toy_Boxes.uasset". Blueprint clone
        bases ALWAYS come from the client-flavor tree (out/client): they are
        materialized by prior client builds and the server pak has always
        shipped client-flavor clone bases from the root out/ tree (proven).
        DP templates (template_path) go through resolve_tp()/template_root
        instead, so server builds get server-flavor DPs.
        """
        if os.path.isabs(path):
            return path
        parts = path.replace(os.sep, "/").split("/", 2)
        if parts[0] == "out" and len(parts) >= 2:
            rest = "/".join(parts[2:]) if parts[1] in ("client", "server") \
                else "/".join(parts[1:])
            flavored = os.path.join(self.repo_root, "out", "client", rest)
            # Legacy flat trees (a single out/ with no per-flavor subdirs)
            # still exist in older worktrees; fall back to them rather than
            # failing every blueprint clone in those trees.
            if os.path.exists(flavored) or not os.path.exists(
                    os.path.join(self.repo_root, path)):
                return flavored
            return os.path.join(self.repo_root, path)
        return os.path.join(self.repo_root, path)

    def _copy_parent_class_assets(self, template: str, dest_dir: str, dp_name: str):
        """Copy a DP template's BlueprintGeneratedClass parent assets next to
        the patch output so UAssetAPI can resolve parent schemas at WRITE time.

        The usmap lacks some game classes (e.g. Farm_Base__C); UAssetAPI then
        falls back to reading the parent's .uasset from the template's own
        directory. The patch op writes into a flat working dir, so without
        this copy the parent lookup fails, the unversioned header skips
        properties, and the written stream desyncs (client TArray crash).
        """
        try:
            dump, _ = self._dump_uasset(os.path.abspath(template), "Parent-class scan")
        except Exception as e:
            self.log(f"  WARNING: parent-class scan failed for {dp_name}: {e}")
            return
        template_dir = os.path.dirname(os.path.abspath(template))
        for line in dump.splitlines():
            if "Class=BlueprintGeneratedClass" not in line:
                continue
            pkg = ""
            for part in line.split(","):
                part = part.strip()
                if part.startswith("ClassPkg="):
                    pkg = part[len("ClassPkg="):].strip()
                    break
            if not pkg:
                continue
            parent_name = pkg.rsplit("/", 1)[-1]
            parent_asset = os.path.join(template_dir, parent_name + ".uasset")
            if not os.path.isfile(parent_asset):
                continue
            if os.path.abspath(parent_asset) == os.path.abspath(template):
                continue
            os.makedirs(dest_dir, exist_ok=True)
            for ext in (".uasset", ".uexp"):
                src = os.path.join(template_dir, parent_name + ext)
                if os.path.isfile(src):
                    shutil.copy2(src, os.path.join(dest_dir, parent_name + ext))
            self.log(f"  Copied parent class asset {parent_name} for {dp_name}")

    def _validate_recipes_config(self):
        """Fail fast on schema mistakes in recipe_entries.json that would
        otherwise be silently ignored and leave vanilla template recipes intact."""
        cfg = self.recipe_config
        errors = []
        allowed_top = {
            "sources", "sinks", "transforms", "catalysts",
            "storage", "demand", "demand_configs",
            "cdo_patches", "export_patches", "passive_supplies", "delivery_points",
            "delivery_point_pak_dir",
            "comment", "_comment", "description", "version",
        }
        for k in cfg:
            if k not in allowed_top:
                hint = " (use 'transforms' instead of 'recipes')" if k == "recipes" else ""
                errors.append(f"Unknown top-level key {k!r} in {self.recipes_path}{hint}")

        for section in ("sources", "sinks", "transforms"):
            for i, entry in enumerate(cfg.get(section, [])):
                dp = entry.get("delivery_point", f"#{i}")
                if "transforms" in entry:
                    errors.append(
                        f"{section}[{dp}] uses 'transforms' instead of required 'recipes'"
                    )
                if "replace_production" in entry:
                    errors.append(
                        f"{section}[{dp}] uses 'replace_production' instead of "
                        f"required 'replace_production_configs'"
                    )
                recipes = entry.get("recipes")
                if entry.get("replace_production_configs") and not recipes:
                    errors.append(
                        f"{section}[{dp}] sets replace_production_configs=true but has no 'recipes'"
                    )
                if isinstance(recipes, list):
                    for j, rec in enumerate(recipes):
                        if "inputs" in rec:
                            errors.append(
                                f"{section}[{dp}].recipes[{j}] uses 'inputs' "
                                f"instead of required 'input_cargos'"
                            )
                        if "outputs" in rec:
                            errors.append(
                                f"{section}[{dp}].recipes[{j}] uses 'outputs' "
                                f"instead of required 'output_cargos'"
                            )
        for i, item in enumerate(cfg.get("export_patches", [])):
            if not isinstance(item, dict) or not item.get("delivery_point") or not isinstance(item.get("exports"), list):
                errors.append(
                    f"export_patches[{i}] must have 'delivery_point' and 'exports' list"
                )
        errors.extend(validate_recipe_storage_demand_config(cfg))
        for msg in check_oversize_dp_parity(self.config, cfg):
            dp_name = msg.split(":", 1)[0]
            # Fail hard for custom Factory_Bottle-derived DPs; warn for vanilla templates.
            if any(
                item.get("delivery_point") == dp_name
                and "Factory_Bottle" in str(item.get("template_path", ""))
                for sec in ("transforms", "sources", "cdo_patches")
                for item in cfg.get(sec, [])
            ):
                errors.append(msg)
            else:
                self.log(f"  WARNING: {msg}")
        if errors:
            self.fail("Recipe config validation failed:\n  - " + "\n  - ".join(errors))

    def _recipe_cdo_config(self, dp_name, recipes, storage_entries,
                          demand_entries=None, cdo_patches=None,
                          replace_production_configs=False,
                          replace_storage=True, passive_entries=None,
                          replace_passive=False, replace_demand=False):
        """Generate --patch-cdo-arrays config for a delivery point."""
        arrays = []

        if recipes:
            entries = []
            for mode, recipe in recipes:
                patches = self._recipe_patches(mode, recipe)
                entries.append({"patches": patches})

            arrays.append({
                "property_name": "ProductionConfigs",
                "template_source": os.path.join(
                    self.repo_root, self.template_root, "Factory_Toy.uasset"),
                "entries": entries,
                "replace": replace_production_configs,
            })

        if demand_entries is not None:
            entries = []
            for entry in demand_entries:
                cargo_key = entry.get("cargo_key", None)
                patches = [
                    {"path": "CargoType", "op": "set_enum",
                     "value": entry.get("cargo_type", "None")},
                ]
                if cargo_key is not None:
                    patches.append({"path": "CargoKey", "op": "set_name",
                                    "value": cargo_key})
                else:
                    patches.append({"path": "CargoKey", "op": "null_ref"})
                patches.extend([
                    {"path": "PaymentMultiplier", "op": "set",
                     "value": entry.get("payment_multiplier", 1)},
                    {"path": "MaxStorage", "op": "set",
                     "value": entry.get("max_storage", 0)},
                ])
                entries.append({"patches": patches})

            arrays.append({
                "property_name": "DemandConfigs",
                "template_source": os.path.join(
                    self.repo_root, self.template_root, "Resident.uasset"),
                "entries": entries,
                # Vanilla template ships {Fuel: 50, None: 10}; a converter whose
                # recipe needs more fuel than 50 must replace it, otherwise the
                # point refuses deliveries past 50 and the recipe never fills.
                "replace": replace_demand,
            })

        if storage_entries is not None:
            entries = []
            for entry in storage_entries:
                patches = [
                    {"path": "CargoType", "op": "set_enum",
                     "value": entry.get("cargo_type", "None")},
                    {"path": "CargoKey", "op": "set_name",
                     "value": entry["cargo_key"]},
                    {"path": "MaxStorage", "op": "set",
                     "value": entry.get("max_storage", 10)},
                ]
                # Clear random range
                patches.append({
                    "path": "MaxStorageRandomRange.X", "op": "set", "value": 0})
                patches.append({
                    "path": "MaxStorageRandomRange.Y", "op": "set", "value": 0})
                entries.append({"patches": patches})

            arrays.append({
                "property_name": "StorageConfigs",
                "template_source": os.path.join(
                    self.repo_root, self.template_root, "Factory_Toy.uasset"),
                # replace=True kills the DP's vanilla CargoType-keyed storage
                # (CourierService: SmallPackage 50 / LargePackage 6). A storage
                # section can opt into append mode via "replace_storage": false.
                "replace": replace_storage,
                "entries": entries,
            })

        # PassiveSupplies spawns deliveries unconditionally regardless of
        # InputInventory / OutputInventory (harbor/terminal behavior). Converters
        # driven by ProductionConfigs should pass an explicit empty list ([])
        # with replace=True to clear inherited template rows such as Factory_Bottle
        # -> GlassBottleBox. Template MUST be an asset whose cooked CDO really
        # serialises PassiveSupplies (Factory_Bottle.uasset under 0.7.20).
        if passive_entries is not None:
            entries = []
            for entry in passive_entries:
                patches = [
                    {"path": "CargoType", "op": "set_enum",
                     "value": entry.get("cargo_type", "None")},
                    {"path": "CargoKey", "op": "set_name",
                     "value": entry["cargo_key"]},
                    {"path": "MinNumCargoPerDelivery", "op": "set",
                     "value": entry.get("min_cargo", 1)},
                    {"path": "MaxNumCargoPerDelivery", "op": "set",
                     "value": entry.get("max_cargo", 2)},
                    {"path": "MaxDeliveries", "op": "set",
                     "value": entry.get("max_deliveries", 3)},
                    {"path": "Priority", "op": "set",
                     "value": entry.get("priority", 0)},
                ]
                entries.append({"patches": patches})

            tpl_asset = (
                passive_entries[0].get("template_asset", "Factory_Bottle.uasset")
                if passive_entries and isinstance(passive_entries[0], dict)
                else "Factory_Bottle.uasset"
            )
            arrays.append({
                "property_name": "PassiveSupplies",
                "template_source": os.path.join(
                    self.repo_root, self.template_root, tpl_asset),
                "replace": replace_passive,
                "entries": entries,
            })

        result = {
            "output_filename": dp_name,
            "arrays": arrays,
        }
        if cdo_patches:
            result["cdo_patches"] = cdo_patches
        return result

    def _recipe_patches(self, mode, recipe):
        """Generate patches for a single production config entry."""
        if mode == "transform":
            # Support both singular ("input_cargo" + "input_count") and plural
            # ("input_cargos" as a {cargo: count} dict, for multi-input recipes).
            if "input_cargos" in recipe:
                input_map = dict(recipe["input_cargos"])
            else:
                input_map = {recipe["input_cargo"]: recipe.get("input_count", 1)}
            if "output_cargos" in recipe:
                output_map = dict(recipe["output_cargos"])
            else:
                output_map = {recipe["output_cargo"]: recipe.get("output_count", 1)}
            production_time = recipe["production_time"]
            hidden = recipe.get("hidden", False)
            speed_mult = recipe.get("speed_multiplier", 1)
        elif mode == "source":
            input_map = {}
            output_map = {recipe["cargo"]: 1}
            production_time = recipe["production_time"]
            hidden = recipe.get("hidden", False)
            speed_mult = recipe.get("speed_multiplier", 1)
        elif mode == "catalyst":
            input_map = {recipe["cargo"]: recipe.get("count", 1)}
            output_map = {}
            production_time = recipe["production_time"]
            hidden = recipe.get("hidden", False)
            speed_mult = recipe.get("speed_multiplier", 2)
        else:  # sink
            input_map = {recipe["cargo"]: 1}
            output_map = {}
            production_time = recipe["production_time"]
            hidden = recipe.get("hidden", True)
            speed_mult = recipe.get("speed_multiplier", 1)

        return [
            {"path": "InputCargos", "op": "set_name_int_map",
             "value": input_map},
            {"path": "OutputCargos", "op": "set_name_int_map",
             "value": output_map},
            {"path": "InputCargoTypes", "op": "clear_map"},
            {"path": "OutputCargoTypes", "op": "clear_map"},
            {"path": "InputCargoGameplayTagQuery", "op": "clear_tag_query"},
            {"path": "OutputCargoRowGameplayTagQuery", "op": "clear_tag_query"},
            {"path": "bStoreInputCargo", "op": "set", "value": False},
            {"path": "ProductionTimeSeconds", "op": "set",
             "value": production_time},
            {"path": "ProductionSpeedMultiplier", "op": "set",
             "value": speed_mult},
            {"path": "LocalFoodSupply", "op": "set", "value": 0},
            {"path": "bHidden", "op": "set", "value": hidden},
            # TimeSinceLastProduction / ProductionFlags are RUNTIME state —
            # deliberately not patched: they're absent from some classes'
            # usmap schemas (write-time FormatException if auto-added), and
            # zero-valued absence was proven fine by the live 0.4.8 faucet.
        ]

    # ── Build hooks ────────────────────────────────────────────────────

    def transform_assets(self):
        """Patch templates into new cargo blueprints."""
        self.log_step(1, "Patch cargo blueprints")
        self.blueprints_output_dir = os.path.join(self.build_dir, "blueprints")
        os.makedirs(self.blueprints_output_dir)

        configs = self._blueprint_clone_configs()
        for template_path, config in configs.items():
            self.run_generic("--clone-asset", config,
                             template_path, self.blueprints_output_dir,
                             "clone-blueprints")
        for entry in self.config.get("entries", []):
            bp_name = entry.get("blueprint_name")
            if not bp_name or not entry.get("mesh_path"):
                continue
            bp_uasset = os.path.join(self.blueprints_output_dir, bp_name, f"{bp_name}.uasset")
            if not os.path.isfile(bp_uasset):
                continue
            tpl = entry.get("blueprint_template", self.blueprint_template)
            tpl_name = entry.get("clone_old_name") or os.path.splitext(os.path.basename(tpl))[0]
            try:
                stdout, stderr = self._dump_uasset(bp_uasset, "Cargo BP collision gate")
            except RuntimeError as exc:
                self.fail(f"Cargo BP dump failed for {bp_name}: {exc}")
            bp_errs = check_cargo_bp_collision_gate(
                bp_name,
                stdout + "\n" + stderr,
                template_name=tpl_name,
                expect_custom_mesh=bool(entry.get("mesh_path")),
            )
            if bp_errs:
                self.fail("Cargo BP collision gate failed:\n  - " + "\n  - ".join(bp_errs))

    def register_in_tables(self):
        """Create child DataTable and register in parent CompositeDataTable."""
        # Resolve Cargos template (base game or compat mod) unless child-only
        cargos_template = None
        if not self.config.get("skip_parent_composite"):
            cargos_template = self.resolve_template_with_compat(
                self.cargos_template, self.CARGOS_PAK_PATH,
            )

        # Step 2a: Clone Cargos_Deprecated → Cargos_ScheduleI (renames internal paths)
        self.log_step("2a", f"Clone child DataTable ({self.CHILD_TABLE_NAME})")
        clone_dir = os.path.join(self.build_dir, "child_clone")
        os.makedirs(clone_dir)

        # Which vanilla table the child is cloned from. Cargos_Deprecated is the
        # default (soft refs only). When hard dump refs must live in OUR child
        # table we clone vanilla Cargos_01 instead: its cook-native import table
        # already carries Ore/M_IronOre, so use_existing_import reuses the slots.
        own_dump = bool(self.config.get("dump_rows_to_child_table"))
        clone_source_name = "Cargos_01" if own_dump else "Cargos_Deprecated"
        clone_template = self.child_table_template
        if own_dump:
            clone_template = os.path.join(self.repo_root, "out", "Cargos_01.uasset")
            if not os.path.exists(clone_template):
                raise SystemExit(
                    f"dump_rows_to_child_table needs the vanilla table {clone_template}")

        clone_config = {
            "assets": [{
                "new_name": self.CHILD_TABLE_NAME,
                "old_name": clone_source_name,
                "new_path": f"/Game/DataAsset/{self.CHILD_TABLE_NAME}",
                "rename_exports": True,
                "rename_imports": True,
                "patch_namemap_0": True,
            }],
        }
        self.run_generic("--clone-asset", clone_config,
                         clone_template, clone_dir,
                         "clone-child-table")

        # Step 2b: Add cargo rows to the cloned child table
        self.log_step("2b", f"Add cargo rows to {self.CHILD_TABLE_NAME}")
        self.child_table_output_dir = os.path.join(self.build_dir, "child_table")
        os.makedirs(self.child_table_output_dir)

        cloned_child = os.path.join(
            clone_dir, self.CHILD_TABLE_NAME, f"{self.CHILD_TABLE_NAME}.uasset")
        config = self._cargo_rows_config()
        if own_dump:
            # The clone carries every vanilla Cargos_01 row; keep only ours so
            # the child table cannot shadow vanilla/Schedule_I content.
            config["keep_only_rows"] = [e["row_name"] for e in self.config["entries"]]
        self.run_generic("--add-rows", config,
                         cloned_child, self.child_table_output_dir,
                         "add-cargo-rows-child")

        # Step 2b1: rows carrying HARD dump refs (e.g. CocaPaste) are added to
        # a REPLACEMENT vanilla Cargos_01 — the child table that already hosts
        # all vanilla rows including dump rows with hard refs. Its cook-native
        # import table already holds Coal/M_Coal; use_existing_import reuses
        # those slots (zero import-table delta). No alignment, no new imports.
        c01_staging = None
        if config.get("composite_rows"):
            self.log_step("2b1", "Add hard-ref dump rows to replacement Cargos_01")
            c01_dir = os.path.join(self.build_dir, "cargos_01")
            os.makedirs(c01_dir, exist_ok=True)
            c01_template = os.path.join(self.repo_root, self.template_root,
                                        "Cargos_01.uasset")
            if not os.path.exists(c01_template):
                c01_template = os.path.join(self.repo_root, "out",
                                            "Cargos_01.uasset")
            self.run_generic("--add-rows",
                             {"output_filename": "Cargos_01",
                              "rows": config["composite_rows"]},
                             c01_template,
                             c01_dir,
                             "add-dump-rows-cargos01")
            c01_staging = os.path.join(c01_dir, "Cargos_01.uasset")

        # Step 2b2: (removed) import-table alignment — superseded by hosting
        # hard-ref rows in a replacement Cargos_01 with zero import delta.

        # Step 2c: Patch parent CompositeDataTable to register child (unless child-only)
        if self.config.get("skip_parent_composite"):
            self.log_step("2c", "Skipping parent CompositeDataTable (skip_parent_composite=true)")
            self.cargos_output_dir = None
        else:
            self.log_step("2c", "Register child in parent CompositeDataTable")
            self.cargos_output_dir = os.path.join(self.build_dir, "cargos")
            os.makedirs(self.cargos_output_dir)

            parent_config = self._composite_parent_config()
            self.run_generic("--patch-export-props", parent_config,
                             cargos_template, self.cargos_output_dir,
                             "patch-composite-parent")

        # Stage the replacement Cargos_01 (same DataAsset folder as Cargos).
        if c01_staging and os.path.exists(c01_staging):
            self.stage_asset(c01_staging, "DataAsset", name="Cargos_01")

        # Step 2d: custom item rows — appended to the Items_Furnitures child
        # table (the master Items composite already includes it as a parent;
        # v0.4.14's separate child + ParentTables patch is superseded).
        if self.item_entries:
            self.log_step("2d", "Add collectible item rows to Items_Furnitures")
            items_dir = os.path.join(self.build_dir, "items")
            self.items_output_dir = items_dir
            os.makedirs(items_dir)
            config = self._item_rows_config()
            self.run_generic("--add-rows", config, self.items_furnitures_template,
                             items_dir, "add-item-rows")

            # Step 2e: matching Buildings_Furnitures rows — the Build flow
            # joins Items.BuildingKey → Buildings_Furnitures row for the
            # placed mesh. Missing row = invisible placement (v0.4.18 bug).
            if any(e.get("type", "furniture") != "item" for e in self.item_entries):
                self.log_step("2e", "Add furniture rows to Buildings_Furnitures")
                buildings_dir = os.path.join(self.build_dir, "buildings")
                self.buildings_output_dir = buildings_dir
                os.makedirs(buildings_dir)
                config = self._building_rows_config()
                self.run_generic("--add-rows", config,
                                 self.buildings_furnitures_template,
                                 buildings_dir, "add-building-rows")

        # Step: Add production config recipes
        self.log_step(3, "Add delivery point recipes")
        self._validate_recipes_config()
        self.recipes_output_dir = os.path.join(self.build_dir, "recipes")
        os.makedirs(self.recipes_output_dir)

        # Group all work by delivery_point
        work_by_dp = {}  # {dp_name: {"template": path, "recipes": [...], "storage": [...], "demand": [...], "cdo": [...]}}

        def resolve_tp(entry):
            tp = entry["template_path"]
            if os.path.isabs(tp):
                return tp
            # Legacy configs may carry an "out/" or "out/client/" prefix; the
            # active --template-root decides which build's templates are used.
            for prefix in ("out/client/", "out/server/", "out/"):
                if tp.startswith(prefix):
                    tp = tp[len(prefix):]
                    break
            return os.path.join(self.repo_root, self.template_root, tp)

        def get_work(dp_name, template_entry):
            return work_by_dp.setdefault(dp_name, {
                "template": resolve_tp(template_entry), "recipes": [],
                "storage": [], "demand": [], "cdo": None, "supplies": [],
                "export_patches": [],
                "has_passive": False,
                "allow_passive_on_converter": False,
                "replace_passive": False,
                "replace_production_configs": template_entry.get("replace_production_configs", False),
                "replace_storage": True})

        for section, mode in [("sources", "source"), ("sinks", "sink"),
                               ("transforms", "transform"),
                               ("catalysts", "catalyst")]:
            for dp in self.recipe_config.get(section, []):
                dp_name = dp["delivery_point"]
                work = get_work(dp_name, dp)
                for recipe in dp["recipes"]:
                    work["recipes"].append((mode, recipe))

        for dp in self.recipe_config.get("storage", []):
            dp_name = dp["delivery_point"]
            work = get_work(dp_name, dp)
            work["has_storage"] = True
            work["replace_storage"] = dp.get("replace_storage", True)
            for entry in dp["entries"]:
                work["storage"].append(entry)

        for dp in self.recipe_config.get("demand_configs", []):
            dp_name = dp["delivery_point"]
            work = get_work(dp_name, dp)
            work["has_demand"] = True
            work["replace_demand"] = dp.get("replace", False)
            for entry in dp["entries"]:
                work["demand"].append(entry)

        for dp in self.recipe_config.get("passive_supplies", []):
            dp_name = dp["delivery_point"]
            work = get_work(dp_name, dp)
            work["has_passive"] = True
            work["replace_passive"] = dp.get("replace", True)
            work["allow_passive_on_converter"] = bool(dp.get("allow_passive_on_converter", False))
            for entry in dp["entries"]:
                work["supplies"].append(entry)

        for dp in self.recipe_config.get("cdo_patches", []):
            dp_name = dp["delivery_point"]
            work = get_work(dp_name, dp)
            work["cdo"] = dp.get("patches", [])

        for dp in self.recipe_config.get("export_patches", []):
            dp_name = dp["delivery_point"]
            work = get_work(dp_name, dp)
            work["export_patches"].extend(dp.get("exports", []))

        # Clone+rename templates that differ from target delivery point name
        cloned_templates = {}
        for dp_name, work in work_by_dp.items():
            template_basename = os.path.splitext(os.path.basename(work["template"]))[0]
            if template_basename != dp_name:
                clone_dir = os.path.join(self.build_dir, "dp_clones", dp_name)
                os.makedirs(clone_dir, exist_ok=True)
                clone_config = {
                    "assets": [{
                        "new_name": dp_name,
                        "old_name": template_basename,
                        "new_path": f"/Game/Objects/Mission/Delivery/DeliveryPoint/{dp_name}",
                        "rename_exports": True,
                        "rename_imports": True,
                        "patch_namemap_0": True,
                    }],
                }
                self.run_generic("--clone-asset", clone_config,
                                 work["template"], clone_dir,
                                 f"clone-dp-{dp_name}")
                cloned_templates[dp_name] = os.path.join(clone_dir, dp_name, f"{dp_name}.uasset")
                self.log(f"  Cloned {template_basename} -> {dp_name}")

        # Process each delivery point
        self._seen_dp_guids = {}
        for dp_name, work in work_by_dp.items():
            template = cloned_templates.get(dp_name, work["template"])
            self._copy_parent_class_assets(template, self.recipes_output_dir, dp_name)
            cdo_patches = list(work["cdo"] or [])
            tpl_stem = os.path.splitext(os.path.basename(work["template"]))[0]
            if tpl_stem != dp_name and not any(
                p.get("path") == "DeliveryPointGuid" for p in cdo_patches
            ):
                cdo_patches.append({
                    "path": "DeliveryPointGuid",
                    "op": "set_or_create_guid",
                    "value": dp_cdo_guid(dp_name),
                })
            config = self._recipe_cdo_config(
                dp_name, work["recipes"],
                work["storage"] if work.get("has_storage") else None,
                demand_entries=work["demand"] if work.get("has_demand") else None,
                cdo_patches=cdo_patches if cdo_patches else None,
                replace_production_configs=work.get("replace_production_configs", False),
                replace_storage=work.get("replace_storage", True),
                passive_entries=work["supplies"] if work.get("has_passive") else None,
                replace_passive=work.get("replace_passive", False),
                replace_demand=work.get("replace_demand", False))
            self.run_generic("--patch-cdo-arrays", config,
                             template, self.recipes_output_dir,
                             f"recipes-{dp_name}")
            if work.get("export_patches"):
                dp_built = os.path.join(self.recipes_output_dir, f"{dp_name}.uasset")
                exp_dir = os.path.join(self.build_dir, "dp_export_patches", dp_name)
                os.makedirs(exp_dir, exist_ok=True)
                exp_cfg = {
                    "output_filename": dp_name,
                    "exports": work["export_patches"],
                }
                self.run_generic("--patch-named-exports", exp_cfg,
                                 dp_built, exp_dir,
                                 f"dp-exports-{dp_name}")
                for ext in (".uasset", ".uexp"):
                    patched_f = os.path.join(exp_dir, f"{dp_name}{ext}")
                    if os.path.isfile(patched_f):
                        shutil.copy2(patched_f, os.path.join(self.recipes_output_dir, f"{dp_name}{ext}"))
            self._verify_dp_dump(dp_name, work)

    def _verify_dp_dump(self, dp_name, work):
        """Post-build dump-gate: assert 0 unversioned-schema warnings and that
        patched ProductionConfigs / StorageConfigs actually landed in the CDO."""
        assert self.recipes_output_dir is not None
        dp_uasset = os.path.join(self.recipes_output_dir, f"{dp_name}.uasset")
        if not os.path.isfile(dp_uasset):
            self.fail(f"Dump-gate: expected built DP missing: {dp_uasset}")
        try:
            stdout, stderr = self._dump_uasset(dp_uasset, "Dump-gate")
        except RuntimeError as exc:
            self.fail(f"Dump-gate: UAssetTool --dump failed for {dp_name}: {exc}")
        out = stdout + "\n" + stderr
        warns = [
            l.strip() for l in out.splitlines()
            if "WARNING:" in l and "MTDelivery" in l
        ]
        if warns:
            self.fail(
                f"Dump-gate failed for {dp_name}: {len(warns)} MTDelivery struct warning(s) "
                f"(possible unversioned struct / Mappings.usmap mismatch): {warns[0]}"
            )
        if work.get("recipes"):
            lines = out.splitlines()
            prod_block = []
            in_prod = False
            for l in lines:
                if "ProductionConfigs (Array[" in l:
                    in_prod = True
                    prod_block.append(l)
                elif in_prod:
                    if l.startswith("    ") and not l.startswith("      ") and l.strip():
                        in_prod = False
                    else:
                        prod_block.append(l)
            prod_text = "\n".join(prod_block)
            if not prod_block or "ProductionConfigs (Array[0])" in prod_text:
                self.fail(f"Dump-gate failed for {dp_name}: ProductionConfigs empty after patching")
            recipe_failures = check_recipe_gate(
                dp_name, out, expected_production_configs(work["recipes"]),
                exact=bool(work.get("replace_production_configs", False)))
            if recipe_failures:
                self.fail(
                    "Dump-gate failed for " + dp_name + ":\n  "
                    + "\n  ".join(recipe_failures))
        if work.get("storage") and "StorageConfigs (Array[0])" in out:
            self.fail(f"Dump-gate failed for {dp_name}: StorageConfigs is Array[0]")

        # Display-name gate: a text patch against a property that the parent CDO never
        # serialised is a silent no-op, and the player sees a blank factory name.
        dp_uexp = os.path.join(self.recipes_output_dir, f"{dp_name}.uexp")
        uexp_bytes = b""
        if os.path.isfile(dp_uexp):
            with open(dp_uexp, "rb") as fh:
                uexp_bytes = fh.read()
        name_failures = check_dp_name_gate(
            dp_name, out, uexp_bytes, expected_name_patches(work.get("cdo"))
        )
        if name_failures:
            self.fail(
                "Dump-gate failed for "
                + dp_name
                + ":\n  "
                + "\n  ".join(name_failures)
            )

        # Storage / Demand / MaxStorage dump-gate
        recipe_inputs = {}
        for mode, rec in work.get("recipes", []):
            if mode == "sink":
                c = rec.get("cargo")
                q = int(rec.get("consume_count", rec.get("count", 1)))
                if c:
                    recipe_inputs[c] = max(recipe_inputs.get(c, 0), q)
            elif mode in ("converter", "catalyst"):
                c = rec.get("input_cargo")
                q = int(rec.get("input_count", 1))
                if c:
                    recipe_inputs[c] = max(recipe_inputs.get(c, 0), q)
            elif mode == "transform":
                for c, q in (rec.get("input_cargos") or {}).items():
                    recipe_inputs[c] = max(recipe_inputs.get(c, 0), int(q))

        tpl_stem = os.path.splitext(os.path.basename(work["template"]))[0]
        is_custom = tpl_stem != dp_name
        sd_failures = check_dp_storage_demand_gate(
            dp_name,
            out,
            recipe_inputs,
            is_custom_dp=is_custom,
            expected_storage=work["storage"] if (is_custom and work.get("has_storage")) else None,
            expected_demand=work["demand"] if (is_custom and work.get("has_demand")) else None,
        )
        if sd_failures:
            self.fail(
                "Dump-gate failed for "
                + dp_name
                + ":\n  "
                + "\n  ".join(sd_failures)
            )

        spawn_exp_failures = check_dp_spawn_and_exports_gate(
            dp_name,
            out,
            cdo_patches=work.get("cdo"),
            expected_exports=work.get("export_patches"),
        )
        if spawn_exp_failures:
            self.fail(
                "Dump-gate failed for "
                + dp_name
                + ":\n  "
                + "\n  ".join(spawn_exp_failures)
            )

        ps_failures = check_dp_passive_supplies_gate(
            dp_name,
            out,
            recipe_inputs,
            is_custom_dp=is_custom,
            expected_passive=work["supplies"] if (is_custom and work.get("has_passive")) else None,
            allow_passive_on_converter=bool(work.get("allow_passive_on_converter", False)),
            template_stem=tpl_stem,
        )
        if ps_failures:
            self.fail(
                "Dump-gate failed for "
                + dp_name
                + ":\n  "
                + "\n  ".join(ps_failures)
            )

        guid_failures = check_dp_guid_gate(
            dp_name,
            out,
            is_custom_dp=is_custom,
            seen_guids=getattr(self, "_seen_dp_guids", None),
        )
        if guid_failures:
            self.fail(
                "Dump-gate failed for "
                + dp_name
                + ":\n  "
                + "\n  ".join(guid_failures)
            )

    def assemble_pak(self):
        """Stage DataTables, blueprints, and delivery point assets."""
        self.log_step(4, "Assemble PAK directory")

        # Parent CompositeDataTable (Cargos.uasset with updated ParentTables)
        if self.cargos_output_dir is not None:
            cargos_asset = os.path.join(self.cargos_output_dir, "Cargos.uasset")
            self.stage_datatable(cargos_asset, "Cargos", "DataAsset")

        # Child DataTable (Cargos_ScheduleI.uasset with our cargo rows)
        child_asset = os.path.join(
            self.child_table_output_dir, f"{self.CHILD_TABLE_NAME}.uasset")
        self.stage_datatable(child_asset, self.CHILD_TABLE_NAME, "DataAsset")

        # Cargo blueprints
        for name in self.cargo_names:
            bp_asset = os.path.join(
                self.blueprints_output_dir, name, f"{name}.uasset")
            if os.path.exists(bp_asset):
                self.stage_asset(bp_asset, "Objects/Mission/Delivery", name=name)

        # Delivery point assets
        all_dps = set()
        for section in ["sources", "sinks", "transforms"]:
            for dp in self.recipe_config.get(section, []):
                all_dps.add(dp["delivery_point"])
        for dp in self.recipe_config.get("storage", []):
            all_dps.add(dp["delivery_point"])
        for dp in self.recipe_config.get("demand_configs", []):
            all_dps.add(dp["delivery_point"])
        for dp in self.recipe_config.get("export_patches", []):
            all_dps.add(dp["delivery_point"])

        for dp_name in all_dps:
            dp_asset = os.path.join(self.recipes_output_dir, f"{dp_name}.uasset")
            if os.path.exists(dp_asset):
                self.stage_asset(
                    dp_asset,
                    "Objects/Mission/Delivery/DeliveryPoint",
                    name=dp_name,
                )

        # Custom cooked cargo meshes/materials in <config_dir>/meshes/ -> AMC/Cargo/
        mesh_dir = os.path.join(os.path.dirname(os.path.abspath(self.config_path)), "meshes")
        for entry in self.config.get("entries", []):
            mp = str(entry.get("mesh_path", ""))
            if mp.startswith("/Game/AMC/Cargo/"):
                mesh_name = mp.rsplit("/", 1)[-1]
                for ext in (".uasset", ".uexp"):
                    req_path = os.path.join(mesh_dir, mesh_name + ext)
                    if not os.path.isfile(req_path):
                        self.fail(
                            f"Cargo {entry.get('row_name')} references {mp} but cooked mesh file "
                            f"is missing: {req_path}"
                        )
        if os.path.isdir(mesh_dir):
            staged_meshes = 0
            for fname in sorted(os.listdir(mesh_dir)):
                if not fname.endswith(".uasset"):
                    continue
                asset_name = fname[:-7]
                if asset_name.startswith("M_AMC_"):
                    self.log(f"  Skipping mod-owned material asset {fname} (vanilla MICs only)")
                    continue
                asset_path = os.path.join(mesh_dir, fname)
                if asset_name.startswith("SM_"):
                    try:
                        stdout, stderr = self._dump_uasset(asset_path, "Material/collision dump")
                    except RuntimeError as exc:
                        self.fail(f"Mesh dump failed for {fname}: {exc}")
                    dump_combined = stdout + "\n" + stderr
                    errs = material_errors(dump_combined, asset_name)
                    if errs:
                        self.fail("Material validation failed:\n  - " + "\n  - ".join(errs))
                    col_errs = check_cargo_mesh_collision_gate(asset_name, dump_combined)
                    if col_errs:
                        self.fail("Cargo mesh collision gate failed:\n  - " + "\n  - ".join(col_errs))
                self.stage_asset(asset_path, "AMC/Cargo", name=asset_name)
                staged_meshes += 1
            if staged_meshes:
                self.log(f"  Staged {staged_meshes} custom cooked mesh/material asset(s) to AMC/Cargo")

        # Items_Furnitures child table (vanilla 441 rows + our collectibles).
        # The master Items composite is NOT shipped — it already lists
        # Items_Furnitures in ParentTables, so the vanilla master resolves
        # our rows. Version-discipline: full replacement of the child, must
        # be re-extracted/rebuilt per game version.
        if self.item_entries and self.items_output_dir:
            child_asset = os.path.join(
                self.items_output_dir, "Items_Furnitures.uasset")
            self.stage_datatable(
                child_asset, "Items_Furnitures", "DataAsset/Items")

        # Buildings_Furnitures table (vanilla 441 rows + furniture-type
        # collectibles) — supplies the placed mesh via Items.BuildingKey
        # join. Full replacement, re-extracted per game version.
        if self.item_entries and self.buildings_output_dir:
            buildings_asset = os.path.join(
                self.buildings_output_dir, "Buildings_Furnitures.uasset")
            self.stage_datatable(
                buildings_asset, "Buildings_Furnitures", "DataAsset/Buildings")

    def print_summary(self):
        self.log(f"  Cargos: {', '.join(self.cargo_names)}")


def main():
    parser = argparse.ArgumentParser(description="Create MotorTown cargo mod PAK")
    add_common_args(parser)
    parser.add_argument("--recipes", "-r", default=None,
                        help="Delivery point recipe entries JSON config")
    parser.add_argument("--cargos-template", default=None,
                        help="Base game Cargos.uasset template")
    parser.add_argument("--blueprint-template", default=None,
                        help="Base game SmallBox.uasset template")
    parser.add_argument("--template-root", default=None,
                        help="Template directory relative to repo root "
                             "(e.g. out/client or out/server). Defaults to out.")
    parser.add_argument("--flavor", default=None, choices=["client", "server"],
                        help="Build flavor (client|server). Defaults the "
                             "template root to out/<flavor> and enables the "
                             "provenance gate + flavor canary.")
    parser.add_argument("--mod", default=None,
                        help="Mod directory (e.g. mods/schedule-i) to load mod.json from")
    parser.add_argument("--items", default=None,
                        help="Items entries JSON config (custom item rows in the "
                             "master Items DataTable)")
    args = parser.parse_args()

    if args.mod:
        mod = load_mod_config(args.mod)
        config_path = mod["configs"][0]
        recipes_path = mod["configs"][1] if len(mod["configs"]) > 1 else args.recipes
        items_path = mod["configs"][2] if len(mod["configs"]) > 2 else args.items
        game_ver = resolve_game_version()
        output_path = compute_output_path(mod, game_ver)
    else:
        config_path = args.config
        recipes_path = args.recipes or "recipe_entries.json"
        items_path = args.items
        output_path = args.output

    builder = CargoModBuilder(
        config_path=config_path,
        output_path=output_path,
        recipes_path=recipes_path,
        compat_mods=args.compat_mod,
        cargos_template=args.cargos_template,
        blueprint_template=args.blueprint_template,
        items_path=items_path,
        template_root=args.template_root,
        flavor=args.flavor,
    )
    if args.mod:
        mod = load_mod_config(args.mod)
        builder.mod_config = mod
        builder.output_path = compute_output_path(
            mod, resolve_game_version(), flavor=args.flavor)
    builder.build()


if __name__ == "__main__":
    main()
