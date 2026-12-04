#!/usr/bin/env python3
"""The built DP must produce exactly the recipes the spec declares.

Regression for the class where a factory shipped a recipe nobody asked for
("the glassworks also sells bottled water"), or an input amount / production
time that came from a copy-pasted sibling plant. The older gate only looked for
each output cargo *name* somewhere in the array, so all of those passed.
"""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from create_cargopack import (  # noqa: E402
    check_recipe_gate,
    expected_production_configs,
    parse_production_configs,
)

# Shape copied from a real UAssetTool --dump of AMC_Glassworks_T3_DP.
DUMP = """    Properties (12):
      ProductionConfigs (Array[2]):
        [0] 0 (StructProperty):
          [0]   InputCargos (Map):
          [0]     FineSand = 8
          [0]     QuicklimePallet = 1
          [0]     Fuel = 1
          [0]   InputCargoTypes (Map):
          [0]   OutputCargos (Map):
          [0]     GlassPanePallet = 4
          [0]   OutputCargoTypes (Map):
          [0]   bMixOutputCargoVariants (Bool): False
          [0]   bStoreInputCargo (Bool): False
          [0]   ProductionTimeSeconds (Float): 600
          [0]   bHidden (Bool): False
        [1] 1 (StructProperty):
          [1]   InputCargos (Map):
          [1]     FineSand = 8
          [1]     QuicklimePallet = 2
          [1]     Fuel = 1
          [1]   InputCargoTypes (Map):
          [1]   OutputCargos (Map):
          [1]     BottlePallete = 4
          [1]   OutputCargoTypes (Map):
          [1]   bStoreInputCargo (Bool): False
          [1]   ProductionTimeSeconds (Float): 720
          [1]   bHidden (Bool): False
      StorageConfigs (Array[1]):
        [0] 0 (StructProperty):
          [0]   CargoKey (Name): GlassPanePallet
          [0]   MaxStorage (Int): 20
"""

SPEC = [
    {"output_cargo": "GlassPanePallet", "output_count": 4, "production_time": 600,
     "input_cargos": {"FineSand": 8, "QuicklimePallet": 1, "Fuel": 1}},
    {"output_cargo": "BottlePallete", "output_count": 4, "production_time": 720,
     "input_cargos": {"FineSand": 8, "QuicklimePallet": 2, "Fuel": 1}},
]


def spec_of(*recipes):
    return expected_production_configs(list(recipes))


class TestParseProductionConfigs(unittest.TestCase):
    def test_parses_exact_shape(self):
        got = parse_production_configs(DUMP)
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0]["inputs"], {"FineSand": 8.0, "QuicklimePallet": 1.0, "Fuel": 1.0})
        self.assertEqual(got[0]["outputs"], {"GlassPanePallet": 4.0})
        self.assertEqual(got[0]["time"], 600.0)
        self.assertFalse(got[0]["hidden"])

    def test_ignores_sibling_arrays_below(self):
        """StorageConfigs reuses the same '[n] n (StructProperty):' shape."""
        got = parse_production_configs(DUMP)
        self.assertEqual(len(got), 2, f"parser leaked into StorageConfigs: {got}")

    def test_no_production_configs_returns_empty(self):
        self.assertEqual(parse_production_configs("    Properties (1):\n      Foo (Int): 1\n"), [])


class TestRecipeGate(unittest.TestCase):
    def test_exact_match_passes(self):
        self.assertEqual(check_recipe_gate("DP", DUMP, spec_of(*SPEC)), [])

    def test_extra_recipe_in_the_build_fails(self):
        """The real bug: a plant producing a cargo its spec never declared."""
        spec = spec_of(SPEC[0])
        errs = check_recipe_gate("DP", DUMP, spec)
        self.assertTrue(any("UNEXPECTED recipe" in e and "BottlePallete" in e for e in errs), errs)
        self.assertTrue(any("2 entr" in e for e in errs), errs)

    def test_wrong_input_amount_fails(self):
        bad = dict(SPEC[0]); bad["input_cargos"] = {"FineSand": 6, "QuicklimePallet": 1, "Fuel": 1}
        errs = check_recipe_gate("DP", DUMP, spec_of(bad, SPEC[1]))
        self.assertTrue(any("missing recipe" in e for e in errs), errs)

    def test_wrong_production_time_fails(self):
        bad = dict(SPEC[0]); bad["production_time"] = 900
        errs = check_recipe_gate("DP", DUMP, spec_of(bad, SPEC[1]))
        self.assertTrue(any("ProductionTimeSeconds 600, spec says 900" in e for e in errs), errs)

    def test_wrong_output_count_fails(self):
        bad = dict(SPEC[0]); bad["output_count"] = 6
        errs = check_recipe_gate("DP", DUMP, spec_of(bad, SPEC[1]))
        self.assertTrue(any("missing recipe" in e for e in errs), errs)

    def test_empty_production_configs_fails_loudly(self):
        errs = check_recipe_gate("DP", "    Properties (0):\n", spec_of(*SPEC))
        self.assertTrue(any("could not be parsed" in e for e in errs), errs)

    def test_no_spec_means_no_opinion(self):
        self.assertEqual(check_recipe_gate("DP", DUMP, []), [])

    def test_hidden_flag_mismatch_fails(self):
        bad = dict(SPEC[0]); bad["hidden"] = True
        errs = check_recipe_gate("DP", DUMP, spec_of(bad, SPEC[1]))
        self.assertTrue(any("bHidden" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
