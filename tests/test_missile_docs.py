"""Keep mods/amc-missile/docs/missiles.html in sync with the mod's JSON config.

The docs page is hand-authored HTML but every number in it is derived from
cargo_entries.json / recipe_entries.json / building_entries.json. These tests
parse the shipped tables and compare them against the config so a config edit
that forgets the docs (or a doc typo) fails the build.

Run: uvx pytest tests/test_missile_docs.py -q
"""

import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
MOD = REPO / "mods" / "amc-missile"
DOC = MOD / "docs" / "missiles.html"

PRETTY = {
    "Cement": "Cement",
    "Limestone": "Limestone",
    "Sand": "Sand",
    "lHBeam_6m": "I-beam, 6 m",
    "SteelCoil_10t": "Steel coil, 10 t",
    "CopperRodCoil_2t": "Copper rod coil, 2 t",
    "CircuitBoardPallet": "Circuit board pallet",
    "GlassPanePallet": "Glass pane pallet",
    "WoodPlank_14ft_5t": "Wood plank, 14 ft",
    "PlasticPipes_6m": "Plastic pipe, 6 m",
    "Fuel": "Fuel",
    "Missile": "Ballistic Missile",
    "EnrichedUranium": "Enriched Uranium",
    "UraniumOre": "Uranium Ore",
    "Tank_250kL": "Tank, 250 kL",
}

LABEL = {
    "AMC_MissileFactory_T1_DP": "Assembly T1",
    "AMC_MissileFactory_T2_DP": "Assembly T2",
    "AMC_Centrifuge_T1_DP": "Enrichment T1",
    "AMC_Centrifuge_T2_DP": "Enrichment T2",
    "AMC_MissilePad_T1_DP": "Launch Complex T1",
    "AMC_MissilePad_T2_DP": "Launch Complex T2",
    "Mine_LimestoneRockQuarry": "Quarry 05",
}

BUILDING_ORDER = [
    ("AMC_MissilePad_01", 0),
    ("AMC_MissilePad_01", 1),
    ("AMC_MissilePad_01", 2),
    ("AMC_MissileFactory_01", 0),
    ("AMC_MissileFactory_01", 1),
    ("AMC_MissileFactory_01", 2),
    ("AMC_Centrifuge_01", 0),
    ("AMC_Centrifuge_01", 1),
    ("AMC_Centrifuge_01", 2),
]


@pytest.fixture(scope="module")
def html() -> str:
    return DOC.read_text()


@pytest.fixture(scope="module")
def tables(html: str) -> list[list[str]]:
    return re.findall(r"<table.*?</table>", html, re.S)


def cells(row: str) -> list[str]:
    return [
        re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c)).strip()
        for c in re.findall(r"<t[dh].*?</t[dh]>", row, re.S)
    ]


def table_rows(table: str, ncols: int, header_first: str) -> set[tuple[str, ...]]:
    out = set()
    for r in re.findall(r"<tr.*?</tr>", table, re.S):
        c = cells(r)
        if len(c) == ncols and c[0] != header_first:
            out.add(tuple(c))
    return out


def load(name: str) -> dict:
    return json.loads((MOD / name).read_text())


def test_doc_tables_present(tables):
    assert len(tables) >= 10, f"expected >=10 tables in docs, found {len(tables)}"


def test_storage_table_matches_config(tables):
    cfg = load("recipe_entries.json")
    doc = None
    for t in tables:
        if "Capacity" in t:
            doc = table_rows(t, 3, "Facility")
            break
    assert doc is not None, "storage capacity table not found"

    expected = set()
    for section in cfg["storage"]:
        facility = LABEL[section["delivery_point"]]
        for entry in section["entries"]:
            expected.add(
                (
                    facility,
                    PRETTY.get(entry["cargo_key"], entry["cargo_key"]),
                    str(entry["max_storage"]),
                )
            )
    assert doc - expected == set(), f"doc rows not in config: {sorted(doc - expected)}"
    assert expected - doc == set(), f"config rows missing from doc: {sorted(expected - doc)}"


def test_material_tables_match_config(tables):
    cfg = load("building_entries.json")
    by_row = {b["row_name"]: b for b in cfg["buildings"]}

    material_tables = [t for t in tables if "Material" in t and "Qty" in t]
    assert len(material_tables) == len(BUILDING_ORDER), (
        f"expected {len(BUILDING_ORDER)} material tables, found {len(material_tables)}"
    )

    for (row_name, step), table in zip(BUILDING_ORDER, material_tables):
        mats: dict = {}
        for pt in by_row[row_name]["patches"]:
            if pt.get("path") == f"Steps[{step}].Materials":
                mats = pt.get("value") or {}
        expected = {(PRETTY.get(k, k), str(v)) for k, v in mats.items()}
        doc = table_rows(table, 2, "Material")
        assert doc - expected == set(), f"{row_name} Step{step}: doc has extra {sorted(doc - expected)}"
        assert expected - doc == set(), f"{row_name} Step{step}: doc missing {sorted(expected - doc)}"


def test_recipe_inputs_match_config(html: str):
    """Every recipe input quantity in the production table must equal the config.

    Messes up silently otherwise: the doc keeps saying '1 cask' after the
    recipe starts consuming 3.
    """
    cfg = load("recipe_entries.json")
    for transform in cfg["transforms"]:
        label = LABEL[transform["delivery_point"]]
        inputs = transform["recipes"][0]["input_cargos"]
        # find the production row for this facility
        row = re.search(rf"<td class=\"item\">{re.escape(label)}</td>\s*<td>(.*?)</td>", html, re.S)
        assert row, f"{label}: production row missing from docs"
        cell = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", row.group(1)))
        for key, qty in inputs.items():
            name = PRETTY.get(key, key)
            # docs use short names in this table (e.g. 'Uranium Ore', 'Steel coil')
            alt = {
                "I-beam, 6 m": "I-beam", "Steel coil, 10 t": "Steel coil",
                "Copper rod coil, 2 t": "Copper rod", "Circuit board pallet": "Circuit board",
                "Glass pane pallet": "Glass pane", "Plastic pipe, 6 m": "Plastic pipe",
                "Wood plank, 14 ft": "Wood plank",
            }.get(name, name)
            assert re.search(rf"{re.escape(alt)}\s*{qty}(?!\d)", cell), (
                f"{label}: docs do not show {alt} {qty} (row: {cell.strip()[:120]})")


def test_production_times_match_config(html: str):
    cfg = load("recipe_entries.json")
    minutes = {"Assembly T1": 20, "Assembly T2": 15, "Enrichment T1": 30, "Enrichment T2": 15}
    for transform in cfg["transforms"]:
        label = LABEL[transform["delivery_point"]]
        seconds = transform["recipes"][0]["production_time"]
        assert seconds == minutes[label] * 60, f"{label}: config {seconds}s != doc {minutes[label]}min"

    quarry = cfg["sources"][0]["recipes"][0]
    assert quarry["production_time"] == 240, "quarry source cycle changed; update docs (4 min)"
    assert "4 min" in html


def test_cargo_rows_match_config(html: str):
    cfg = load("cargo_entries.json")
    for cargo in cfg["entries"]:
        wmin, wmax = cargo["weight_min"], cargo["weight_max"]
        for value in (wmin, wmax):
            assert f"{value:,}" in html, f"{cargo['row_name']} weight {value:,} missing from docs"
        for space in cargo["cargo_space_types"]:
            assert space in html, f"space type {space} missing from docs"
