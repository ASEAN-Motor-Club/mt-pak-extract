"""Unit tests for building placement validators in scripts/create_buildingpack.py."""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from create_buildingpack import (  # noqa: E402
    collider_errors,
    floating_buffer_errors,
    mesh_bounds_errors,
)


def test_collider_errors_accepts_explicit_boxes_without_convex():
    dump = """
    Export[0]: Name=BodySetup_0
      AggGeom (StructProperty):
        BoxElems (Array[6]):
        ConvexElems (Array[0]):
      CollisionTraceFlag (Byte): 0 [ECollisionTraceFlag]
    """
    assert collider_errors(dump, "SM_Test") == []


def test_collider_errors_rejects_convex_hull():
    dump = """
    Export[0]: Name=BodySetup_0
      AggGeom (StructProperty):
        ConvexElems (Array[1]):
        BoxElems (Array[0]):
    """
    errs = collider_errors(dump, "SM_Test")
    assert any("ConvexElems" in e for e in errs)
    assert any("BoxElems" in e for e in errs)


def test_collider_errors_rejects_empty_agggeom_even_with_ctf():
    dump = """
    Export[0]: Name=BodySetup_0
      CollisionTraceFlag (Byte): CTF_UseComplexAsSimple
    """
    errs = collider_errors(dump, "SM_Test")
    assert len(errs) == 1
    assert "BoxElems" in errs[0]


def test_mesh_bounds_errors_passes_clamped_and_fails_tall():
    ok_dump = """
      ExtendedBounds (StructProperty):
        Origin (StructProperty):
          Origin (Vector) = (0, 0, 1100)
        BoxExtent (StructProperty):
          BoxExtent (Vector) = (2000, 2000, 1100)
        SphereRadius (Double): 3641.76
    """
    assert mesh_bounds_errors(ok_dump, "SM_Ok") == []

    tall_dump = """
      ExtendedBounds (StructProperty):
        Origin (StructProperty):
          Origin (Vector) = (0, 0, 2276)
        BoxExtent (StructProperty):
          BoxExtent (Vector) = (2000, 2000, 2294)
        SphereRadius (Double): 3641.76
    """
    errs = mesh_bounds_errors(tall_dump, "SM_Tall")
    assert len(errs) == 1
    assert "4570.0 cm" in errs[0]


def test_floating_buffer_errors_catches_missing_and_invalid_prop():
    cfg = {
        "cloned_actors": [
            {
                "new_name": "AMC_Big",
                "exports": [
                    {
                        "export_name": "AreaBoudingBox",
                        "patches": [
                            {"path": "BoxExtent", "op": "set_vector", "x": 2000, "y": 2000, "z": 1100}
                        ],
                    }
                ],
            }
        ],
        "buildings": [
            {
                "row_name": "AMC_Big_01",
                "patches": [
                    {"path": "Steps[0].ActorClass", "op": "set_soft_object", "asset": "AMC_Big_C"},
                    {"path": "bSkipFloatingCheckOnBuild", "op": "set", "value": True},
                ],
            }
        ],
    }
    errs = floating_buffer_errors(cfg)
    assert len(errs) == 2
    assert any("bSkipFloatingCheckOnBuild" in e for e in errs)
    assert any("FloatingBufferDistanceOverride" in e for e in errs)


def test_real_configs_pass_floating_buffer_gate():
    for rel in (
        "mods/amc-missile/building_entries.json",
        "mods/amc-pyramid/building_entries.industry.json",
    ):
        cfg = json.loads((REPO / rel).read_text())
        assert floating_buffer_errors(cfg) == [], f"{rel} failed floating_buffer_errors"
