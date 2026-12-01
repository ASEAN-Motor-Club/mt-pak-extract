#!/usr/bin/env python3
"""Generate streamlined hybrid Pyramid Construction Site OBJ (UE cm, Z-up, front=-Y):
  - 46m x 42m expanded site pad + 35.4m x 35.4m concrete pyramid slab
  - Asymmetric 5-tier WIP pyramid core (~10.2m) w/ partial 51.5-deg casing, formwork, rebar, haul ramp
  - 35.6m open-lattice Tower Crane on +X apron hoisting a precast stone block mid-lift
  - High-tier wrap-around steel scaffolding + corner stair tower

All ground-level props (office, portaloos, pallets, brick/concrete stacks, rebar stacks,
wire/metal-sheet fences, barriers, lower scaffolds, workers, lights, sound) come from
Motor Town's native PolygonConstruction assets via cloning Garage_01_Construction!
"""
import importlib.util, json, math, os

# Reuse MeshBuilder from gen_construction_site_v2.py
spec = importlib.util.spec_from_file_location(
    "v2", "/opt/data/workspace/mt-pak-extract-wt-pyramid/mods/amc-pyramid/meshes/src/gen_construction_site_v2.py"
)
v2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v2)

UE_OUT = "/opt/data/cache/scratch/pyramid_mesh_v2/SM_AMC_Pyramid_01_Construction.obj"
REPO_SRC_OUT = "/opt/data/workspace/mt-pak-extract-wt-pyramid/mods/amc-pyramid/meshes/src/SM_AMC_Pyramid_01_Construction.obj"


def build_hybrid_core():
    m = v2.MeshBuilder()
    CONC = "ConcreteMat"   # -> /Game/Env/Materials/MI_Mable_02 (matte limestone/concrete, NOT M_RoadMaster)
    STEEL = "SteelMat"     # -> /Game/Env/Materials/MI_Mable_01 (matte dark stone/steel, NOT M_RoadMaster)

    # 1. Expanded site pad (46m x 42m: X in [-2000, +2600], Y in [-2000, +2200])
    m.add_box(STEEL, -2000, 2600, -2000, 2200, 0, 25)
    # Raised 35.4m x 35.4m pyramid concrete foundation slab
    m.add_box(CONC, -1770, 1770, -1770, 1770, 25, 65)

    # 2. Unfinished, Asymmetric 5-Tier WIP Pyramid Core (centered at 0,0)
    # Tier 1: Z = 65..260
    m.add_box(CONC, -1680, 1680, -1680, 1680, 65, 260)
    # Partial 51.5-deg smooth outer casing on -X and +Y faces
    m.add_wedge_slope(
        CONC,
        [(-1750, -1680, 65), (-1680, -1680, 65), (-1680, 1680, 65), (-1750, 1680, 65)],
        [(-1550, -1550, 260), (-1480, -1550, 260), (-1480, 1550, 260), (-1550, 1550, 260)],
    )
    m.add_wedge_slope(
        CONC,
        [(-1680, 1680, 65), (1680, 1680, 65), (1680, 1750, 65), (-1680, 1750, 65)],
        [(-1550, 1480, 260), (1550, 1480, 260), (1550, 1550, 260), (-1550, 1550, 260)],
    )

    # Tier 2: Z = 260..455 (notched on +X/-Y corner)
    m.add_box(CONC, -1520, 1520, -400, 1520, 260, 455)
    m.add_box(CONC, -1520, 950, -1520, -400, 260, 455)
    m.add_wedge_slope(
        CONC,
        [(-1550, -200, 260), (-1480, -200, 260), (-1480, 1520, 260), (-1550, 1520, 260)],
        [(-1390, -200, 455), (-1320, -200, 455), (-1320, 1390, 455), (-1390, 1390, 455)],
    )

    # Tier 3: Z = 455..650 + staggered edge blocks
    m.add_box(CONC, -1340, 1340, -1340, 1340, 455, 650)
    for bx in (-1200, -820, -440, 120, 540, 920):
        m.add_box(CONC, bx, bx + 260, -1385, -1330, 455, 590)

    # Tier 4: Z = 650..845 (incomplete L-shape + formwork panels & raker struts)
    m.add_box(CONC, -1150, 1150, 50, 1150, 650, 845)
    m.add_box(CONC, -1150, 180, -1150, 50, 650, 845)
    m.add_box(STEEL, 180, 198, -1160, 60, 650, 895)
    for py in (-1000, -650, -300, 0):
        m.add_beam(STEEL, (198, py, 860), (380, py, 650), 7.0)
        m.add_beam(STEEL, (198, py, 740), (320, py, 650), 6.0)
    m.add_box(STEEL, 180, 1160, 32, 50, 650, 895)
    for px in (350, 650, 950):
        m.add_beam(STEEL, (px, 32, 860), (px, -150, 650), 7.0)

    # Tier 5: Z = 845..1020 (active top deck + loose staged blocks + rebar cages)
    m.add_box(CONC, -960, 760, 180, 960, 845, 1020)
    m.add_box(CONC, -960, -180, -780, 180, 845, 1020)
    for bx, by, bz in [
        (420, -620, 650), (620, -620, 650), (500, -420, 650),
        (-650, 450, 1020), (-420, 450, 1020), (150, 550, 1020),
    ]:
        m.add_box(CONC, bx, bx + 160, by, by + 110, bz, bz + 95)

    for rx, ry, rz in [
        (-860, -680, 1020), (-520, -680, 1020), (-260, -680, 1020),
        (-260, -320, 1020), (-260, 80, 1020), (120, 260, 1020),
        (460, 260, 1020), (680, 260, 1020), (680, 620, 1020),
        (680, 860, 1020), (-860, 860, 1020), (-200, 860, 1020),
    ]:
        for dx, dy in [(-18, -18), (18, -18), (18, 18), (-18, 18)]:
            m.add_box(STEEL, rx + dx - 3, rx + dx + 3, ry + dy - 3, ry + dy + 3, rz, rz + 175)
        for tz in (rz + 55, rz + 115):
            m.add_box(STEEL, rx - 20, rx + 20, ry - 20, ry - 15, tz - 2, tz + 2)
            m.add_box(STEEL, rx - 20, rx + 20, ry + 15, ry + 20, tz - 2, tz + 2)

    # Sloped construction haul ramp on -X side
    m.add_wedge_slope(
        CONC,
        [(-1920, -1720, 25), (-1540, -1720, 25), (-1540, -420, 25), (-1920, -420, 25)],
        [(-1920, -1720, 85), (-1540, -1720, 85), (-1540, -420, 455), (-1920, -420, 455)],
    )
    for i in range(6):
        t = i / 5.0
        ry = -1700 + t * 1260
        rz = 85 + t * 370
        m.add_box(STEEL, -1918, -1904, ry - 7, ry + 7, rz, rz + 110)
    m.add_beam(STEEL, (-1911, -1700, 190), (-1911, -440, 560), 6.0)

    # 3. High-tier Wrap-Around Steel Scaffolding (upper tiers & corner stair tower;
    #    ground-level scaffolding uses real vanilla PolygonConstruction SM_Prop_Scaffold_*)
    def add_scaffold_run_x(x_start, x_end, y_inner, depth, z_base, n_levels, level_h=240.0, bay_w=300.0):
        n_bays = max(1, int(round(abs(x_end - x_start) / bay_w)))
        dx = (x_end - x_start) / n_bays
        y0, y1 = y_inner, y_inner + depth
        z_top = z_base + n_levels * level_h + 100.0
        for i in range(n_bays + 1):
            px = x_start + i * dx
            for py in (y0, y1):
                m.add_box(STEEL, px - 6, px + 6, py - 6, py + 6, z_base, z_top)
        for lv in range(1, n_levels + 1):
            tz = z_base + lv * level_h
            for py in (y0, y1):
                m.add_box(STEEL, min(x_start, x_end), max(x_start, x_end), py - 5, py + 5, tz - 5, tz + 5)
            m.add_box(STEEL, min(x_start, x_end), max(x_start, x_end), y1 - 4, y1 + 4, tz + 100, tz + 108)
            m.add_box(CONC, min(x_start, x_end) + 6, max(x_start, x_end) - 6, min(y0, y1) + 8, max(y0, y1) - 8, tz, tz + 10)
            for i in range(n_bays + 1):
                px = x_start + i * dx
                m.add_box(STEEL, px - 5, px + 5, min(y0, y1), max(y0, y1), tz - 5, tz + 5)
            for i in range(n_bays):
                if (i + lv) % 2 == 0:
                    xa, xb = x_start + i * dx, x_start + (i + 1) * dx
                    m.add_beam(STEEL, (xa, y1, tz - level_h), (xb, y1, tz), 4.0)
                    m.add_beam(STEEL, (xb, y1, tz - level_h), (xa, y1, tz), 4.0)

    def add_scaffold_run_y(y_start, y_end, x_inner, depth, z_base, n_levels, level_h=240.0, bay_w=300.0):
        n_bays = max(1, int(round(abs(y_end - y_start) / bay_w)))
        dy = (y_end - y_start) / n_bays
        x0, x1 = x_inner, x_inner + depth
        z_top = z_base + n_levels * level_h + 100.0
        for i in range(n_bays + 1):
            py = y_start + i * dy
            for px in (x0, x1):
                m.add_box(STEEL, px - 6, px + 6, py - 6, py + 6, z_base, z_top)
        for lv in range(1, n_levels + 1):
            tz = z_base + lv * level_h
            for px in (x0, x1):
                m.add_box(STEEL, px - 5, px + 5, min(y_start, y_end), max(y_start, y_end), tz - 5, tz + 5)
            m.add_box(STEEL, x1 - 4, x1 + 4, min(y_start, y_end), max(y_start, y_end), tz + 100, tz + 108)
            m.add_box(CONC, min(x0, x1) + 8, max(x0, x1) - 8, min(y_start, y_end) + 6, max(y_start, y_end) - 6, tz, tz + 10)
            for i in range(n_bays + 1):
                py = y_start + i * dy
                m.add_box(STEEL, min(x0, x1), max(x0, x1), py - 5, py + 5, tz - 5, tz + 5)
            for i in range(n_bays):
                if (i + lv) % 2 == 0:
                    ya, yb = y_start + i * dy, y_start + (i + 1) * dy
                    m.add_beam(STEEL, (x1, ya, tz - level_h), (x1, yb, tz), 4.0)
                    m.add_beam(STEEL, (x1, yb, tz - level_h), (x1, ya, tz), 4.0)

    add_scaffold_run_x(-1450, -250, -1550, -180, 65, n_levels=3, level_h=240.0, bay_w=300.0)
    add_scaffold_run_x(250, 1550, -1550, -180, 65, n_levels=4, level_h=240.0, bay_w=325.0)
    add_scaffold_run_x(-950, 200, -1180, -160, 650, n_levels=2, level_h=240.0, bay_w=285.0)
    add_scaffold_run_y(-1450, 1500, 1540, 180, 65, n_levels=4, level_h=240.0, bay_w=325.0)
    add_scaffold_run_y(-200, 1050, 1180, 160, 650, n_levels=2, level_h=240.0, bay_w=310.0)

    # Corner Stair/Access Tower at (-1620, +1620)
    tcx, tcy, th = -1620.0, 1620.0, 140.0
    tz_base, t_levels, t_lh = 65.0, 5, 230.0
    t_top = tz_base + t_levels * t_lh + 110.0
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.add_box(STEEL, tcx + sx * th - 8, tcx + sx * th + 8, tcy + sy * th - 8, tcy + sy * th + 8, tz_base, t_top)
    for lv in range(1, t_levels + 1):
        tz = tz_base + lv * t_lh
        for sy in (-1, 1):
            m.add_box(STEEL, tcx - th, tcx + th, tcy + sy * th - 5, tcy + sy * th + 5, tz - 5, tz + 5)
        for sx in (-1, 1):
            m.add_box(STEEL, tcx + sx * th - 5, tcx + sx * th + 5, tcy - th, tcy + th, tz - 5, tz + 5)
        if lv % 2 == 1:
            m.add_box(CONC, tcx - th + 8, tcx + th - 8, tcy + 10, tcy + th - 8, tz, tz + 10)
            m.add_beam(CONC, (tcx - th + 45, tcy - th + 20, tz - t_lh + 10), (tcx - th + 45, tcy + 10, tz + 5), 24.0)
        else:
            m.add_box(CONC, tcx - th + 8, tcx + th - 8, tcy - th + 8, tcy - 10, tz, tz + 10)
            m.add_beam(CONC, (tcx + th - 45, tcy + th - 20, tz - t_lh + 10), (tcx + th - 45, tcy - 10, tz + 5), 24.0)
        m.add_beam(STEEL, (tcx - th, tcy - th, tz - t_lh), (tcx - th, tcy + th, tz), 4.5)
        m.add_beam(STEEL, (tcx - th, tcy + th, tz - t_lh), (tcx + th, tcy + th, tz), 4.5)

    # 4. 35.6m Open-Lattice Tower Crane on +X apron (X=+2150, Y=+550)
    crx, cry = 2150.0, 550.0
    m.add_box(CONC, crx - 240, crx + 240, cry - 240, cry + 240, 25, 120)
    m.add_box(CONC, crx - 180, crx + 180, cry - 180, cry + 180, 120, 200)
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.add_box(STEEL, crx + sx * 130 - 55, crx + sx * 130 + 55, cry + sy * 130 - 55, cry + sy * 130 + 55, 120, 235)

    mh, mast_z0, n_mast_bays, bay_h = 95.0, 200.0, 11, 260.0
    mast_z1 = mast_z0 + n_mast_bays * bay_h
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.add_box(STEEL, crx + sx * mh - 10, crx + sx * mh + 10, cry + sy * mh - 10, cry + sy * mh + 10, mast_z0, mast_z1)
    for b in range(n_mast_bays + 1):
        bz = mast_z0 + b * bay_h
        for sy in (-1, 1):
            m.add_box(STEEL, crx - mh, crx + mh, cry + sy * mh - 6, cry + sy * mh + 6, bz - 6, bz + 6)
        for sx in (-1, 1):
            m.add_box(STEEL, crx + sx * mh - 6, crx + sx * mh + 6, cry - mh, cry + mh, bz - 6, bz + 6)
        if b < n_mast_bays:
            z_lo, z_hi = bz, bz + bay_h
            flip = 1 if (b % 2 == 0) else -1
            for sx in (-1, 1):
                m.add_beam(STEEL, (crx + sx * mh, cry - flip * mh, z_lo), (crx + sx * mh, cry + flip * mh, z_hi), 5.5)
            for sy in (-1, 1):
                m.add_beam(STEEL, (crx - flip * mh, cry + sy * mh, z_lo), (crx + flip * mh, cry + sy * mh, z_hi), 5.5)

    jib_angle = math.atan2(-700.0, -2450.0)
    ca, sa = math.cos(jib_angle), math.sin(jib_angle)
    def c_pt(u, v, z):
        return (crx + u * ca - v * sa, cry + u * sa + v * ca, z)

    m.add_rotated_box(STEEL, crx, cry, mast_z1 - 35, 220, 220, 70, jib_angle)
    cab_c = c_pt(110, -165, 2820)
    m.add_rotated_box(CONC, cab_c[0], cab_c[1], 2820, 230, 150, 240, jib_angle)
    win_c = c_pt(195, -165, 2890)
    m.add_rotated_box(STEEL, win_c[0], win_c[1], 2890, 75, 130, 130, jib_angle)

    peak = c_pt(0, 0, 3560)
    for su in (-95, 95):
        for sv in (-95, 95):
            m.add_beam(STEEL, c_pt(su, sv, mast_z1 + 30), peak, 9.0)
    m.add_rotated_box(STEEL, crx, cry, 3530, 60, 60, 55, jib_angle)

    jib_len, n_jib_bays = 3400.0, 12
    du = jib_len / n_jib_bays
    jib_z0, jib_z1, jib_hw = mast_z1 + 35.0, mast_z1 + 220.0, 78.0
    m.add_beam(STEEL, c_pt(0, -jib_hw, jib_z0), c_pt(jib_len, -jib_hw, jib_z0), 8.5)
    m.add_beam(STEEL, c_pt(0,  jib_hw, jib_z0), c_pt(jib_len,  jib_hw, jib_z0), 8.5)
    m.add_beam(STEEL, c_pt(0,  0,      jib_z1), c_pt(jib_len,  0,      jib_z1), 9.0)
    for b in range(n_jib_bays + 1):
        u0 = b * du
        m.add_beam(STEEL, c_pt(u0, -jib_hw, jib_z0), c_pt(u0,  jib_hw, jib_z0), 5.0)
        m.add_beam(STEEL, c_pt(u0, -jib_hw, jib_z0), c_pt(u0,  0,      jib_z1), 5.0)
        m.add_beam(STEEL, c_pt(u0,  jib_hw, jib_z0), c_pt(u0,  0,      jib_z1), 5.0)
        if b < n_jib_bays:
            u1 = (b + 1) * du
            if b % 2 == 0:
                m.add_beam(STEEL, c_pt(u0, -jib_hw, jib_z0), c_pt(u1, 0, jib_z1), 4.5)
                m.add_beam(STEEL, c_pt(u0,  jib_hw, jib_z0), c_pt(u1, 0, jib_z1), 4.5)
            else:
                m.add_beam(STEEL, c_pt(u0, 0, jib_z1), c_pt(u1, -jib_hw, jib_z0), 4.5)
                m.add_beam(STEEL, c_pt(u0, 0, jib_z1), c_pt(u1,  jib_hw, jib_z0), 4.5)

    cj_len = -1150.0
    m.add_beam(STEEL, c_pt(0, -85, jib_z0), c_pt(cj_len, -85, jib_z0), 9.0)
    m.add_beam(STEEL, c_pt(0,  85, jib_z0), c_pt(cj_len,  85, jib_z0), 9.0)
    for b in range(1, 5):
        u = b * (cj_len / 4.0)
        m.add_beam(STEEL, c_pt(u, -85, jib_z0), c_pt(u, 85, jib_z0), 6.0)
    for ci in range(4):
        uc = cj_len + 110 + ci * 85
        cw_c = c_pt(uc, 0, jib_z0 + 10)
        m.add_rotated_box(CONC, cw_c[0], cw_c[1], jib_z0 - 15, 65, 220, 260, jib_angle)

    m.add_beam(STEEL, peak, c_pt(1500, 0, jib_z1), 4.0)
    m.add_beam(STEEL, peak, c_pt(2750, 0, jib_z1), 4.0)
    m.add_beam(STEEL, peak, c_pt(cj_len + 60, -85, jib_z0 + 25), 4.0)
    m.add_beam(STEEL, peak, c_pt(cj_len + 60,  85, jib_z0 + 25), 4.0)

    trolley_u, hook_z = 2250.0, 1520.0
    tr_c = c_pt(trolley_u, 0, jib_z0 - 45)
    m.add_rotated_box(STEEL, tr_c[0], tr_c[1], jib_z0 - 55, 130, 175, 55, jib_angle)
    m.add_beam(STEEL, c_pt(trolley_u, -24, jib_z0 - 55), c_pt(trolley_u, -24, hook_z), 3.0)
    m.add_beam(STEEL, c_pt(trolley_u,  24, jib_z0 - 55), c_pt(trolley_u,  24, hook_z), 3.0)
    hk_c = c_pt(trolley_u, 0, hook_z - 70)
    m.add_rotated_box(STEEL, hk_c[0], hk_c[1], hook_z - 70, 55, 75, 75, jib_angle)
    load_c = c_pt(trolley_u, 0, 1280)
    m.add_beam(STEEL, c_pt(trolley_u, 0, hook_z - 70), c_pt(trolley_u - 90, 0, 1390), 2.8)
    m.add_beam(STEEL, c_pt(trolley_u, 0, hook_z - 70), c_pt(trolley_u + 90, 0, 1390), 2.8)
    m.add_rotated_box(CONC, load_c[0], load_c[1], 1280, 240, 140, 110, jib_angle)

    info = m.write_ue_and_web(UE_OUT, "/opt/data/cache/scratch/pyramid_mesh_v2/SM_AMC_Pyramid_01_Construction_web.obj", "SM_AMC_Pyramid_01_Construction")
    import shutil
    shutil.copy2(UE_OUT, REPO_SRC_OUT)
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    build_hybrid_core()
