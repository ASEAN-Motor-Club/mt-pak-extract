#!/usr/bin/env python3
"""Unit tests for DP StorageConfigs/DemandConfigs/MaxStorage validators and dump-gates."""

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from create_composite_hub import validate_manifest  # noqa: E402
from create_cargopack import CargoModBuilder  # noqa: E402
from dp_gates import (  # noqa: E402
    check_actor_child_actor_gate,
    check_dp_guid_gate,
    check_dp_passive_supplies_gate,
    check_dp_storage_demand_gate,
    dp_cdo_guid,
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


    def test_parse_passive_supplies_and_delivery_point_guid(self):
        dump = """
  Export[1]: Name=Default__AMC_Test_DP_C, Class=1, Outer=0, C#Type=NormalExport
    NormalExport CDO: 4 properties
      DeliveryPointGuid (StructProperty) IsZero=False
        DeliveryPointGuid (StructProperty):
          DeliveryPointGuid (Guid): 112233445566778899aabbccddeeff00
      PassiveSupplies (ArrayProperty) IsZero=False
        PassiveSupplies (Array[1]):
          [0] 0 (StructProperty):
          [0]   CargoType (Enum): None
          [0]   CargoKey (Name): Missile
          [0]   MinNumCargoPerDelivery (Int): 1
          [0]   MaxNumCargoPerDelivery (Int): 2
          [0]   MaxDeliveries (Int): 3
          [0]   Priority (Int): 0
  Export[2]: Name=ExecuteUbergraph_AMC_Test_DP
      DeliveryPointGuid (Guid): 00000000000000000000000000000000
"""
        parsed = parse_dp_cdo_dump(dump)
        self.assertTrue(parsed["passive_supplies_present"])
        self.assertEqual(parsed["delivery_point_guid"], "112233445566778899aabbccddeeff00")
        self.assertEqual(len(parsed["passive_supplies"]), 1)
        self.assertEqual(parsed["passive_supplies"][0]["cargo_key"], "Missile")
        self.assertEqual(parsed["passive_supplies"][0]["max_deliveries"], 3)

    def test_passive_supplies_dump_gate_catches_converter_and_bottle_leak(self):
        converter_dump = """
  Export[1]: Name=Default__AMC_MissileFactory_T1_DP_C, Class=1, Outer=0
      PassiveSupplies (Array[1]):
        [0] 0 (StructProperty):
        [0]   CargoType (Enum): None
        [0]   CargoKey (Name): Missile
"""
        errs = check_dp_passive_supplies_gate(
            "AMC_MissileFactory_T1_DP",
            converter_dump,
            {"EnrichedUranium": 3},
            is_custom_dp=True,
            expected_passive=[],
            template_stem="Factory_Bottle",
        )
        joined = "\n".join(errs)
        self.assertIn("converter DP has non-empty PassiveSupplies", joined)
        self.assertIn("expected 0", joined)

        # Opt-in override allows converter passive supplies when explicitly requested
        self.assertEqual(
            check_dp_passive_supplies_gate(
                "AMC_MissileFactory_T1_DP",
                converter_dump,
                {"EnrichedUranium": 3},
                is_custom_dp=True,
                expected_passive=[{"cargo_key": "Missile"}],
                allow_passive_on_converter=True,
                template_stem="Factory_Bottle",
            ),
            [],
        )

        # Unreplaced Factory_Bottle GlassBottleBox leak rejected
        bottle_leak_dump = """
  Export[1]: Name=Default__AMC_Custom_DP_C, Class=1, Outer=0
      PassiveSupplies (Array[1]):
        [0] 0 (StructProperty):
        [0]   CargoType (Enum): None
        [0]   CargoKey (Name): GlassBottleBox
"""
        leak_errs = check_dp_passive_supplies_gate(
            "AMC_Custom_DP",
            bottle_leak_dump,
            {},
            is_custom_dp=True,
            template_stem="Factory_Bottle",
        )
        self.assertTrue(any("GlassBottleBox" in e for e in leak_errs), leak_errs)

        # Clean Array[0] passes
        clean_dump = """
  Export[1]: Name=Default__AMC_MissileFactory_T1_DP_C, Class=1, Outer=0
      PassiveSupplies (Array[0]):
"""
        self.assertEqual(
            check_dp_passive_supplies_gate(
                "AMC_MissileFactory_T1_DP",
                clean_dump,
                {"EnrichedUranium": 3},
                is_custom_dp=True,
                expected_passive=[],
                template_stem="Factory_Bottle",
            ),
            [],
        )

    def test_dp_guid_gate_rejects_missing_zero_and_duplicates(self):
        missing_dump = "  Export[1]: Name=Default__AMC_A_DP_C, Class=1, Outer=0\n"
        self.assertTrue(any("missing or invalid" in e for e in check_dp_guid_gate("AMC_A_DP", missing_dump)))

        zero_dump = """
  Export[1]: Name=Default__AMC_A_DP_C, Class=1, Outer=0
      DeliveryPointGuid (Guid): 00000000000000000000000000000000
"""
        self.assertTrue(any("all-zero" in e for e in check_dp_guid_gate("AMC_A_DP", zero_dump)))

        seen: dict[str, str] = {}
        dup_guid = dp_cdo_guid("AMC_A_DP")
        dump_a = f"  Export[1]: Name=Default__AMC_A_DP_C\n      DeliveryPointGuid (Guid): {dup_guid}\n"
        dump_b = f"  Export[1]: Name=Default__AMC_B_DP_C\n      DeliveryPointGuid (Guid): {dup_guid}\n"
        self.assertEqual(check_dp_guid_gate("AMC_A_DP", dump_a, seen_guids=seen), [])
        dup_errs = check_dp_guid_gate("AMC_B_DP", dump_b, seen_guids=seen)
        self.assertTrue(any("collides with AMC_A_DP" in e for e in dup_errs), dup_errs)

    def test_recipe_validator_rejects_converter_passive_and_missing_passive_section(self):
        bad_passive_cfg = {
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
                    "entries": [{"cargo_key": "Fuel", "max_storage": 100}],
                }
            ],
            "demand_configs": [
                {
                    "delivery_point": "AMC_Test_DP",
                    "template_path": "Factory_Bottle.uasset",
                    "replace": True,
                    "entries": [{"cargo_key": "Fuel", "max_storage": 100}],
                }
            ],
            "passive_supplies": [
                {
                    "delivery_point": "AMC_Test_DP",
                    "template_path": "Factory_Bottle.uasset",
                    "replace": True,
                    "entries": [{"cargo_key": "X", "max_deliveries": 2}],
                }
            ],
        }
        errs = validate_recipe_storage_demand_config(bad_passive_cfg)
        self.assertTrue(any("converter DP has non-empty passive_supplies" in e for e in errs), errs)

        missing_passive_cfg = dict(bad_passive_cfg)
        missing_passive_cfg["passive_supplies"] = []
        errs2 = validate_recipe_storage_demand_config(missing_passive_cfg)
        self.assertTrue(any("must explicitly declare passive_supplies" in e for e in errs2), errs2)

    def test_missile_converters_have_empty_passive_and_unique_guids(self):
        recipe_cfg = json.loads((REPO / "mods/amc-missile/recipe_entries.json").read_text())
        self.assertEqual(len(recipe_cfg["passive_supplies"]), 4)
        for ps in recipe_cfg["passive_supplies"]:
            self.assertTrue(ps.get("replace"))
            self.assertEqual(ps.get("entries"), [], ps["delivery_point"])

        bld_cfg = json.loads((REPO / "mods/amc-missile/building_entries.json").read_text())
        all_custom_dps = [ps["delivery_point"] for ps in recipe_cfg["passive_supplies"]] + [
            dp["new_name"] for dp in bld_cfg["delivery_points"]
        ]
        self.assertEqual(len(all_custom_dps), 6)
        guids = [dp_cdo_guid(dp) for dp in all_custom_dps]
        self.assertEqual(len(set(guids)), 6)
        self.assertTrue(all(g != "0" * 32 for g in guids))

    def test_recipe_cdo_config_emits_empty_passive_replace(self):
        builder = CargoModBuilder.__new__(CargoModBuilder)
        builder.repo_root = str(REPO)
        builder.template_root = "out"
        cfg = builder._recipe_cdo_config(
            "AMC_MissileFactory_T1_DP",
            [],
            [],
            passive_entries=[],
            replace_passive=True,
        )
        ps_arrays = [a for a in cfg["arrays"] if a["property_name"] == "PassiveSupplies"]
        self.assertEqual(len(ps_arrays), 1)
        self.assertTrue(ps_arrays[0]["replace"])
        self.assertEqual(ps_arrays[0]["entries"], [])


if __name__ == "__main__":
    unittest.main()
