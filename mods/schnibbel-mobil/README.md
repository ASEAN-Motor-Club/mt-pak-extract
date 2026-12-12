# Schnibbelmobil

A buyable truck built on the vanilla **Atlas 6x2 Semi** (`Atlas_6x2_Semi`), with a
custom body mesh authored in Blender. Vanilla donor stays untouched: the variant
ships on its own class, row and mesh paths.

## What ships where

| Piece | Path | How it was made |
|---|---|---|
| Vehicle row | `MotorTown/Content/DataAsset/Vehicles/Vehicles_Truck` (29 rows) | `mtbpinjector clone-vehicle-row` from `Atlas_6x2_Semi` |
| Vehicle class | `MotorTown/Content/Cars/Models/Atlas/Schnibbelmobil` | same-length byte rename of the donor BP |
| Body mesh | `MotorTown/Content/Cars/Models/Atlas/Schnibbel_Body` | Blender OBJ -> UE 5.5.4 Linux cook, materials patched |
| Dealer bay | `ue4ss/AMC_SchnibbelmobilBay/Scripts/main.lua` | runtime `MTDealerVehicleSpawnPoint` |

The class lives in the donor's folder (`Cars/Models/Atlas`) because the byte rename
only rewrites tokens of equal length; `Atlas_6x2_Semi` is 14 characters and
`Schnibbelmobil` is 14. The body sits beside the vanilla `6x2_Semi_Frame`, so the
vanilla Atlas keeps its own mesh.

## Build order

1. **Extract** the donor from the client pak (`mt-pak-extract-wt-0720`, pak
   `v0.7.20` build 1167): `Atlas_6x2_Semi`, `6x2_Semi_Frame`, `Vehicles_Truck`.
2. **Clone the class** — `scripts/clone_bp.py <extracted dir> <out dir>`. Byte
   rename, length-asserted, no re-serialisation (a cooked BP has no schema in
   `Mappings.usmap`, so a re-save silently drops CDO edits).
3. **Remap the mesh** — `scripts/remap_slots.py in.obj out.obj` collapses the
   model's ~27 source materials onto the two slots the donor body exposes:
   `Body_01` (paint, `M_Body`) and `Body_02` (palette atlas, `M_Palette`). Anything
   named `*Palette*` goes to `Body_02`; everything else is bodywork. Slot order
   matters: `Body_01` must be index 0.
4. **Cook** on the Linux UE 5.5.4 host (`motortown-linux-mesh-cook`). Import as one
   OBJ, Nanite off, `CTF_USE_COMPLEX_AS_SIMPLE`, save, then
   `-run=Cook -TargetPlatform=<Linux|Windows> -CookAll`.
5. **Bind materials** — `configs/mat_patch.json`, applied with
   `UAssetTool --patch-named-exports` against the *cooked* mesh: the cook leaves
   every slot on `WorldGridMaterial`, so both `StaticMaterials[i].MaterialInterface`
   entries get repointed at the vanilla materials the donor body uses.
6. **Clone the row** — `configs/row_schnibbel.json` is the equivalent `--add-rows`
   shape, but **do not use it on the vehicle table**: the fork's writer emits a
   package that no longer parses as `DataTableExport` and rewrites `VehicleClass`
   as an `ObjectProperty` instead of the donor's `SoftObject`. Use
   `mtbpinjector clone-vehicle-row` with the worktree's own `Mappings.usmap`.
7. **Parts gating — nothing to do for this donor.** Measured on 0.7.20 build 1167:
   `AeroParts` (413 rows), `Wheels` (121 rows), `VehicleParts0`, `CargoBed`,
   `Suspensions`, `Engines`, `Headlights`, `Horns`, `UtilityParts`, `License`,
   `Transmissions` contain **no** row whose `VehicleKeys` names `Atlas_6x2_Semi`.
   The two Atlas-specific aero rows (`Atlas_6x2_Semi_Roof_01/02`) carry an *empty*
   `VehicleKeys` and gate through gameplay tags instead (`Vehicle.Key.Atlas`), which
   the cloned row inherits verbatim along with the rest of the struct. So the
   `VehicleKeys` allowlist recipe does not apply here — verify against the packed
   table before adding patches that are not needed.
8. **Pack**: `mod_pack <stage dir> <name>_P.pak` (mount `../../../`).

## Status: client testing

Everything except the body mesh is proven on a live Windows client (0.7.20 build
1167). The custom body itself does not load yet — summoning the vehicle fails,
and the vehicle appears with the vanilla `6x2_Semi_Frame` body only.

| Probe | Result |
|---|---|
| Vanilla-body pak (class + row, donor mesh untouched) | spawns, renders as the vanilla Atlas |
| **2 m box** shipped as `Schnibbel_Body` through the identical pipeline | **spawns, box visible on the chassis** |
| Full body mesh, materials patched | summon fails |
| Full body mesh, materials untouched | summon fails |
| Body mesh decimated to 15,522 triangles | summon fails |

The box result is the load-bearing one: a Linux-cooked `StaticMesh` **does** load
on the Windows client, and the class → row → mesh path resolves. That kills the
"Windows-only cook" theory this README used to carry — a Win64 cook is not
required to ship a mesh, and neither is a Windows box.

## What was ruled out

- **Cook platform** — the box proves Linux-cooked meshes load on Windows.
- **Row / class / mesh path** — all three work with the box in the same slots.
- **Pak packing** — the shipped pak extracts back byte-identical
  (`Schnibbel_Body.uexp` sha256 `8aa12d7e…` both sides).
- **Load order** — reproduced with a single Schnibbel pak in `Paks`.
- **Material binding** — patched and unpatched builds fail identically, so
  `StaticMaterials` is not the trigger.
- **Simple collision / hull count** — the body carries **zero** simple-collision
  primitives: `StaticMeshEditorSubsystem.get_simple_collision_count` returns 0 on
  a real editor session, and clearing `AggGeom.ConvexElems` changes the package by
  only 2,128 bytes. There are no hulls to choke on.
- **Triangle volume alone** — 15,522 triangles (22% of the original) still fails.

## Remaining differences from the working probe

- Package weight: 14,667,547 B body vs 3,205 B box. Inside it, a 4,954,031 B
  `StaticMesh` export, a 3,786,673 B `BodySetup` and a 5,926,839 B `NavCollision`
  export. Vanilla `6x2_Semi_Frame` is 970 KB end to end.
- Two material slots (`Body_01`, `Body_02`) vs one.
- A real UV set and tangents — the import warns about *degenerate tangent bases*
  and *nearly zero tangents / bi-normals* (MikkTSpace, tolerance 1E-4).

Those warnings are the only signal in the whole build that the mesh data itself is
suspect, and they are next on the list along with a mid-size (≈40 k triangle) cook
to locate a threshold if one exists.

## Open work

- Body mesh does not load; candidates above. The client log was not available for
  this round, so the failure is characterised by elimination rather than by an
  engine error string.
- Parts menu / attachment fitting unverified in game (step 7 measured no allowlist
  edits were needed — that is table inference, not a live test).
- `Atlas_6x2_Semi` is a `SemiTractor` with `bTrailerHauling=False`; if the variant
  should pull the flatbed trailer, that row field needs flipping and the fifth-wheel
  part row checked.

## Built artefacts (scratch, not committed)

- `zzz_AMC_SchnibbelBOX_P.pak` — 75,017 B, class + row + 2 m probe box. Spawns.
- `zzz_AMC_SchnibbelVanillaBody_P.pak` — class + row, donor mesh. Spawns.
- `zzz_AMC_SchnibbelNoPatch_P.pak` — 14.7 MB, full body mesh as cooked (no material
  patch). Summon fails.
- `zzz_AMC_SchnibbelLo_P.pak` — 3.7 MB, body decimated to 15,522 triangles.
  Summon fails.
- Cooked body: `Schnibbel_Body.uasset` 3,050 B + `.uexp` 14,667,547 B.
- The `zzz_` prefix outranks every other pak in the test client's folder, including
  `zzz_AMC_Shuto_P.pak` (`Schnibbel…` < `Shuto…` at the character after `S`).

## Reproducing the probes

```
scripts/make_probe_box.py          # writes a 2 m box OBJ (6 quads, one slot)
scripts/decimate_probe.py <in.obj> <out.obj> <ratio>
scripts/strip_collision.py         # editor-session collision strip (no-op here:
                                   # the mesh has no simple collision to strip)
```

The strip script must run in a **full editor session**
(`UnrealEditor <uproject> -nullrhi -ExecutePythonScript=…`), not a commandlet:
`unreal.get_editor_subsystem` returns `None` under `-run=pythonscript`, which is why
the first two strip attempts did nothing.
