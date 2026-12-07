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
import uuid


_AMC_DP_GUID_NS = uuid.UUID("6f8d3b2c-9a14-4e7b-b3d1-8c2f5a90e417")


def dp_cdo_guid(dp_name: str) -> str:
    """Deterministic non-zero 32-char hex GUID per custom DP class name."""
    return uuid.uuid5(_AMC_DP_GUID_NS, f"AMC_DP:{dp_name}").hex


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
    """Parse StorageConfigs, DemandConfigs, PassiveSupplies, scalar MaxStorage,
    DeliveryPointGuid, and TextProperty metadata from UAssetTool --dump output."""
    storage_configs: list[dict] = []
    demand_configs: list[dict] = []
    passive_supplies: list[dict] = []
    passive_supplies_present = False
    scalar_max_storage: int | None = None
    delivery_point_guid: str | None = None
    text_props: dict[str, dict] = {}

    section: str | None = None  # "StorageConfigs" | "DemandConfigs" | "PassiveSupplies" | None
    current_entry: dict | None = None
    in_cdo = True

    def flush():
        nonlocal current_entry
        if current_entry is not None:
            if section == "StorageConfigs":
                storage_configs.append(current_entry)
            elif section == "DemandConfigs":
                demand_configs.append(current_entry)
            elif section == "PassiveSupplies":
                passive_supplies.append(current_entry)
            current_entry = None

    re_arr_hdr = re.compile(
        r"^\s{6,10}(StorageConfigs|DemandConfigs|PassiveSupplies)\s+\(Array\[(\d+)\]\):"
    )
    re_entry = re.compile(r"^\s+\[(\d+)\] \S+\s+\(StructProperty\):")
    re_enum = re.compile(r"^\s+\[\d+\]\s+CargoType\s+\(Enum\):\s*(.+)$")
    re_key = re.compile(r"^\s+\[\d+\]\s+CargoKey\s+\(Name\):\s*(.+)$")
    re_max = re.compile(r"^\s+\[\d+\]\s+MaxStorage\s+\(Int\):\s*(-?\d+)$")
    re_pay = re.compile(r"^\s+\[\d+\]\s+PaymentMultiplier\s+\(Float\):\s*([0-9.eE+-]+)$")
    re_min_deliv = re.compile(r"^\s+\[\d+\]\s+MinNumCargoPerDelivery\s+\(Int\):\s*(-?\d+)$")
    re_max_deliv = re.compile(r"^\s+\[\d+\]\s+MaxNumCargoPerDelivery\s+\(Int\):\s*(-?\d+)$")
    re_max_delivs = re.compile(r"^\s+\[\d+\]\s+MaxDeliveries\s+\(Int\):\s*(-?\d+)$")
    re_prio = re.compile(r"^\s+\[\d+\]\s+Priority\s+\(Int\):\s*(-?\d+)$")
    re_scalar_max = re.compile(r"^\s{6,10}MaxStorage\s+\(Int\):\s*(-?\d+)$")
    re_dp_guid = re.compile(r"^\s+DeliveryPointGuid\s+\(Guid\):\s*([0-9a-fA-F]{32})\s*$")
    re_text = re.compile(
        r"^\s+(\w+)\s+\(TextProperty\):\s*Flags=(\d+)\s+\(([^)]*)\)\s+Hist=(\S+)\s+Invariant=(.*)$"
    )
    re_top_prop = re.compile(r"^\s{6}\w+\s+\(\w+Property\)\s+IsZero=")
    re_export = re.compile(r"^\s{0,4}Export\[\d+\]:\s*Name=([^,\s]+)")

    for line in dump_text.splitlines():
        m_exp = re_export.match(line)
        if m_exp:
            flush()
            section = None
            in_cdo = m_exp.group(1).startswith("Default__")
            continue

        if not in_cdo:
            continue

        m_guid = re_dp_guid.match(line)
        if m_guid:
            delivery_point_guid = m_guid.group(1).lower()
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
            if section == "PassiveSupplies":
                passive_supplies_present = True
            continue

        m_smax = re_scalar_max.match(line)
        if m_smax and section is None:
            scalar_max_storage = int(m_smax.group(1))
            continue

        if section in ("StorageConfigs", "DemandConfigs", "PassiveSupplies"):
            m_ent = re_entry.match(line)
            if m_ent:
                flush()
                if section == "PassiveSupplies":
                    current_entry = {
                        "cargo_type": "None",
                        "cargo_key": None,
                        "min_cargo": 1,
                        "max_cargo": 1,
                        "max_deliveries": 0,
                        "priority": 0,
                    }
                else:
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
                if section == "PassiveSupplies":
                    m_min = re_min_deliv.match(line)
                    if m_min:
                        current_entry["min_cargo"] = int(m_min.group(1))
                        continue
                    m_maxd = re_max_deliv.match(line)
                    if m_maxd:
                        current_entry["max_cargo"] = int(m_maxd.group(1))
                        continue
                    m_md = re_max_delivs.match(line)
                    if m_md:
                        current_entry["max_deliveries"] = int(m_md.group(1))
                        continue
                    m_pr = re_prio.match(line)
                    if m_pr:
                        current_entry["priority"] = int(m_pr.group(1))
                        continue
                else:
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
        "passive_supplies": passive_supplies,
        "passive_supplies_present": passive_supplies_present,
        "scalar_max_storage": scalar_max_storage,
        "delivery_point_guid": delivery_point_guid,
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


def check_dp_passive_supplies_gate(
    dp_name: str,
    dump_text: str,
    recipe_inputs: dict[str, int] | None = None,
    *,
    is_custom_dp: bool = True,
    expected_passive: list[dict] | None = None,
    allow_passive_on_converter: bool = False,
    template_stem: str | None = None,
) -> list[str]:
    """Post-build dump-gate for PassiveSupplies on custom and converter DPs."""
    parsed = parse_dp_cdo_dump(dump_text)
    passive = parsed["passive_supplies"]
    errors: list[str] = []

    if recipe_inputs and not allow_passive_on_converter and passive:
        keys = [e.get("cargo_key") or e.get("cargo_type") for e in passive]
        errors.append(
            f"{dp_name}: converter DP has non-empty PassiveSupplies={keys} "
            f"(spawns deliveries with 0 inputs; set entries=[] or allow_passive_on_converter=true)"
        )

    if is_custom_dp and template_stem == "Factory_Bottle" and expected_passive is None:
        for idx, entry in enumerate(passive):
            if entry.get("cargo_key") == "GlassBottleBox":
                errors.append(
                    f"{dp_name}: PassiveSupplies[{idx}] leaked vanilla GlassBottleBox from Factory_Bottle"
                )

    if expected_passive is not None:
        if len(passive) != len(expected_passive):
            errors.append(
                f"{dp_name}: PassiveSupplies has {len(passive)} entr(ies), expected {len(expected_passive)}"
            )
        else:
            for idx, (exp, got) in enumerate(zip(expected_passive, passive)):
                exp_k = _norm_key(exp.get("cargo_key") or exp.get("cargo"))
                if got.get("cargo_key") != exp_k:
                    errors.append(
                        f"{dp_name}: PassiveSupplies[{idx}] expected CargoKey={exp_k!r}, "
                        f"got {got.get("cargo_key")!r}"
                    )

    return errors


def check_dp_guid_gate(
    dp_name: str,
    dump_text: str,
    *,
    is_custom_dp: bool = True,
    seen_guids: dict[str, str] | None = None,
) -> list[str]:
    """Post-build dump-gate requiring non-zero, unique DeliveryPointGuid on custom DPs."""
    parsed = parse_dp_cdo_dump(dump_text)
    guid = parsed.get("delivery_point_guid")
    errors: list[str] = []

    if is_custom_dp:
        if not guid or not re.fullmatch(r"[0-9a-f]{32}", guid):
            errors.append(
                f"{dp_name}: missing or invalid DeliveryPointGuid in CDO dump ({guid!r})"
            )
        elif guid == "0" * 32:
            errors.append(
                f"{dp_name}: DeliveryPointGuid is all-zero (0000...); collides with other zero-GUID DPs"
            )

    if seen_guids is not None and guid and guid != "0" * 32:
        prev = seen_guids.get(guid)
        if prev is not None and prev != dp_name:
            errors.append(
                f"{dp_name}: DeliveryPointGuid {guid} collides with {prev}"
            )
        else:
            seen_guids[guid] = dp_name

    return errors


def validate_recipe_storage_demand_config(recipe_config: dict) -> list[str]:
    """Pre-build config validator for recipe_entries.json."""
    errors: list[str] = []

    # Collect per-DP metadata
    templates: dict[str, str] = {}
    inputs_by_dp: dict[str, dict[str, int]] = {}
    storage_by_dp: dict[str, dict] = {}
    demand_by_dp: dict[str, dict] = {}
    passive_by_dp: dict[str, dict] = {}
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

    for item in recipe_config.get("passive_supplies", []):
        record_tpl(item)
        dp = item.get("delivery_point")
        if dp:
            passive_by_dp[dp] = item

    for item in recipe_config.get("cdo_patches", []):
        record_tpl(item)
        dp = item.get("delivery_point")
        if not dp:
            continue
        for p in item.get("patches", []):
            if p.get("path") == "MaxStorage" and p.get("op") == "set":
                scalar_max_by_dp[dp] = int(p["value"])

    all_dps = sorted(
        set(templates) | set(inputs_by_dp) | set(storage_by_dp) | set(demand_by_dp) | set(passive_by_dp)
    )

    for dp in all_dps:
        tp = templates.get(dp, "")
        tpl_stem = os.path.splitext(os.path.basename(tp))[0] if tp else dp
        is_custom = bool(tp) and tpl_stem != dp

        s_cfg = storage_by_dp.get(dp)
        d_cfg = demand_by_dp.get(dp)
        p_cfg = passive_by_dp.get(dp)
        dp_inputs = inputs_by_dp.get(dp, {})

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
            if tpl_stem == "Factory_Bottle" or dp_inputs:
                if p_cfg is None or not p_cfg.get("replace", False):
                    errors.append(
                        f"{dp}: custom DP (cloned from {tpl_stem}) must explicitly declare "
                        f"passive_supplies with replace=true (may be empty entries=[])"
                    )

        if dp_inputs and p_cfg is not None:
            p_entries = p_cfg.get("entries") or []
            if p_entries and not p_cfg.get("allow_passive_on_converter", False):
                keys = [e.get("cargo_key") or e.get("cargo_type") for e in p_entries]
                errors.append(
                    f"{dp}: converter DP has non-empty passive_supplies={keys} "
                    f"(spawns deliveries with 0 inputs; set entries=[] or allow_passive_on_converter=true)"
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
    seen_explicit_guids: dict[str, str] = {}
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

        p_entries = dp.get("passive_supplies") or []
        if dp.get("sinks") and p_entries and not dp.get("allow_passive_on_converter", False):
            errors.append(
                f"{name}: DP with sinks has non-empty passive_supplies without allow_passive_on_converter=true"
            )

        explicit_guid = dp.get("delivery_point_guid")
        if explicit_guid is not None:
            norm_g = str(explicit_guid).replace("-", "").strip().lower()
            if not re.fullmatch(r"[0-9a-f]{32}", norm_g) or norm_g == "0" * 32:
                errors.append(
                    f"{name}: invalid or all-zero delivery_point_guid {explicit_guid!r}"
                )
            elif norm_g in seen_explicit_guids:
                errors.append(
                    f"{name}: duplicate delivery_point_guid {norm_g} (already used by {seen_explicit_guids[norm_g]})"
                )
            else:
                seen_explicit_guids[norm_g] = name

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


def _iter_dump_exports(dump_text: str):
    """Yield (export_name, export_class, lines) from UAssetTool --dump output."""
    re_exp = re.compile(r"^\s*Export\[\d+\]:\s+Name=(\S+),\s+Class=([^,\s]+)")
    current_name: str | None = None
    current_cls: str | None = None
    buf: list[str] = []
    for line in dump_text.splitlines():
        m = re_exp.match(line)
        if m:
            if current_name is not None:
                yield current_name, current_cls or "", buf
            current_name = m.group(1)
            current_cls = m.group(2)
            buf = [line]
        elif current_name is not None:
            buf.append(line)
    if current_name is not None:
        yield current_name, current_cls or "", buf


def parse_static_mesh_collision(dump_text: str) -> dict:
    """Parse ExtendedBounds and BodySetup AggGeom boxes/convex hulls from UAssetTool --dump."""
    origin: tuple[float, float, float] | None = None
    extent: tuple[float, float, float] | None = None
    box_elems: list[dict] = []
    convex_elems: list[list[tuple[float, float, float]]] = []

    re_origin = re.compile(r"Origin\s+\(Vector\)\s*=\s*\(([^,]+),\s*([^,]+),\s*([^)]+)\)")
    re_extent = re.compile(r"BoxExtent\s+\(Vector\)\s*=\s*\(([^,]+),\s*([^,]+),\s*([^)]+)\)")
    re_vec = re.compile(r"\(([-0-9.eE+]+),\s*([-0-9.eE+]+),\s*([-0-9.eE+]+)\)")
    re_center = re.compile(r"Center\s+\(Vector\)\s*=\s*\(([^,]+),\s*([^,]+),\s*([^)]+)\)")
    re_rot = re.compile(r"Rotation\s+\(Rotator\)\s*=\s*\(P=([^,]+),\s*Y=([^,]+),\s*R=([^)]+)\)")
    re_axis = re.compile(r"^\s*\[\d+\]\s+(X|Y|Z)\s+\(Float\):\s*([-0-9.eE+]+)")

    in_box_elems = False
    in_convex_elems = False
    cur_box: dict | None = None
    cur_convex: list[tuple[float, float, float]] | None = None

    def flush_box():
        nonlocal cur_box
        if cur_box is not None:
            box_elems.append(cur_box)
            cur_box = None

    def flush_convex():
        nonlocal cur_convex
        if cur_convex is not None:
            convex_elems.append(cur_convex)
            cur_convex = None

    for line in dump_text.splitlines():
        mo = re_origin.search(line)
        if mo:
            origin = (float(mo.group(1)), float(mo.group(2)), float(mo.group(3)))
            continue
        me = re_extent.search(line)
        if me:
            extent = (float(me.group(1)), float(me.group(2)), float(me.group(3)))
            continue

        if "BoxElems (Array[" in line:
            flush_box()
            flush_convex()
            in_box_elems = True
            in_convex_elems = False
            continue
        if "ConvexElems (Array[" in line:
            flush_box()
            flush_convex()
            in_convex_elems = True
            in_box_elems = False
            continue
        if any(tok in line for tok in ("SphereElems (Array[", "SphylElems (Array[", "DefaultInstance", "ExtendedBounds (")):
            flush_box()
            flush_convex()
            in_box_elems = False
            in_convex_elems = False

        if in_box_elems:
            if "] BoxElems (StructProperty):" in line:
                flush_box()
                cur_box = {"center": (0.0, 0.0, 0.0), "rotation": (0.0, 0.0, 0.0), "x": 0.0, "y": 0.0, "z": 0.0}
                continue
            if cur_box is not None:
                mc = re_center.search(line)
                if mc:
                    cur_box["center"] = (float(mc.group(1)), float(mc.group(2)), float(mc.group(3)))
                    continue
                mr = re_rot.search(line)
                if mr:
                    cur_box["rotation"] = (float(mr.group(1)), float(mr.group(2)), float(mr.group(3)))
                    continue
                ma = re_axis.match(line)
                if ma:
                    cur_box[ma.group(1).lower()] = float(ma.group(2))
                    continue

        if in_convex_elems:
            if "] ConvexElems (StructProperty):" in line:
                flush_convex()
                cur_convex = []
                continue
            if cur_convex is not None and "VertexData (Vector)" in line:
                mv = re_vec.search(line)
                if mv:
                    cur_convex.append((float(mv.group(1)), float(mv.group(2)), float(mv.group(3))))
                    continue

    flush_box()
    flush_convex()
    return {
        "origin": origin,
        "box_extent": extent,
        "box_elems": box_elems,
        "convex_elems": convex_elems,
    }


def check_cargo_mesh_collision_gate(mesh_name: str, dump_text: str) -> list[str]:
    """Validate StaticMesh simple collision bounds match visual ExtendedBounds."""
    parsed = parse_static_mesh_collision(dump_text)
    origin = parsed["origin"]
    extent = parsed["box_extent"]
    box_elems = parsed["box_elems"]
    convex_elems = parsed["convex_elems"]
    errors: list[str] = []

    if origin is None or extent is None:
        return [f"{mesh_name}: missing ExtendedBounds in mesh dump"]
    if not box_elems and not convex_elems:
        return [f"{mesh_name}: BodySetup AggGeom has 0 BoxElems and 0 ConvexElems (no simple collision)"]

    mins = [float("inf"), float("inf"), float("inf")]
    maxs = [float("-inf"), float("-inf"), float("-inf")]

    for bx in box_elems:
        cx, cy, cz = bx["center"]
        hx, hy, hz = bx["x"] * 0.5, bx["y"] * 0.5, bx["z"] * 0.5
        for i, (c, h) in enumerate(((cx, hx), (cy, hy), (cz, hz))):
            mins[i] = min(mins[i], c - h)
            maxs[i] = max(maxs[i], c + h)

    for verts in convex_elems:
        for vx, vy, vz in verts:
            for i, v in enumerate((vx, vy, vz)):
                mins[i] = min(mins[i], v)
                maxs[i] = max(maxs[i], v)

    for idx, axis in enumerate(("X", "Y", "Z")):
        vis_len = extent[idx] * 2.0
        col_len = maxs[idx] - mins[idx]
        if vis_len > 1.0:
            if col_len > 1.5 * vis_len or col_len < 0.5 * vis_len:
                errors.append(
                    f"{mesh_name}: collision {axis} extent {col_len:.1f} cm mismatches visual "
                    f"ExtendedBounds {vis_len:.1f} cm (must be within 0.5x..1.5x)"
                )

    vis_min_z = origin[2] - extent[2]
    if vis_min_z >= -2.0 and mins[2] < -10.0:
        errors.append(
            f"{mesh_name}: collision min Z={mins[2]:.1f} cm extends underground "
            f"(visual min Z={vis_min_z:.1f} cm)"
        )

    return errors


def check_cargo_bp_collision_gate(
    bp_name: str,
    dump_text: str,
    *,
    template_name: str = "",
    expect_custom_mesh: bool = False,
) -> list[str]:
    """Validate cloned MTCargo blueprint has no leftover template collision or SM_MERGED bloat."""
    errors: list[str] = []
    for exp_name, _cls, lines in _iter_dump_exports(dump_text):
        body = "\n".join(lines)
        if exp_name == "Box_GEN_VARIABLE":
            has_cargo = "CollisionProfileName (Name): Cargo" in body
            if expect_custom_mesh and "BoxPalletA" not in template_name:
                errors.append(f"{bp_name}: unexpected Box_GEN_VARIABLE export in custom-mesh cargo BP")
            elif has_cargo and expect_custom_mesh and "BoxPalletA" not in template_name:
                errors.append(f"{bp_name}: Box_GEN_VARIABLE still carries Cargo collision profile")
        if exp_name.startswith("SM_MERGED_"):
            if expect_custom_mesh and "BoxPalletA" not in template_name:
                errors.append(f"{bp_name}: unexpected {exp_name} component in custom-mesh cargo BP")
            else:
                if "CollisionProfileName (Name): Cargo" in body:
                    errors.append(
                        f"{bp_name}: secondary {exp_name} was corrupted with CollisionProfileName=Cargo"
                    )
                if "MassInKgOverride (Float):" in body:
                    errors.append(
                        f"{bp_name}: secondary {exp_name} was corrupted with MassInKgOverride"
                    )
    return errors


def check_building_rotation_gate(
    actor_name: str,
    dump_text: str,
    expected_rotations: dict[str, tuple[float, float, float]] | None = None,
) -> list[str]:
    """Fail if any RelativeRotation became RawStructProperty or missed expected (P, Y, R)."""
    errors: list[str] = []
    re_raw = re.compile(r"RelativeRotation\s+\(RawStructProperty\)")
    re_rot = re.compile(
        r"RelativeRotation\s+\(Rotator\)\s*=\s*\(P=([-0-9.eE+]+),\s*Y=([-0-9.eE+]+),\s*R=([-0-9.eE+]+)\)"
    )

    found_rots: dict[str, tuple[float, float, float]] = {}
    for exp_name, _cls, lines in _iter_dump_exports(dump_text):
        for line in lines:
            if re_raw.search(line):
                errors.append(
                    f"{actor_name}/{exp_name}: RelativeRotation serialized as RawStructProperty "
                    "(broken UAssetTool FPropertyTypeName)"
                )
            m = re_rot.search(line)
            if m:
                found_rots[exp_name] = (float(m.group(1)), float(m.group(2)), float(m.group(3)))

    for exp_name, want in (expected_rotations or {}).items():
        got = found_rots.get(exp_name)
        if got is None:
            errors.append(
                f"{actor_name}/{exp_name}: expected RelativeRotation (Rotator)={want}, not found in dump"
            )
            continue
        if any(abs(g - w) > 0.05 for g, w in zip(got, want)):
            errors.append(
                f"{actor_name}/{exp_name}: RelativeRotation={got}, expected {want}"
            )

    return errors


def check_dp_spawn_and_exports_gate(
    dp_name: str,
    dump_text: str,
    *,
    cdo_patches: list[dict] | None = None,
    expected_exports: list[dict] | None = None,
) -> list[str]:
    """Verify CDO bLoadCargoBySpawnAtPoint and named export patches landed in the cooked DP."""
    errors: list[str] = []
    exports = list(_iter_dump_exports(dump_text))
    export_map = {name: "\n".join(lines) for name, _cls, lines in exports}

    want_spawn = None
    for patch in cdo_patches or []:
        if patch.get("path") == "bLoadCargoBySpawnAtPoint" and patch.get("op") in ("set", "set_bool"):
            want_spawn = bool(patch.get("value"))

    if want_spawn is not None:
        cdo_text = next((body for name, body in export_map.items() if name.startswith("Default__")), "")
        m = re.search(r"bLoadCargoBySpawnAtPoint\s+\(Bool\):\s*(True|False)", cdo_text)
        if not m:
            errors.append(
                f"{dp_name}: bLoadCargoBySpawnAtPoint={want_spawn} was patched but is absent from CDO dump"
            )
        elif (m.group(1) == "True") != want_spawn:
            errors.append(
                f"{dp_name}: bLoadCargoBySpawnAtPoint={m.group(1)} in CDO dump, expected {want_spawn}"
            )

    for exp_spec in expected_exports or []:
        ename = exp_spec.get("export_name", "")
        body = export_map.get(ename)
        if body is None:
            errors.append(f"{dp_name}: expected patched export {ename!r} not found in dump")
            continue
        for patch in exp_spec.get("patches", []):
            if patch.get("op") == "set_vector" and patch.get("path") == "RelativeLocation":
                m = re.search(
                    r"RelativeLocation\s+\(Vector\)\s*=\s*\(([-0-9.eE+]+),\s*([-0-9.eE+]+),\s*([-0-9.eE+]+)\)",
                    body,
                )
                if not m:
                    errors.append(f"{dp_name}/{ename}: RelativeLocation not found in export dump")
                else:
                    got = (float(m.group(1)), float(m.group(2)), float(m.group(3)))
                    want = (float(patch["x"]), float(patch["y"]), float(patch["z"]))
                    if any(abs(g - w) > 0.05 for g, w in zip(got, want)):
                        errors.append(
                            f"{dp_name}/{ename}: RelativeLocation={got}, expected {want}"
                        )

    return errors


def check_oversize_dp_parity(cargo_config: dict | None, recipe_config: dict | None) -> list[str]:
    """Ensure DPs producing CargoFlags & 64 (Oversize) cargos set bLoadCargoBySpawnAtPoint=true."""
    if not cargo_config or not recipe_config:
        return []
    oversize_cargos = {
        e["row_name"]
        for e in cargo_config.get("entries", [])
        if int(e.get("cargo_flags", 0)) & 64
    }
    if not oversize_cargos:
        return []

    spawn_at_point_by_dp: dict[str, bool] = {}
    for cdo in recipe_config.get("cdo_patches", []):
        dp = cdo.get("delivery_point")
        if not dp:
            continue
        for patch in cdo.get("patches", []):
            if patch.get("path") == "bLoadCargoBySpawnAtPoint":
                spawn_at_point_by_dp[dp] = bool(patch.get("value"))

    errors: list[str] = []
    for section in ("transforms", "sources"):
        for item in recipe_config.get(section, []):
            dp = item.get("delivery_point")
            if not dp:
                continue
            produced: set[str] = set()
            for rec in item.get("recipes", []):
                if section == "sources" and rec.get("cargo"):
                    produced.add(rec["cargo"])
                for c in (rec.get("output_cargos") or {}):
                    produced.add(c)
                if rec.get("output_cargo"):
                    produced.add(rec["output_cargo"])
            bad = sorted(produced & oversize_cargos)
            if bad and not spawn_at_point_by_dp.get(dp, False):
                errors.append(
                    f"{dp}: produces Oversize cargo(s) {bad} (CargoFlags & 64) without "
                    f"cdo_patches bLoadCargoBySpawnAtPoint=true"
                )
    return errors
