#!/usr/bin/env python3
"""Regression tests for the building envelope gate.

Every tiered industry building shipped with its delivery point parked 18-21 m
away from the last prop and 0.5 m outside its own `AreaBoudingBox`. The box was
sized to the 45 m plot, so the vendor size looked legal while the actor's real
occupied footprint stretched past the plot edge. Sheer geometry; nothing in the
build noticed because nothing compared the props, the locators and the box.

`envelope_errors()` closes that hole. These tests pin each failure mode and the
one legitimate escape hatch.

Run with:
    python3 -m unittest tests/test_building_envelope_gate.py -v
"""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from create_buildingpack import (  # noqa: E402
    APRON_MAX_CM,
    APRON_MIN_CM,
    envelope_errors,
    load_mesh_bounds,
)

# A 1 m cube, origin-centred, so prop positions map straight to metres.
CUBE = {"SM_Test_Cube": {"min": [-50.0, -50.0, 0.0], "max": [50.0, 50.0, 100.0]}}


def make_actor(box_half=2250.0, dp=(0.0, -2300.0, 50.0), props=(), locators=None,
               **extra):
    """Build a cloned_actors entry shaped like the real config."""
    exports = [
        {
            "export_name": "AreaBoudingBox",
            "patches": [
                {"path": "BoxExtent", "op": "set_vector", "x": box_half, "y": box_half, "z": 1200.0},
                {"path": "RelativeLocation", "op": "set_vector", "x": 0.0, "y": 0.0, "z": 1200.0},
            ],
        },
        {
            "export_name": "ChildActor_GEN_VARIABLE",
            "patches": [{"path": "RelativeLocation", "op": "set_vector",
                         "x": dp[0], "y": dp[1], "z": dp[2]}],
        },
    ]
    if locators:
        for name, loc in locators.items():
            exports.append({
                "export_name": name,
                "patches": [{"path": "RelativeLocation", "op": "set_vector",
                             "x": loc[0], "y": loc[1], "z": loc[2]}],
            })
    set_meshes = []
    for i, (asset, loc, yaw) in enumerate(props):
        comp = f"Prop_{i:02d}_GEN_VARIABLE"
        set_meshes.append({"export_name": comp, "package": f"/Game/Test/{asset}",
                           "asset": asset})
        exports.append({
            "export_name": comp,
            "patches": [
                {"path": "RelativeLocation", "op": "set_vector",
                 "x": loc[0], "y": loc[1], "z": loc[2]},
                {"path": "RelativeRotation", "op": "set_rotator",
                 "pitch": 0.0, "yaw": yaw, "roll": 0.0},
            ],
        })
    actor = {"new_name": "AMC_Test_01", "exports": exports,
             "set_static_meshes": set_meshes}
    actor.update(extra)
    return actor


class TestEnvelopeGate(unittest.TestCase):
    def test_clean_building_passes(self):
        # Prop edge at Y=-4.5, DP at Y=-8.0 -> 3.5 m apron, both inside a 22.5 m box.
        actor = make_actor(dp=(0.0, -800.0, 50.0), props=[("SM_Test_Cube", (0.0, -400.0, 0.0), 0.0)])
        self.assertEqual(envelope_errors(actor, CUBE), [])

    def test_dp_parked_far_from_content_fails(self):
        """The exact industry regression: 18-21 m of empty apron."""
        actor = make_actor(dp=(0.0, -2300.0, 50.0), props=[("SM_Test_Cube", (0.0, -500.0, 0.0), 0.0)])
        errs = envelope_errors(actor, CUBE)
        self.assertTrue(any("limit" in e and "delivery point" in e for e in errs), errs)
        self.assertIn(f"{APRON_MAX_CM/100:.1f} m", " ".join(errs))

    def test_dp_outside_box_fails(self):
        actor = make_actor(box_half=1000.0, dp=(0.0, -1300.0, 50.0),
                           props=[("SM_Test_Cube", (0.0, -400.0, 0.0), 0.0)])
        errs = envelope_errors(actor, CUBE)
        self.assertTrue(any("ChildActor_GEN_VARIABLE" in e and "outside" in e for e in errs), errs)

    def test_locator_outside_box_fails(self):
        actor = make_actor(dp=(0.0, -700.0, 50.0),
                           props=[("SM_Test_Cube", (0.0, -400.0, 0.0), 0.0)],
                           locators={"InteractionLocator": (2400.0, 0.0, 50.0)})
        errs = envelope_errors(actor, CUBE)
        self.assertTrue(any("InteractionLocator" in e for e in errs), errs)

    def test_dp_too_close_fails(self):
        actor = make_actor(dp=(0.0, -550.0, 50.0),
                           props=[("SM_Test_Cube", (0.0, -500.0, 0.0), 0.0)])
        errs = envelope_errors(actor, CUBE)
        self.assertTrue(any("clear apron" in e for e in errs), errs)
        self.assertIn(f"{APRON_MIN_CM/100:.1f} m", " ".join(errs))

    def test_prop_outside_box_fails(self):
        # Cube half-extent 50 cm at Y=+2400 -> reaches 2450 > 1000 cm box.
        actor = make_actor(box_half=1000.0, dp=(0.0, -500.0, 50.0),
                           props=[("SM_Test_Cube", (0.0, -400.0, 0.0), 0.0),
                                  ("SM_Test_Cube", (0.0, 2400.0, 0.0), 0.0)])
        errs = envelope_errors(actor, CUBE)
        self.assertTrue(any("sticks out of" in e for e in errs), errs)

    def test_rotation_is_accounted_for(self):
        # A 10 m-long fake mesh; yaw 90 swings the long axis onto Y.
        long_mesh = {"SM_Test_Long": {"min": [-100.0, -500.0, 0.0], "max": [100.0, 500.0, 100.0]}}
        straight = make_actor(dp=(0.0, -1000.0, 50.0),
                              props=[("SM_Test_Long", (0.0, 0.0, 0.0), 0.0)])
        turned = make_actor(dp=(0.0, -1000.0, 50.0),
                            props=[("SM_Test_Long", (0.0, 0.0, 0.0), 90.0)])
        self.assertEqual(envelope_errors(straight, long_mesh), [])
        self.assertTrue(envelope_errors(turned, long_mesh),
                        "yaw=90 must rotate the 10 m axis onto Y and overflow the box")

    def test_unknown_mesh_fails_loudly(self):
        actor = make_actor(dp=(0.0, -700.0, 50.0),
                           props=[("SM_Not_In_Table", (0.0, -400.0, 0.0), 0.0)])
        errs = envelope_errors(actor, CUBE)
        self.assertTrue(any("no entry in data/mesh_envelope_bounds.json" in e for e in errs), errs)

    def test_missing_relative_location_fails(self):
        actor = make_actor(dp=(0.0, -700.0, 50.0))
        actor["set_static_meshes"] = [
            {"export_name": "Prop_99_GEN_VARIABLE", "package": "/Game/Test/SM_Test_Cube",
             "asset": "SM_Test_Cube"}
        ]
        errs = envelope_errors(actor, CUBE)
        self.assertTrue(any("envelope unverifiable" in e for e in errs), errs)

    def test_explicit_opt_out_is_honoured(self):
        actor = make_actor(dp=(0.0, -2300.0, 50.0),
                           props=[("SM_Test_Cube", (0.0, -500.0, 0.0), 0.0)],
                           allow_envelope_overflow=True)
        self.assertEqual(envelope_errors(actor, CUBE), [])

    def test_cleared_components_are_ignored(self):
        actor = make_actor(dp=(0.0, -800.0, 50.0),
                           props=[("SM_Test_Cube", (0.0, -400.0, 0.0), 0.0),
                                  ("SM_Test_Cube", (0.0, 5000.0, 0.0), 0.0)])
        actor["clear_static_meshes"] = ["Prop_01_GEN_VARIABLE"]
        self.assertEqual(envelope_errors(actor, CUBE), [])


# --- Delivery point clarity -------------------------------------------------

# A 20 m x 20 m x 8 m building volume: tall enough to hide a player.
BIG_MESH = {"SM_Big_Building": {"min": [-1000.0, -1000.0, 0.0], "max": [1000.0, 1000.0, 800.0]}}
# A 2 m x 2 m concrete slab, 20 cm thick: a DP standing on it is normal.
SLAB = {"SM_Slab": {"min": [-100.0, -100.0, 0.0], "max": [100.0, 100.0, 20.0]}}


def actor_with_mesh(asset_bounds, dp=(0.0, -1900.0, 50.0), mesh_loc=(0.0, 0.0, 0.0),
                    yaw=0.0, **extra):
    (asset, _), = asset_bounds.items()
    actor = make_actor(dp=dp, props=[], **extra)
    actor["set_static_meshes"] = [
        {"export_name": "Prop_00_GEN_VARIABLE", "package": f"/Game/Test/{asset}", "asset": asset}
    ]
    actor["exports"].append({
        "export_name": "Prop_00_GEN_VARIABLE",
        "patches": [
            {"path": "RelativeLocation", "op": "set_vector",
             "x": mesh_loc[0], "y": mesh_loc[1], "z": mesh_loc[2]},
            {"path": "RelativeRotation", "op": "set_rotator",
             "pitch": 0.0, "yaw": yaw, "roll": 0.0},
        ],
    })
    return actor


class TestDeliveryPointClarity(unittest.TestCase):
    def test_dp_inside_building_volume_fails(self):
        """The Pyramid case: DP clamped to -17 m inside a mesh that reaches -17.5 m."""
        from create_buildingpack import dp_obscured_errors
        actor = actor_with_mesh(BIG_MESH, dp=(0.0, -500.0, 50.0))
        errs = dp_obscured_errors(actor, BIG_MESH)
        self.assertTrue(any("INSIDE mesh SM_Big_Building" in e for e in errs), errs)

    def test_dp_clear_of_building_passes(self):
        from create_buildingpack import dp_obscured_errors
        actor = actor_with_mesh(BIG_MESH, dp=(0.0, -1900.0, 50.0))
        self.assertEqual(dp_obscured_errors(actor, BIG_MESH), [])

    def test_dp_on_flat_slab_is_fine(self):
        """A 20 cm pad cannot obscure a marker; don't cry wolf on loading pads."""
        from create_buildingpack import dp_obscured_errors
        actor = actor_with_mesh(SLAB, dp=(0.0, 0.0, 50.0))
        self.assertEqual(dp_obscured_errors(actor, SLAB), [])

    def test_dp_hugging_a_wall_fails(self):
        from create_buildingpack import dp_obscured_errors
        # Mesh south edge at -10.00 m; DP at -10.20 m leaves only 20 cm.
        actor = actor_with_mesh(BIG_MESH, dp=(0.0, -1020.0, 50.0))
        errs = dp_obscured_errors(actor, BIG_MESH)
        self.assertTrue(any("only 0.20 m clear" in e for e in errs), errs)

    def test_explicit_mesh_exemption_is_honoured(self):
        from create_buildingpack import dp_obscured_errors
        actor = actor_with_mesh(BIG_MESH, dp=(0.0, -500.0, 50.0),
                                dp_mesh_exempt=["SM_Big_Building"])
        self.assertEqual(dp_obscured_errors(actor, BIG_MESH), [])

    def test_rotated_mesh_is_checked_in_world_space(self):
        from create_buildingpack import dp_obscured_errors
        # 0.4 x 20 m volume. Yaw 0 leaves the DP at Y=-15 m clear; yaw 90 turns
        # the long axis onto X, so the same point is only covered when rotated.
        longv = {"SM_Long": {"min": [-20.0, -1000.0, 0.0], "max": [20.0, 1000.0, 400.0]}}
        straight = actor_with_mesh(longv, dp=(-900.0, 0.0, 50.0), yaw=0.0)
        turned = actor_with_mesh(longv, dp=(-900.0, 0.0, 50.0), yaw=90.0)
        self.assertEqual(dp_obscured_errors(straight, longv), [])
        self.assertTrue(dp_obscured_errors(turned, longv),
                        "yaw=90 swings the 20 m axis onto X, so the box shrinks in Y and "
                        "the DP at Y=-15 m must still be evaluated in world space")


class TestMeshBoundsTable(unittest.TestCase):
    def test_table_ships_with_the_repo(self):
        """The gate must never silently skip because the table is absent."""
        bounds = load_mesh_bounds()
        self.assertGreater(len(bounds), 1000)
        entry = bounds["SM_Prop_Crate_01"]
        self.assertEqual(len(entry["min"]), 3)
        self.assertLess(entry["min"][0], entry["max"][0])


if __name__ == "__main__":
    unittest.main()
