#!/usr/bin/env python3
"""Generate redesigned megaproject Pyramid Construction Site (46m x 42m, 35.5m tower crane,
wrap-around scaffolding, unfinished asymmetric 5-tier pyramid core, staging yard).

Exports:
  - UE-cm Z-up OBJ (front = -Y) -> mods/amc-pyramid/meshes/src/SM_AMC_Pyramid_01_Construction_v2.obj
  - Meter-scale Y-up OBJ (front = +Z) -> /opt/data/cache/scratch/egypt_preview/SM_AMC_Pyramid_01_Construction.obj
"""

import json
import math
import os

UE_OUT = "/opt/data/workspace/mt-pak-extract-wt-pyramid/mods/amc-pyramid/meshes/src/SM_AMC_Pyramid_01_Construction_v2.obj"
WEB_DIR = "/opt/data/cache/scratch/egypt_preview"
WEB_OUT = os.path.join(WEB_DIR, "SM_AMC_Pyramid_01_Construction.obj")
os.makedirs(WEB_DIR, exist_ok=True)


def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vmul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def vcross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def vdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vnorm(a):
    l = math.sqrt(vdot(a, a))
    return (a[0] / l, a[1] / l, a[2] / l) if l > 1e-9 else (0.0, 0.0, 1.0)


class MeshBuilder:
    def __init__(self):
        self.verts = []
        self.uvs = []
        self.faces_by_mat = {}

    def _add_tri(self, mat, p0, p1, p2, uv0, uv1, uv2):
        i0 = len(self.verts) + 1
        self.verts.extend([p0, p1, p2])
        u0 = len(self.uvs) + 1
        self.uvs.extend([uv0, uv1, uv2])
        self.faces_by_mat.setdefault(mat, []).append(
            ((i0, u0), (i0 + 1, u0 + 1), (i0 + 2, u0 + 2))
        )

    def _signed_vol(self, p0, p1, p2):
        return (
            p0[0] * (p1[1] * p2[2] - p1[2] * p2[1])
            - p0[1] * (p1[0] * p2[2] - p1[2] * p2[0])
            + p0[2] * (p1[0] * p2[1] - p1[1] * p2[0])
        ) / 6.0

    def _box_uv(self, p, n, uv_scale=400.0):
        ax, ay, az = abs(n[0]), abs(n[1]), abs(n[2])
        if az >= ax and az >= ay:
            return (p[0] / uv_scale, p[1] / uv_scale)
        elif ax >= ay:
            return (p[1] / uv_scale, p[2] / uv_scale)
        else:
            return (p[0] / uv_scale, p[2] / uv_scale)

    def add_quad_oriented(self, mat, p0, p1, p2, p3, ref_center, uv_scale=400.0):
        n = vcross(vsub(p1, p0), vsub(p2, p0))
        mid = (
            (p0[0] + p1[0] + p2[0] + p3[0]) * 0.25,
            (p0[1] + p1[1] + p2[1] + p3[1]) * 0.25,
            (p0[2] + p1[2] + p2[2] + p3[2]) * 0.25,
        )
        if vdot(n, vsub(mid, ref_center)) < 0:
            p1, p3 = p3, p1
            n = vmul(n, -1.0)
        u0 = self._box_uv(p0, n, uv_scale)
        u1 = self._box_uv(p1, n, uv_scale)
        u2 = self._box_uv(p2, n, uv_scale)
        u3 = self._box_uv(p3, n, uv_scale)
        self._add_tri(mat, p0, p1, p2, u0, u1, u2)
        self._add_tri(mat, p0, p2, p3, u0, u2, u3)

    def add_box(self, mat, x0, x1, y0, y1, z0, z1, uv_scale=400.0):
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        if z1 < z0:
            z0, z1 = z1, z0
        c = [
            (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
            (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
        ]
        center = ((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5)
        for a, b, d, e in [
            (0, 3, 2, 1),
            (4, 5, 6, 7),
            (0, 1, 5, 4),
            (2, 3, 7, 6),
            (3, 0, 4, 7),
            (1, 2, 6, 5),
        ]:
            self.add_quad_oriented(mat, c[a], c[b], c[d], c[e], center, uv_scale)

    def add_rotated_box(self, mat, cx, cy, z0, sx, sy, sz, angle_rad, uv_scale=400.0):
        """Box centered at (cx, cy), Z in [z0, z0+sz], rotated by angle_rad around Z."""
        ca, sa = math.cos(angle_rad), math.sin(angle_rad)
        hx, hy = sx * 0.5, sy * 0.5
        local = [
            (-hx, -hy, z0), (hx, -hy, z0), (hx, hy, z0), (-hx, hy, z0),
            (-hx, -hy, z0 + sz), (hx, -hy, z0 + sz), (hx, hy, z0 + sz), (-hx, hy, z0 + sz),
        ]
        c = [(cx + x * ca - y * sa, cy + x * sa + y * ca, z) for x, y, z in local]
        center = (cx, cy, z0 + sz * 0.5)
        for a, b, d, e in [
            (0, 3, 2, 1), (4, 5, 6, 7),
            (0, 1, 5, 4), (2, 3, 7, 6),
            (3, 0, 4, 7), (1, 2, 6, 5),
        ]:
            self.add_quad_oriented(mat, c[a], c[b], c[d], c[e], center, uv_scale)

    def add_beam(self, mat, p0, p1, radius, uv_scale=400.0):
        """Square-section structural strut/cable connecting 3D points p0 -> p1."""
        d = vsub(p1, p0)
        length = math.sqrt(vdot(d, d))
        if length < 1e-4:
            return
        fwd = vmul(d, 1.0 / length)
        up_ref = (0.0, 0.0, 1.0) if abs(fwd[2]) < 0.92 else (1.0, 0.0, 0.0)
        right = vnorm(vcross(fwd, up_ref))
        up = vnorm(vcross(right, fwd))
        offsets = [
            vadd(vmul(right, -radius), vmul(up, -radius)),
            vadd(vmul(right,  radius), vmul(up, -radius)),
            vadd(vmul(right,  radius), vmul(up,  radius)),
            vadd(vmul(right, -radius), vmul(up,  radius)),
        ]
        ring0 = [vadd(p0, o) for o in offsets]
        ring1 = [vadd(p1, o) for o in offsets]
        center = vmul(vadd(p0, p1), 0.5)
        self.add_quad_oriented(mat, ring0[0], ring0[3], ring0[2], ring0[1], center, uv_scale)
        self.add_quad_oriented(mat, ring1[0], ring1[1], ring1[2], ring1[3], center, uv_scale)
        for i in range(4):
            j = (i + 1) % 4
            self.add_quad_oriented(mat, ring0[i], ring0[j], ring1[j], ring1[i], center, uv_scale)

    def add_wedge_slope(self, mat, pts_bottom, pts_top, uv_scale=400.0):
        """Frustum/wedge connecting 4 bottom vertices to 4 top vertices (CCW from above)."""
        all_p = pts_bottom + pts_top
        center = (
            sum(p[0] for p in all_p) / 8.0,
            sum(p[1] for p in all_p) / 8.0,
            sum(p[2] for p in all_p) / 8.0,
        )
        self.add_quad_oriented(mat, pts_bottom[0], pts_bottom[3], pts_bottom[2], pts_bottom[1], center, uv_scale)
        self.add_quad_oriented(mat, pts_top[0], pts_top[1], pts_top[2], pts_top[3], center, uv_scale)
        for i in range(4):
            j = (i + 1) % 4
            self.add_quad_oriented(mat, pts_bottom[i], pts_bottom[j], pts_top[j], pts_top[i], center, uv_scale)

    def add_mound(self, mat, cx, cy, z0, rx, ry, h, segs=10, uv_scale=400.0):
        """Low-poly aggregate/sand/gravel pile."""
        ring = [
            (cx + rx * math.cos(2 * math.pi * i / segs),
             cy + ry * math.sin(2 * math.pi * i / segs), z0)
            for i in range(segs)
        ]
        apex = (cx + rx * 0.08, cy - ry * 0.06, z0 + h)
        base_c = (cx, cy, z0)
        for i in range(segs):
            j = (i + 1) % segs
            # side
            n = vcross(vsub(ring[j], ring[i]), vsub(apex, ring[i]))
            self._add_tri(mat, ring[i], ring[j], apex,
                          self._box_uv(ring[i], n, uv_scale),
                          self._box_uv(ring[j], n, uv_scale),
                          self._box_uv(apex, n, uv_scale))
            # base (-Z)
            nb = (0, 0, -1)
            self._add_tri(mat, base_c, ring[j], ring[i],
                          self._box_uv(base_c, nb, uv_scale),
                          self._box_uv(ring[j], nb, uv_scale),
                          self._box_uv(ring[i], nb, uv_scale))

    def write_ue_and_web(self, ue_path, web_path, name):
        xs = [v[0] for v in self.verts]
        ys = [v[1] for v in self.verts]
        zs = [v[2] for v in self.verts]
        total_tris = sum(len(f) for f in self.faces_by_mat.values())
        vol = 0.0
        for faces in self.faces_by_mat.values():
            for (i0, _), (i1, _), (i2, _) in faces:
                vol += self._signed_vol(self.verts[i0 - 1], self.verts[i1 - 1], self.verts[i2 - 1])
        assert vol > 0, f"Negative volume: {vol}"

        # 1. UE cm Z-up OBJ
        with open(ue_path, "w") as f:
            f.write(f"# {name} (UE cm, Z-up, front=-Y)\n")
            f.write(f"o {name}\n")
            for x, y, z in self.verts:
                f.write(f"v {x:.2f} {y:.2f} {z:.2f}\n")
            for u, v in self.uvs:
                f.write(f"vt {u:.4f} {v:.4f}\n")
            for mat, faces in self.faces_by_mat.items():
                f.write(f"usemtl {mat}\n")
                for (v0, u0), (v1, u1), (v2, u2) in faces:
                    f.write(f"f {v0}/{u0} {v1}/{u1} {v2}/{u2}\n")

        # 2. Web meter Y-up OBJ (UE x,y,z -> Web x, z, -y * 0.01; note parity: det = +1!)
        # Wait: (x, y, z) -> (x, z, -y): det = 1*(0 - (-1)) = +1 (right-handed preserved!)
        # Verify: front in UE is -Y -> in Web is +Z!
        with open(web_path, "w") as f:
            f.write(f"# {name} (Web meters, Y-up, front=+Z)\n")
            f.write(f"o {name}\n")
            for x, y, z in self.verts:
                f.write(f"v {x * 0.01:.4f} {z * 0.01:.4f} {-y * 0.01:.4f}\n")
            for u, v in self.uvs:
                f.write(f"vt {u:.4f} {v:.4f}\n")
            for mat, faces in self.faces_by_mat.items():
                f.write(f"usemtl {mat}\n")
                for (v0, u0), (v1, u1), (v2, u2) in faces:
                    f.write(f"f {v0}/{u0} {v1}/{u1} {v2}/{u2}\n")

        return {
            "name": name,
            "triangles": total_tris,
            "materials": list(self.faces_by_mat.keys()),
            "bounds_m": {
                "x": [round(min(xs) / 100.0, 2), round(max(xs) / 100.0, 2)],
                "y": [round(min(ys) / 100.0, 2), round(max(ys) / 100.0, 2)],
                "z": [round(min(zs) / 100.0, 2), round(max(zs) / 100.0, 2)],
            },
            "size_m": [
                round((max(xs) - min(xs)) / 100.0, 2),
                round((max(ys) - min(ys)) / 100.0, 2),
                round((max(zs) - min(zs)) / 100.0, 2),
            ],
        }


def build_construction_site():
    m = MeshBuilder()

    # Materials (4 distinct matte, non-road slots):
    CONC = "mat_concrete"       # matte concrete/stone blocks & slab
    DARK = "mat_darkstone"      # compacted dark gravel pad / heavy steel base / rebar / cables / counterweights
    STEEL = "mat_steel_dark"    # scaffolding frames, steel I-beams, rebar, crane cab glass/trim
    CRANE = "mat_crane_yellow"  # painted safety-yellow tower crane lattice & jib
    WOOD = "mat_timber"         # scaffold planks, formwork panels, pallets, site office trim

    # =========================================================================
    # 1. EXPANDED SITE PAD (46m x 42m: X in [-2000, +2600], Y in [-2000, +2200])
    # =========================================================================
    # Compacted site apron (Z = 0..30 cm)
    m.add_box(DARK, -2000, 2600, -2000, 2200, 0, 30)
    # Raised concrete pyramid foundation slab (35.4m x 35.4m, Z = 30..65 cm)
    m.add_box(CONC, -1770, 1770, -1770, 1770, 30, 65)

    # =========================================================================
    # 2. UNFINISHED, ASYMMETRIC 5-TIER WIP PYRAMID CORE (centered at 0,0)
    #    True pyramid half-width at height z: h(z) = 1750 * (1 - z / 2200)
    # =========================================================================
    # Tier 1: Z = 65..260 (h_top ~ 1543)
    m.add_box(CONC, -1680, 1680, -1680, 1680, 65, 260)
    # Partial smooth 51.5-deg outer casing wedges already installed on -X and +Y faces!
    # -X face casing (X from -1750..-1680 at bottom to -1543..-1480 at Z=260)
    m.add_wedge_slope(
        CONC,
        [(-1750, -1680, 65), (-1680, -1680, 65), (-1680, 1680, 65), (-1750, 1680, 65)],
        [(-1550, -1550, 260), (-1480, -1550, 260), (-1480, 1550, 260), (-1550, 1550, 260)],
    )
    # +Y face casing (Y from +1680..+1750 at bottom to +1480..+1550 at Z=260)
    m.add_wedge_slope(
        CONC,
        [(-1680, 1680, 65), (1680, 1680, 65), (1680, 1750, 65), (-1680, 1750, 65)],
        [(-1550, 1480, 260), (1550, 1480, 260), (1550, 1550, 260), (-1550, 1550, 260)],
    )

    # Tier 2: Z = 260..455 (h ~ 1510 -> 1390), notched on +X/-Y corner (WIP!)
    m.add_box(CONC, -1520, 1520, -400, 1520, 260, 455)
    m.add_box(CONC, -1520, 950, -1520, -400, 260, 455)
    # Partial casing continuing up -X face on Tier 2 (only southern half installed!)
    m.add_wedge_slope(
        CONC,
        [(-1550, -200, 260), (-1480, -200, 260), (-1480, 1520, 260), (-1550, 1520, 260)],
        [(-1390, -200, 455), (-1320, -200, 455), (-1320, 1390, 455), (-1390, 1390, 455)],
    )

    # Tier 3: Z = 455..650 (h ~ 1340)
    m.add_box(CONC, -1340, 1340, -1340, 1340, 455, 650)
    # Individual staggered masonry blocks protruding along the -Y edge of Tier 3
    for bx in (-1200, -820, -440, 120, 540, 920):
        m.add_box(CONC, bx, bx + 260, -1385, -1330, 455, 590)

    # Tier 4: Z = 650..845 (h ~ 1150) — incomplete L-shape, missing +X/-Y quadrant!
    m.add_box(CONC, -1150, 1150, 50, 1150, 650, 845)
    m.add_box(CONC, -1150, 180, -1150, 50, 650, 845)

    # Active concrete timber FORMWORK panels + angled raker struts along Tier 4 pour edge!
    # Along X=180, Y in [-1150, 50]
    m.add_box(WOOD, 180, 198, -1160, 60, 650, 895)
    for py in (-1000, -650, -300, 0):
        m.add_beam(WOOD, (198, py, 860), (380, py, 650), 7.0)
        m.add_beam(WOOD, (198, py, 740), (320, py, 650), 6.0)
    # Along Y=50, X in [180, 1150]
    m.add_box(WOOD, 180, 1160, 32, 50, 650, 895)
    for px in (350, 650, 950):
        m.add_beam(WOOD, (px, 32, 860), (px, -150, 650), 7.0)

    # Tier 5 (active top work deck): Z = 845..1020, partial half-built core on -X/+Y!
    m.add_box(CONC, -960, 760, 180, 960, 845, 1020)
    m.add_box(CONC, -960, -180, -780, 180, 845, 1020)
    # Loose stone blocks staged on the active Tier 4 & Tier 5 work decks
    for bx, by, bz in [
        (420, -620, 650), (620, -620, 650), (500, -420, 650),
        (-650, 450, 1020), (-420, 450, 1020), (150, 550, 1020),
    ]:
        m.add_box(CONC, bx, bx + 160, by, by + 110, bz, bz + 95)

    # Protruding vertical REBAR CAGES along Tier 5 active pour edges (classic WIP silhouette!)
    rebar_clusters = [
        (-860, -680, 1020), (-520, -680, 1020), (-260, -680, 1020),
        (-260, -320, 1020), (-260, 80, 1020), (120, 260, 1020),
        (460, 260, 1020), (680, 260, 1020), (680, 620, 1020),
        (680, 860, 1020), (-860, 860, 1020), (-200, 860, 1020),
    ]
    for rx, ry, rz in rebar_clusters:
        for dx, dy in [(-18, -18), (18, -18), (18, 18), (-18, 18)]:
            m.add_box(STEEL, rx + dx - 3, rx + dx + 3, ry + dy - 3, ry + dy + 3, rz, rz + 175)
        # horizontal rebar ties
        for tz in (rz + 55, rz + 115):
            m.add_box(STEEL, rx - 20, rx + 20, ry - 20, ry - 15, tz - 2, tz + 2)
            m.add_box(STEEL, rx - 20, rx + 20, ry + 15, ry + 20, tz - 2, tz + 2)

    # Sloped construction haul ramp on -X side (Y = -1750 -> -450, Z = 65 -> 455)
    m.add_wedge_slope(
        WOOD,
        [(-1920, -1720, 30), (-1540, -1720, 30), (-1540, -420, 30), (-1920, -420, 30)],
        [(-1920, -1720, 85), (-1540, -1720, 85), (-1540, -420, 455), (-1920, -420, 455)],
    )
    # Ramp safety handrail on outer (-X) side
    for i in range(6):
        t = i / 5.0
        ry = -1700 + t * 1260
        rz = 85 + t * 370
        m.add_box(STEEL, -1918, -1904, ry - 7, ry + 7, rz, rz + 110)
    m.add_beam(STEEL, (-1911, -1700, 190), (-1911, -440, 560), 6.0)

    # =========================================================================
    # 3. WRAP-AROUND MULTI-TIER SCAFFOLDING SYSTEM
    #    Continuous open-frame steel bays + X-bracing + 3 timber plank levels
    # =========================================================================
    def add_scaffold_run_x(x_start, x_end, y_inner, depth, z_base, n_levels, level_h=240.0, bay_w=300.0):
        """Continuous scaffold run parallel to X axis (faces -Y or +Y)."""
        length = abs(x_end - x_start)
        n_bays = max(1, int(round(length / bay_w)))
        dx = (x_end - x_start) / n_bays
        y0 = y_inner
        y1 = y_inner + depth  # depth can be negative (extending toward -Y)
        z_top = z_base + n_levels * level_h + 100.0

        # Vertical standards
        for i in range(n_bays + 1):
            px = x_start + i * dx
            for py in (y0, y1):
                m.add_box(STEEL, px - 6, px + 6, py - 6, py + 6, z_base, z_top)

        # Horizontal ledgers, transoms, timber plank decks, handrails, and X-bracing
        for lv in range(1, n_levels + 1):
            tz = z_base + lv * level_h
            # Longitudinal ledgers (inner & outer)
            for py in (y0, y1):
                m.add_box(STEEL, min(x_start, x_end), max(x_start, x_end), py - 5, py + 5, tz - 5, tz + 5)
            # Outer safety handrail + mid-rail
            m.add_box(STEEL, min(x_start, x_end), max(x_start, x_end), y1 - 4, y1 + 4, tz + 100, tz + 108)
            m.add_box(STEEL, min(x_start, x_end), max(x_start, x_end), y1 - 4, y1 + 4, tz + 52, tz + 58)
            # Timber plank deck + toeboard
            m.add_box(WOOD, min(x_start, x_end) + 6, max(x_start, x_end) - 6, min(y0, y1) + 8, max(y0, y1) - 8, tz, tz + 10)
            m.add_box(WOOD, min(x_start, x_end) + 6, max(x_start, x_end) - 6, y1 - 12 if depth > 0 else y1 + 4, y1 - 4 if depth > 0 else y1 + 12, tz + 10, tz + 28)

            # Transoms & alternating diagonal X-braces on outer face
            for i in range(n_bays + 1):
                px = x_start + i * dx
                m.add_box(STEEL, px - 5, px + 5, min(y0, y1), max(y0, y1), tz - 5, tz + 5)
            for i in range(n_bays):
                if (i + lv) % 2 == 0:
                    xa = x_start + i * dx
                    xb = x_start + (i + 1) * dx
                    za = tz - level_h
                    zb = tz
                    m.add_beam(STEEL, (xa, y1, za), (xb, y1, zb), 4.0)
                    m.add_beam(STEEL, (xb, y1, za), (xa, y1, zb), 4.0)

    def add_scaffold_run_y(y_start, y_end, x_inner, depth, z_base, n_levels, level_h=240.0, bay_w=300.0):
        """Continuous scaffold run parallel to Y axis (faces +X or -X)."""
        length = abs(y_end - y_start)
        n_bays = max(1, int(round(length / bay_w)))
        dy = (y_end - y_start) / n_bays
        x0 = x_inner
        x1 = x_inner + depth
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
            m.add_box(STEEL, x1 - 4, x1 + 4, min(y_start, y_end), max(y_start, y_end), tz + 52, tz + 58)
            m.add_box(WOOD, min(x0, x1) + 8, max(x0, x1) - 8, min(y_start, y_end) + 6, max(y_start, y_end) - 6, tz, tz + 10)
            m.add_box(WOOD, x1 - 12 if depth > 0 else x1 + 4, x1 - 4 if depth > 0 else x1 + 12, min(y_start, y_end) + 6, max(y_start, y_end) - 6, tz + 10, tz + 28)

            for i in range(n_bays + 1):
                py = y_start + i * dy
                m.add_box(STEEL, min(x0, x1), max(x0, x1), py - 5, py + 5, tz - 5, tz + 5)
            for i in range(n_bays):
                if (i + lv) % 2 == 0:
                    ya = y_start + i * dy
                    yb = y_start + (i + 1) * dy
                    za = tz - level_h
                    zb = tz
                    m.add_beam(STEEL, (x1, ya, za), (x1, yb, zb), 4.0)
                    m.add_beam(STEEL, (x1, yb, za), (x1, ya, zb), 4.0)

    # Front (-Y) face: two multi-tier scaffold wings (3 levels = 7.8m on left, 4 levels = 10.2m on right)
    add_scaffold_run_x(-1450, -250, -1550, -180, 65, n_levels=3, level_h=240.0, bay_w=300.0)
    add_scaffold_run_x(250, 1550, -1550, -180, 65, n_levels=4, level_h=240.0, bay_w=325.0)
    # Upper-tier scaffolding stepping inward on -Y face (rising to 12.2m!)
    add_scaffold_run_x(-950, 200, -1180, -160, 650, n_levels=2, level_h=240.0, bay_w=285.0)

    # Crane-side (+X) face: full 4-level continuous scaffold wrapping the active side (rising to 10.7m!)
    add_scaffold_run_y(-1450, 1500, 1540, 180, 65, n_levels=4, level_h=240.0, bay_w=325.0)
    # Upper-tier scaffolding on +X face rising to 12.2m
    add_scaffold_run_y(-200, 1050, 1180, 160, 650, n_levels=2, level_h=240.0, bay_w=310.0)

    # Dedicated Corner Stair/Access Tower at (-1650, +1650) rising to 12.5m with zigzag timber flights!
    tcx, tcy, tsz = -1620.0, 1620.0, 280.0
    th = tsz * 0.5
    tz_base = 65.0
    t_levels = 5
    t_lh = 230.0
    t_top = tz_base + t_levels * t_lh + 110.0
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = tcx + sx * th, tcy + sy * th
            m.add_box(STEEL, px - 8, px + 8, py - 8, py + 8, tz_base, t_top)
    for lv in range(1, t_levels + 1):
        tz = tz_base + lv * t_lh
        # perimeter rings
        for sy in (-1, 1):
            m.add_box(STEEL, tcx - th, tcx + th, tcy + sy * th - 5, tcy + sy * th + 5, tz - 5, tz + 5)
        for sx in (-1, 1):
            m.add_box(STEEL, tcx + sx * th - 5, tcx + sx * th + 5, tcy - th, tcy + th, tz - 5, tz + 5)
        # half-landing deck + diagonal stair ramp from previous level
        if lv % 2 == 1:
            m.add_box(WOOD, tcx - th + 8, tcx + th - 8, tcy + 10, tcy + th - 8, tz, tz + 10)
            m.add_beam(WOOD, (tcx - th + 45, tcy - th + 20, tz - t_lh + 10), (tcx - th + 45, tcy + 10, tz + 5), 24.0)
        else:
            m.add_box(WOOD, tcx - th + 8, tcx + th - 8, tcy - th + 8, tcy - 10, tz, tz + 10)
            m.add_beam(WOOD, (tcx + th - 45, tcy + th - 20, tz - t_lh + 10), (tcx + th - 45, tcy - 10, tz + 5), 24.0)
        # exterior X-braces on outer faces
        za, zb = tz - t_lh, tz
        m.add_beam(STEEL, (tcx - th, tcy - th, za), (tcx - th, tcy + th, zb), 4.5)
        m.add_beam(STEEL, (tcx - th, tcy + th, za), (tcx + th, tcy + th, zb), 4.5)

    # =========================================================================
    # 4. TOWER CRANE (Centerpiece! Standing on +X apron at X=+2150, Y=+550)
    #    Mast = 30.5m, Cathead apex = 35.5m, Main jib = 34m over pyramid center!
    # =========================================================================
    crx, cry = 2150.0, 550.0
    # Heavy cruciform concrete ballast base + 4 counterweight slabs
    m.add_box(CONC, crx - 240, crx + 240, cry - 240, cry + 240, 30, 120)
    m.add_box(CONC, crx - 180, crx + 180, cry - 180, cry + 180, 120, 200)
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.add_box(DARK, crx + sx * 130 - 55, crx + sx * 130 + 55,
                      cry + sy * 130 - 55, cry + sy * 130 + 55, 120, 235)

    # Open-lattice square steel mast (190 x 190 cm, Z = 200..3060 cm)
    mh = 95.0
    mast_z0 = 200.0
    n_mast_bays = 11
    bay_h = 260.0
    mast_z1 = mast_z0 + n_mast_bays * bay_h  # 3060 cm (30.6m)

    # 4 heavy corner chords
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = crx + sx * mh, cry + sy * mh
            m.add_box(CRANE, px - 10, px + 10, py - 10, py + 10, mast_z0, mast_z1)

    # Horizontal lattice rings + alternating diagonal braces on all 4 faces
    for b in range(n_mast_bays + 1):
        bz = mast_z0 + b * bay_h
        for sy in (-1, 1):
            m.add_box(CRANE, crx - mh, crx + mh, cry + sy * mh - 6, cry + sy * mh + 6, bz - 6, bz + 6)
        for sx in (-1, 1):
            m.add_box(CRANE, crx + sx * mh - 6, crx + sx * mh + 6, cry - mh, cry + mh, bz - 6, bz + 6)
        if b < n_mast_bays:
            z_lo, z_hi = bz, bz + bay_h
            flip = 1 if (b % 2 == 0) else -1
            # +X and -X faces
            for sx in (-1, 1):
                px = crx + sx * mh
                m.add_beam(CRANE, (px, cry - flip * mh, z_lo), (px, cry + flip * mh, z_hi), 5.5)
            # +Y and -Y faces
            for sy in (-1, 1):
                py = cry + sy * mh
                m.add_beam(CRANE, (crx - flip * mh, py, z_lo), (crx + flip * mh, py, z_hi), 5.5)

    # Internal mast access ladder spine
    m.add_box(STEEL, crx - 28, crx - 20, cry - 6, cry + 6, mast_z0, mast_z1)
    m.add_box(STEEL, crx + 20, crx + 28, cry - 6, cry + 6, mast_z0, mast_z1)

    # Slewing turntable + upper jib orientation (pointing diagonally across pyramid center!)
    # Direction from (2150, 550) toward (-300, -150): angle ~ 196 deg
    jib_angle = math.atan2(-700.0, -2450.0)
    ca, sa = math.cos(jib_angle), math.sin(jib_angle)
    # Local crane-head frame: u along jib (+u = forward toward pyramid), v perpendicular
    def c_pt(u, v, z):
        return (crx + u * ca - v * sa, cry + u * sa + v * ca, z)

    # Slewing ring collar
    m.add_rotated_box(STEEL, crx, cry, mast_z1 - 35, 220, 220, 70, jib_angle)

    # Cantilevered Operator Cab (at Z = 2820..3060, side of mast facing pyramid)
    cab_c = c_pt(110, -165, 2820)
    m.add_rotated_box(CRANE, cab_c[0], cab_c[1], 2820, 230, 150, 240, jib_angle)
    # Cab dark front window recess
    win_c = c_pt(195, -165, 2890)
    m.add_rotated_box(STEEL, win_c[0], win_c[1], 2890, 75, 130, 130, jib_angle)

    # A-frame Cathead Peak (Z = 3060 -> 3560 cm = 35.6m!)
    peak = c_pt(0, 0, 3560)
    for su in (-95, 95):
        for sv in (-95, 95):
            m.add_beam(CRANE, c_pt(su, sv, mast_z1 + 30), peak, 9.0)
    m.add_rotated_box(CRANE, crx, cry, 3530, 60, 60, 55, jib_angle)

    # Main Horizontal Triangular-Truss Jib (u = 0 -> 3400 cm = 34m long!)
    jib_len = 3400.0
    n_jib_bays = 12
    du = jib_len / n_jib_bays
    jib_z0 = mast_z1 + 35.0      # 3095 cm
    jib_z1 = jib_z0 + 185.0      # 3280 cm (top apex chord)
    jib_hw = 78.0                # half-width of bottom chords

    # 3 continuous main jib chords (bottom-left, bottom-right, top-apex)
    m.add_beam(CRANE, c_pt(0, -jib_hw, jib_z0), c_pt(jib_len, -jib_hw, jib_z0), 8.5)
    m.add_beam(CRANE, c_pt(0,  jib_hw, jib_z0), c_pt(jib_len,  jib_hw, jib_z0), 8.5)
    m.add_beam(CRANE, c_pt(0,  0,      jib_z1), c_pt(jib_len,  0,      jib_z1), 9.0)

    # Triangular truss web bays
    for b in range(n_jib_bays + 1):
        u0 = b * du
        # triangular cross-frame at u0
        m.add_beam(CRANE, c_pt(u0, -jib_hw, jib_z0), c_pt(u0,  jib_hw, jib_z0), 5.0)
        m.add_beam(CRANE, c_pt(u0, -jib_hw, jib_z0), c_pt(u0,  0,      jib_z1), 5.0)
        m.add_beam(CRANE, c_pt(u0,  jib_hw, jib_z0), c_pt(u0,  0,      jib_z1), 5.0)
        if b < n_jib_bays:
            u1 = (b + 1) * du
            if b % 2 == 0:
                m.add_beam(CRANE, c_pt(u0, -jib_hw, jib_z0), c_pt(u1, 0, jib_z1), 4.5)
                m.add_beam(CRANE, c_pt(u0,  jib_hw, jib_z0), c_pt(u1, 0, jib_z1), 4.5)
            else:
                m.add_beam(CRANE, c_pt(u0, 0, jib_z1), c_pt(u1, -jib_hw, jib_z0), 4.5)
                m.add_beam(CRANE, c_pt(u0, 0, jib_z1), c_pt(u1,  jib_hw, jib_z0), 4.5)

    # Counter-Jib (u = 0 -> -1150 cm = 11.5m long) + 4 heavy concrete counterweight slabs
    cj_len = -1150.0
    m.add_beam(CRANE, c_pt(0, -85, jib_z0), c_pt(cj_len, -85, jib_z0), 9.0)
    m.add_beam(CRANE, c_pt(0,  85, jib_z0), c_pt(cj_len,  85, jib_z0), 9.0)
    for b in range(1, 5):
        u = b * (cj_len / 4.0)
        m.add_beam(CRANE, c_pt(u, -85, jib_z0), c_pt(u, 85, jib_z0), 6.0)
    # 4 precast concrete counterweight slabs stacked vertically at the tail
    for ci in range(4):
        uc = cj_len + 110 + ci * 85
        cw_c = c_pt(uc, 0, jib_z0 + 10)
        m.add_rotated_box(CONC, cw_c[0], cw_c[1], jib_z0 - 15, 65, 220, 260, jib_angle)

    # Pendant tie cables from cathead peak to main jib & counter-jib
    m.add_beam(STEEL, peak, c_pt(1500, 0, jib_z1), 4.0)
    m.add_beam(STEEL, peak, c_pt(2750, 0, jib_z1), 4.0)
    m.add_beam(STEEL, peak, c_pt(cj_len + 60, -85, jib_z0 + 25), 4.0)
    m.add_beam(STEEL, peak, c_pt(cj_len + 60,  85, jib_z0 + 25), 4.0)

    # Trolley + Twin Hoist Cables + Hook Block + Suspended Precast Stone Block Mid-Lift!
    trolley_u = 2250.0  # hangs right over the unfinished pyramid top deck!
    tr_c = c_pt(trolley_u, 0, jib_z0 - 45)
    m.add_rotated_box(STEEL, tr_c[0], tr_c[1], jib_z0 - 55, 130, 175, 55, jib_angle)
    hook_z = 1520.0
    m.add_beam(STEEL, c_pt(trolley_u, -24, jib_z0 - 55), c_pt(trolley_u, -24, hook_z), 3.0)
    m.add_beam(STEEL, c_pt(trolley_u,  24, jib_z0 - 55), c_pt(trolley_u,  24, hook_z), 3.0)
    hk_c = c_pt(trolley_u, 0, hook_z - 70)
    m.add_rotated_box(CRANE, hk_c[0], hk_c[1], hook_z - 70, 55, 75, 75, jib_angle)
    # Sling straps down to suspended stone block (Z = 1280..1390 cm)
    load_c = c_pt(trolley_u, 0, 1280)
    m.add_beam(STEEL, c_pt(trolley_u, 0, hook_z - 70), c_pt(trolley_u - 90, 0, 1390), 2.8)
    m.add_beam(STEEL, c_pt(trolley_u, 0, hook_z - 70), c_pt(trolley_u + 90, 0, 1390), 2.8)
    m.add_rotated_box(CONC, load_c[0], load_c[1], 1280, 240, 140, 110, jib_angle)

    # =========================================================================
    # 5. STAGING YARD & SITE STORYTELLING PROPS
    # =========================================================================
    # Portable site office / container in -X, -Y corner (-1600, -1620)
    m.add_box(STEEL, -1880, -1260, -1820, -1560, 45, 315)
    # Office corrugated roof cap & timber footing skids
    m.add_box(WOOD, -1870, -1270, -1810, -1775, 30, 45)
    m.add_box(WOOD, -1870, -1270, -1605, -1570, 30, 45)
    m.add_box(CRANE, -1890, -1250, -1830, -1550, 315, 330)
    # Recessed door & entry step facing +Y
    m.add_box(WOOD, -1480, -1380, -1565, -1550, 45, 245)
    m.add_box(CONC, -1500, -1360, -1550, -1480, 30, 52)

    # Material laydown yard on +X apron (X in [+1920, +2480], Y in [-1700, -250])
    # 5a. Stacked stone/concrete blocks on timber pallets
    for py in (-1580, -1240, -900):
        m.add_box(WOOD, 1980, 2240, py, py + 220, 30, 46)
        m.add_box(CONC, 1995, 2225, py + 15, py + 205, 46, 145)
        m.add_box(CONC, 2005, 2215, py + 25, py + 195, 145, 230)
    # 5b. Bundled steel I-beams on timber dunnage (Y in [-700, -100])
    for dy in (-640, -240):
        m.add_box(WOOD, 2280, 2490, dy, dy + 22, 30, 50)
    for bx in (2310, 2365, 2420, 2465):
        m.add_box(STEEL, bx - 14, bx + 14, -720, -120, 50, 82)
        m.add_box(STEEL, bx - 14, bx + 14, -700, -140, 82, 114)
    # 5c. Timber plank stack near crane
    m.add_box(WOOD, 1950, 2450, 1180, 1420, 30, 115)
    m.add_box(WOOD, 1970, 2430, 1200, 1400, 115, 185)
    # 5d. Aggregate / sand / gravel mound in +X, +Y yard
    m.add_mound(CONC, 2180, 1820, 30, 310, 260, 195, segs=10)

    # =========================================================================
    # 6. PERIMETER SITE HOARDING / JERSEY BARRIERS (46m x 42m, 12m -Y truck gate!)
    # =========================================================================
    # Low jersey-barrier curb + fence posts + double rails around perimeter
    # Leave wide 12m truck entry at X in [-600, +600] on -Y (Y = -1980)
    def add_barrier_run_x(x0, x1, y):
        m.add_box(CONC, x0, x1, y - 22, y + 22, 30, 105)
        length = abs(x1 - x0)
        n = max(1, int(round(length / 400.0)))
        for i in range(n + 1):
            px = x0 + i * (x1 - x0) / n
            m.add_box(STEEL, px - 6, px + 6, y - 6, y + 6, 105, 200)
        m.add_box(CRANE, x0, x1, y - 5, y + 5, 185, 196)
        m.add_box(STEEL, x0, x1, y - 4, y + 4, 142, 150)

    def add_barrier_run_y(y0, y1, x):
        m.add_box(CONC, x - 22, x + 22, y0, y1, 30, 105)
        length = abs(y1 - y0)
        n = max(1, int(round(length / 400.0)))
        for i in range(n + 1):
            py = y0 + i * (y1 - y0) / n
            m.add_box(STEEL, x - 6, x + 6, py - 6, py + 6, 105, 200)
        m.add_box(CRANE, x - 5, x + 5, y0, y1, 185, 196)
        m.add_box(STEEL, x - 4, x + 4, y0, y1, 142, 150)

    add_barrier_run_x(-1980, -600, -1980)   # -Y left
    add_barrier_run_x(600, 2580, -1980)     # -Y right
    add_barrier_run_x(-1980, 2580, 2180)    # +Y back
    add_barrier_run_y(-1980, 2180, -1980)   # -X left
    add_barrier_run_y(-1980, 2180, 2580)    # +X right

    # Gate bollard posts flanking the 12m truck entrance on -Y
    for gx in (-600, 600):
        m.add_box(CRANE, gx - 16, gx + 16, -1996, -1964, 30, 240)

    return m.write_ue_and_web(UE_OUT, WEB_OUT, "SM_AMC_Pyramid_01_Construction")


if __name__ == "__main__":
    info = build_construction_site()
    print(json.dumps(info, indent=2))
