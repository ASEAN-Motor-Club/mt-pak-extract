AMC Building Designer (FModel + Blender -> Motor Town AMC_FactoryBase)
======================================================================

1. Export props in FModel:
   - Settings -> Models -> Mesh Format = glTF (2.0), Save Texture = PNG.
   - Browse any Motor Town folder (PolygonFarm, PolygonConstruction,
     AssetsvilleTown2, Env/Meshes, etc.) and Save Mesh (or Export Folder).
   - Exports land in: <FModel>/Output/Exports/MotorTown/Content/.../*.gltf

2. Build your Blender Asset Library + Plot Template (one-time, re-run any time
   you export new props in FModel):
   - Run setup_designer.bat (or edit FMODEL_DIR inside it first).
   - Creates:
       AMC_PropLibrary.blend       (Asset Browser library, every prop tagged
                                    with its real /Game/... UE path)
       AMC_BuildingDesigner.blend  (25x25m & 45x45m plot floors + DP guides)

3. Enable the Asset Library in Blender (one-time):
   - Edit -> Preferences -> File Paths -> Asset Libraries -> '+' -> select this
     folder (D:\AMC_Designer).

4. Design a building:
   - Open AMC_BuildingDesigner.blend (Save As e.g. Brickworks_T1.blend).
   - Toggle `_GUIDES_25x25` (fits 30x30m plot) or `_GUIDES_45x45` (heavy plot).
     - Yellow box = Operational DP drop zone
     - Orange box = Upgrade Construction DP drop zone
     - Cyan box   = Interaction terminal
   - Open an Asset Browser pane, drag props into the `PROPS` collection,
     move/rotate/scale freely (keep <= 64 props inside the colored floor).

5. Export to Motor Town JSON:
   - Switch to the Scripting tab -> open `export_amc_layout.py`.
   - Set BUILDING_NAME, PLOT_CLASS ("25x25" or "45x45"), and DP_NAME at top.
   - Click Run Script (Alt+P) -> writes `<BUILDING_NAME>_layout.json`!
   - Send/drop that JSON back to Yumemi to pack directly into the mod PAK.
