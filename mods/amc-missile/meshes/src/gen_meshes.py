#!/usr/bin/env python3
"""AMC Nuclear Missile Program — 100% custom mesh generator.

Merged OBJ meshes (one static mesh, several material slots) in UE centimetres,
base at Z = 0, centred on (0, 0).

Run:  python3 mods/amc-missile/meshes/src/gen_meshes.py [mesh_name ...]
Out:  mods/amc-missile/meshes/src/<mesh>.obj + <mesh>.materials.json

Hull-like bodies are lathes (closed manifold, outward normals). Bolt-on parts
(fins, braces, pipes, clamps) are separate closed solids that intersect each
other — normal game-art practice; every solid is individually outward-facing.
"""

import json
import math
import sys
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
TAU = math.pi * 2.0

MATERIALS = [
    "M_AMC_Concrete",
    "M_AMC_Steel",
    "M_AMC_PaintWhite",
    "M_AMC_HazardYellow",
    "M_AMC_HazardBlack",
    "M_AMC_MissileShell",
    "M_AMC_MissileCourse",
    "M_AMC_Glass",
    "M_AMC_Rust",
    "M_AMC_Gravel",
]

CONCRETE, STEEL, WHITE, YELLOW, BLACK = (
    "M_AMC_Concrete", "M_AMC_Steel", "M_AMC_PaintWhite",
    "M_AMC_HazardYellow", "M_AMC_HazardBlack")
SHELL, COURSE, GLASS, RUST, GRAVEL = (
    "M_AMC_MissileShell", "M_AMC_MissileCourse", "M_AMC_Glass",
    "M_AMC_Rust", "M_AMC_Gravel")


def _norm(v):
    ln = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    return (0.0, 0.0, 0.0) if ln < 1e-9 else (v[0] / ln, v[1] / ln, v[2] / ln)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


class Mesh:
    def __init__(self):
        self.verts, self.uvs, self.normals = [], [], []
        self.tris = {}
        self.degenerate = 0

    # ---- low level ----
    def tri(self, mat, p0, p1, p2, uvs=((0, 0), (1, 0), (0, 1))):
        n = _norm(_cross(_sub(p1, p0), _sub(p2, p0)))
        if n == (0.0, 0.0, 0.0):
            self.degenerate += 1
            return
        i = len(self.verts) + 1
        self.verts.extend([p0, p1, p2])
        self.uvs.extend(uvs)
        j = len(self.normals) + 1
        self.normals.extend([n, n, n])
        self.tris.setdefault(mat, []).append(
            ((i, i, j), (i + 1, i + 1, j), (i + 2, i + 2, j)))

    def face(self, mat, pts, uv_scale=200.0):
        for k in range(1, len(pts) - 1):
            a, b, c = pts[0], pts[k], pts[k + 1]
            uv = tuple((p[0] / uv_scale, p[1] / uv_scale) for p in (a, b, c))
            self.tri(mat, a, b, c, uv)

    def hexa(self, mat, c, uv_scale=200.0):
        """8 corners; winding auto-resolved to face away from the centroid."""
        cx = sum(p[0] for p in c) / 8.0
        cy = sum(p[1] for p in c) / 8.0
        cz = sum(p[2] for p in c) / 8.0
        centroid = (cx, cy, cz)
        for f in ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4),
                  (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            quad = [c[i] for i in f]
            fcx = sum(p[0] for p in quad) / 4.0
            fcy = sum(p[1] for p in quad) / 4.0
            fcz = sum(p[2] for p in quad) / 4.0
            n = _norm(_cross(_sub(quad[1], quad[0]), _sub(quad[2], quad[0])))
            out = _sub((fcx, fcy, fcz), centroid)
            if n[0] * out[0] + n[1] * out[1] + n[2] * out[2] < 0:
                quad.reverse()
            self.face(mat, quad, uv_scale)

    def box(self, mat, x0, x1, y0, y1, z0, z1, uv_scale=200.0):
        self.hexa(mat, [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], uv_scale)

    def member(self, mat, p0, p1, t=60.0, uv_scale=200.0):
        d = _sub(p1, p0)
        L = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2)
        if L < 1e-6:
            return
        u = _mul(d, 1.0 / L)
        a = (0.0, 0.0, 1.0) if abs(u[2]) < 0.9 else (1.0, 0.0, 0.0)
        w = _norm(_cross(u, a))
        v = _cross(w, u)
        h = t / 2.0
        c = []
        for p in (p0, p1):
            c += [_add(_add(p, _mul(w, h)), _mul(v, h)),
                  _add(_add(p, _mul(w, -h)), _mul(v, h)),
                  _add(_add(p, _mul(w, -h)), _mul(v, -h)),
                  _add(_add(p, _mul(w, h)), _mul(v, -h))]
        self.hexa(mat, c, uv_scale)

    def lathe(self, profile, segs=28, cap_bottom=True, cap_top=True):
        rings = []
        for r, z, _m in profile:
            rings.append([(r * math.cos(TAU * s / segs),
                           r * math.sin(TAU * s / segs), z) for s in range(segs)])
        for k in range(len(profile) - 1):
            mat = profile[k][2]
            lo, hi = rings[k], rings[k + 1]
            for s in range(segs):
                n = (s + 1) % segs
                u0, u1 = s / segs, (s + 1) / segs
                self.tri(mat, lo[s], lo[n], hi[n], ((u0, 0), (u1, 0), (u1, 1)))
                self.tri(mat, lo[s], hi[n], hi[s], ((u0, 0), (u1, 1), (u0, 1)))
        if cap_bottom and profile[0][0] > 1e-6:
            c = (0.0, 0.0, profile[0][1])
            for s in range(segs):
                n = (s + 1) % segs
                self.tri(profile[0][2], c, rings[0][n], rings[0][s])
        if cap_top and profile[-1][0] > 1e-6:
            c = (0.0, 0.0, profile[-1][1])
            for s in range(segs):
                n = (s + 1) % segs
                self.tri(profile[-2][2], c, rings[-1][s], rings[-1][n])

    def cyl(self, mat, r, z0, z1, segs=20, caps=True, r0=None, r1=None):
        r0 = r if r0 is None else r0
        r1 = r if r1 is None else r1
        self.lathe([(r0, z0, mat), (r1, z1, mat)], segs=segs,
                   cap_bottom=caps, cap_top=caps)

    def tank(self, mat, cx, cy, z, r, length, axis='x', segs=18):
        """Horizontal cylindrical tank with dished ends."""
        prof = [(0.0, -length / 2 - r * 0.6, mat),
                (r * 0.55, -length / 2 - r * 0.35, mat),
                (r, -length / 2, mat),
                (r, length / 2, mat),
                (r * 0.55, length / 2 + r * 0.35, mat),
                (0.0, length / 2 + r * 0.6, mat)]
        sub = Mesh()
        sub.lathe(prof, segs=segs)
        for tris in sub.tris.values():
            for a, b, c in tris:
                pts = [(sub.verts[a[0] - 1], sub.verts[b[0] - 1], sub.verts[c[0] - 1])][0]
                out = []
                for p in pts:
                    if axis == 'x':          # lathe axis Z -> world X
                        out.append((p[1] + cx, p[2] + cy, p[0] + z))
                    else:                    # -> world Y
                        out.append((p[0] + cx, p[2] + cy, p[1] + z))
                self.tri(mat, out[0], out[1], out[2])

    # ---- reporting ----
    def stats(self):
        vol = 0.0
        ntris = 0
        for tris in self.tris.values():
            for a, b, c in tris:
                p0, p1, p2 = (self.verts[a[0] - 1], self.verts[b[0] - 1], self.verts[c[0] - 1])
                vol += (p0[0] * (p1[1] * p2[2] - p1[2] * p2[1])
                        - p0[1] * (p1[0] * p2[2] - p1[2] * p2[0])
                        + p0[2] * (p1[0] * p2[1] - p1[1] * p2[0])) / 6.0
                ntris += 1
        return vol, ntris

    def write(self, path, name):
        vol, ntris = self.stats()
        lines = [f"# AMC {name}", "# units: centimetres"]
        lines += [f"v {v[0]:.3f} {v[1]:.3f} {v[2]:.3f}" for v in self.verts]
        lines += [f"vt {t[0]:.5f} {t[1]:.5f}" for t in self.uvs]
        lines += [f"vn {n[0]:.5f} {n[1]:.5f} {n[2]:.5f}" for n in self.normals]
        counts = {}
        for mat in MATERIALS:
            tris = self.tris.get(mat)
            if not tris:
                continue
            counts[mat] = len(tris)
            lines.append(f"usemtl {mat}")
            lines += [f"f {a[0]}/{a[1]}/{a[2]} {b[0]}/{b[1]}/{b[2]} {c[0]}/{c[1]}/{c[2]}"
                      for a, b, c in tris]
        path.write_text("\n".join(lines) + "\n")

        xs = [v[0] for v in self.verts]
        ys = [v[1] for v in self.verts]
        zs = [v[2] for v in self.verts]
        info = {
            "mesh": name,
            "verts": len(self.verts),
            "tris": ntris,
            "degenerate_tris_skipped": self.degenerate,
            "signed_volume_cm3": round(vol, 1),
            "material_slots": list(counts.keys()),
            "tris_per_material": counts,
            "bounds_cm": {"x": [round(min(xs), 1), round(max(xs), 1)],
                          "y": [round(min(ys), 1), round(max(ys), 1)],
                          "z": [round(min(zs), 1), round(max(zs), 1)]},
        }
        path.with_suffix(".materials.json").write_text(json.dumps(info, indent=2) + "\n")
        b = info["bounds_cm"]
        print(f"{name:32s} {len(self.verts):6d}v {ntris:5d}t slots={len(counts)} "
              f"x={b['x']} y={b['y']} z={b['z']}")
        return info


# ==========================================================================
# SM_AMC_Missile — heavy ICBM, 34 m tall, 3.0 m diameter, three stages
# ==========================================================================
R1, R2, R3 = 150.0, 142.0, 134.0
SEGS = 28


def _ogive_points(r0, z0, z1, rings=16, power=0.58):
    pts = []
    for k in range(1, rings):
        t = k / rings
        pts.append((r0 * (1.0 - t) ** power, z0 + (z1 - z0) * t))
    pts.append((0.8, z1))
    return pts


def build_missile(z0=0.0, mesh=None):
    m = mesh if mesh is not None else Mesh()
    dz = z0
    prof = [
        (196.0, -70.0, COURSE),
        (150.0, 0.0, SHELL),
        (150.0, 1300.0, SHELL),
        (154.0, 1300.0, COURSE),
        (154.0, 1340.0, COURSE),
        (150.0, 1340.0, SHELL),
        (150.0, 1400.0, SHELL),
        (142.0, 1460.0, SHELL),
        (142.0, 2440.0, SHELL),
        (146.0, 2440.0, COURSE),
        (146.0, 2480.0, COURSE),
        (142.0, 2480.0, SHELL),
        (142.0, 2500.0, SHELL),
        (134.0, 2540.0, SHELL),
        (134.0, 2960.0, SHELL),
        (137.0, 2960.0, YELLOW),
        (137.0, 3010.0, YELLOW),
        (134.0, 3010.0, SHELL),
        (134.0, 3080.0, SHELL),
    ]
    prof += [(r, z, SHELL) for r, z in _ogive_points(134.0, 3080.0, 3400.0)]
    m.lathe([(r, z + dz, mat) for r, z, mat in prof], segs=SEGS)

    m.box(COURSE, 140.0, 172.0, -22.0, 22.0, 120.0 + dz, 2980.0 + dz, uv_scale=150.0)

    for k in range(4):
        ang = TAU * k / 4 + math.pi / 4
        ca, sa = math.cos(ang), math.sin(ang)

        def rot(x, y, z):
            return (x * ca - y * sa, x * sa + y * ca, z + dz)

        inner = [rot(R1 - 8, -20.0, 40.0), rot(R1 - 8, 20.0, 40.0),
                 rot(R1 - 8, 20.0, 640.0), rot(R1 - 8, -20.0, 640.0)]
        outer = [rot(470.0, -8.0, 160.0), rot(470.0, 8.0, 160.0),
                 rot(470.0, 8.0, 500.0), rot(470.0, -8.0, 500.0)]
        m.hexa(BLACK, inner + outer, uv_scale=150.0)
    return m


# ==========================================================================
# Launch pad — shared geometry
# ==========================================================================
PAD = 2200.0
MOUNT_TOP = 175.0
TOWER_TOP = 4400.0


def _apron(m, z0=0.0, size=PAD, thick=25.0, mat=CONCRETE):
    m.box(mat, -size, size, -size, size, z0, z0 + thick, uv_scale=400.0)


def _hazard_ring(m, cx, cy, r, w, z, segs=24):
    inner, outer = [], []
    for s in range(segs):
        t = TAU * s / segs
        inner.append((cx + (r - w) * math.cos(t), cy + (r - w) * math.sin(t), z))
        outer.append((cx + r * math.cos(t), cy + r * math.sin(t), z))
    for s in range(segs):
        n = (s + 1) % segs
        m.face(YELLOW, [outer[s], outer[n], inner[n], inner[s]], uv_scale=100.0)


def _fence(m, half, z=25.0, post_h=190.0, step=420.0):
    n = int((2 * half) // step)
    for i in range(n + 1):
        t = -half + i * step
        for x, y in ((t, -half), (t, half), (-half, t), (half, t)):
            m.box(STEEL, x - 12, x + 12, y - 12, y + 12, z, z + post_h, uv_scale=100.0)
    for y in (-half, half):
        for zz in (z + 40, z + 100, z + 165):
            m.box(STEEL, -half, half, y - 6, y + 6, zz, zz + 10, uv_scale=150.0)
    for x in (-half, half):
        for zz in (z + 40, z + 100, z + 165):
            m.box(STEEL, x - 6, x + 6, -half, half, zz, zz + 10, uv_scale=150.0)


def _lattice_tower(m, cx=-1050.0, half=450.0, z0=MOUNT_TOP, z1=4600.0, bays=10,
                   t=55.0, open_face=1):
    """Square lattice service gantry, offset from the vehicle, one face open."""
    legs = [(cx - half, -half), (cx + half, -half), (cx + half, half), (cx - half, half)]
    for x, y in legs:
        m.box(STEEL, x - t / 2, x + t / 2, y - t / 2, y + t / 2, z0, z1, uv_scale=160.0)
    step = (z1 - z0) / bays
    for b in range(bays + 1):
        z = z0 + b * step
        for i in range(4):
            x0, y0 = legs[i]
            x1, y1 = legs[(i + 1) % 4]
            if b % 2 == 0:
                m.member(STEEL, (x0, y0, z), (x1, y1, z), t=40.0)
        if b < bays:
            for i in range(4):
                if i == open_face:
                    continue
                x0, y0 = legs[i]
                x1, y1 = legs[(i + 1) % 4]
                m.member(STEEL, (x0, y0, z), (x1, y1, z + step), t=30.0)
                m.member(STEEL, (x1, y1, z), (x0, y0, z + step), t=30.0)
    # grating platforms at the two service levels
    for z in (1500.0, 2750.0):
        m.box(STEEL, cx - half, cx + half + 320.0, -half, half, z - 25, z, uv_scale=200.0)
        # handrail on the open (vehicle) side
        for yy in (-half, half):
            m.box(STEEL, cx + half - 20, cx + half + 320.0, yy - 12, yy + 12,
                  z, z + 120, uv_scale=100.0)
        m.box(STEEL, cx + half + 300.0, cx + half + 320.0, -half, half, z, z + 120,
              uv_scale=100.0)
    # hammerhead crane on the mast head
    m.box(STEEL, cx - 1080.0, cx + 700.0, -45, 45, z1, z1 + 110, uv_scale=200.0)
    m.box(STEEL, cx - 1080.0, cx - 820.0, -160, 160, z1 - 260, z1 + 110, uv_scale=200.0)
    m.box(STEEL, cx - 240.0, cx - 160.0, -30, 30, z1 - 900, z1, uv_scale=80.0)
    # ladder up the back face
    m.member(STEEL, (cx + half + 40, half - 60, z0), (cx + half + 40, half - 60, z1), t=26.0)
    for b in range(0, 40):
        zz = z0 + b * 110.0
        if zz > z1 - 120:
            break
        m.box(STEEL, cx + half + 30, cx + half + 70, half - 100, half - 40, zz, zz + 14,
              uv_scale=60.0)


def _umbilical_mast(m, z0=MOUNT_TOP, z_top=3250.0):
    """Fixed service mast with three swing arms onto the vehicle."""
    m.box(STEEL, -330.0, -240.0, -70.0, 70.0, z0, z_top, uv_scale=160.0)
    m.box(STEEL, -380.0, -190.0, -110.0, 110.0, z0, z0 + 40, uv_scale=120.0)
    for z in (1150.0, 2000.0, 2900.0):
        m.box(STEEL, -240.0, -160.0, -80.0, 80.0, z, z + 90, uv_scale=90.0)
        m.box(COURSE, -200.0, -120.0, -55.0, 55.0, z + 20, z + 70, uv_scale=70.0)


def _deluge(m):
    """Water deluge risers around the launch mount."""
    for k in range(4):
        a = TAU * k / 4 + math.pi / 4
        cx, cy = 640 * math.cos(a), 640 * math.sin(a)
        m.cyl(RUST, r=45, z0=25, z1=780, segs=10)
        m.member(RUST, (cx, cy, 780), (cx * 0.35, cy * 0.35, 330), t=40.0)


def _service_arm(m, tower_edge, z, target=-150.0, w=140.0, h=110.0):
    """Articulated boom from the gantry face to the vehicle skin."""
    m.box(STEEL, tower_edge - 40, target + 60, -w / 2, w / 2, z, z + h, uv_scale=120.0)
    m.box(STEEL, target + 20, target + 120, -w / 2 - 30, w / 2 + 30, z - 30, z + h + 30,
          uv_scale=100.0)
    # umbilical hose dropping onto the vehicle
    m.member(COURSE, (target + 70, 0, z + h), (target + 10, 0, z + h + 160), t=34.0)


def _mast(m, cx, cy, half, z0, z1, bays, t=45.0):
    legs = [(-half, -half), (half, -half), (half, half), (-half, half)]
    for x, y in legs:
        m.box(RUST, cx + x - t / 2, cx + x + t / 2, cy + y - t / 2, cy + y + t / 2,
              z0, z1, uv_scale=200.0)
    step = (z1 - z0) / bays
    for b in range(bays + 1):
        z = z0 + b * step
        for i in range(4):
            x0, y0 = legs[i]
            x1, y1 = legs[(i + 1) % 4]
            m.member(RUST, (cx + x0, cy + y0, z), (cx + x1, cy + y1, z), t=26.0)
        if b < bays:
            for i in range(4):
                x0, y0 = legs[i]
                x1, y1 = legs[(i + 1) % 4]
                m.member(RUST, (cx + x0, cy + y0, z), (cx + x1, cy + y1, z + step), t=20.0)


def _light_head(m, cx, cy, z):
    m.box(STEEL, cx - 70, cx + 70, cy - 40, cy + 40, z, z + 50, uv_scale=80.0)
    m.box(GLASS, cx - 60, cx + 60, cy - 34, cy + 34, z + 50, z + 62, uv_scale=80.0)


def _tank_farm(m, cx, cy, z=25.0):
    """Bermed propellant farm, set well back from the launcher."""
    m.box(CONCRETE, cx - 850, cx + 850, cy - 520, cy + 520, z, z + 60, uv_scale=300.0)
    m.tank(WHITE, cx - 380, cy, z + 300, r=210, length=620, axis='x')
    m.tank(WHITE, cx + 340, cy, z + 300, r=210, length=620, axis='x')
    for dx in (-700, -80, 60, 660):
        m.box(STEEL, cx + dx - 40, cx + dx + 40, cy - 150, cy + 150, z + 60, z + 130,
              uv_scale=150.0)
    # pipe run from the farm back toward the mount
    m.box(RUST, cx - 30, cx + 30, cy - 900, cy - 40, z + 60, z + 88, uv_scale=100.0)


def _blast_wall(m, y, width=2600.0, height=900.0):
    m.box(CONCRETE, -width / 2, width / 2, y - 45, y + 45, 0.0, height, uv_scale=300.0)
    for x in (-width / 2 + 60, width / 2 - 60):
        m.box(CONCRETE, x - 90, x + 90, y - 120, y + 120, 0.0, height * 1.06, uv_scale=300.0)


def _hold_down_clamps(m):
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.box(STEEL, sx * 300 - 65, sx * 300 + 65, sy * 300 - 65, sy * 300 + 65,
                  MOUNT_TOP, MOUNT_TOP + 150, uv_scale=100.0)


def build_pad_site():
    m = Mesh()
    _apron(m, mat=GRAVEL, thick=22.0)
    _fence(m, PAD - 110)
    m.box(WHITE, -1900, -1100, 900, 1500, 22, 320, uv_scale=300.0)
    m.box(GLASS, -1720, -1180, 1460, 1500, 130, 270, uv_scale=120.0)
    for x in (-1900, -1500):
        m.box(RUST, x, x + 300, -1500, -1180, 22, 280, uv_scale=200.0)
    for i in range(6):
        m.member(STEEL, (-200 + i * 42, -700, 80), (1500, -700, 80), t=34.0)
        m.member(STEEL, (-200 + i * 42, -760, 80), (1500, -760, 80), t=34.0)
    for i in range(3):
        m.box(STEEL, 900, 1600, 200 + i * 190, 380 + i * 190, 22, 62, uv_scale=200.0)
    for i in range(4):
        m.box(GRAVEL, -1700 + i * 40, -700 - i * 40, -300 - i * 40, 300 + i * 40,
              22, 82 + i * 45, uv_scale=300.0)
    m.box(STEEL, 1200, 2000, -900, -300, 22, 90, uv_scale=250.0)
    m.box(STEEL, 1500, 1750, -750, -450, 90, 700, uv_scale=150.0)
    m.member(STEEL, (1625, -600, 700), (500, -200, 1500), t=60.0)
    return m


def build_pad_t1():
    m = Mesh()
    _apron(m)
    _fence(m, PAD - 130)
    _hazard_ring(m, 0, 0, 900.0, 90.0, 26.0)
    _hazard_ring(m, 0, 0, 700.0, 60.0, 26.0)
    # launch mount
    m.cyl(CONCRETE, r=520, z0=25.0, z1=MOUNT_TOP - 25, segs=32)
    m.cyl(STEEL, r=560, z0=MOUNT_TOP - 25, z1=MOUNT_TOP, segs=32)
    # flame trench: shoulders + dark deflector chute running forward (-Y)
    for sx in (-1, 1):
        m.box(CONCRETE, sx * 300, sx * 560, -1250, -300, 25, 170, uv_scale=250.0)
    m.box(BLACK, -300, 300, -1250, -300, 25, 60, uv_scale=200.0)
    m.box(BLACK, -260, 260, -300, 200, 25, 150, uv_scale=150.0)
    _hold_down_clamps(m)
    _lattice_tower(m)
    _service_arm(m, -600.0, 1500.0)
    _service_arm(m, -600.0, 2750.0)
    _umbilical_mast(m)
    _deluge(m)
    # three lightning masts at 120 deg, wires over the vehicle
    tops = []
    for k in range(3):
        a = math.pi / 2 + TAU * k / 3
        cx, cy = 1700 * math.cos(a), 1700 * math.sin(a)
        _mast(m, cx, cy, 70, 25, 5400, 7)
        tops.append((cx, cy, 5400))
    for i in range(3):
        m.member(STEEL, tops[i], tops[(i + 1) % 3], t=20.0)
    for cx, cy, cz in tops:
        m.member(STEEL, (cx, cy, cz), (0.0, 0.0, 4200.0), t=18.0)
    # floodlight towers
    for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        cx, cy = sx * 1900, sy * 1900
        m.cyl(STEEL, r=70, z0=25, z1=1250, segs=12)
        _light_head(m, cx, cy, 1250)
    _tank_farm(m, 1300.0, 1500.0)
    # support building / equipment shelter
    m.box(WHITE, -1900, -1300, 1100, 1600, 25, 330, uv_scale=300.0)
    m.box(STEEL, -1850, -1350, 1550, 1620, 120, 260, uv_scale=120.0)
    _blast_wall(m, 2050.0)
    return m


def build_pad_t2():
    m = build_pad_t1()
    build_missile(z0=MOUNT_TOP, mesh=m)
    for z in (1500.0, 2750.0):
        m.box(COURSE, -210, -140, -70, 70, z + 100, z + 150, uv_scale=80.0)
    return m


# ==========================================================================
# Missile assembly plant
# ==========================================================================
def _roof(m, mat, x0, x1, y0, y1, z_eave, rise, overhang=60.0, uv_scale=300.0):
    ym = (y0 + y1) / 2.0
    xa, xb = x0 - overhang, x1 + overhang
    ya, yb = y0 - overhang, y1 + overhang
    slabs = [
        [(xa, ya, z_eave), (xb, ya, z_eave), (xb, ym, z_eave + rise), (xa, ym, z_eave + rise)],
        [(xa, ym, z_eave + rise), (xb, ym, z_eave + rise), (xb, yb, z_eave), (xa, yb, z_eave)],
    ]
    for sl in slabs:
        top = [(p[0], p[1], p[2] + 18.0) for p in sl]
        m.face(mat, sl, uv_scale)
        m.face(mat, list(reversed(top)), uv_scale)
        for i in range(4):
            m.face(mat, [sl[i], sl[(i + 1) % 4], top[(i + 1) % 4], top[i]], uv_scale)


def _hall(m, x0, x1, y0, y1, z0, eave, rise, door_w, door_h, wall=40.0):
    m.box(WHITE, x0, x1, y1 - wall, y1, z0, eave, uv_scale=400.0)
    m.box(WHITE, x0, x0 + wall, y0, y1, z0, eave, uv_scale=400.0)
    m.box(WHITE, x1 - wall, x1, y0, y1, z0, eave, uv_scale=400.0)
    xm = (x0 + x1) / 2.0
    m.box(WHITE, x0, xm - door_w / 2, y0, y0 + wall, z0, eave, uv_scale=400.0)
    m.box(WHITE, xm + door_w / 2, x1, y0, y0 + wall, z0, eave, uv_scale=400.0)
    m.box(WHITE, xm - door_w / 2, xm + door_w / 2, y0, y0 + wall, z0 + door_h, eave, uv_scale=400.0)
    m.box(STEEL, xm - door_w / 2 - 15, xm + door_w / 2 + 15, y0 - 15, y0 + wall + 15,
          z0 + door_h, z0 + door_h + 45, uv_scale=200.0)
    m.box(YELLOW, xm - door_w / 2 - 40, xm - door_w / 2, y0 - 30, y0 + wall + 30,
          z0, z0 + door_h + 45, uv_scale=150.0)
    m.box(YELLOW, xm + door_w / 2, xm + door_w / 2 + 40, y0 - 30, y0 + wall + 30,
          z0, z0 + door_h + 45, uv_scale=150.0)
    _roof(m, WHITE, x0, x1, y0, y1, eave, rise)


def _rack(m, cx, cy, z0, w, d, h, levels=3):
    for i in range(levels):
        z = z0 + i * (h / levels)
        m.box(STEEL, cx - w / 2, cx + w / 2, cy - d / 2, cy + d / 2, z, z + 12, uv_scale=120.0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.box(STEEL, cx + sx * w / 2 - 12, cx + sx * w / 2 + 12,
                  cy + sy * d / 2 - 12, cy + sy * d / 2 + 12, z0, z0 + h, uv_scale=100.0)


def build_factory_site():
    m = Mesh()
    _apron(m, mat=GRAVEL, thick=22.0)
    _fence(m, PAD - 110)
    m.box(WHITE, -1900, -1200, 1000, 1560, 22, 330, uv_scale=300.0)
    m.box(GLASS, -1720, -1260, 1520, 1560, 140, 280, uv_scale=120.0)
    for x in (-1900, -1520):
        m.box(RUST, x, x + 300, -1560, -1200, 22, 290, uv_scale=200.0)
    for i in range(3):
        m.box(STEEL, 700, 1500, 300 + i * 220, 480 + i * 220, 22, 72, uv_scale=200.0)
    for i in range(4):
        m.box(CONCRETE, -300 + i * 30, 500 - i * 30, -900 - i * 30, -300 + i * 30,
              22, 82 + i * 30, uv_scale=250.0)
    return m


def build_factory_t1():
    m = Mesh()
    _apron(m)
    _hall(m, -1500, 1500, 200, 1500, 25, 1150, 380, door_w=1400, door_h=900)
    for i in range(6):
        m.box(STEEL, -1100 + i * 380, -980 + i * 380, -700, -250, 25, 85, uv_scale=120.0)
    m.box(YELLOW, -1250, 1250, -760, -700, 25, 32, uv_scale=200.0)
    for x in (-1250, 1250):
        m.box(STEEL, x - 60, x + 60, -780, -180, 25, 1400, uv_scale=200.0)
    m.box(STEEL, -1310, 1310, -720, -240, 1400, 1520, uv_scale=300.0)
    m.box(STEEL, -180, 180, -560, -400, 1180, 1400, uv_scale=100.0)
    for i in range(3):
        _rack(m, 1050, -100 + i * 420, 25, 700, 320, 480)
    _rack(m, -1200, -100, 25, 420, 700, 420)
    return m


def build_factory_t2():
    m = build_factory_t1()
    _hall(m, -2050, -700, 200, 1500, 25, 3000, 900, door_w=900, door_h=2400)
    m.box(STEEL, -1700, -1000, 500, 1200, 25, 120, uv_scale=250.0)
    for x in (-1650, -1050):
        for y in (600, 1100):
            m.cyl(STEEL, r=90, z0=120, z1=320, segs=10)
    for cx in (1650, 1850):
        m.cyl(WHITE, r=330, z0=420, z1=1080, segs=18)
        m.cyl(WHITE, r=0, z0=200, z1=420, segs=18, r0=120, r1=330)
        m.cyl(WHITE, r=0, z0=1080, z1=1300, segs=18, r0=330, r1=120)
        for a in range(4):
            t = TAU * a / 4 + math.pi / 4
            m.member(STEEL, (cx + 200 * math.cos(t), 1000 + 200 * math.sin(t), 25),
                     (cx + 300 * math.cos(t), 1000 + 300 * math.sin(t), 420), t=36.0)
    m.box(CONCRETE, 600, 1400, 1200, 1800, 25, 700, uv_scale=300.0)
    m.box(BLACK, 700, 1300, 1500, 1700, 700, 762, uv_scale=150.0)
    return m


BUILDERS = {
    "SM_AMC_Missile": build_missile,
    "SM_AMC_MissilePad_Site": build_pad_site,
    "SM_AMC_MissilePad_T1": build_pad_t1,
    "SM_AMC_MissilePad_T2": build_pad_t2,
    "SM_AMC_MissileFactory_Site": build_factory_site,
    "SM_AMC_MissileFactory_T1": build_factory_t1,
    "SM_AMC_MissileFactory_T2": build_factory_t2,
}


def main(argv):
    names = argv[1:] or list(BUILDERS)
    rc = 0
    for name in names:
        info = BUILDERS[name]().write(OUT_DIR / f"{name}.obj", name)
        if info["signed_volume_cm3"] <= 0 or info["degenerate_tris_skipped"]:
            print(f"  !! CHECK FAILED for {name}")
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
