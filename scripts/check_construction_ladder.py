#!/usr/bin/env python3
"""Validate that every building ladder has exactly the sites it actually uses.

The build ladder for a placeable business is:

    Steps[0] = construction site  ->  Steps[1] = T1  ->  Steps[2] = T2  ->  ...

so a business needs exactly ONE construction actor, placed first, and the
upgrades build instantly. Nothing enforced that, and four design passes each
authored a site per tier: eight construction actors shipped into the pak,
rendered, gated and plot-fit-audited while being referenced by nothing.

Gates (all pure config, no pak, no meshes):

  1. every actor class a building row points at is defined in cloned_actors
  2. every defined *_Construction actor is used by at least one building row
  3. a construction actor only ever sits at Steps[0] - never a tier step
  4. no construction actor carries a tier suffix (_T1_/_T2_/_T3_): one site
     serves the whole ladder, so the suffix is a lie that invites duplicates
  5. a multi-step row (a real ladder) starts with a construction actor
  6. no asset is referenced twice at different steps of the same row

Usage: python3 scripts/check_construction_ladder.py <building_entries.json>
Exit code 1 on any failure.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SITE_SUFFIX = "_Construction"
TIER_IN_SITE = re.compile(r"_T[0-9]+_?$")


def actor_of_package(package: str) -> str:
    """'/Game/Objects/Housing/Building/AMC_X' -> 'AMC_X'."""
    return package.rstrip("/").rsplit("/", 1)[-1]


def step_refs(row: dict) -> list[tuple[int, str]]:
    """[(step_index, actor_name)] for every Steps[i].ActorClass patch."""
    out = []
    for p in row.get("patches", []):
        m = re.fullmatch(r"Steps\[(\d+)\]\.ActorClass", p.get("path", ""))
        if m:
            out.append((int(m.group(1)), actor_of_package(p.get("package", ""))))
    return sorted(out)


def check(cfg: dict) -> list[str]:
    errs: list[str] = []
    rows = cfg.get("buildings") or []
    defined = {a["new_name"] for a in cfg.get("cloned_actors") or [] if a.get("new_name")}
    paths = {a.get("new_path", "").rsplit("/", 1)[-1] for a in cfg.get("cloned_actors") or []}
    defined_all = defined | paths
    sites_defined = {n for n in defined_all if n.endswith(SITE_SUFFIX)}
    used_actors: set[str] = set()
    sites_used: set[str] = set()

    for row in rows:
        rn = row.get("row_name", "?")
        refs = step_refs(row)
        for step, name in refs:
            used_actors.add(name)
            is_site = name.endswith(SITE_SUFFIX)
            if is_site:
                sites_used.add(name)
            # 1. dangling reference
            if name not in defined_all:
                errs.append(f"{rn}: Steps[{step}] points at {name}, which is not a defined cloned_actor")
            # 3. a site may only be the first step
            if is_site and step != 0:
                errs.append(f"{rn}: construction site {name} sits at Steps[{step}], "
                            f"but a site is only ever Steps[0]")
            # 4. tier suffix on a site name
            if is_site and TIER_IN_SITE.search(name[: -len(SITE_SUFFIX)]):
                errs.append(f"{rn}: {name} names a tier; one site serves the whole ladder")
        # 5. a ladder must start with a site
        if len(refs) > 1:
            first_step, first_name = refs[0]
            if not first_name.endswith(SITE_SUFFIX):
                errs.append(f"{rn}: {len(refs)}-step ladder starts at {first_name}, not a construction site")
        # 6. same asset twice in one row
        names = [n for _, n in refs]
        dupes = {n for n in names if names.count(n) > 1}
        for d in sorted(dupes):
            errs.append(f"{rn}: {d} appears at more than one step")

    # 2. orphaned sites
    for s in sorted(sites_defined - sites_used):
        errs.append(f"{s}: construction site is defined but no building row uses it")
    return errs


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    cfg = json.loads(Path(sys.argv[1]).read_text())
    errs = check(cfg)
    sites = [a["new_name"] for a in cfg.get("cloned_actors") or []
             if str(a.get("new_name", "")).endswith(SITE_SUFFIX)]
    if errs:
        for e in errs:
            print(f"FAIL {e}")
        print(f"\nconstruction ladder: FAIL ({len(errs)} problem(s))")
        return 1
    print(f"construction ladder: PASS ({len(sites)} site(s), "
          f"{len(cfg.get('buildings') or [])} building rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
