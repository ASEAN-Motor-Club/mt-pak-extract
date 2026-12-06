#!/usr/bin/env python3
"""Regression tests for the delivery-point display-name build gate.

Background: every AMC factory delivery point was cloned from `Factory_Bottle`,
whose cooked CDO does not serialise `MissionPointName` (the property equals the
parent default). `set_localization_guid` only writes to a property that already
exists, so the patch silently no-op'd and every factory shipped nameless — no
error, no warning, just a blank label in game.

The gate below asserts three independent things, because each one alone can pass
on a broken build:

  1. no text patch was skipped for an absent property,
  2. the property is actually serialised in the cooked CDO dump,
  3. the expected string is present in the cooked `.uexp`.

Run with:
    python3 -m unittest tests/test_cargo_dp_name_gate.py -v
"""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from create_cargopack import (  # noqa: E402
    SKIPPED_PATCH_MARKER,
    check_dp_name_gate,
    expected_name_patches,
)


# A dump shape that mimics UAssetTool --dump for a correctly named DP.
GOOD_DUMP = """
      MissionPointName (TextProperty) IsZero=False
        MissionPointName (TextProperty): Flags=2 (CultureInvariant) Hist=None Invariant=Glassworks
      MissionPointType (EnumProperty) IsZero=False
        MissionPointType (Enum): Factory
"""

# The broken shape: the property never made it into the CDO.
BROKEN_DUMP = """
      MissionPointType (EnumProperty) IsZero=False
        MissionPointType (Enum): Factory
"""

NAME_PATCH = [
    {
        "path": "MissionPointName",
        "op": "set_or_create_localization_guid",
        "value": "Glassworks",
    }
]


class TestExpectedNamePatches(unittest.TestCase):
    def test_collects_value_bearing_localisation_patch(self):
        self.assertEqual(
            expected_name_patches(NAME_PATCH), {"MissionPointName": "Glassworks"}
        )

    def test_accepts_legacy_set_localization_guid(self):
        patches = [dict(NAME_PATCH[0], op="set_localization_guid")]
        self.assertEqual(
            expected_name_patches(patches), {"MissionPointName": "Glassworks"}
        )

    def test_ignores_guid_only_rotation(self):
        patches = [{"path": "MissionPointName", "op": "set_localization_guid"}]
        self.assertEqual(expected_name_patches(patches), {})

    def test_ignores_unrelated_ops(self):
        patches = [
            {"path": "PaymentMultiplier", "op": "set", "value": 1.0},
            {"path": "MissionPointType", "op": "set_enum", "value": "X"},
        ]
        self.assertEqual(expected_name_patches(patches), {})

    def test_handles_missing_config(self):
        self.assertEqual(expected_name_patches(None), {})


class TestCheckDpNameGate(unittest.TestCase):
    def test_passes_on_named_dp(self):
        failures = check_dp_name_gate(
            "AMC_Glassworks_T3_DP", GOOD_DUMP, b'...BPTYPE_Normal...Glassworks...',
            {"MissionPointName": "Glassworks"},
        )
        self.assertEqual(failures, [])

    def test_fails_when_property_not_serialised(self):
        """The exact Factory_Bottle failure mode."""
        failures = check_dp_name_gate(
            "AMC_Glassworks_T3_DP", BROKEN_DUMP, b'...Glassworks...',
            {"MissionPointName": "Glassworks"},
        )
        self.assertEqual(len(failures), 1)
        self.assertIn("not serialised in the cooked CDO", failures[0])

    def test_fails_when_string_missing_from_uexp(self):
        failures = check_dp_name_gate(
            "AMC_Glassworks_T3_DP", GOOD_DUMP, b"nothing here",
            {"MissionPointName": "Glassworks"},
        )
        self.assertEqual(len(failures), 1)
        self.assertIn("missing from the cooked .uexp", failures[0])

    def test_fails_when_patch_was_skipped(self):
        skip_dump = BROKEN_DUMP + (
            f"    {SKIPPED_PATCH_MARKER}: MissionPointName\n"
        )
        failures = check_dp_name_gate(
            "AMC_Glassworks_T3_DP", skip_dump, b'...Glassworks...',
            {"MissionPointName": "Glassworks"},
        )
        self.assertTrue(any("silently skipped" in f for f in failures), failures)

    def test_reports_all_three_ways_at_once(self):
        skip_dump = BROKEN_DUMP + f"    {SKIPPED_PATCH_MARKER}: MissionPointName\n"
        failures = check_dp_name_gate(
            "AMC_Glassworks_T3_DP", skip_dump, b"nothing",
            {"MissionPointName": "Glassworks"},
        )
        self.assertEqual(len(failures), 3, failures)

    def test_non_name_property_is_not_asserted(self):
        """set_localization_guid on a non-name path must not trip the gate."""
        failures = check_dp_name_gate(
            "AMC_Foo_DP", BROKEN_DUMP, b"", {"SomeDescription": "hello"},
        )
        self.assertEqual(failures, [])


    def test_fails_when_text_flags_not_culture_invariant(self):
        bad_flags_dump = """
      MissionPointName (TextProperty) IsZero=False
        MissionPointName (TextProperty): Flags=0 (None) Hist=None Invariant=Glassworks
"""
        failures = check_dp_name_gate(
            "AMC_Glassworks_T3_DP", bad_flags_dump, b"...Glassworks...",
            {"MissionPointName": "Glassworks"},
        )
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("CultureInvariant", failures[0])


if __name__ == "__main__":
    unittest.main()
