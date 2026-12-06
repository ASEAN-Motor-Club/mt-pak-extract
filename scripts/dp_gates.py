"""Shared pre-build config validators and post-build dump-gates for delivery points.

Covers both create_cargopack.py (recipe_entries.json) and create_buildingpack.py
(building_entries.json delivery_points):
  - Explicit DemandConfigs / StorageConfigs declaration on custom DPs (never inherit
    vanilla Factory_Bottle {Fuel: 50, Container: 10} rows silently).
  - StorageConfigs CargoKey entries must have CargoType == None (never Container=9).
  - Recipe inputs must fit within StorageConfigs and not be capped below qty by
    DemandConfigs.
  - Scalar CDO MaxStorage >= max(StorageConfigs.MaxStorage).
  - TextPropertyData Flags=2 (CultureInvariant) gate helper.
"""

from __future__ import annotations

import os
import re


def _norm_enum(val: str | None) -> str:
    if not val:
        return "None"
    s = val.strip()
    if "::" in s:
        s = s.rsplit("::", 1)[-1]
    return s


def _norm_key(val: str | None) -> str | None:
    if val is None:
        return None
    s = val.strip()
    if s in ("", "(null)", "None"):
        return None
    return s


def parse_dp_cdo_dump(dump_text: str) -> dict:
    """Parse StorageConfigs, DemandConfigs, scalar MaxStorage, and TextProperty
    metadata from UAssetTool --dump output."""
    storage_configs: list[dict] = []
    demand_configs: list[dict] = []
    scalar_max_storage: int | None = None
    text_props: dict[str, dict] = {}

    section: str | None = None  # "StorageConfigs" | "DemandConfigs" | None
    current_entry: dict | None = None

    def flush():
        nonlocal current_entry
        if current_entry is not None:
            if section == "StorageConfigs":
                storage_configs.append(current_entry)
            elif section == "DemandConfigs":
                demand_configs.append(current_entry)
            current_entry = None

    re_arr_hdr = re.compile(r"^\s{6,10}(StorageConfigs|DemandConfigs)\s+\(Array\[(\d+)\]\):")
    re_entry = re.compile(r"^\s+\[(\d+)\] \S+\s+\(StructProperty\):")
    re_enum = re.compile(r"^\s+\[\d+\]\s+CargoType\s+\(Enum\):\s*(.+)$")
    re_key = re.compile(r"^\s+\[\d+\]\s+CargoKey\s+\(Name\):\s*(.+)$")
    re_max = re.compile(r"^\s+\[\d+\]\s+MaxStorage\s+\(Int\):\s*(-?\d+)$")
    re_pay = re.compile(r"^\s+\[\d+\]\s+PaymentMultiplier\s+\(Float\):\s*([0-9.eE+-]+)$")
    re_scalar_max = re.compile(r"^\s{6,10}MaxStorage\s+\(Int\):\s*(-?\d+)$")
    re_text = re.compile(
        r"^\s+(\w+)\s+\(TextProperty\):\s*Flags=(\d+)\s+\(([^)]*)\)\s+Hist=(\S+)\s+Invariant=(.*)$"
    )
    re_top_prop = re.compile(r"^\s{6}\w+\s+\(\w+Property\)\s+IsZero=")
    re_export = re.compile(r"^\s{2}Export\[\d+\]:")

    for line in dump_text.splitlines():
        if re_export.match(line):
            flush()
            section = None
            continue

        m_text = re_text.match(line)
        if m_text:
            text_props[m_text.group(1)] = {
                "flags": int(m_text.group(2)),
                "flags_name": m_text.group(3),
                "hist": m_text.group(4),
                "invariant": m_text.group(5),
            }
            continue

        if re_top_prop.match(line):
            flush()
            section = None
            continue

        m_arr = re_arr_hdr.match(line)
        if m_arr:
            flush()
            section = m_arr.group(1)
            continue

        m_smax = re_scalar_max.match(line)
        if m_smax and section is None:
            scalar_max_storage = int(m_smax.group(1))
            continue

        if section in ("StorageConfigs", "DemandConfigs"):
            m_ent = re_entry.match(line)
            if m_ent:
                flush()
                current_entry = {
                    "cargo_type": "None",
                    "cargo_key": None,
                    "max_storage": 0,
                }
                continue
            if current_entry is not None:
                m_e = re_enum.match(line)
                if m_e:
                    current_entry["cargo_type"] = _norm_enum(m_e.group(1))
                    continue
                m_k = re_key.match(line)
                if m_k:
                    current_entry["cargo_key"] = _norm_key(m_k.group(1))
                    continue
                m_m = re_max.match(line)
                if m_m:
                    current_entry["max_storage"] = int(m_m.group(1))
                    continue
                m_p = re_pay.match(line)
                if m_p:
                    current_entry["payment_multiplier"] = float(m_p.group(1))
                    continue

    flush()
    return {
        "storage_configs": storage_configs,
        "demand_configs": demand_configs,
        "scalar_max_storage": scalar_max_storage,
        "text_props": text_props,
    }


def check_dp_storage_demand_gate(
    dp_name: str,
    dump_text: str,
    recipe_inputs: dict[str, int] | None = None,
    *,
    is_custom_dp: bool = True,
    expected_storage: list[dict] | None = None,
    expected_demand: list[dict] | None = None,
) -> list[str]:
    """Post-build dump-gate for StorageConfigs, DemandConfigs, and MaxStorage."""
    parsed = parse_dp_cdo_dump(dump_text)
    storage = parsed["storage_configs"]
    demand = parsed["demand_configs"]
    scalar_max = parsed["scalar_max_storage"]
    errors: list[str] = []

    # 1. Every StorageConfigs entry with a CargoKey MUST have CargoType == None
    for idx, entry in enumerate(storage):
        if entry["cargo_key"] is not None and entry["cargo_type"] != "None":
            errors.append(
                f"{dp_name}: StorageConfigs[{idx}] ({entry["cargo_key"]}) has "
                f"CargoType={entry["cargo_type"]!r}, expected 'None' (leaked template CargoType)"
            )

    # 2. Custom DPs must not carry leaked Factory_Bottle Container wildcard demand
    #    unless explicitly declared in expected_demand.
    declared_container_wildcard = any(
        _norm_key(e.get("cargo_key")) is None and _norm_enum(e.get("cargo_type")) == "Container"
        for e in (expected_demand or [])
    )
    if is_custom_dp and not declared_container_wildcard:
        for idx, entry in enumerate(demand):
            if entry["cargo_key"] is None and entry["cargo_type"] == "Container":
                errors.append(
                    f"{dp_name}: DemandConfigs[{idx}] has undeclared template row "
                    f"(CargoType=Container, CargoKey=None, MaxStorage={entry["max_storage"]})"
                )

    # 3. Every recipe input (cargo, qty) must have StorageConfigs >= qty (CargoType=None)
    #    and must NOT be capped below qty in DemandConfigs.
    for cargo, qty in (recipe_inputs or {}).items():
        s_matches = [
            e for e in storage
            if e["cargo_key"] == cargo and e["cargo_type"] == "None"
        ]
        if not s_matches:
            errors.append(
                f"{dp_name}: recipe input {cargo!r} (qty={qty}) missing from StorageConfigs "
                f"with CargoType=None"
            )
        else:
            max_s = max(e["max_storage"] for e in s_matches)
            if max_s < qty:
                errors.append(
                    f"{dp_name}: StorageConfigs for {cargo!r} has MaxStorage={max_s} < recipe qty {qty}"
                )

        for idx, entry in enumerate(demand):
            if entry["cargo_key"] == cargo and entry["max_storage"] < qty:
                errors.append(
                    f"{dp_name}: DemandConfigs[{idx}] caps {cargo!r} at "
                    f"MaxStorage={entry["max_storage"]} < recipe qty {qty}"
                )

    # 4. Scalar MaxStorage >= max(StorageConfigs.MaxStorage)
    if scalar_max is not None and storage:
        max_cfg = max(e["max_storage"] for e in storage)
        if scalar_max < max_cfg:
            errors.append(
                f"{dp_name}: scalar MaxStorage={scalar_max} < max(StorageConfigs.MaxStorage)={max_cfg}"
            )

    # 5. If expected_storage / expected_demand were explicitly passed, verify counts & keys
    if expected_storage is not None:
        exp_map = {
            _norm_key(e.get("cargo_key") or e.get("cargo")): int(e.get("max_storage", 0))
            for e in expected_storage
        }
        got_map = {e["cargo_key"]: e["max_storage"] for e in storage}
        for k, v in exp_map.items():
            if got_map.get(k) != v:
                errors.append(
                    f"{dp_name}: StorageConfigs[{k!r}] expected MaxStorage={v}, got {got_map.get(k)!r}"
                )

    if expected_demand is not None:
        if len(demand) != len(expected_demand):
            errors.append(
                f"{dp_name}: DemandConfigs has {len(demand)} entr(ies), expected {len(expected_demand)}"
            )
        else:
            for idx, (exp, got) in enumerate(zip(expected_demand, demand)):
                exp_k = _norm_key(exp.get("cargo_key") or exp.get("cargo"))
                exp_t = _norm_enum(exp.get("cargo_type"))
                exp_m = int(exp.get("max_storage", 0))
                if got["cargo_key"] != exp_k or got["cargo_type"] != exp_t or got["max_storage"] != exp_m:
                    errors.append(
                        f"{dp_name}: DemandConfigs[{idx}] expected "
                        f"(key={exp_k!r}, type={exp_t!r}, max={exp_m}), got "
                        f"(key={got["cargo_key"]!r}, type={got["cargo_type"]!r}, max={got["max_storage"]})"
                    )

    return errors


def validate_recipe_storage_demand_config(recipe_config: dict) -> list[str]:
    """Pre-build config validator for recipe_entries.json."""
    errors: list[str] = []

    # Collect per-DP metadata
    templates: dict[str, str] = {}
    inputs_by_dp: dict[str, dict[str, int]] = {}
    storage_by_dp: dict[str, dict] = {}
    demand_by_dp: dict[str, dict] = {}
    scalar_max_by_dp: dict[str, int] = {}

    def record_tpl(item: dict):
        dp = item.get("delivery_point")
        tp = item.get("template_path")
        if dp and tp and dp not in templates:
            templates[dp] = tp

    for section in ("sources", "sinks", "converters", "transforms", "catalysts"):
        for item in recipe_config.get(section, []):
            record_tpl(item)
            dp = item.get("delivery_point")
            if not dp:
                continue
            dp_in = inputs_by_dp.setdefault(dp, {})
            for rec in item.get("recipes", []):
                if section == "sinks":
                    c = rec.get("cargo")
                    q = int(rec.get("consume_count", rec.get("count", 1)))
                    if c:
                        dp_in[c] = max(dp_in.get(c, 0), q)
                elif section in ("converters", "catalysts"):
                    c = rec.get("input_cargo")
                    q = int(rec.get("input_count", 1))
                    if c:
                        dp_in[c] = max(dp_in.get(c, 0), q)
                elif section == "transforms":
                    for c, q in (rec.get("input_cargos") or {}).items():
                        dp_in[c] = max(dp_in.get(c, 0), int(q))

    for item in recipe_config.get("storage", []):
        record_tpl(item)
        dp = item.get("delivery_point")
        if dp:
            storage_by_dp[dp] = item

    for item in recipe_config.get("demand_configs", []):
        record_tpl(item)
        dp = item.get("delivery_point")
        if dp:
            demand_by_dp[dp] = item

    for item in recipe_config.get("cdo_patches", []):
        record_tpl(item)
        dp = item.get("delivery_point")
        if not dp:
            continue
        for p in item.get("patches", []):
            if p.get("path") == "MaxStorage" and p.get("op") == "set":
                scalar_max_by_dp[dp] = int(p["value"])

    all_dps = sorted(set(templates) | set(inputs_by_dp) | set(storage_by_dp) | set(demand_by_dp))

    for dp in all_dps:
        tp = templates.get(dp, "")
        tpl_stem = os.path.splitext(os.path.basename(tp))[0] if tp else dp
        is_custom = bool(tp) and tpl_stem != dp

        s_cfg = storage_by_dp.get(dp)
        d_cfg = demand_by_dp.get(dp)

        if is_custom:
            if s_cfg is None or not s_cfg.get("replace_storage", True):
                errors.append(
                    f"{dp}: custom DP (cloned from {tpl_stem}) must explicitly declare "
                    f"storage with replace_storage=true"
                )
            if d_cfg is None or not d_cfg.get("replace", False):
                errors.append(
                    f"{dp}: custom DP (cloned from {tpl_stem}) must explicitly declare "
                    f"demand_configs with replace=true (may be empty entries=[])"
                )

        # Check storage entries
        s_entries = (s_cfg or {}).get("entries", [])
        s_map: dict[str, int] = {}
        for idx, e in enumerate(s_entries):
            ck = _norm_key(e.get("cargo_key"))
            ct = _norm_enum(e.get("cargo_type"))
            ms = int(e.get("max_storage", 0))
            if ck is not None and ct != "None":
                errors.append(
                    f"{dp}: storage[{idx}] ({ck}) has cargo_type={ct!r}; CargoKey storage must use 'None'"
                )
            if ck is not None:
                s_map[ck] = max(s_map.get(ck, 0), ms)

        # Check demand entries
        d_entries = (d_cfg or {}).get("entries", [])
        for idx, e in enumerate(d_entries):
            ck = _norm_key(e.get("cargo_key"))
            ct = _norm_enum(e.get("cargo_type"))
            if ck is None and ct == "None":
                errors.append(
                    f"{dp}: demand_configs[{idx}] has cargo_key=null and cargo_type='None' (dead wildcard row)"
                )

        # Check recipe inputs vs storage and demand
        for cargo, qty in inputs_by_dp.get(dp, {}).items():
            if cargo not in s_map:
                errors.append(
                    f"{dp}: recipe input {cargo!r} (qty={qty}) missing from storage"
                )
            elif s_map[cargo] < qty:
                errors.append(
                    f"{dp}: storage for {cargo!r} is {s_map[cargo]} < recipe qty {qty}"
                )
            for idx, e in enumerate(d_entries):
                if _norm_key(e.get("cargo_key")) == cargo and int(e.get("max_storage", 0)) < qty:
                    errors.append(
                        f"{dp}: demand_configs[{idx}] caps {cargo!r} at "
                        f"{e.get("max_storage")} < recipe qty {qty}"
                    )

        # Check scalar MaxStorage >= max(storage)
        if dp in scalar_max_by_dp and s_entries:
            max_s = max(int(e.get("max_storage", 0)) for e in s_entries)
            if scalar_max_by_dp[dp] < max_s:
                errors.append(
                    f"{dp}: cdo_patches MaxStorage={scalar_max_by_dp[dp]} < max(storage)={max_s}"
                )

    return errors


def validate_building_dp_configs(cfg: dict) -> list[str]:
    """Pre-build config validator for delivery_points in building_entries.json."""
    errors: list[str] = []
    for dp in cfg.get("delivery_points", []):
        name = dp.get("new_name", "<unnamed>")
        tpl = dp.get("template_asset", "")
        tpl_stem = os.path.splitext(os.path.basename(tpl))[0] if tpl else ""
        is_custom = bool(tpl_stem) and tpl_stem != name

        if is_custom:
            if "demand_configs" not in dp:
                errors.append(
                    f"{name}: custom DP (cloned from {tpl_stem}) must explicitly declare "
                    f"'demand_configs' (list, may be [])"
                )
            if "storage" not in dp and not dp.get("sinks"):
                errors.append(
                    f"{name}: custom DP (cloned from {tpl_stem}) must explicitly declare "
                    f"'storage' (list, may be [])"
                )

        # Effective storage list: explicit storage overrides sink-derived storage
        if "storage" in dp:
            s_entries = dp["storage"]
        else:
            s_entries = [
                {"cargo": s["cargo"], "max_storage": s.get("max_storage", 50)}
                for s in dp.get("sinks", [])
            ]

        s_map: dict[str, int] = {}
        for idx, e in enumerate(s_entries):
            ck = _norm_key(e.get("cargo") or e.get("cargo_key"))
            ct = _norm_enum(e.get("cargo_type"))
            ms = int(e.get("max_storage", 0))
            if ck is not None and ct != "None":
                errors.append(
                    f"{name}: storage[{idx}] ({ck}) has cargo_type={ct!r}; must be 'None'"
                )
            if ck is not None:
                s_map[ck] = max(s_map.get(ck, 0), ms)

        d_entries = dp.get("demand_configs") or []
        for idx, e in enumerate(d_entries):
            ck = _norm_key(e.get("cargo_key") or e.get("cargo"))
            ct = _norm_enum(e.get("cargo_type"))
            if ck is None and ct == "None":
                errors.append(
                    f"{name}: demand_configs[{idx}] has cargo_key=null and cargo_type='None'"
                )

        for s in dp.get("sinks", []):
            cargo = s.get("cargo")
            qty = int(s.get("consume_count", 1))
            if not cargo:
                continue
            if cargo not in s_map:
                errors.append(f"{name}: sink input {cargo!r} (qty={qty}) missing from storage")
            elif s_map[cargo] < qty:
                errors.append(
                    f"{name}: storage for {cargo!r} is {s_map[cargo]} < sink consume_count {qty}"
                )
            for idx, e in enumerate(d_entries):
                ek = _norm_key(e.get("cargo_key") or e.get("cargo"))
                if ek == cargo and int(e.get("max_storage", 0)) < qty:
                    errors.append(
                        f"{name}: demand_configs[{idx}] caps {cargo!r} at "
                        f"{e.get("max_storage")} < sink consume_count {qty}"
                    )

        for p in dp.get("cdo_patches", []):
            if p.get("path") == "MaxStorage" and p.get("op") == "set" and s_entries:
                max_s = max(int(e.get("max_storage", 0)) for e in s_entries)
                if int(p["value"]) < max_s:
                    errors.append(
                        f"{name}: cdo_patches MaxStorage={p['value']} < max(storage)={max_s}"
                    )

    # Every actor cloned from AMC_FactoryBase inherits ChildActorClass=MTDeliveryPoint
    # (which spawns Water on the board) unless it explicitly overrides or clears it.
    for actor in cfg.get("cloned_actors", []):
        name = actor.get("new_name") or actor.get("name") or "<unnamed>"
        tpl_file = str(actor.get("template_file", ""))
        old_name = str(actor.get("old_name", ""))
        if "AMC_FactoryBase" in tpl_file or old_name == "AMC_FactoryBase":
            if not actor.get("set_child_actor_class"):
                errors.append(
                    f"cloned_actors[{name}]: cloned from AMC_FactoryBase without "
                    f"set_child_actor_class (must either bind a *_C DP or explicitly clear "
                    f"with package='None', asset='None')"
                )

    return errors


def check_actor_child_actor_gate(
    actor_name: str,
    dump_text: str,
    expected_sac: dict | list[dict] | None = None,
) -> list[str]:
    """Post-build dump-gate preventing bare MTDeliveryPoint ChildActorClass leaks."""
    errors: list[str] = []

    # Parse Imports: Import[idx]: ClassPkg=..., Class=<cls>, Outer=..., Name=<name>
    imports: dict[int, tuple[str, str]] = {}
    re_imp = re.compile(
        r"^\s*Import\[(\d+)\]:\s+ClassPkg=\S+,\s+Class=([^,\s]+),\s+Outer=\S+,\s+Name=(.+)$"
    )
    re_exp = re.compile(r"^\s*Export\[(\d+)\]:\s+Name=([^,\s]+)")
    re_cac_cls = re.compile(r"^\s*ChildActorClass\s+\(Object\):\s+Index=(-?\d+)")
    re_cac_tpl = re.compile(r"^\s*ChildActorTemplate\s+\(Object\):\s+Index=(-?\d+)")

    has_child_var = False
    in_child_var = False
    cls_idx: int | None = None
    tpl_idx: int | None = None

    for line in dump_text.splitlines():
        m_i = re_imp.match(line)
        if m_i:
            idx = int(m_i.group(1))
            imports[-(idx + 1)] = (m_i.group(2).strip(), m_i.group(3).strip())
            continue
        m_e = re_exp.match(line)
        if m_e:
            exp_name = m_e.group(2)
            in_child_var = exp_name == "ChildActor_GEN_VARIABLE"
            if in_child_var:
                has_child_var = True
            continue
        if in_child_var:
            mc = re_cac_cls.match(line)
            if mc:
                cls_idx = int(mc.group(1))
            mt = re_cac_tpl.match(line)
            if mt:
                tpl_idx = int(mt.group(1))

    if has_child_var and cls_idx is not None and cls_idx < 0:
        imp_cls, imp_name = imports.get(cls_idx, ("?", "?"))
        if imp_name == "MTDeliveryPoint" or imp_cls != "BlueprintGeneratedClass" or not imp_name.endswith("_C"):
            errors.append(
                f"{actor_name}: ChildActor_GEN_VARIABLE.ChildActorClass points to "
                f"Index={cls_idx} ({imp_cls} {imp_name!r}) — bare MTDeliveryPoint or "
                f"non-_C class leaks Water onto the delivery board"
            )

    if expected_sac:
        sacs = [expected_sac] if isinstance(expected_sac, dict) else expected_sac
        for sac in sacs:
            want_pkg = str(sac.get("package", ""))
            want_cls = str(sac.get("asset", ""))
            if want_pkg.lower() == "none" and want_cls.lower() == "none":
                if cls_idx != 0 or tpl_idx != 0:
                    errors.append(
                        f"{actor_name}: ChildActorClass/ChildActorTemplate clear failed "
                        f"(ChildActorClass={cls_idx}, ChildActorTemplate={tpl_idx}, expected 0/0)"
                    )
            else:
                imp_cls, imp_name = imports.get(cls_idx or 0, ("?", "?"))
                if not (want_cls.endswith("_C") and imp_cls == "BlueprintGeneratedClass" and imp_name == want_cls):
                    errors.append(
                        f"{actor_name}: ChildActorClass binding invalid "
                        f"(want=BlueprintGeneratedClass {want_cls!r}, got={imp_cls} {imp_name!r} Index={cls_idx})"
                    )
                if tpl_idx != 0:
                    errors.append(
                        f"{actor_name}: ChildActorTemplate Index={tpl_idx}, expected 0"
                    )

    return errors
