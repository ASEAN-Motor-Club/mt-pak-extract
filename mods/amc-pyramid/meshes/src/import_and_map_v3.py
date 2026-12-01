import unreal

LOG_PATH = "/var/lib/amc-pyramid-cook-v2/import.out"

def log(msg):
    with open(LOG_PATH, "a") as f:
        f.write(msg + "\n")
        f.flush()

open(LOG_PATH, "w").close()
log("Starting v2 dual-mesh import + pre-cook material binding...")

asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
editor_lib = unreal.EditorAssetLibrary

def ensure_mic(pkg_path, asset_name):
    full = f"{pkg_path}/{asset_name}"
    if editor_lib.does_asset_exist(full):
        mat = editor_lib.load_asset(full)
        log(f"Loaded existing MIC: {mat.get_path_name()}")
        return mat
    factory = unreal.MaterialInstanceConstantFactoryNew()
    mat = asset_tools.create_asset(asset_name, pkg_path, unreal.MaterialInstanceConstant, factory)
    editor_lib.save_asset(mat.get_path_name(), only_if_is_dirty=False)
    log(f"Created placeholder MIC: {mat.get_path_name()}")
    return mat

mat_concrete = ensure_mic("/Game/Env/Materials/Road", "MI_Road_Concrete_01")
mat_scaffold = mat_concrete

def import_and_bind(obj_file, asset_name, slot_map):
    task = unreal.AssetImportTask()
    task.filename = obj_file
    task.destination_path = "/Game/AMC/Buildings"
    task.destination_name = asset_name
    task.replace_existing = True
    task.automated = True
    task.save = True

    opts = unreal.FbxImportUI()
    opts.import_mesh = True
    opts.import_textures = False
    opts.import_materials = False
    opts.import_as_skeletal = False
    opts.static_mesh_import_data.combine_meshes = True
    opts.static_mesh_import_data.auto_generate_collision = True
    opts.static_mesh_import_data.build_nanite = False
    task.options = opts

    asset_tools.import_asset_tasks([task])
    mesh_path = f"/Game/AMC/Buildings/{asset_name}"
    mesh = editor_lib.load_asset(mesh_path)
    if not mesh:
        raise RuntimeError(f"Failed to load {mesh_path}")

    body_setup = mesh.get_editor_property("body_setup")
    if body_setup:
        body_setup.set_editor_property(
            "collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_DEFAULT
        )

    static_mats = list(mesh.get_editor_property("static_materials"))
    for idx in range(len(static_mats)):
        sname = str(static_mats[idx].get_editor_property("material_slot_name"))
        target_mat = slot_map.get(sname, mat_concrete)
        static_mats[idx].set_editor_property("material_interface", target_mat)
        log(f"  [{asset_name}] slot[{idx}] ({sname}) -> {target_mat.get_path_name()}")
    mesh.set_editor_property("static_materials", static_mats)

    bounds = mesh.get_bounds()
    log(
        f"[{asset_name}] Bounds origin=({bounds.origin.x:.1f}, {bounds.origin.y:.1f}, {bounds.origin.z:.1f}), "
        f"extent=({bounds.box_extent.x:.1f}, {bounds.box_extent.y:.1f}, {bounds.box_extent.z:.1f})"
    )
    editor_lib.save_asset(mesh_path, only_if_is_dirty=False)
    return mesh

m_pyr = import_and_bind(
    "/var/lib/amc-pyramid-cook-v2/SM_AMC_Pyramid_01.obj",
    "SM_AMC_Pyramid_01",
    {"PyramidConcrete": mat_concrete},
)
m_site = import_and_bind(
    "/var/lib/amc-pyramid-cook-v2/SM_AMC_Pyramid_01_Construction.obj",
    "SM_AMC_Pyramid_01_Construction",
    {"ConcreteMat": mat_concrete, "ScaffoldMat": mat_scaffold},
)

level_subsys = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
level_subsys.new_level("/Game/AMC/Buildings/CookMap")
actor_subsys = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

for mesh, loc in [(m_pyr, unreal.Vector(0, 0, 0)), (m_site, unreal.Vector(5000, 0, 0))]:
    a = actor_subsys.spawn_actor_from_class(unreal.StaticMeshActor, loc)
    a.static_mesh_component.set_static_mesh(mesh)

level_subsys.save_current_level()
log("Saved CookMap with both meshes.")
log("DONE")
