"""Throwaway structural check for the AMC Missile JSON configs."""
import json
from pathlib import Path

DIR = Path(__file__).resolve().parent
failed = []


def check(label, condition):
    if condition:
        print(f"PASS {label}")
    else:
        print(f"FAIL {label}")
        failed.append(label)


try:
    mod = json.loads((DIR / "mod.json").read_text())
    building = json.loads((DIR / "building_entries.json").read_text())
    cargo = json.loads((DIR / "cargo_entries.json").read_text())
    recipe = json.loads((DIR / "recipe_entries.json").read_text())
    check("all four JSON files parse cleanly", True)
except json.JSONDecodeError as exc:
    check(f"all four JSON files parse cleanly ({exc})", False)
    raise SystemExit(1)

check("2 building rows", len(building["buildings"]) == 2)
check("2 item rows", len(building["items"]) == 2)
check("4 delivery points", len(building["delivery_points"]) == 4)
check("6 cloned actors", len(building["cloned_actors"]) == 6)
check("6 mesh entries", len(building["meshes"]) == 6)

expected_clear = [f"Prop_{i:02d}_GEN_VARIABLE" for i in range(1, 64)]
for actor in building["cloned_actors"]:
    check(f"{actor['new_name']} clear_static_meshes == Prop_01..Prop_63",
          actor.get("clear_static_meshes") == expected_clear)

for row in building["buildings"]:
    paths = {p["path"] for p in row["patches"]}
    for i in range(3):
        check(f"{row['row_name']} has Steps[{i}]",
              any(p.startswith(f"Steps[{i}].") for p in paths))

check("mod.json configs = building_entries.json",
      mod["configs"] == ["building_entries.json"])
check("cargo has exactly one entry named Missile",
      len(cargo["entries"]) == 1 and cargo["entries"][0]["row_name"] == "Missile")
check("recipe has 4 DPs covered", len(recipe["recipes"]) == 4)

print("PASS" if not failed else f"FAIL ({len(failed)} checks failed)")
raise SystemExit(1 if failed else 0)
