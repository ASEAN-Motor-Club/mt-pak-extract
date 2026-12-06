#!/usr/bin/env python3
"""Unit tests for cargo collision, building rotation, and oversize DP gates."""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from dp_gates import (  # noqa: E402
    check_building_rotation_gate,
    check_cargo_bp_collision_gate,
    check_cargo_mesh_collision_gate,
    check_dp_spawn_and_exports_gate,
    check_oversize_dp_parity,
)


GOOD_MISSILE_MESH_DUMP = """
      AggGeom (StructProperty):
        BoxElems (Array[1]):
          [0] BoxElems (StructProperty):
          [0]   Center (StructProperty):
          [0]     Center (Vector) = (3, 0, 133.5)
          [0]   Rotation (StructProperty):
          [0]     Rotation (Rotator) = (P=0, Y=0, R=0)
          [0]   X (Float): 2026
          [0]   Y (Float): 238
          [0]   Z (Float): 267
      ExtendedBounds (StructProperty):
        Origin (StructProperty):
          Origin (Vector) = (3, 0, 133.5)
        BoxExtent (StructProperty):
          BoxExtent (Vector) = (1013, 119, 133.5)
"""

STALE_VERTICAL_ICBM_DUMP = """
      AggGeom (StructProperty):
        ConvexElems (Array[1]):
          [0] ConvexElems (StructProperty):
          [0]   VertexData (Array[4]):
          [0]     [0] VertexData (Vector) = (-338.0, -338.0, -70.1)
          [0]     [1] VertexData (Vector) = (338.0, 338.0, 3400.1)
      ExtendedBounds (StructProperty):
        Origin (StructProperty):
          Origin (Vector) = (3, 0, 133.5)
        BoxExtent (StructProperty):
          BoxExtent (Vector) = (1013, 119, 133.5)
"""

EMPTY_COLLISION_MESH_DUMP = """
      AggGeom (StructProperty):
        BoxElems (Array[0]):
        ConvexElems (Array[0]):
      ExtendedBounds (StructProperty):
        Origin (StructProperty):
          Origin (Vector) = (3, 0, 133.5)
        BoxExtent (StructProperty):
          BoxExtent (Vector) = (1013, 119, 133.5)
"""


class TestCargoMeshCollisionGate(unittest.TestCase):
    def test_accepts_matching_box_elem(self):
        self.assertEqual(
            check_cargo_mesh_collision_gate("SM_AMC_Missile", GOOD_MISSILE_MESH_DUMP),
            [],
        )

    def test_rejects_stale_vertical_icbm_convex_hull(self):
        errs = check_cargo_mesh_collision_gate("SM_AMC_Missile", STALE_VERTICAL_ICBM_DUMP)
        self.assertTrue(any("Y extent" in e for e in errs), errs)
        self.assertTrue(any("Z extent" in e for e in errs), errs)
        self.assertTrue(any("underground" in e for e in errs), errs)

    def test_rejects_missing_simple_collision(self):
        errs = check_cargo_mesh_collision_gate("SM_AMC_Missile", EMPTY_COLLISION_MESH_DUMP)
        self.assertEqual(len(errs), 1)
        self.assertIn("no simple collision", errs[0])


class TestCargoBpCollisionGate(unittest.TestCase):
    def test_accepts_clean_boxpalletec_clone(self):
        dump = """
  Export[6]: Name=Mesh, Class=StaticMeshComponent, Outer=2
        MassInKgOverride (Float): 34000
"""
        self.assertEqual(
            check_cargo_bp_collision_gate(
                "Missile", dump, template_name="BoxPalleteC", expect_custom_mesh=True
            ),
            [],
        )

    def test_rejects_leaked_box_and_sm_merged_on_custom_mesh_bp(self):
        dump = """
  Export[4]: Name=Box_GEN_VARIABLE, Class=BoxComponent, Outer=1
        CollisionProfileName (Name): Cargo
  Export[9]: Name=SM_MERGED_0, Class=StaticMeshComponent, Outer=1
        CollisionProfileName (Name): Cargo
        MassInKgOverride (Float): 34000
"""
        errs = check_cargo_bp_collision_gate(
            "Missile", dump, template_name="BoxPalleteC", expect_custom_mesh=True
        )
        self.assertTrue(any("Box_GEN_VARIABLE" in e for e in errs), errs)
        self.assertTrue(any("SM_MERGED_0" in e for e in errs), errs)

    def test_rejects_corrupted_sm_merged_even_on_boxpalleta(self):
        dump = """
  Export[9]: Name=SM_MERGED_0, Class=StaticMeshComponent, Outer=1
        CollisionProfileName (Name): Cargo
        MassInKgOverride (Float): 5000
"""
        errs = check_cargo_bp_collision_gate(
            "OldCargo", dump, template_name="BoxPalletA", expect_custom_mesh=True
        )
        self.assertEqual(len(errs), 2, errs)


class TestBuildingRotationGate(unittest.TestCase):
    def test_accepts_proper_rotator_export(self):
        dump = """
  Export[11]: Name=ChildActor_GEN_VARIABLE, Class=ChildActorComponent, Outer=1
        RelativeRotation (StructProperty) IsZero=False
          RelativeRotation (Rotator) = (P=0, Y=-90, R=0)
"""
        self.assertEqual(
            check_building_rotation_gate(
                "AMC_MissileFactory_T2",
                dump,
                {"ChildActor_GEN_VARIABLE": (0.0, -90.0, 0.0)},
            ),
            [],
        )

    def test_rejects_raw_struct_property_bug(self):
        dump = """
  Export[11]: Name=ChildActor_GEN_VARIABLE, Class=ChildActorComponent, Outer=1
        RelativeRotation (RawStructProperty) IsZero=False
"""
        errs = check_building_rotation_gate(
            "AMC_MissileFactory_T2",
            dump,
            {"ChildActor_GEN_VARIABLE": (0.0, -90.0, 0.0)},
        )
        self.assertTrue(any("RawStructProperty" in e for e in errs), errs)


class TestDpSpawnAndOversizeParity(unittest.TestCase):
    def test_dp_spawn_and_exports_gate_passes(self):
        dump = """
  Export[1]: Name=Default__AMC_MissileFactory_T2_DP_C, Class=1
        bLoadCargoBySpawnAtPoint (Bool): True
  Export[12]: Name=InteractionCube_GEN_VARIABLE, Class=StaticMeshComponent
        RelativeLocation (Vector) = (0, 0, 0)
"""
        errs = check_dp_spawn_and_exports_gate(
            "AMC_MissileFactory_T2_DP",
            dump,
            cdo_patches=[{"path": "bLoadCargoBySpawnAtPoint", "op": "set", "value": True}],
            expected_exports=[{
                "export_name": "InteractionCube_GEN_VARIABLE",
                "patches": [{"path": "RelativeLocation", "op": "set_vector", "x": 0, "y": 0, "z": 0}],
            }],
        )
        self.assertEqual(errs, [])

    def test_dp_spawn_and_exports_gate_fails_when_missing(self):
        dump = """
  Export[1]: Name=Default__AMC_MissileFactory_T2_DP_C, Class=1
  Export[12]: Name=InteractionCube_GEN_VARIABLE, Class=StaticMeshComponent
        RelativeLocation (Vector) = (-200, 0, 100)
"""
        errs = check_dp_spawn_and_exports_gate(
            "AMC_MissileFactory_T2_DP",
            dump,
            cdo_patches=[{"path": "bLoadCargoBySpawnAtPoint", "op": "set", "value": True}],
            expected_exports=[{
                "export_name": "InteractionCube_GEN_VARIABLE",
                "patches": [{"path": "RelativeLocation", "op": "set_vector", "x": 0, "y": 0, "z": 0}],
            }],
        )
        self.assertEqual(len(errs), 2, errs)

    def test_oversize_dp_parity(self):
        cargo = {"entries": [{"row_name": "Missile", "cargo_flags": 67}]}
        bad_recipe = {
            "transforms": [{
                "delivery_point": "AMC_MissileFactory_T2_DP",
                "recipes": [{"output_cargos": {"Missile": 1}}],
            }],
            "cdo_patches": [],
        }
        errs = check_oversize_dp_parity(cargo, bad_recipe)
        self.assertEqual(len(errs), 1)
        self.assertIn("bLoadCargoBySpawnAtPoint", errs[0])

        good_recipe = {
            "transforms": bad_recipe["transforms"],
            "cdo_patches": [{
                "delivery_point": "AMC_MissileFactory_T2_DP",
                "patches": [{"path": "bLoadCargoBySpawnAtPoint", "op": "set", "value": True}],
            }],
        }
        self.assertEqual(check_oversize_dp_parity(cargo, good_recipe), [])


if __name__ == "__main__":
    unittest.main()
