#!/usr/bin/env python3
"""Unit tests for DP StorageConfigs/DemandConfigs/MaxStorage validators and dump-gates."""

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from create_composite_hub import validate_manifest  # noqa: E402
from dp_gates import (  # noqa: E402
    check_actor_child_actor_gate,
    check_dp_storage_demand_gate,
    parse_dp_cdo_dump,
    validate_building_dp_configs,
    validate_recipe_storage_demand_config,
)


GOOD_CONVERTER_DUMP = """
  Export[1]: Name=Default__AMC_Centrifuge_T2_DP_C, Class=1, Outer=0, C#Type=NormalExport
    NormalExport CDO: 10 properties
      MissionPointName (TextProperty) IsZero=False
        MissionPointName (TextProperty): Flags=2 (CultureInvariant) Hist=None Invariant=Uranium Enrichment Plant
      DemandConfigs (ArrayProperty) IsZero=False
        DemandConfigs (Array[2]):
          [0] 0 (StructProperty):
          [0]   CargoType (Enum): EDeliveryCargoType::None
          [0]   CargoKey (Name): UraniumOre
          [0]   PaymentMultiplier (Float): 1
          [0]   MaxStorage (Int): 48
          [1] 1 (StructProperty):
          [1]   CargoType (Enum): EDeliveryCargoType::None
          [1]   CargoKey (Name): Fuel
          [1]   PaymentMultiplier (Float): 1
          [1]   MaxStorage (Int): 240
      StorageConfigs (ArrayProperty) IsZero=False
        StorageConfigs (Array[3]):
          [0] 0 (StructProperty):
          [0]   CargoType (Enum): None
          [0]   CargoKey (Name): UraniumOre
          [0]   MaxStorage (Int): 48
          [1] 1 (StructProperty):
          [1]   CargoType (Enum): None
          [1]   CargoKey (Name): Fuel
          [1]   MaxStorage (Int): 240
          [2] 2 (StructProperty):
          [2]   CargoType (Enum): None
          [2]   CargoKey (Name): EnrichedUranium
          [2]   MaxStorage (Int): 12
      MaxStorage (IntProperty) IsZero=False
        MaxStorage (Int): 240
  Export[2]: Name=ExecuteUbergraph_AMC_Centrifuge_T2_DP
"""

BROKEN_V014_DUMP = """
  Export[1]: Name=Default__AMC_Centrifuge_T2_DP_C, Class=1, Outer=0, C#Type=NormalExport
    NormalExport CDO: 10 properties
      MissionPointName (TextProperty) IsZero=False
        MissionPointName (TextProperty): Flags=0 (None) Hist=None Invariant=Uranium Enrichment Plant
      DemandConfigs (ArrayProperty) IsZero=False
        DemandConfigs (Array[2]):
          [0] 0 (StructProperty):
          [0]   CargoType (Enum): None
          [0]   CargoKey (Name): Fuel
          [0]   PaymentMultiplier (Float): 1
          [0]   MaxStorage (Int): 50
          [1] 1 (StructProperty):
          [1]   CargoType (Enum): Container
          [1]   CargoKey (Name): (null)
          [1]   PaymentMultiplier (Float): 1
          [1]   MaxStorage (Int): 10
      StorageConfigs (ArrayProperty) IsZero=False
        StorageConfigs (Array[3]):
          [0] 0 (StructProperty):
          [0]   CargoType (Enum): Container
          [0]   CargoKey (Name): UraniumOre
          [0]   MaxStorage (Int): 48
          [1] 1 (StructProperty):
          [1]   CargoType (Enum): Container
          [1]   CargoKey (Name): Fuel
          [1]   MaxStorage (Int): 240
          [2] 2 (StructProperty):
          [2]   CargoType (Enum): Container
          [2]   CargoKey (Name): EnrichedUranium
          [2]   MaxStorage (Int): 12
      MaxStorage (IntProperty) IsZero=False
        MaxStorage (Int): 50
  Export[2]: Name=ExecuteUbergraph_AMC_Centrifuge_T2_DP
"""


class TestDpGates(unittest.TestCase):
    def test_parse_good_dump(self):
        parsed = parse_dp_cdo_dump(GOOD_CONVERTER_DUMP)
        self.assertEqual(parsed["scalar_max_storage"], 240)
        self.assertEqual(len(parsed["storage_configs"]), 3)
        self.assertEqual(len(parsed["demand_configs"]), 2)
        self.assertEqual(parsed["text_props"]["MissionPointName"]["flags"], 2)

    def test_good_dump_passes(self):
        errs = check_dp_storage_demand_gate(
            "AMC_Centrifuge_T2_DP",
            GOOD_CONVERTER_DUMP,
            {"UraniumOre": 12, "Fuel": 60},
            is_custom_dp=True,
        )
        self.assertEqual(errs, [])

    def test_v014_broken_dump_catches_all_defects(self):
        errs = check_dp_storage_demand_gate(
            "AMC_Centrifuge_T2_DP",
            BROKEN_V014_DUMP,
            {"UraniumOre": 12, "Fuel": 60},
            is_custom_dp=True,
        )
        joined = "\n".join(errs)
        self.assertIn("CargoType='Container'", joined)
        self.assertIn("undeclared template row", joined)
        self.assertIn("caps 'Fuel' at MaxStorage=50 < recipe qty 60", joined)
        self.assertIn("scalar MaxStorage=50 < max(StorageConfigs.MaxStorage)=240", joined)

    def test_recipe_config_validator_rejects_missing_demand_and_low_cap(self):
        bad_cfg = {
            "transforms": [
                {
                    "delivery_point": "AMC_Test_DP",
                    "template_path": "Factory_Bottle.uasset",
                    "replace_production_configs": True,
                    "recipes": [{"input_cargos": {"Fuel": 60}, "output_cargos": {"X": 1}}],
                }
            ],
            "storage": [
                {
                    "delivery_point": "AMC_Test_DP",
                    "template_path": "Factory_Bottle.uasset",
                    "replace_storage": True,
                    "entries": [{"cargo_key": "Fuel", "max_storage": 40}],
                }
            ],
            "demand_configs": [],
        }
        errs = validate_recipe_storage_demand_config(bad_cfg)
        joined = "\n".join(errs)
        self.assertIn("must explicitly declare demand_configs", joined)
        self.assertIn("storage for 'Fuel' is 40 < recipe qty 60", joined)

    def test_building_dp_validator_rejects_missing_demand_configs(self):
        bad_cfg = {
            "delivery_points": [
                {
                    "template_asset": "MotorTown/Content/Objects/Mission/Delivery/DeliveryPoint/Factory_Bottle",
                    "new_name": "AMC_MissilePad_T2_DP",
                    "sinks": [{"cargo": "Missile", "consume_count": 1, "max_storage": 4}],
                }
            ]
        }
        errs = validate_building_dp_configs(bad_cfg)
        self.assertTrue(any("must explicitly declare 'demand_configs'" in e for e in errs), errs)

    def test_real_amc_missile_configs_pass(self):
        recipe_cfg = json.loads((REPO / "mods/amc-missile/recipe_entries.json").read_text())
        self.assertEqual(validate_recipe_storage_demand_config(recipe_cfg), [])

        bld_cfg = json.loads((REPO / "mods/amc-missile/building_entries.json").read_text())
        self.assertEqual(validate_building_dp_configs(bld_cfg), [])

        hub_cfg = json.loads((REPO / "mods/amc-composites/hub_manifest.json").read_text())
        self.assertEqual(validate_manifest(hub_cfg), [])

    def test_site_actors_explicitly_clear_child_actor_class(self):
        bld_cfg = json.loads((REPO / "mods/amc-missile/building_entries.json").read_text())
        sites = [a for a in bld_cfg["cloned_actors"] if a["new_name"].endswith("_Site")]
        self.assertEqual(
            {a["new_name"] for a in sites},
            {"AMC_MissilePad_Site", "AMC_MissileFactory_Site", "AMC_Centrifuge_Site"},
        )
        for site in sites:
            sac = site.get("set_child_actor_class")
            self.assertIsInstance(sac, dict, site["new_name"])
            self.assertEqual(sac.get("package"), "None", site["new_name"])
            self.assertEqual(sac.get("asset"), "None", site["new_name"])

    def test_factory_base_without_set_child_actor_class_rejected(self):
        bad_cfg = {
            "cloned_actors": [
                {
                    "new_name": "AMC_BadSite",
                    "old_name": "AMC_FactoryBase",
                    "template_file": "templates/AMC_FactoryBase.uasset",
                }
            ]
        }
        errs = validate_building_dp_configs(bad_cfg)
        self.assertTrue(
            any("AMC_FactoryBase without set_child_actor_class" in e for e in errs),
            errs,
        )

    def test_actor_child_actor_gate_catches_bare_mtdeliverypoint_and_allows_clear_or_dp(self):
        bare_dump = """
  Import[13]: ClassPkg=/Script/CoreUObject, Class=Class, Outer=-24, Name=MTDeliveryPoint
  Export[4]: Name=ChildActor_GEN_VARIABLE, Class=ChildActorComponent, Outer=2
    Properties (3):
      ChildActorClass (Object): Index=-14
      ChildActorTemplate (Object): Index=6
"""
        errs = check_actor_child_actor_gate("AMC_BadSite", bare_dump, None)
        self.assertTrue(any("bare MTDeliveryPoint" in e for e in errs), errs)

        cleared_dump = """
  Export[4]: Name=ChildActor_GEN_VARIABLE, Class=ChildActorComponent, Outer=2
    Properties (3):
      ChildActorClass (Object): Index=0
      ChildActorTemplate (Object): Index=0
"""
        self.assertEqual(
            check_actor_child_actor_gate(
                "AMC_MissilePad_Site",
                cleared_dump,
                {"package": "None", "asset": "None"},
            ),
            [],
        )

        bound_dump = """
  Import[38]: ClassPkg=/Script/Engine, Class=BlueprintGeneratedClass, Outer=-38, Name=AMC_MissilePad_T1_DP_C
  Export[4]: Name=ChildActor_GEN_VARIABLE, Class=ChildActorComponent, Outer=2
    Properties (3):
      ChildActorClass (Object): Index=-39
      ChildActorTemplate (Object): Index=0
"""
        self.assertEqual(
            check_actor_child_actor_gate(
                "AMC_MissilePad_T1",
                bound_dump,
                {"package": "/Game/Objects/Mission/Delivery/DeliveryPoint/AMC_MissilePad_T1_DP", "asset": "AMC_MissilePad_T1_DP_C"},
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
