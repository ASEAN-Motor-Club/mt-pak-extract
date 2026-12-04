#!/usr/bin/env python3
"""AMC Nuclear Missile Program — 100% custom mesh generator (v2 redesign).

Merged OBJ meshes (one static mesh, up to 10 M_AMC_* material slots) in UE
centimetres, base at Z = 0, centred on (0, 0).

Orientation convention (matches Motor Town building_entries.json):
  -Y = front / street / drive-in apron (DeliveryLocator, ChildActor, InteractionLocator)
  +Y = rear of plot
  +X = right (east) when facing the building from the street
  +Z = up
  Cargo mesh SM_AMC_Missile is HORIZONTAL along X (nose +X, tail -X) on a heavy
  steel flatbed shipping cradle so it sits cleanly on flatbed/lowboy trailers.

Run:  python3 mods/amc-missile/meshes/src/gen_meshes.py [mesh_name ...]
Out:  mods/amc-missile/meshes/src/<mesh>.obj + <mesh>.materials.json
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
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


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
    def tri(self, mat, p0, p1, p2, uvs=((0, 0), (1, 0), (0, 1)), norms=None):
        fn = _norm(_cross(_sub(p1, p0), _sub(p2, p0)))
        if fn == (0.0, 0.0, 0.0):
            self.degenerate += 1
            return
        i = len(self.verts) + 1
        self.verts.extend([p0, p1, p2])
        self.uvs.extend(uvs)
        j = len(self.normals) + 1
        if norms is None:
            self.normals.extend([fn, fn, fn])
        else:
            self.normals.extend(norms)
        self.tris.setdefault(mat, []).append(
            ((i, i, j), (i + 1, i + 1, j + 1), (i + 2, i + 2, j + 2)))

    def face(self, mat, pts, uv_scale=200.0):
        # Compute planar UVs from the dominant face axis
        fn = _norm(_cross(_sub(pts[1], pts[0]), _sub(pts[2], pts[0])))
        ax, ay, az = abs(fn[0]), abs(fn[1]), abs(fn[2])
        def _uv(p):
            if az >= ax and az >= ay:
                return (p[0] / uv_scale, p[1] / uv_scale)
            elif ax >= ay:
                return (p[1] / uv_scale, p[2] / uv_scale)
            return (p[0] / uv_scale, p[2] / uv_scale)
        for k in range(1, len(pts) - 1):
            a, b, c = pts[0], pts[k], pts[k + 1]
            self.tri(mat, a, b, c, (_uv(a), _uv(b), _uv(c)))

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
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        if z1 < z0:
            z0, z1 = z1, z0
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

    def lathe(self, profile, cx=0.0, cy=0.0, segs=28, cap_bottom=True, cap_top=True,
              axis='z', smooth=True):
        """Lathe a list of (r, z_along_axis, mat) around (cx, cy).

        axis='z': revolves around vertical Z at (cx, cy).
        axis='x': revolves around horizontal X; cx is X-origin, cy is Y-center,
                  and profile z_along_axis maps to X, with vertical offset passed via
                  separate helper or cx/cy/cz.
        Uses smooth analytical vertex normals across the meridian to eliminate seams.
        """
        rings = []
        rdirs = [(math.cos(TAU * s / segs), math.sin(TAU * s / segs)) for s in range(segs)]
        for r, z, _m in profile:
            if axis == 'z':
                rings.append([(cx + r * ca, cy + r * sa, z) for ca, sa in rdirs])
            else:  # horizontal along X, centered at (Y=cx, Z=cy)
                rings.append([(z, cx + r * ca, cy + r * sa) for ca, sa in rdirs])

        for k in range(len(profile) - 1):
            r0, z0, mat = profile[k]
            r1, z1, _ = profile[k + 1]
            dr = r1 - r0
            dz = z1 - z0
            seg_len = math.hypot(dr, dz)
            if seg_len < 1e-6:
                continue
            # Outward profile slope normal in (r, z) plane: (dz, -dr)
            nr = dz / seg_len
            nz = -dr / seg_len
            lo, hi = rings[k], rings[k + 1]
            for s in range(segs):
                n = (s + 1) % segs
                u0, u1 = s / segs, (s + 1) / segs
                if smooth:
                    c0, s0 = rdirs[s]
                    c1, s1 = rdirs[n]
                    if axis == 'z':
                        n0 = _norm((c0 * nr, s0 * nr, nz))
                        n1 = _norm((c1 * nr, s1 * nr, nz))
                    else:
                        n0 = _norm((nz, c0 * nr, s0 * nr))
                        n1 = _norm((nz, c1 * nr, s1 * nr))
                    self.tri(mat, lo[s], lo[n], hi[n], ((u0, 0), (u1, 0), (u1, 1)), (n0, n1, n1))
                    self.tri(mat, lo[s], hi[n], hi[s], ((u0, 0), (u1, 1), (u0, 1)), (n0, n1, n0))
                else:
                    self.tri(mat, lo[s], lo[n], hi[n], ((u0, 0), (u1, 0), (u1, 1)))
                    self.tri(mat, lo[s], hi[n], hi[s], ((u0, 0), (u1, 1), (u0, 1)))

        if cap_bottom and profile[0][0] > 1e-6:
            z = profile[0][1]
            c = (cx, cy, z) if axis == 'z' else (z, cx, cy)
            for s in range(segs):
                n = (s + 1) % segs
                self.tri(profile[0][2], c, rings[0][n], rings[0][s])
        if cap_top and profile[-1][0] > 1e-6:
            z = profile[-1][1]
            c = (cx, cy, z) if axis == 'z' else (z, cx, cy)
            for s in range(segs):
                n = (s + 1) % segs
                self.tri(profile[-2][2], c, rings[-1][s], rings[-1][n])

    def cyl(self, mat, r, z0, z1, cx=0.0, cy=0.0, segs=20, caps=True, r0=None, r1=None):
        """Vertical cylinder/frustum centered at (cx, cy)."""
        r0 = r if r0 is None else r0
        r1 = r if r1 is None else r1
        self.lathe([(r0, z0, mat), (r1, z1, mat)], cx=cx, cy=cy, segs=segs,
                   cap_bottom=caps, cap_top=caps, axis='z', smooth=True)

    def sphere(self, mat, cx, cy, cz, r, segs=22, rings=10):
        """Smooth UV sphere centered at (cx, cy, cz)."""
        prof = []
        for i in range(rings + 1):
            phi = -math.pi / 2 + math.pi * i / rings
            rr = max(0.5 if i in (0, rings) else 0.0, r * math.cos(phi))
            zz = cz + r * math.sin(phi)
            prof.append((rr, zz, mat))
        self.lathe(prof, cx=cx, cy=cy, segs=segs, cap_bottom=True, cap_top=True,
                   axis='z', smooth=True)

    def tank_horiz(self, mat, cx, cy, cz, r, length, axis='x', segs=20, band_mat=None):
        """Horizontal cylindrical propellant tank with dished ends and optional hazard bands."""
        hl = length / 2.0
        prof = [
            (1.0, -hl - r * 0.55, mat),
            (r * 0.52, -hl - r * 0.42, mat),
            (r * 0.86, -hl - r * 0.20, mat),
            (r, -hl, mat),
        ]
        if band_mat:
            prof += [
                (r, -hl * 0.55, mat),
                (r + 4.0, -hl * 0.55, band_mat),
                (r + 4.0, -hl * 0.35, band_mat),
                (r, -hl * 0.35, mat),
                (r, hl * 0.35, mat),
                (r + 4.0, hl * 0.35, band_mat),
                (r + 4.0, hl * 0.55, band_mat),
                (r, hl * 0.55, mat),
            ]
        prof += [
            (r, hl, mat),
            (r * 0.86, hl + r * 0.20, mat),
            (r * 0.52, hl + r * 0.42, mat),
            (1.0, hl + r * 0.55, mat),
        ]
        if axis == 'x':
            shifted = [(rr, z + cx, m) for rr, z, m in prof]
            self.lathe(shifted, cx=cy, cy=cz, segs=segs, axis='x', smooth=True)
        else:
            # Build along X at origin then rotate 90 deg into Y
            sub = Mesh()
            sub.lathe(prof, cx=0.0, cy=0.0, segs=segs, axis='x', smooth=True)
            for m_key, tris in sub.tris.items():
                for a, b, c in tris:
                    pts = [sub.verts[a[0] - 1], sub.verts[b[0] - 1], sub.verts[c[0] - 1]]
                    nrm = [sub.normals[a[2] - 1], sub.normals[b[2] - 1], sub.normals[c[2] - 1]]
                    out_p = [(cx - p[1], cy + p[0], cz + p[2]) for p in pts]
                    out_n = [(-n[1], n[0], n[2]) for n in nrm]
                    self.tri(m_key, out_p[0], out_p[1], out_p[2], norms=out_n)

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

    def write(self, path, name, flip_y=False):
        if flip_y:
            self.verts = [(v[0], -v[1], v[2]) for v in self.verts]
            self.normals = [(n[0], -n[1], n[2]) for n in self.normals]
            self.tris = {mat: [(a, c, b) for a, b, c in tris] for mat, tris in self.tris.items()}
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
# ICBM geometry helpers (vertical 34 m for Launch Pad T2, horizontal 9.8 m
# on flatbed transport cradle for SM_AMC_Missile cargo)
# ==========================================================================
def _ogive_points(r0, z0, z1, rings=16, power=0.62):
    pts = []
    for k in range(1, rings):
        t = k / rings
        pts.append((r0 * (1.0 - t) ** power, z0 + (z1 - z0) * t))
    pts.append((1.2, z1))
    return pts


def _icbm_profile(scale=1.0, z0=0.0):
    """Multi-stage ICBM profile (34.0 m tall at scale=1.0, R1=155 cm, ogive ~2.6 dia)."""
    s = scale
    prof = [
        # Aft thrust skirt & boattail flare
        (178.0 * s, 0.0 * s + z0, COURSE),
        (182.0 * s, 35.0 * s + z0, COURSE),
        (160.0 * s, 110.0 * s + z0, COURSE),
        (155.0 * s, 140.0 * s + z0, SHELL),
        # Stage 1 body
        (155.0 * s, 1220.0 * s + z0, SHELL),
        (161.0 * s, 1220.0 * s + z0, COURSE),
        (161.0 * s, 1275.0 * s + z0, COURSE),
        (155.0 * s, 1275.0 * s + z0, SHELL),
        (155.0 * s, 1340.0 * s + z0, SHELL),
        # Stage 1->2 tapered interstage
        (146.0 * s, 1450.0 * s + z0, COURSE),
        (146.0 * s, 1490.0 * s + z0, SHELL),
        # Stage 2 body
        (146.0 * s, 2180.0 * s + z0, SHELL),
        (151.0 * s, 2180.0 * s + z0, COURSE),
        (151.0 * s, 2230.0 * s + z0, COURSE),
        (146.0 * s, 2230.0 * s + z0, SHELL),
        # Stage 2->3 tapered interstage
        (134.0 * s, 2340.0 * s + z0, COURSE),
        (134.0 * s, 2380.0 * s + z0, SHELL),
        # Stage 3 + warhead bus + hazard instrumentation collar
        (134.0 * s, 2660.0 * s + z0, SHELL),
        (138.0 * s, 2660.0 * s + z0, BLACK),
        (138.0 * s, 2710.0 * s + z0, BLACK),
        (138.0 * s, 2710.0 * s + z0, YELLOW),
        (138.0 * s, 2770.0 * s + z0, YELLOW),
        (138.0 * s, 2770.0 * s + z0, BLACK),
        (138.0 * s, 2810.0 * s + z0, BLACK),
        (134.0 * s, 2810.0 * s + z0, SHELL),
    ]
    # Long 2.2-diameter ogive RV nose cone (590 cm at scale=1.0 -> total 3400 cm)
    og = _ogive_points(134.0 * s, 2810.0 * s + z0, 3400.0 * s + z0, rings=18, power=0.62)
    for r, z in og[:-2]:
        prof.append((r, z, SHELL))
    # Metallic ablation tip cap
    for r, z in og[-2:]:
        prof.append((r, z, COURSE))
    return prof


def build_missile_vertical(m, z0=0.0, scale=1.0, segs=32):
    """Full-scale vertical ICBM standing on a launch ring at Z = z0."""
    s = scale
    prof = _icbm_profile(scale=s, z0=z0)
    m.lathe(prof, cx=0.0, cy=0.0, segs=segs, axis='z', smooth=True)

    # 4 rocket engine nozzle bells recessed under the aft skirt
    for k in range(4):
        ang = TAU * k / 4 + math.pi / 4
        nx = 72.0 * s * math.cos(ang)
        ny = 72.0 * s * math.sin(ang)
        m.cyl(COURSE, r=0, z0=z0 - 95.0 * s, z1=z0 + 15.0 * s,
              cx=nx, cy=ny, segs=16, r0=56.0 * s, r1=30.0 * s)

    # Dorsal avionics cable raceway + clamp bands
    m.box(COURSE, 146.0 * s, 174.0 * s, -24.0 * s, 24.0 * s,
          140.0 * s + z0, 2650.0 * s + z0, uv_scale=120.0)

    # 4 thick, beveled cruciform tail fins (angled 45 deg) with root fairings
    for k in range(4):
        ang = TAU * k / 4 + math.pi / 4
        ca, sa = math.cos(ang), math.sin(ang)

        def rot(x, y, z):
            return (x * ca - y * sa, x * sa + y * ca, z + z0)

        # Beveled trapezoid fin (thick root 34 cm -> tapered tip 14 cm)
        inner = [rot(150.0 * s, -17.0 * s, 50.0 * s),
                 rot(150.0 * s, 17.0 * s, 50.0 * s),
                 rot(150.0 * s, 17.0 * s, 660.0 * s),
                 rot(150.0 * s, -17.0 * s, 660.0 * s)]
        outer = [rot(390.0 * s, -7.0 * s, 130.0 * s),
                 rot(390.0 * s, 7.0 * s, 130.0 * s),
                 rot(390.0 * s, 7.0 * s, 470.0 * s),
                 rot(390.0 * s, -7.0 * s, 470.0 * s)]
        m.hexa(BLACK, inner + outer, uv_scale=120.0)
        # Steel root fairing gusset
        fair = [rot(148.0 * s, -24.0 * s, 35.0 * s),
                rot(148.0 * s, 24.0 * s, 35.0 * s),
                rot(148.0 * s, 24.0 * s, 690.0 * s),
                rot(148.0 * s, -24.0 * s, 690.0 * s),
                rot(200.0 * s, -14.0 * s, 85.0 * s),
                rot(200.0 * s, 14.0 * s, 85.0 * s),
                rot(200.0 * s, 14.0 * s, 610.0 * s),
                rot(200.0 * s, -14.0 * s, 610.0 * s)]
        m.hexa(COURSE, fair, uv_scale=100.0)
    return m


def build_missile():
    """SM_AMC_Missile — Realistic ~20.2 m Hwasong-17 parade ICBM on military steel cradle.

    Length ~20.2 m along X (-1010..+1010 cm), width ~2.36 m along Y, height ~2.62 m.
    Dark charcoal-black booster + crisp white parade telemetry/RV bands + metallic steel
    interstage/weld collars + large 4-nozzle gimbaled cluster with turbopump ducting +
    blunted ogive MIRV shroud + heavy concrete-grey/steel military transport cradle.
    """
    m = Mesh()
    cz = 154.0  # centerline height above flatbed deck (Z=0)

    # ---- 1. Multi-stage Hwasong-17 revolved fuselage profile (X = -920 .. +1010 cm) ----
    # (radius_cm, x_cm, material)
    prof = [
        # Recessed aft heat-shield bulkhead -> flared thrust skirt (O 2.04 m at base)
        (76.0, -920.0, BLACK),
        (102.0, -920.0, STEEL),
        (103.0, -895.0, STEEL),
        (102.0, -890.0, BLACK),
        (95.0,  -780.0, BLACK),   # flared aft thrust skirt
        # Stage 1 main booster (O 1.90 m, deep charcoal with raised steel rib collars)
        (95.0,  -555.0, BLACK),
        (97.5,  -550.0, STEEL),
        (97.5,  -525.0, STEEL),
        (95.0,  -520.0, BLACK),
        (95.0,  -255.0, BLACK),
        (97.5,  -250.0, STEEL),
        (97.5,  -225.0, STEEL),
        (95.0,  -220.0, BLACK),
        (95.0,   -15.0, BLACK),
        # Enclosed heavy tapered interstage adapter (clear diameter step 95 -> 84 cm)
        (97.5,   -10.0, STEEL),
        (97.5,    15.0, STEEL),
        (93.0,    20.0, CONCRETE),
        (85.0,   130.0, CONCRETE),
        (87.0,   135.0, STEEL),
        (87.0,   160.0, STEEL),
        # Stage 2 booster (O 1.68 m) with iconic Hwasong-17 white parade band
        (84.0,   165.0, BLACK),
        (84.0,   310.0, BLACK),
        (84.4,   314.0, WHITE),
        (84.4,   430.0, WHITE),
        (84.0,   434.0, BLACK),
        (84.0,   585.0, BLACK),
        # MIRV payload shroud collar + crisp white upper shroud
        (87.0,   590.0, STEEL),
        (87.0,   618.0, STEEL),
        (85.5,   622.0, WHITE),
        (85.5,   745.0, WHITE),
    ]
    # Blunter, realistic Hwasong-17 MIRV ogive shroud (X = 745 .. 1010 cm, 265 cm)
    x_og0, x_og1 = 745.0, 1010.0
    r_base, r_tip = 85.5, 22.0
    og_steps = 16
    for i in range(1, og_steps + 1):
        t = i / og_steps
        x_cur = x_og0 + (x_og1 - x_og0) * t
        r_cur = r_tip + (r_base - r_tip) * math.pow(max(0.0, 1.0 - t), 0.52)
        mat = BLACK if t > 0.58 else WHITE
        prof.append((r_cur, x_cur, mat))
    # Rounded ablative nose cap
    prof.append((12.0, 1016.0, BLACK))

    m.lathe(prof, cx=0.0, cy=cz, segs=36, axis='x', smooth=True)

    # ---- 2. Large 4-nozzle gimbaled main engine cluster (fills ~70% of aft bulkhead) ----
    for k in range(4):
        ang = TAU * k / 4 + math.pi / 4
        ny = 46.0 * math.cos(ang)
        nz = cz + 46.0 * math.sin(ang)
        bell = [
            (43.0, -1010.0, STEEL),
            (40.0, -1004.0, BLACK),
            (22.0,  -915.0, BLACK),
            (27.0,  -915.0, STEEL),
        ]
        m.lathe(bell, cx=ny, cy=nz, segs=20, axis='x', smooth=True)
        # Gimbal actuator strut + propellant feed elbow per nozzle
        m.member(STEEL, (-915.0, ny * 1.45, cz + (nz - cz) * 1.45),
                 (-965.0, ny * 1.15, cz + (nz - cz) * 1.15), t=6.0, uv_scale=40.0)
    # Central turbopump manifold & gas-generator exhaust pipe
    m.lathe([(18.0, -980.0, BLACK), (24.0, -915.0, STEEL)], cx=0.0, cy=cz, segs=14, axis='x', smooth=True)

    # ---- 3. Compact low-profile aft aerodynamic stabilizer strakes (45 deg) ----
    for k in range(4):
        ang = TAU * k / 4 + math.pi / 4
        ca, sa = math.cos(ang), math.sin(ang)

        def rot_x(x_along, r_rad, t_tan):
            return (x_along, r_rad * ca - t_tan * sa, cz + r_rad * sa + t_tan * ca)

        inner = [rot_x(-905.0, 96.0, -7.0),
                 rot_x(-905.0, 96.0,  7.0),
                 rot_x(-720.0, 93.0,  7.0),
                 rot_x(-720.0, 93.0, -7.0)]
        outer = [rot_x(-890.0, 126.0, -2.5),
                 rot_x(-890.0, 126.0,  2.5),
                 rot_x(-770.0, 122.0,  2.5),
                 rot_x(-770.0, 122.0, -2.5)]
        m.hexa(BLACK, inner + outer, uv_scale=60.0)

    # ---- 4. Dorsal & side propellant/cable raceways + interstage stiffeners ----
    m.box(STEEL, -820.0, 585.0, -13.0, 13.0, cz + 82.0, cz + 104.0, uv_scale=80.0)
    m.box(BLACK, -805.0, 575.0, -8.0, 8.0, cz + 102.0, cz + 111.0, uv_scale=80.0)
    for cx_clamp in range(-760, 560, 165):
        m.box(STEEL, cx_clamp - 9.0, cx_clamp + 9.0, -16.0, 16.0, cz + 80.0, cz + 113.0, uv_scale=60.0)
    for sy in (-1, 1):
        m.box(STEEL, 180.0, 560.0, sy * 83.0 - 9.0, sy * 83.0 + 9.0, cz - 9.0, cz + 9.0, uv_scale=60.0)
        # External interstage axial stiffener ribs
        for k in range(8):
            ang = TAU * k / 8
            ry = 93.5 * math.cos(ang)
            rz = cz + 93.5 * math.sin(ang)
            m.member(STEEL, (15.0, ry, rz), (135.0, ry * 0.92, cz + (rz - cz) * 0.92), t=7.0, uv_scale=40.0)

    # ---- 5. Heavy Military Steel Transport Cradle (contrasting CONCRETE grey + STEEL) ----
    for sy in (-1, 1):
        yc = sy * 94.0
        m.box(CONCRETE, -820.0, 720.0, yc - 17.0, yc + 17.0, 0.0, 7.0, uv_scale=120.0)
        m.box(CONCRETE, -820.0, 720.0, yc - 5.5, yc + 5.5, 7.0, 25.0, uv_scale=120.0)
        m.box(STEEL,    -820.0, 720.0, yc - 17.0, yc + 17.0, 25.0, 32.0, uv_scale=120.0)
        for tx in (-750.0, -400.0, -50.0, 300.0, 640.0):
            m.box(STEEL, tx - 14.0, tx + 14.0, yc + sy * 17.0, yc + sy * 25.0, 6.0, 28.0, uv_scale=60.0)

    for bx in (-630.0, -230.0, 170.0, 560.0):
        m.box(CONCRETE, bx - 22.0, bx + 22.0, -112.0, 112.0, 0.0, 32.0, uv_scale=100.0)
        m.box(STEEL,    bx - 24.0, bx + 24.0, -114.0, 114.0, 28.0, 34.0, uv_scale=100.0)
        for sy in (-1, 1):
            c_pts = [
                (bx - 16.0, sy * 104.0, 32.0), (bx + 16.0, sy * 104.0, 32.0),
                (bx + 16.0, sy * 40.0,  32.0), (bx - 16.0, sy * 40.0,  32.0),
                (bx - 16.0, sy * 96.0, 138.0), (bx + 16.0, sy * 96.0, 138.0),
                (bx + 16.0, sy * 46.0,  96.0), (bx - 16.0, sy * 46.0,  96.0),
            ]
            m.hexa(CONCRETE, c_pts, uv_scale=80.0)
            m.box(STEEL, bx - 20.0, bx + 20.0, sy * 96.0 - 4.0, sy * 96.0 + 4.0, 32.0, 138.0, uv_scale=60.0)
            m.box(STEEL, bx - 10.0, bx + 10.0, sy * 106.0 - 6.0, sy * 106.0 + 6.0, 44.0, 78.0, uv_scale=40.0)
        m.box(BLACK, bx - 18.0, bx + 18.0, -48.0, 48.0, 32.0, 86.0, uv_scale=60.0)
        strap_r = 97.5 if bx < 0 else (86.5 if bx < 500 else 88.0)
        for s_i in range(14):
            a0 = math.pi * s_i / 14.0
            a1 = math.pi * (s_i + 1) / 14.0
            p0 = (bx, strap_r * math.cos(a0), cz + strap_r * math.sin(a0))
            p1 = (bx, strap_r * math.cos(a1), cz + strap_r * math.sin(a1))
            m.member(STEEL, p0, p1, t=6.5, uv_scale=40.0)
    return m


# ==========================================================================
# Shared industrial / architectural building components
# ==========================================================================
PAD = 1960.0


def _apron_with_curb(m, size=PAD, thick=26.0, mat=CONCRETE, curb_mat=STEEL):
    """Beveled concrete/gravel pad with perimeter curb lip & front driveway lane."""
    m.box(mat, -size, size, -size, size, 0.0, thick, uv_scale=400.0)
    # Subtle stepped foundation plinth underneath for clean terrain grounding
    m.box(CONCRETE, -size - 40, size + 40, -size - 40, size + 40, -18.0, 6.0, uv_scale=400.0)
    # Yellow hazard striping flanking the -Y vehicle entrance lane
    for sx in (-1, 1):
        m.box(YELLOW, sx * 620.0 - 20.0, sx * 620.0 + 20.0, -size + 20.0, -size + 620.0,
              thick, thick + 2.5, uv_scale=120.0)


def _security_fence(m, half, z=26.0, post_h=260.0, step=350.0, gate_half_w=620.0):
    """2.6 m industrial security fence with 12.4 m OPEN vehicle gate on -Y front."""
    # Top/mid/bottom horizontal rails + barbed-wire outriggers
    def _rail_seg(x0, x1, y0, y1):
        for zz in (z + 45, z + 135, z + 225, z + 258):
            if abs(y1 - y0) < 1e-3:
                m.box(STEEL, x0, x1, y0 - 7, y0 + 7, zz, zz + 12, uv_scale=150.0)
            else:
                m.box(STEEL, x0 - 7, x0 + 7, y0, y1, zz, zz + 12, uv_scale=150.0)

    def _post(x, y, out_dx, out_dy):
        m.box(STEEL, x - 14, x + 14, y - 14, y + 14, z, z + post_h, uv_scale=100.0)
        # Angled security outrigger arm at top
        m.member(STEEL, (x, y, z + post_h - 6),
                 (x + out_dx * 42, y + out_dy * 42, z + post_h + 38), t=14.0)

    # Back (+Y), Left (-X), Right (+X) full runs
    _rail_seg(-half, half, half, half)
    _rail_seg(-half, -half, -half, half)
    _rail_seg(half, half, -half, half)
    # Front (-Y) split around the wide open vehicle gate
    _rail_seg(-half, -gate_half_w, -half, -half)
    _rail_seg(gate_half_w, half, -half, -half)

    n = int((2 * half) // step)
    for i in range(n + 1):
        t = -half + i * (2 * half / n)
        _post(t, half, 0, 1)
        _post(-half, t, -1, 0)
        _post(half, t, 1, 0)
        if abs(t) >= gate_half_w - 10:
            _post(t, -half, 0, -1)

    # Concrete gate piers + yellow/black safety bollards flanking the -Y entrance
    for sx in (-1, 1):
        gx = sx * gate_half_w
        m.box(CONCRETE, gx - 55, gx + 55, -half - 55, -half + 55, z, z + 300, uv_scale=180.0)
        m.box(YELLOW, gx - 58, gx + 58, -half - 58, -half + 58, z + 260, z + 295, uv_scale=100.0)
        # Protective steel bollard just inside gate
        m.cyl(YELLOW, r=24, z0=z, z1=z + 110, cx=gx - sx * 75, cy=-half - 90, segs=12)
        m.cyl(BLACK, r=25, z0=z + 75, z1=z + 95, cx=gx - sx * 75, cy=-half - 90, segs=12)


def _site_trailer(m, x0, y0, z0, w=780.0, d=340.0, h=300.0):
    """Detailed portable site office trailer with overhang roof, windows, door, stairs, AC."""
    # Steel chassis skids
    m.box(STEEL, x0 + 20, x0 + w - 20, y0 + 20, y0 + d - 20, z0, z0 + 35, uv_scale=150.0)
    # Main body
    m.box(WHITE, x0, x0 + w, y0, y0 + d, z0 + 35, z0 + h, uv_scale=240.0)
    # Thick roof slab with overhang + fascia
    m.box(STEEL, x0 - 25, x0 + w + 25, y0 - 25, y0 + d + 25, z0 + h, z0 + h + 28, uv_scale=200.0)
    # Recessed ribbon windows on -Y face with steel mullions
    for wx in (x0 + 90, x0 + 270, x0 + 450):
        m.box(STEEL, wx - 8, wx + 138, y0 - 8, y0 + 10, z0 + 135, z0 + 245, uv_scale=80.0)
        m.box(GLASS, wx, wx + 130, y0 - 12, y0 + 4, z0 + 143, z0 + 237, uv_scale=80.0)
    # Entry door + concrete/steel steps on -Y face
    dx = x0 + w - 135
    m.box(STEEL, dx - 8, dx + 108, y0 - 10, y0 + 8, z0 + 35, z0 + 245, uv_scale=80.0)
    m.box(COURSE, dx, dx + 100, y0 - 14, y0 + 4, z0 + 42, z0 + 238, uv_scale=80.0)
    m.box(STEEL, dx - 20, dx + 120, y0 - 95, y0, z0 + 24, z0 + 38, uv_scale=80.0)
    m.box(STEEL, dx - 20, dx + 120, y0 - 135, y0 - 85, z0, z0 + 20, uv_scale=80.0)
    # Rooftop HVAC unit
    m.box(STEEL, x0 + 120, x0 + 280, y0 + 80, y0 + 240, z0 + h + 28, z0 + h + 95, uv_scale=100.0)


def _shipping_container(m, x0, y0, z0, length=600.0, width=245.0, height=260.0, mat=RUST, axis='x'):
    """Corrugated industrial shipping container with corner castings & rib relief."""
    if axis == 'x':
        x1, y1 = x0 + length, y0 + width
    else:
        x1, y1 = x0 + width, y0 + length
    m.box(mat, x0, x1, y0, y1, z0, z0 + height, uv_scale=200.0)
    # Top/bottom perimeter steel frame rails
    for zz in (z0, z0 + height - 18):
        m.box(STEEL, x0 - 4, x1 + 4, y0 - 4, y1 + 4, zz, zz + 18, uv_scale=150.0)
    # Corrugation ribs along long sides
    if axis == 'x':
        for rx in range(int(x0 + 45), int(x1 - 30), 65):
            m.box(mat, rx, rx + 20, y0 - 6, y1 + 6, z0 + 20, z0 + height - 20, uv_scale=100.0)
    else:
        for ry in range(int(y0 + 45), int(y1 - 30), 65):
            m.box(mat, x0 - 6, x1 + 6, ry, ry + 20, z0 + 20, z0 + height - 20, uv_scale=100.0)


def _tower_crane(m, cx, cy, z0=26.0, mast_h=2200.0, jib_angle_deg=-30.0):
    """Engineered construction tower crane: concrete ballast, lattice mast, cab, jib, hook."""
    # Concrete ballast base block
    m.box(CONCRETE, cx - 220, cx + 220, cy - 220, cy + 220, z0, z0 + 130, uv_scale=200.0)
    # 4-leg lattice mast
    half = 95.0
    bays = 10
    z_top = z0 + 130 + mast_h
    step = mast_h / bays
    legs = [(cx - half, cy - half), (cx + half, cy - half),
            (cx + half, cy + half), (cx - half, cy + half)]
    for lx, ly in legs:
        m.box(YELLOW, lx - 16, lx + 16, ly - 16, ly + 16, z0 + 130, z_top, uv_scale=120.0)
    for b in range(bays):
        zb = z0 + 130 + b * step
        for i in range(4):
            p0 = (legs[i][0], legs[i][1], zb)
            p1 = (legs[(i + 1) % 4][0], legs[(i + 1) % 4][1], zb)
            p2 = (legs[(i + 1) % 4][0], legs[(i + 1) % 4][1], zb + step)
            m.member(YELLOW, p0, p1, t=18.0)
            m.member(YELLOW, p0, p2, t=14.0)

    # Slewing ring + operator cab
    m.cyl(STEEL, r=125, z0=z_top, z1=z_top + 65, cx=cx, cy=cy, segs=16)
    ang = math.radians(jib_angle_deg)
    ca, sa = math.cos(ang), math.sin(ang)

    def _pt(u, v, dz):
        return (cx + u * ca - v * sa, cy + u * sa + v * ca, z_top + dz)

    # Operator cab beside slewing mast
    cab_pts = [
        _pt(-40, 105, -80), _pt(160, 105, -80), _pt(160, 245, -80), _pt(-40, 245, -80),
        _pt(-40, 105, 130), _pt(160, 105, 130), _pt(160, 245, 130), _pt(-40, 245, 130),
    ]
    m.hexa(YELLOW, cab_pts, uv_scale=120.0)
    cab_win = [
        _pt(155, 118, -30), _pt(172, 118, -30), _pt(172, 232, -30), _pt(155, 232, -30),
        _pt(155, 118, 105), _pt(172, 118, 105), _pt(172, 232, 105), _pt(155, 232, 105),
    ]
    m.hexa(GLASS, cab_win, uv_scale=80.0)

    # Cathead apex + main jib (18 m) + counter-jib (6.5 m) with concrete blocks
    apex = _pt(0, 0, 440)
    for sx in (-80, 80):
        for sy in (-80, 80):
            m.member(YELLOW, _pt(sx, sy, 65), apex, t=22.0)

    jib_len = 1750.0
    cjib_len = 650.0
    # Triangular jib truss (2 bottom chords + 1 top chord)
    m.member(YELLOW, _pt(-cjib_len, -65, 65), _pt(jib_len, -65, 65), t=24.0)
    m.member(YELLOW, _pt(-cjib_len, 65, 65), _pt(jib_len, 65, 65), t=24.0)
    m.member(YELLOW, _pt(-cjib_len, 0, 185), _pt(jib_len, 0, 185), t=24.0)
    for u in range(-600, 1750, 200):
        m.member(YELLOW, _pt(u, -65, 65), _pt(u, 65, 65), t=14.0)
        m.member(YELLOW, _pt(u, -65, 65), _pt(u, 0, 185), t=14.0)
        m.member(YELLOW, _pt(u, 65, 65), _pt(u, 0, 185), t=14.0)
        if u + 200 <= 1700:
            m.member(YELLOW, _pt(u, -65, 65), _pt(u + 200, 0, 185), t=12.0)
            m.member(YELLOW, _pt(u, 65, 65), _pt(u + 200, 0, 185), t=12.0)

    # Stay pendants from apex to jib & counter-jib
    m.member(STEEL, apex, _pt(1250, 0, 185), t=16.0)
    m.member(STEEL, apex, _pt(-620, 0, 185), t=16.0)

    # Concrete counterweight slabs at tail of counter-jib
    cw = [
        _pt(-630, -110, 40), _pt(-430, -110, 40), _pt(-430, 110, 40), _pt(-630, 110, 40),
        _pt(-630, -110, 230), _pt(-430, -110, 230), _pt(-430, 110, 230), _pt(-630, 110, 230),
    ]
    m.hexa(CONCRETE, cw, uv_scale=150.0)

    # Trolley + dual hoist cables + yellow hook block
    tu = 1150.0
    tr = [
        _pt(tu - 65, -75, 25), _pt(tu + 65, -75, 25), _pt(tu + 65, 75, 25), _pt(tu - 65, 75, 25),
        _pt(tu - 65, -75, 65), _pt(tu + 65, -75, 65), _pt(tu + 65, 75, 65), _pt(tu - 65, 75, 65),
    ]
    m.hexa(STEEL, tr, uv_scale=80.0)
    m.member(STEEL, _pt(tu, -24, 25), _pt(tu, -24, -760), t=10.0)
    m.member(STEEL, _pt(tu, 24, 25), _pt(tu, 24, -760), t=10.0)
    hk = [
        _pt(tu - 35, -35, -830), _pt(tu + 35, -35, -830), _pt(tu + 35, 35, -830), _pt(tu - 35, 35, -830),
        _pt(tu - 35, -35, -755), _pt(tu + 35, -35, -755), _pt(tu + 35, 35, -755), _pt(tu - 35, 35, -755),
    ]
    m.hexa(YELLOW, hk, uv_scale=60.0)


def _hazard_ring(m, cx, cy, r, w, z, segs=32):
    inner, outer = [], []
    for s in range(segs):
        t = TAU * s / segs
        inner.append((cx + (r - w) * math.cos(t), cy + (r - w) * math.sin(t), z))
        outer.append((cx + r * math.cos(t), cy + r * math.sin(t), z))
    for s in range(segs):
        n = (s + 1) % segs
        mat = YELLOW if s % 2 == 0 else BLACK
        m.face(mat, [outer[s], outer[n], inner[n], inner[s]], uv_scale=100.0)


# ==========================================================================
# Launch Pad — Stage 0: Construction Site
# ==========================================================================
def build_pad_site():
    m = Mesh()
    _apron_with_curb(m, mat=GRAVEL, thick=24.0)
    # Concrete entrance driveway apron on -Y front
    m.box(CONCRETE, -660, 660, -PAD, -1100, 24.0, 30.0, uv_scale=300.0)
    _security_fence(m, PAD - 80, z=24.0, gate_half_w=620.0)

    # Centerpiece: Reinforced concrete launch-table foundation & flame trench under construction
    # Circular outer foundation ring (poured concrete + formwork)
    m.cyl(CONCRETE, r=620, z0=24, z1=160, cx=0, cy=0, segs=32)
    m.cyl(BLACK, r=360, z0=158, z1=168, cx=0, cy=0, segs=24)  # dark excavated flame pit
    # Flame trench excavation walls extending toward +Y
    for sx in (-1, 1):
        m.box(CONCRETE, sx * 320, sx * 520, 260, 1450, 24, 210, uv_scale=250.0)
    m.box(BLACK, -320, 320, 260, 1450, 24, 52, uv_scale=200.0)
    # Protruding rebar cages around the foundation ring
    for k in range(16):
        ang = TAU * k / 16
        rx, ry = 480 * math.cos(ang), 480 * math.sin(ang)
        m.box(RUST, rx - 10, rx + 10, ry - 10, ry + 10, 160, 340, uv_scale=60.0)
    # Timber/steel formwork panels & yellow safety barriers around excavation
    for sx in (-1, 1):
        m.box(YELLOW, sx * 760 - 15, sx * 760 + 15, -760, 760, 24, 125, uv_scale=120.0)
    m.box(YELLOW, -760, 760, -760 - 15, -760 + 15, 24, 125, uv_scale=120.0)

    # Proper construction tower crane positioned beside the launch foundation
    _tower_crane(m, cx=-1180.0, cy=280.0, z0=24.0, mast_h=2100.0, jib_angle_deg=-15.0)

    # Site office trailer near -Y/+X front-right gate
    _site_trailer(m, x0=750.0, y0=-1500.0, z0=24.0, w=820.0, d=340.0, h=300.0)

    # Two corrugated shipping containers (tool crib / parts)
    _shipping_container(m, x0=-1720.0, y0=-1450.0, z0=24.0, mat=RUST, axis='x')
    _shipping_container(m, x0=-1720.0, y0=-1100.0, z0=24.0, mat=STEEL, axis='x')

    # Material staging yard: stacked steel I-beams on dunnage & precast concrete slabs
    for i in range(5):
        by = -650.0 + i * 95.0
        m.box(RUST, 760, 1620, by, by + 48, 44, 102, uv_scale=150.0)
        m.box(RUST, 760, 1620, by, by + 48, 112, 170, uv_scale=150.0)
    for bx in (880, 1500):
        m.box(CONCRETE, bx - 30, bx + 30, -680, -180, 24, 44, uv_scale=100.0)
    # Stacked precast concrete foundation blocks
    for layer in range(3):
        m.box(CONCRETE, 890 + layer * 25, 1580 - layer * 25, 420 + layer * 25, 1150 - layer * 25,
              24 + layer * 78, 24 + (layer + 1) * 74, uv_scale=220.0)
    return m


# ==========================================================================
# Launch Pad — Stage 1: Empty ICBM Launch Complex (38 m gantry, 44 m masts)
# ==========================================================================
MOUNT_TOP = 360.0
GANTRY_TOP = 3850.0


def _launch_table(m):
    """Elevated reinforced concrete launch pedestal (Z=26..360 cm) + flame trench to +Y."""
    # Sloped trapezoidal concrete launch table (12 m base -> 9.6 m top)
    table = [
        (-620, -620, 26), (620, -620, 26), (620, 620, 26), (-620, 620, 26),
        (-480, -480, MOUNT_TOP), (480, -480, MOUNT_TOP),
        (480, 480, MOUNT_TOP), (-480, 480, MOUNT_TOP),
    ]
    m.hexa(CONCRETE, table, uv_scale=300.0)
    # Heavy steel launch deck ring & central exhaust aperture
    m.cyl(STEEL, r=360, z0=MOUNT_TOP - 8, z1=MOUNT_TOP + 22, cx=0, cy=0, segs=32)
    m.cyl(BLACK, r=210, z0=MOUNT_TOP + 18, z1=MOUNT_TOP + 26, cx=0, cy=0, segs=24)

    # Deep flame trench channel exiting toward rear (+Y) into the angled blast deflector
    for sx in (-1, 1):
        m.box(CONCRETE, sx * 290, sx * 520, 460, 1520, 26, 340, uv_scale=250.0)
    m.box(BLACK, -290, 290, 460, 1520, 26, 75, uv_scale=200.0)

    # Buttressed, angled concrete flame deflector wall at rear (+Y = 1750..1950)
    # (Sloped ramp face deflects exhaust upward — NOT a flat billboard on the front!)
    defl = [
        (-950, 1500, 26), (950, 1500, 26), (950, 1820, 26), (-950, 1820, 26),
        (-950, 1680, 740), (950, 1680, 740), (950, 1820, 740), (-950, 1820, 740),
    ]
    m.hexa(CONCRETE, defl, uv_scale=300.0)
    # Heavy rear concrete buttresses supporting the deflector wall
    for bx in (-750, -250, 250, 750):
        m.box(CONCRETE, bx - 55, bx + 55, 1800, 1920, 26, 680, uv_scale=200.0)
    # Scorched black steel blast plate on the deflector ramp
    m.box(BLACK, -340, 340, 1520, 1680, 30, 520, uv_scale=200.0)

    # 4 bold articulated hold-down clamp arms on the launch ring (0, 90, 180, 270 deg)
    for k in range(4):
        ang = TAU * k / 4
        ca, sa = math.cos(ang), math.sin(ang)
        cx, cy = 275 * ca, 275 * sa
        m.box(STEEL, cx - 65, cx + 65, cy - 65, cy + 65, MOUNT_TOP + 18, MOUNT_TOP + 210, uv_scale=90.0)
        # Yellow articulated clamp arm reaching inward to grip the missile skirt
        jx, jy = 195 * ca, 195 * sa
        m.member(YELLOW, (cx, cy, MOUNT_TOP + 185), (jx, jy, MOUNT_TOP + 260), t=58.0)
        m.box(YELLOW, jx - 36, jx + 36, jy - 36, jy + 36, MOUNT_TOP + 225, MOUNT_TOP + 295, uv_scale=80.0)

    # 4 water deluge spray risers PROPERLY positioned at the 4 corners of the launch table!
    for k in range(4):
        ang = TAU * k / 4 + math.pi / 4
        dx, dy = 430 * math.cos(ang), 430 * math.sin(ang)
        m.cyl(RUST, r=36, z0=MOUNT_TOP, z1=MOUNT_TOP + 420, cx=dx, cy=dy, segs=12)
        m.cyl(STEEL, r=52, z0=MOUNT_TOP, z1=MOUNT_TOP + 35, cx=dx, cy=dy, segs=12)
        # Angled spray manifold nozzle aimed at the launch ring
        m.member(RUST, (dx, dy, MOUNT_TOP + 400), (dx * 0.58, dy * 0.58, MOUNT_TOP + 220), t=34.0)

    # Access stairs climbing the -Y front-right face of the launch table (16 gentler risers)
    for step_i in range(16):
        sz = 26.0 + step_i * ((MOUNT_TOP - 26.0) / 16.0)
        sy = -1140.0 + step_i * 40.0
        m.box(STEEL, 240, 440, sy, sy + 44, sz, sz + 22, uv_scale=80.0)
    # Handrails & stringers on stairs
    for rx in (240, 440):
        m.member(STEEL, (rx, -1140, 32), (rx, -500, MOUNT_TOP - 10), t=26.0)
        m.member(YELLOW, (rx, -1140, 125), (rx, -500, MOUNT_TOP + 105), t=16.0)


def _service_gantry(m, engaged=False):
    """38.5 m engineered service gantry offset at X = -920 (clears missile cleanly).

    Features: concrete foundation piers, tapered lower flare, heavy corner chords,
    3-sided X-bracing, enclosed elevator core, 4 railed work platforms, hammerhead
    crane, and 3 umbilical swing arms.
    """
    cx = -920.0
    half_base = 440.0
    half_top = 340.0
    z0 = 26.0
    z_flare = 750.0
    z1 = GANTRY_TOP

    # 4 heavy concrete foundation piers
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = cx + sx * half_base, sy * half_base
            m.box(CONCRETE, px - 85, px + 85, py - 85, py + 85, z0, z0 + 110, uv_scale=150.0)

    # Tapered lower flare (z0+110 -> z_flare)
    base_legs = [(cx - half_base, -half_base), (cx + half_base, -half_base),
                 (cx + half_base, half_base), (cx - half_base, half_base)]
    main_legs = [(cx - half_top, -half_top), (cx + half_top, -half_top),
                 (cx + half_top, half_top), (cx - half_top, half_top)]
    for i in range(4):
        m.member(STEEL, (base_legs[i][0], base_legs[i][1], z0 + 110),
                 (main_legs[i][0], main_legs[i][1], z_flare), t=68.0)
        j = (i + 1) % 4
        if i != 1:  # +X vehicle-facing side stays open
            m.member(STEEL, (base_legs[i][0], base_legs[i][1], z0 + 110),
                     (main_legs[j][0], main_legs[j][1], z_flare), t=36.0)
            m.member(STEEL, (base_legs[j][0], base_legs[j][1], z0 + 110),
                     (main_legs[i][0], main_legs[i][1], z_flare), t=36.0)

    # Main 4-leg vertical truss tower (z_flare -> z1)
    for lx, ly in main_legs:
        m.box(STEEL, lx - 34, lx + 34, ly - 34, ly + 34, z_flare, z1, uv_scale=160.0)

    bays = 9
    step = (z1 - z_flare) / bays
    for b in range(bays + 1):
        z = z_flare + b * step
        for i in range(4):
            j = (i + 1) % 4
            m.member(STEEL, (main_legs[i][0], main_legs[i][1], z),
                     (main_legs[j][0], main_legs[j][1], z), t=38.0)
        if b < bays:
            for i in range(4):
                if i == 1:  # +X face open toward missile
                    continue
                j = (i + 1) % 4
                m.member(STEEL, (main_legs[i][0], main_legs[i][1], z),
                         (main_legs[j][0], main_legs[j][1], z + step), t=28.0)
                m.member(STEEL, (main_legs[j][0], main_legs[j][1], z),
                         (main_legs[i][0], main_legs[i][1], z + step), t=28.0)

    # Enclosed personnel elevator core running up the rear (-X) face
    m.box(WHITE, cx - half_top - 150, cx - half_top + 20, -140, 140, z0 + 110, z1 - 120, uv_scale=220.0)
    m.box(STEEL, cx - half_top - 158, cx - half_top + 24, -148, 148, z1 - 120, z1 + 30, uv_scale=150.0)

    # 4 cantilevered work platforms with yellow safety railings
    plat_zs = (1150.0, 1950.0, 2750.0, 3500.0)
    for pz in plat_zs:
        m.box(STEEL, cx - half_top, cx + half_top + 210, -half_top - 20, half_top + 20,
              pz - 28, pz, uv_scale=180.0)
        # Yellow safety railings on all sides
        for yy in (-half_top - 15, half_top + 15):
            m.box(YELLOW, cx - half_top, cx + half_top + 210, yy - 8, yy + 8, pz + 95, pz + 112, uv_scale=100.0)
        m.box(YELLOW, cx + half_top + 198, cx + half_top + 212, -half_top - 15, half_top + 15,
              pz + 95, pz + 112, uv_scale=100.0)

    # Top machinery house + balanced hammerhead service crane
    m.box(WHITE, cx - 320, cx + 320, -280, 280, z1, z1 + 260, uv_scale=220.0)
    m.box(STEEL, cx - 340, cx + 340, -300, 300, z1 + 260, z1 + 300, uv_scale=180.0)
    # Crane boom reaching over the missile axis (0, 0) + counter-boom
    m.box(YELLOW, cx - 720, 180, -65, 65, z1 + 260, z1 + 380, uv_scale=180.0)
    m.box(CONCRETE, cx - 740, cx - 500, -145, 145, z1 + 140, z1 + 380, uv_scale=150.0)
    # Diagonal crane stay struts from machinery roof
    m.member(STEEL, (cx, 0, z1 + 540), (140, 0, z1 + 380), t=24.0)
    m.member(STEEL, (cx, 0, z1 + 540), (cx - 640, 0, z1 + 380), t=24.0)
    m.box(STEEL, cx - 45, cx + 45, -45, 45, z1 + 300, z1 + 560, uv_scale=100.0)
    # Hoist block hanging over launch axis
    m.member(STEEL, (0, 0, z1 + 260), (0, 0, z1 + 40), t=16.0)
    m.box(YELLOW, -45, 45, -45, 45, z1 - 20, z1 + 45, uv_scale=80.0)

    # 3 articulated umbilical swing arms (reaching to missile skin if engaged, else retracted)
    arm_zs = (1580.0, 2450.0, 3100.0)
    x_start = cx + half_top
    x_end = -152.0 if engaged else -360.0
    for az in arm_zs:
        # Twin truss boom rails
        m.box(STEEL, x_start - 30, x_end, -78, -42, az, az + 85, uv_scale=120.0)
        m.box(STEEL, x_start - 30, x_end, 42, 78, az, az + 85, uv_scale=120.0)
        m.box(STEEL, x_start - 30, x_end, -78, 78, az, az + 22, uv_scale=120.0)
        # Yellow umbilical coupling head
        m.box(YELLOW, x_end - 25, x_end + 35, -95, 95, az - 18, az + 105, uv_scale=80.0)
        if engaged:
            # Flexible propellant/avionics hoses curving into the missile collar
            m.member(COURSE, (x_end + 15, -35, az + 65), (-142, -20, az + 20), t=24.0)
            m.member(COURSE, (x_end + 15, 35, az + 65), (-142, 20, az + 20), t=24.0)


def _propellant_farm(m):
    """Bermed propellant tank farm at (+1220, +620) with concrete saddles, LOX sphere & pipe bridge."""
    fx, fy = 1220.0, 620.0
    z0 = 26.0
    # Concrete containment basin with raised perimeter berm walls
    m.box(CONCRETE, fx - 640, fx + 640, fy - 760, fy + 760, z0, z0 + 24, uv_scale=300.0)
    for sx in (-1, 1):
        m.box(CONCRETE, fx + sx * 615 - 25, fx + sx * 615 + 25, fy - 760, fy + 760, z0, z0 + 135, uv_scale=200.0)
    for sy in (-1, 1):
        m.box(CONCRETE, fx - 640, fx + 640, fy + sy * 735 - 25, fy + sy * 735 + 25, z0, z0 + 135, uv_scale=200.0)

    # 2 horizontal cylindrical propellant tanks on concrete saddles
    for ty in (fy - 360, fy + 80):
        m.tank_horiz(WHITE, fx - 40, ty, z0 + 260, r=165, length=740, axis='x', segs=22, band_mat=YELLOW)
        for sx in (-280, 200):
            m.box(CONCRETE, fx + sx - 35, fx + sx + 35, ty - 145, ty + 145, z0 + 24, z0 + 140, uv_scale=120.0)

    # 1 cryogenic LOX sphere at (fx + 50, fy + 500) on 6 braced steel legs
    sx_c, sy_c, sz_c = fx + 50, fy + 480, z0 + 420
    m.sphere(WHITE, sx_c, sy_c, sz_c, r=210, segs=22, rings=10)
    for k in range(6):
        a = TAU * k / 6
        m.member(STEEL, (sx_c + 160 * math.cos(a), sy_c + 160 * math.sin(a), z0 + 24),
                 (sx_c + 200 * math.cos(a), sy_c + 200 * math.sin(a), sz_c), t=24.0)

    # Overhead steel pipe rack connecting the tank farm straight to the launch table!
    m.box(RUST, 450, fx - 40, fy - 375, fy - 345, z0 + 360, z0 + 390, uv_scale=100.0)
    m.box(WHITE, 450, fx - 40, fy - 335, fy - 305, z0 + 360, z0 + 390, uv_scale=100.0)
    # Turn pipes toward the launch table at X = 480
    m.box(RUST, 450, 480, 0, fy - 345, z0 + 360, z0 + 390, uv_scale=100.0)
    m.box(WHITE, 490, 520, 0, fy - 305, z0 + 360, z0 + 390, uv_scale=100.0)
    # Pipe-rack steel T-supports along both X and Y runs
    for px in (660, 960):
        m.box(STEEL, px - 18, px + 18, fy - 390, fy - 290, z0, z0 + 360, uv_scale=100.0)
    for py in (140, 260):
        m.box(STEEL, 440, 530, py - 18, py + 18, z0, z0 + 360, uv_scale=100.0)


def _control_bunker(m, cx=-1400.0, cy=1200.0, z0=26.0):
    """Sloped-wall reinforced concrete blockhouse with recessed blast door, slit window, radar."""
    bunk = [
        (cx - 420, cy - 320, z0), (cx + 420, cy - 320, z0),
        (cx + 420, cy + 320, z0), (cx - 420, cy + 320, z0),
        (cx - 350, cy - 260, z0 + 360), (cx + 350, cy - 260, z0 + 360),
        (cx + 350, cy + 260, z0 + 360), (cx - 350, cy + 260, z0 + 360),
    ]
    m.hexa(CONCRETE, bunk, uv_scale=250.0)
    # Thick roof parapet slab
    m.box(CONCRETE, cx - 370, cx + 370, cy - 280, cy + 280, z0 + 360, z0 + 405, uv_scale=200.0)
    # Armored slit observation window facing the launch pad (-Y/+X)
    m.box(STEEL, cx - 220, cx + 220, cy - 312, cy - 255, z0 + 210, z0 + 305, uv_scale=100.0)
    m.box(GLASS, cx - 205, cx + 205, cy - 318, cy - 260, z0 + 225, z0 + 290, uv_scale=100.0)
    # Blast door on +X side
    m.box(STEEL, cx + 345, cx + 415, cy - 95, cy + 95, z0, z0 + 230, uv_scale=100.0)
    m.box(YELLOW, cx + 350, cx + 420, cy - 102, cy + 102, z0 + 225, z0 + 250, uv_scale=80.0)
    # Rooftop telemetry radar mast & dish
    m.cyl(STEEL, r=32, z0=z0 + 405, z1=z0 + 720, cx=cx - 120, cy=cy + 40, segs=12)
    m.cyl(WHITE, r=0, z0=z0 + 710, z1=z0 + 810, cx=cx - 120, cy=cy + 40, segs=18, r0=25, r1=145)
    # Roof HVAC exhaust box
    m.box(STEEL, cx + 80, cx + 260, cy - 100, cy + 120, z0 + 405, z0 + 500, uv_scale=120.0)


def _lightning_mast(m, cx, cy, z0=26.0, z1=4350.0):
    """Tapered 4-leg steel lightning protection mast on a concrete pier."""
    m.box(CONCRETE, cx - 120, cx + 120, cy - 120, cy + 120, z0, z0 + 90, uv_scale=150.0)
    bays = 10
    hb, ht = 85.0, 28.0
    step = (z1 - (z0 + 90)) / bays
    for b in range(bays):
        t0 = b / bays
        t1 = (b + 1) / bays
        h0 = hb + (ht - hb) * t0
        h1 = hb + (ht - hb) * t1
        zb0 = z0 + 90 + b * step
        zb1 = zb0 + step
        p0s = [(cx - h0, cy - h0, zb0), (cx + h0, cy - h0, zb0),
               (cx + h0, cy + h0, zb0), (cx - h0, cy + h0, zb0)]
        p1s = [(cx - h1, cy - h1, zb1), (cx + h1, cy - h1, zb1),
               (cx + h1, cy + h1, zb1), (cx - h1, cy + h1, zb1)]
        for i in range(4):
            j = (i + 1) % 4
            m.member(RUST, p0s[i], p1s[i], t=26.0)
            m.member(RUST, p0s[i], p0s[j], t=18.0)
            m.member(RUST, p0s[i], p1s[j], t=15.0)
    # Lightning rod finial at apex
    m.cyl(STEEL, r=0, z0=z1, z1=z1 + 220, cx=cx, cy=cy, segs=10, r0=22, r1=4)


def _floodlight_tower(m, cx, cy, z0=26.0, h=1450.0):
    """Steel floodlight pole PROPERLY centered at (cx, cy) with cross-arm & light heads."""
    m.box(CONCRETE, cx - 65, cx + 65, cy - 65, cy + 65, z0, z0 + 60, uv_scale=100.0)
    m.cyl(STEEL, r=0, z0=z0 + 60, z1=z0 + h, cx=cx, cy=cy, segs=12, r0=38, r1=20)
    # Cross-arm + twin floodlight housings with glass lenses
    m.box(STEEL, cx - 130, cx + 130, cy - 22, cy + 22, z0 + h - 18, z0 + h + 18, uv_scale=80.0)
    for dx in (-80, 80):
        m.box(STEEL, cx + dx - 38, cx + dx + 38, cy - 30, cy + 30, z0 + h + 18, z0 + h + 75, uv_scale=60.0)
        m.box(GLASS, cx + dx - 32, cx + dx + 32, cy - 34, cy + 34, z0 + h + 24, z0 + h + 68, uv_scale=60.0)


def build_pad_t1(engaged=False):
    m = Mesh()
    _apron_with_curb(m, mat=CONCRETE, thick=26.0)
    _security_fence(m, PAD - 80, z=26.0, gate_half_w=620.0)
    _hazard_ring(m, 0.0, 0.0, 960.0, 75.0, 28.0)
    _launch_table(m)
    _service_gantry(m, engaged=engaged)
    _propellant_farm(m)
    _control_bunker(m)

    # 4 perimeter lightning protection masts with clean catenary wires between tops
    mast_coords = [(-1620, -1580), (1620, -1580), (1620, 1620), (-1620, 1620)]
    for mx, my in mast_coords:
        _lightning_mast(m, mx, my, z0=26.0, z1=4350.0)
    for i in range(4):
        x0, y0 = mast_coords[i]
        x1, y1 = mast_coords[(i + 1) % 4]
        m.member(STEEL, (x0, y0, 4340.0), (x1, y1, 4340.0), t=16.0)

    # 4 floodlight towers inset from corners (properly grounded at cx, cy!)
    for fx, fy in ((-1520, -1480), (1520, -1480), (1520, 1480), (-1520, 1480)):
        _floodlight_tower(m, fx, fy, z0=26.0, h=1350.0)

    # Small guardhouse beside the -Y entrance gate
    m.box(WHITE, 680, 1020, -1860, -1580, 26, 300, uv_scale=200.0)
    m.box(STEEL, 655, 1045, -1885, -1555, 300, 328, uv_scale=180.0)
    m.box(GLASS, 720, 980, -1866, -1845, 145, 245, uv_scale=80.0)
    return m


def build_pad_t2():
    m = build_pad_t1(engaged=True)
    # Full 34.0 m vertical ICBM standing on the elevated launch ring (Z = 380..3780 cm)
    build_missile_vertical(m, z0=MOUNT_TOP + 20.0, scale=1.0, segs=32)
    return m


# ==========================================================================
# Missile Assembly Plant — Stage 0: Construction Site
# ==========================================================================
def build_factory_site():
    m = Mesh()
    _apron_with_curb(m, mat=GRAVEL, thick=24.0)
    m.box(CONCRETE, -660, 660, -PAD, -900, 24.0, 30.0, uv_scale=300.0)
    _security_fence(m, PAD - 80, z=24.0, gate_half_w=620.0)

    # Poured concrete assembly-hall floor slab (30 m x 16 m)
    m.box(CONCRETE, -1520, 1520, -100, 1520, 24, 58, uv_scale=350.0)

    # Half-erected steel portal frame (6 pairs of heavy steel I-beam columns + roof trusses)
    eave = 1080.0
    ridge = 1380.0
    col_xs = [-1450, -870, -290, 290, 870, 1450]
    for cx in col_xs:
        for cy in (-40, 1460):
            # Concrete pier + vertical steel column
            m.box(CONCRETE, cx - 55, cx + 55, cy - 55, cy + 55, 58, 125, uv_scale=120.0)
            m.box(STEEL, cx - 26, cx + 26, cy - 26, cy + 26, 125, eave, uv_scale=150.0)
        # Pitched roof truss spanning Y = -40..1460
        m.member(STEEL, (cx, -40, eave), (cx, 710, ridge), t=36.0)
        m.member(STEEL, (cx, 1460, eave), (cx, 710, ridge), t=36.0)
        m.member(STEEL, (cx, -40, eave - 40), (cx, 1460, eave - 40), t=28.0)
        m.member(STEEL, (cx, 710, eave - 40), (cx, 710, ridge), t=26.0)
        for ty in (240, 1180):
            m.member(STEEL, (cx, ty, eave - 40), (cx, ty, eave + (ridge - eave) * 0.4), t=22.0)

    # Longitudinal eave beams & ridge purlin
    for cy in (-40, 1460):
        m.member(STEEL, (-1450, cy, eave), (1450, cy, eave), t=32.0)
    m.member(STEEL, (-1450, 710, ridge), (1450, 710, ridge), t=32.0)

    # Partial corrugated wall cladding installed on rear + east bay (shows active progress!)
    m.box(WHITE, 290, 1450, 1445, 1485, 58, eave, uv_scale=300.0)
    m.box(WHITE, 1435, 1475, -40, 1460, 58, eave, uv_scale=300.0)

    # Erection tower crane beside the steel frame
    _tower_crane(m, cx=-1420.0, cy=-820.0, z0=24.0, mast_h=1850.0, jib_angle_deg=35.0)

    # Site office trailer + 2 containers + material stacks
    _site_trailer(m, x0=800.0, y0=-1520.0, z0=24.0, w=800.0, d=340.0, h=300.0)
    _shipping_container(m, x0=-1720.0, y0=-1580.0, z0=24.0, mat=RUST, axis='x')
    for i in range(4):
        by = -1020.0 + i * 95.0
        m.box(RUST, 720, 1580, by, by + 46, 42, 98, uv_scale=150.0)
    return m


# ==========================================================================
# Uranium chain props (drums, trefoil placards, enriched-uranium cask)
# ==========================================================================
def _plane_pt(o, u, v, n, a, b, d):
    return (o[0] + u[0] * a + v[0] * b + n[0] * d,
            o[1] + u[1] * a + v[1] * b + n[1] * d,
            o[2] + u[2] * a + v[2] * b + n[2] * d)


def _plate(m, mat, o, u, v, n, a0, a1, b0, b1, d0, d1, uv_scale=60.0):
    c = [_plane_pt(o, u, v, n, a, b, d) for d in (d0, d1)
         for (a, b) in ((a0, b0), (a1, b0), (a1, b1), (a0, b1))]
    m.hexa(mat, c, uv_scale)


def _trefoil(m, o, u, v, n, s, d0=0.0):
    """Radiation trefoil placard: orange backing square + charcoal disc + 3 blades.

    o = centre on the host surface, u/v = in-plane right/up, n = outward normal, s = half-size.
    """
    _plate(m, YELLOW, o, u, v, n, -s, s, -s, s, d0, d0 + 3.0)

    def sector(r0, r1, t0, t1, steps):
        for k in range(steps):
            a0 = t0 + (t1 - t0) * k / steps
            a1 = t0 + (t1 - t0) * (k + 1) / steps
            q = [(r0 * math.cos(a0), r0 * math.sin(a0)), (r1 * math.cos(a0), r1 * math.sin(a0)),
                 (r1 * math.cos(a1), r1 * math.sin(a1)), (r0 * math.cos(a1), r0 * math.sin(a1))]
            c = [_plane_pt(o, u, v, n, a, b, d) for d in (d0 + 3.0, d0 + 5.0) for (a, b) in q]
            m.hexa(BLACK, c, uv_scale=40.0)

    sector(0.5, 0.18 * s, 0.0, TAU, 12)
    for centre in (90.0, 210.0, 330.0):
        c = math.radians(centre)
        sector(0.27 * s, 0.90 * s, c - math.radians(30.0), c + math.radians(30.0), 5)


def _drum(m, cx, cy, z0, r=28.5, h=88.0, mat=YELLOW, segs=16):
    """Steel 200 L drum: chimes, two rolling hoops, recessed lid with bungs."""
    prof = [(r - 1.5, z0, STEEL), (r, z0 + 1.5, STEEL), (r, z0 + 4.0, mat)]
    for f in (0.33, 0.66):
        zc = z0 + h * f
        prof += [(r, zc - 2.0, BLACK), (r + 1.8, zc - 2.0, BLACK),
                 (r + 1.8, zc + 2.0, mat), (r, zc + 2.0, mat)]
    prof += [(r, z0 + h - 4.0, STEEL), (r + 0.8, z0 + h - 4.0, STEEL), (r + 0.8, z0 + h, STEEL),
             (r - 2.5, z0 + h, mat), (r - 2.5, z0 + h - 1.5, mat)]
    m.lathe(prof, cx=cx, cy=cy, segs=segs, axis='z', smooth=False)
    for bx, by in ((cx + r * 0.5, cy), (cx - r * 0.55, cy + r * 0.2)):
        m.cyl(STEEL, r=3.2, z0=z0 + h - 1.5, z1=z0 + h + 0.8, cx=bx, cy=by, segs=8)


def _drum_pallet(m, cx, cy, z0, placards=True):
    """4 strapped ore drums on a 120 x 120 cm timber pallet (top deck at z0 + 12.5)."""
    for sx in (-52.0, 0.0, 52.0):
        m.box(RUST, cx + sx - 5, cx + sx + 5, cy - 60, cy + 60, z0, z0 + 10, uv_scale=60.0)
    for i in range(7):
        by = cy - 51.5 + i * 17.17
        m.box(RUST, cx - 60, cx + 60, by - 7, by + 7, z0 + 10, z0 + 12.5, uv_scale=60.0)
    zd = z0 + 12.5
    for sx in (-30.0, 30.0):
        for sy in (-30.0, 30.0):
            _drum(m, cx + sx, cy + sy, zd)
    for zs in (zd + 28.0, zd + 70.0):
        for sy in (-1, 1):
            m.box(BLACK, cx - 60.5, cx + 60.5, cy + sy * 60.5 - 0.6, cy + sy * 60.5 + 0.6, zs - 1.75, zs + 1.75, uv_scale=40.0)
        for sx in (-1, 1):
            m.box(BLACK, cx + sx * 60.5 - 0.6, cx + sx * 60.5 + 0.6, cy - 60.5, cy + 60.5, zs - 1.75, zs + 1.75, uv_scale=40.0)
    if placards:
        for sy in (-1, 1):
            _trefoil(m, (cx, cy + sy * 61.1, zd + 52.0), (1, 0, 0), (0, 0, 1), (0, sy, 0), 14.0)


def build_uranium_ore():
    """SM_AMC_UraniumOreDrums - UraniumOre cargo (pallet of 4 yellowcake drums, ~1.2 x 1.3 x 1.0 m)."""
    m = Mesh()
    _drum_pallet(m, 0.0, 0.0, 0.0)
    return m


def _uranium_cask_local(m):
    """SM_AMC_UraniumCask - EnrichedUranium cargo.

    Horizontal finned transport cask (O1.6 m over fins, 3.6 m body) with orange impact
    limiters, lifting trunnions and a valve guard, strapped on a steel skid.
    ~5.5 x 1.9 x 2.2 m, ~12 t.
    """
    cz = 120.0   # cask axis height
    BL = 180.0   # body half-length
    LL = 70.0    # impact limiter length
    SK = 260.0   # skid half-length
    # ---- steel skid ----
    for sy in (-1, 1):
        y0, y1 = sorted((sy * 62.0, sy * 78.0))
        m.box(STEEL, -SK, SK, y0, y1, 0, 4, uv_scale=80.0)
        m.box(STEEL, -SK, SK, sy * 70 - 3, sy * 70 + 3, 4, 18, uv_scale=80.0)
        m.box(STEEL, -SK, SK, y0, y1, 18, 22, uv_scale=80.0)
        for lx in (-SK + 15, 0.0, SK - 15):  # lashing lugs
            m.box(YELLOW, lx - 8, lx + 8, sy * 78.0, sy * 86.0, 4, 18, uv_scale=40.0)
        for px in (-60.0, 60.0):
            _trefoil(m, (px, sy * 78.0, 11.0), (1, 0, 0), (0, 0, 1), (0, sy, 0), 10.0)
    for xm in (-SK + 30, -45.0, 45.0, SK - 30):
        m.box(STEEL, xm - 6, xm + 6, -62, 62, 6, 20, uv_scale=60.0)
    # ---- cask body with cooling fins + impact limiters ----
    e0, e1 = BL + 2.0, BL + LL
    prof = [(60.0, -e1, YELLOW), (88.0, -e1, YELLOW), (95.0, -e1 + 7, YELLOW),
            (95.0, -e0 - 8, YELLOW), (88.0, -e0, YELLOW), (70.0, -e0, STEEL)]
    fins = [fx for fx in range(-168, 169, 14) if not (106 <= abs(fx) <= 164)]
    for fx in fins:
        prof += [(70.0, fx - 1.5, STEEL), (80.0, fx - 1.5, STEEL), (80.0, fx + 1.5, STEEL), (70.0, fx + 1.5, STEEL)]
    prof += [(70.0, e0, YELLOW), (88.0, e0, YELLOW), (95.0, e0 + 8, YELLOW),
             (95.0, e1 - 7, YELLOW), (88.0, e1, YELLOW), (60.0, e1, YELLOW)]
    m.lathe(prof, cx=0.0, cy=cz, segs=28, axis='x', smooth=False)
    # Bolt circle on both limiter faces
    for side in (-1, 1):
        for k in range(12):
            a = TAU * k / 12
            bx = side * (e1 + 1.0)
            m.box(STEEL, bx - 2, bx + 2, 78 * math.cos(a) - 3, 78 * math.cos(a) + 3,
                  cz + 78 * math.sin(a) - 3, cz + 78 * math.sin(a) + 3, uv_scale=20.0)
    # Valve guard on the +X end, trefoil on the -X end
    m.box(STEEL, e1, e1 + 22, -32, 32, cz - 18, cz + 18, uv_scale=40.0)
    m.box(BLACK, e1 + 22, e1 + 26, -24, 24, cz - 12, cz + 12, uv_scale=40.0)
    _trefoil(m, (-e1, 0.0, cz), (0, -1, 0), (0, 0, 1), (-1, 0, 0), 42.0)
    # ---- saddles (in the unfinned bands) ----
    for bx in (-120.0, 120.0):
        for sy in (-1, 1):
            m.hexa(STEEL, [(bx - 12, sy * 75, 22), (bx + 12, sy * 75, 22),
                           (bx + 12, sy * 30, 22), (bx - 12, sy * 30, 22),
                           (bx - 12, sy * 66, 97), (bx + 12, sy * 66, 97),
                           (bx + 12, sy * 30, 57), (bx - 12, sy * 30, 57)], uv_scale=60.0)
        m.box(BLACK, bx - 12, bx + 12, -30, 30, 22, 52, uv_scale=40.0)
    # ---- lifting trunnions (in the unfinned bands) ----
    for tx in (-150.0, 150.0):
        for sy in (-1, 1):
            m.member(STEEL, (tx, sy * 68.0, cz), (tx, sy * 100.0, cz), t=26.0, uv_scale=40.0)
            m.member(YELLOW, (tx, sy * 100.0, cz), (tx, sy * 106.0, cz), t=34.0, uv_scale=40.0)
    # ---- tie-down straps over the body ----
    for sx in (-63.0, 63.0):
        n = 14
        for k in range(n):
            a0, a1 = math.pi * k / n, math.pi * (k + 1) / n
            m.member(BLACK, (sx, 82 * math.cos(a0), cz + 82 * math.sin(a0)),
                     (sx, 82 * math.cos(a1), cz + 82 * math.sin(a1)), t=6.0, uv_scale=40.0)
        for sy in (-1, 1):
            m.member(BLACK, (sx, sy * 82.0, cz), (sx, sy * 72.0, 22.0), t=6.0, uv_scale=40.0)


def _merge_offset(dst, src, ox, oy, oz):
    for mat, tris in src.tris.items():
        for a, b, c in tris:
            pts = [src.verts[i[0] - 1] for i in (a, b, c)]
            nrm = [src.normals[i[2] - 1] for i in (a, b, c)]
            uvs = [src.uvs[i[1] - 1] for i in (a, b, c)]
            dst.tri(mat, *[(p[0] + ox, p[1] + oy, p[2] + oz) for p in pts], uvs=tuple(uvs), norms=nrm)


def _uranium_cask(m, ox=0.0, oy=0.0, oz=0.0):
    sub = Mesh()
    _uranium_cask_local(sub)
    _merge_offset(m, sub, ox, oy, oz)


def build_uranium_cask():
    """SM_AMC_UraniumCask - EnrichedUranium cargo (finned transport cask on a skid, ~5.4 x 2.1 x 2.15 m)."""
    m = Mesh()
    _uranium_cask_local(m)
    return m


def _centrifuge_hall(m, x0, x1, y0, y1, z0, h):
    """Windowless reinforced-concrete cascade hall: solid block, pilasters, coping, parapet."""
    m.box(CONCRETE, x0, x1, y0, y1, z0, h, uv_scale=350.0)
    m.box(GRAVEL, x0 - 12, x1 + 12, y0 - 12, y1 + 12, z0, z0 + 90, uv_scale=200.0)
    m.box(STEEL, x0 - 10, x1 + 10, y0 - 10, y1 + 10, h - 40, h, uv_scale=200.0)
    for px in [x0 + 40 + i * (x1 - x0 - 80) / max(1, round((x1 - x0) / 360.0)) for i in range(int(max(1, round((x1 - x0) / 360.0))) + 1)]:
        m.box(CONCRETE, px - 25, px + 25, y0 - 22, y0, z0 + 90, h - 40, uv_scale=200.0)
    # Parapet ring
    t = 25.0
    m.box(STEEL, x0, x1, y0, y0 + t, h, h + 60, uv_scale=200.0)
    m.box(STEEL, x0, x1, y1 - t, y1, h, h + 60, uv_scale=200.0)
    m.box(STEEL, x0, x0 + t, y0, y1, h, h + 60, uv_scale=200.0)
    m.box(STEEL, x1 - t, x1, y0, y1, h, h + 60, uv_scale=200.0)


def _louver(m, x0, x1, y_face, z0, z1, n=-1):
    """Charcoal louvre panel with steel slats on a wall facing n*Y."""
    m.box(BLACK, x0, x1, y_face + n * 3, y_face, z0, z1, uv_scale=60.0)
    z = z0 + 12
    while z < z1 - 8:
        m.box(STEEL, x0, x1, y_face + n * 7, y_face, z, z + 6, uv_scale=40.0)
        z += 22


def _substation(m, x0, y0, z0=26.0):
    """Centrifuge power: 2 oil transformers with radiators + porcelain bushings on a pad."""
    m.box(CONCRETE, x0, x0 + 560, y0, y0 + 420, z0, z0 + 20, uv_scale=200.0)
    for tx in (x0 + 60, x0 + 320):
        m.box(STEEL, tx, tx + 200, y0 + 80, y0 + 300, z0 + 20, z0 + 270, uv_scale=100.0)
        for fy in range(int(y0 + 95), int(y0 + 290), 24):
            for side in (-1, 1):
                xf = tx - 22 if side < 0 else tx + 200
                m.box(BLACK, xf, xf + 22, fy, fy + 8, z0 + 50, z0 + 240, uv_scale=40.0)
        for k in range(3):
            m.cyl(WHITE, r=8, z0=z0 + 270, z1=z0 + 340, cx=tx + 50 + k * 50, cy=y0 + 190, segs=10)
    for bx, by in ((x0 + 20, y0 - 30), (x0 + 540, y0 - 30)):
        m.cyl(YELLOW, r=18, z0=z0, z1=z0 + 110, cx=bx, cy=by, segs=10)


# ==========================================================================
# Missile Assembly Plant — Stage 1 & Stage 2
# ==========================================================================
def _thick_gable_roof(m, mat, x0, x1, y0, y1, z_eave, rise, thick=38.0, overhang=75.0,
                      fascia_mat=STEEL, clerestory=True, overhang_x0=None):
    """Properly joined, thick gable roof with fascia beams, gable-end walls, and optional monitor."""
    ym = (y0 + y1) / 2.0
    ov0 = overhang if overhang_x0 is None else overhang_x0
    xa, xb = x0 - ov0, x1 + overhang
    ya, yb = y0 - overhang, y1 + overhang

    # Two thick sloped roof slabs (8-corner hexahedra -> watertight, zero paper-thin edges!)
    for (p_low_y, p_hi_y) in ((ya, ym), (yb, ym)):
        c = [
            (xa, p_low_y, z_eave), (xb, p_low_y, z_eave),
            (xb, p_hi_y, z_eave + rise), (xa, p_hi_y, z_eave + rise),
            (xa, p_low_y, z_eave + thick), (xb, p_low_y, z_eave + thick),
            (xb, p_hi_y, z_eave + rise + thick), (xa, p_hi_y, z_eave + rise + thick),
        ]
        m.hexa(mat, c, uv_scale=350.0)

    # Steel ridge cap & eave fascia trim
    m.box(fascia_mat, xa - 10, xb + 10, ym - 35, ym + 35,
          z_eave + rise + thick - 5, z_eave + rise + thick + 24, uv_scale=150.0)
    for ey in (ya, yb):
        m.box(fascia_mat, xa - 6, xb + 6, ey - 16, ey + 16,
              z_eave - 12, z_eave + thick + 8, uv_scale=150.0)

    # Solid gable-end triangles on x0 and x1 so the roof is completely enclosed
    for gx, dx in ((x0, 42.0), (x1 - 42.0, 42.0)):
        # Approximate triangle with narrow top ridge bar (6-face prism via hexa)
        g_pts = [
            (gx, y0, z_eave), (gx + dx, y0, z_eave),
            (gx + dx, y1, z_eave), (gx, y1, z_eave),
            (gx, ym - 12, z_eave + rise), (gx + dx, ym - 12, z_eave + rise),
            (gx + dx, ym + 12, z_eave + rise), (gx, ym + 12, z_eave + rise),
        ]
        m.hexa(mat, g_pts, uv_scale=300.0)

    # Optional industrial clerestory skylight monitor along the ridge
    if clerestory:
        mx0, mx1 = x0 + 260, x1 - 260
        my0, my1 = ym - 240, ym + 240
        mz0 = z_eave + rise * 0.72
        mz1 = z_eave + rise + 210.0
        m.box(STEEL, mx0, mx1, my0, my1, mz0, mz1, uv_scale=200.0)
        m.box(GLASS, mx0 + 40, mx1 - 40, my0 - 8, my1 + 8, mz0 + 60, mz1 - 35, uv_scale=120.0)
        m.box(STEEL, mx0 - 30, mx1 + 30, my0 - 35, my1 + 35, mz1, mz1 + 32, uv_scale=200.0)


def _industrial_hall(m, x0, x1, y0, y1, z0, eave, rise, door_w, door_h, wall=45.0, overhang_x0=None):
    """Detailed aerospace assembly hall with pilasters, ribbon windows, recessed hangar door, HVAC."""
    # Rear (+Y) and side walls
    m.box(WHITE, x0, x1, y1 - wall, y1, z0, eave, uv_scale=380.0)
    m.box(WHITE, x0, x0 + wall, y0, y1, z0, eave, uv_scale=380.0)
    m.box(WHITE, x1 - wall, x1, y0, y1, z0, eave, uv_scale=380.0)
    # Concrete wainscot plinth around base of building (real industrial weight!)
    m.box(CONCRETE, x0 - 14, x1 + 14, y1 - wall - 14, y1 + 14, z0, z0 + 180, uv_scale=250.0)
    m.box(CONCRETE, x0 - 14, x0 + wall + 14, y0 - 14, y1 + 14, z0, z0 + 180, uv_scale=250.0)
    m.box(CONCRETE, x1 - wall - 14, x1 + 14, y0 - 14, y1 + 14, z0, z0 + 180, uv_scale=250.0)

    # Front (-Y) hero facade with massive hangar door opening + lintel + hazard jambs
    xm = (x0 + x1) / 2.0
    m.box(WHITE, x0, xm - door_w / 2, y0, y0 + wall, z0, eave, uv_scale=380.0)
    m.box(WHITE, xm + door_w / 2, x1, y0, y0 + wall, z0, eave, uv_scale=380.0)
    m.box(WHITE, xm - door_w / 2, xm + door_w / 2, y0, y0 + wall, z0 + door_h, eave, uv_scale=380.0)
    # Front concrete wainscot flanking the door
    m.box(CONCRETE, x0 - 14, xm - door_w / 2 - 40, y0 - 14, y0 + wall + 14, z0, z0 + 180, uv_scale=250.0)
    m.box(CONCRETE, xm + door_w / 2 + 40, x1 + 14, y0 - 14, y0 + wall + 14, z0, z0 + 180, uv_scale=250.0)

    # Recessed partially-raised ribbed steel hangar door + dark interior depth backing
    m.box(BLACK, xm - door_w / 2, xm + door_w / 2, y0 + 28, y0 + 48, z0, z0 + door_h, uv_scale=200.0)
    m.box(STEEL, xm - door_w / 2 + 10, xm + door_w / 2 - 10, y0 + 12, y0 + 30,
          z0 + door_h * 0.58, z0 + door_h, uv_scale=160.0)
    # Heavy steel lintel & yellow/black hazard jambs
    m.box(STEEL, xm - door_w / 2 - 55, xm + door_w / 2 + 55, y0 - 28, y0 + wall + 20,
          z0 + door_h, z0 + door_h + 60, uv_scale=180.0)
    for sx in (-1, 1):
        jx = xm + sx * (door_w / 2 + 24)
        m.box(YELLOW, jx - 24, jx + 24, y0 - 28, y0 + wall + 20, z0, z0 + door_h + 60, uv_scale=120.0)
        # Steel protective bollards outside door jambs
        m.cyl(YELLOW, r=22, z0=z0, z1=z0 + 115, cx=jx + sx * 45, cy=y0 - 65, segs=10)

    # Clerestory ribbon windows on front & sides (with steel frames)
    wz0, wz1 = eave - 240, eave - 95
    for wx0, wx1 in ((x0 + 110, xm - door_w / 2 - 110), (xm + door_w / 2 + 110, x1 - 110)):
        if wx1 - wx0 > 180:
            m.box(STEEL, wx0 - 12, wx1 + 12, y0 - 14, y0 + 8, wz0 - 12, wz1 + 12, uv_scale=120.0)
            m.box(GLASS, wx0, wx1, y0 - 18, y0 + 4, wz0, wz1, uv_scale=120.0)

    # External structural steel pilasters along front & rear walls every ~5 m
    span = x1 - x0
    n_bay = max(2, int(round(span / 520.0)))
    for i in range(n_bay + 1):
        px = x0 + i * span / n_bay
        m.box(STEEL, px - 22, px + 22, y1 - 10, y1 + 36, z0, eave, uv_scale=180.0)
        if abs(px - xm) > door_w / 2 + 45:
            m.box(STEEL, px - 22, px + 22, y0 - 36, y0 + 10, z0, eave, uv_scale=180.0)

    # Personnel entrance door + steel canopy awning on front-right facade
    if x1 - (xm + door_w / 2) > 420:
        px = x1 - 280
        m.box(STEEL, px - 70, px + 70, y0 - 18, y0 + 10, z0, z0 + 235, uv_scale=80.0)
        m.box(COURSE, px - 58, px + 58, y0 - 22, y0 + 6, z0 + 8, z0 + 225, uv_scale=80.0)
        m.box(STEEL, px - 120, px + 120, y0 - 140, y0, z0 + 250, z0 + 275, uv_scale=100.0)

    _thick_gable_roof(m, WHITE, x0, x1, y0, y1, eave, rise, thick=38.0, overhang=75.0,
                      fascia_mat=STEEL, clerestory=True, overhang_x0=overhang_x0)


def _bridge_gantry_crane(m, x0=-1250.0, x1=1250.0, y0=-1050.0, y1=-480.0, z0=26.0, h=1280.0):
    """Heavy industrial A-frame overhead gantry crane spanning the loading apron."""
    ym = (y0 + y1) / 2.0
    for sx, x in ((-1, x0), (1, x1)):
        # Concrete rail footings
        m.box(CONCRETE, x - 90, x + 90, y0 - 80, y1 + 80, z0, z0 + 55, uv_scale=150.0)
        # A-frame legs sloping inward to bridge girder
        m.member(YELLOW, (x, y0, z0 + 55), (x, ym - 90, z0 + h), t=58.0)
        m.member(YELLOW, (x, y1, z0 + 55), (x, ym + 90, z0 + h), t=58.0)
        # Cross tie beam at mid-height
        m.member(YELLOW, (x, y0 + 70, z0 + h * 0.45), (x, y1 - 70, z0 + h * 0.45), t=36.0)
    # Twin box-girder bridge beams
    m.box(YELLOW, x0 - 140, x1 + 140, ym - 135, ym - 55, z0 + h - 30, z0 + h + 115, uv_scale=200.0)
    m.box(YELLOW, x0 - 140, x1 + 140, ym + 55, ym + 135, z0 + h - 30, z0 + h + 115, uv_scale=200.0)
    # Catwalk + handrail atop bridge
    m.box(STEEL, x0 - 120, x1 + 120, ym - 55, ym + 55, z0 + h + 100, z0 + h + 118, uv_scale=150.0)
    # Underslung hoist trolley + hook beam
    m.box(STEEL, -180, 180, ym - 150, ym + 150, z0 + h - 140, z0 + h - 25, uv_scale=100.0)
    m.member(STEEL, (-70, ym, z0 + h - 140), (-70, ym, z0 + h - 380), t=14.0)
    m.member(STEEL, (70, ym, z0 + h - 140), (70, ym, z0 + h - 380), t=14.0)
    m.box(BLACK, -120, 120, ym - 35, ym + 35, z0 + h - 420, z0 + h - 370, uv_scale=80.0)


def _storage_rack(m, cx, cy, z0, w=580.0, d=220.0, h=420.0, levels=3):
    for i in range(levels):
        z = z0 + 30 + i * ((h - 30) / levels)
        m.box(STEEL, cx - w / 2, cx + w / 2, cy - d / 2, cy + d / 2, z, z + 16, uv_scale=120.0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.box(YELLOW, cx + sx * w / 2 - 14, cx + sx * w / 2 + 14,
                  cy + sy * d / 2 - 14, cy + sy * d / 2 + 14, z0, z0 + h, uv_scale=100.0)


def build_factory_t1(vab_join=False):
    m = Mesh()
    _apron_with_curb(m, mat=CONCRETE, thick=26.0)
    _security_fence(m, PAD - 80, z=26.0, gate_half_w=620.0)

    # Main horizontal missile assembly hall (facing -Y street apron)
    _industrial_hall(m, -1400, 1400, 180, 1580, 26, eave=1120, rise=360,
                     door_w=1180, door_h=820, overhang_x0=0.0 if vab_join else None)

    # Heavy A-frame overhead gantry crane spanning the -Y loading apron
    _bridge_gantry_crane(m, x0=-1220, x1=1220, y0=-1080, y1=-440, z0=26, h=1240)

    # Partially assembled missile stage resting on assembly cradle in the loading bay!
    # (Immediately tells the player this is a MISSILE assembly plant!)
    m.tank_horiz(SHELL, 0.0, -760.0, 165.0, r=86.0, length=740.0, axis='x', segs=22, band_mat=YELLOW)
    for sx in (-260, 0, 260):
        m.box(YELLOW, sx - 24, sx + 24, -860, -660, 26, 115, uv_scale=80.0)

    # East logistics yard: component storage racks + industrial transformer cabinets
    for i in range(2):
        _storage_rack(m, 1520, -350 + i * 380, 26, w=480, d=210, h=420)
    m.box(STEEL, 1420, 1760, 480, 760, 26, 260, uv_scale=120.0)
    m.box(RUST, 1420, 1760, 820, 1100, 26, 260, uv_scale=120.0)

    # Rooftop exhaust stacks on main hall
    for sx in (-850, 850):
        m.cyl(STEEL, r=42, z0=1250, z1=1680, cx=sx, cy=1280, segs=12)

    # Gate guardhouse at front-right
    m.box(WHITE, 720, 1060, -1860, -1580, 26, 300, uv_scale=200.0)
    m.box(STEEL, 695, 1085, -1885, -1555, 300, 328, uv_scale=180.0)
    m.box(GLASS, 760, 1020, -1866, -1845, 145, 245, uv_scale=80.0)
    return m


def build_factory_t2():
    m = build_factory_t1(vab_join=True)

    # ---- High-Bay Vertical Integration Building (VAB) on west side (clean non-clipping join!) ----
    # Positioned at X = -2060..-1400 (abuts T1 hall cleanly at X = -1400!), Y = 180..1580, H = 2500 cm
    vx0, vx1 = -1860.0, -1400.0
    vy0, vy1 = 180.0, 1580.0
    vh = 2520.0
    m.box(WHITE, vx0, vx1, vy0, vy1, 26.0, vh, uv_scale=400.0)
    # Concrete base plinth
    m.box(CONCRETE, vx0 - 16, vx1 + 10, vy0 - 16, vy1 + 16, 26.0, 220.0, uv_scale=250.0)
    # Proper thick roof parapet wall (no paper-thin flap!)
    m.box(STEEL, vx0 - 24, vx1 + 24, vy0 - 24, vy1 + 24, vh, vh + 75.0, uv_scale=200.0)
    m.box(CONCRETE, vx0 + 25, vx1 - 25, vy0 + 25, vy1 - 25, vh - 10, vh + 25.0, uv_scale=250.0)
    # Rooftop bridge-crane penthouse + telemetry mast
    m.box(STEEL, vx0 + 90, vx1 - 90, vy0 + 220, vy1 - 220, vh + 25, vh + 240, uv_scale=180.0)
    m.cyl(RUST, r=24, z0=vh + 240, z1=vh + 620, cx=(vx0 + vx1) / 2, cy=(vy0 + vy1) / 2, segs=10)

    # Massive tall vertical hangar door facing -Y (5.2 m wide x 19.5 m tall) with ribbed steel panels
    vxm = (vx0 + vx1) / 2.0
    m.box(STEEL, vxm - 180, vxm + 180, vy0 - 22, vy0 + 18, 26.0, 1980.0, uv_scale=180.0)
    m.box(COURSE, vxm - 165, vxm + 165, vy0 - 28, vy0 + 8, 36.0, 1960.0, uv_scale=160.0)
    # Horizontal ribbed door panel lines
    for dz in range(280, 1920, 260):
        m.box(STEEL, vxm - 250, vxm + 250, vy0 - 34, vy0 - 18, dz, dz + 24, uv_scale=100.0)
    # Yellow/black hazard door jambs & lintel
    for sx in (-1, 1):
        m.box(YELLOW, vxm + sx * 195 - 18, vxm + sx * 195 + 18, vy0 - 32, vy0 + 20, 26.0, 2020.0, uv_scale=120.0)
    m.box(YELLOW, vxm - 213, vxm + 213, vy0 - 32, vy0 + 20, 1980.0, 2035.0, uv_scale=120.0)
    # High-bay clerestory glazing band above door & on west wall
    m.box(GLASS, vx0 + 50, vx1 - 50, vy0 - 16, vy0 + 8, 2180.0, 2380.0, uv_scale=120.0)
    m.box(GLASS, vx0 - 16, vx0 + 8, vy0 + 120, vy1 - 120, 2180.0, 2380.0, uv_scale=120.0)
    # Vertical structural steel ribs on west facade
    for ry in (vy0 + 80, vy0 + 480, vy0 + 880, vy0 + 1280):
        m.box(STEEL, vx0 - 32, vx0 + 12, ry - 20, ry + 20, 26.0, vh, uv_scale=180.0)

    # ---- 2 Cryogenic Propellant Spheres PROPERLY positioned in the east yard! ----
    for sy_c in (640.0, 1260.0):
        sx_c, sz_c = 1660.0, 560.0
        m.sphere(WHITE, sx_c, sy_c, sz_c, r=220.0, segs=22, rings=10)
        # Concrete ring footing
        m.cyl(CONCRETE, r=215, z0=26, z1=65, cx=sx_c, cy=sy_c, segs=18)
        # 6 angled steel support legs properly anchored at (sx_c, sy_c)
        for k in range(6):
            a = TAU * k / 6
            m.member(STEEL, (sx_c + 165 * math.cos(a), sy_c + 165 * math.sin(a), 65),
                     (sx_c + 210 * math.cos(a), sy_c + 210 * math.sin(a), sz_c), t=24.0)
        # Equatorial hazard band ring
        m.cyl(YELLOW, r=226, z0=sz_c - 16, z1=sz_c + 16, cx=sx_c, cy=sy_c, segs=22, caps=False)
        # Overhead cryo feed pipe + steel wall penetration flange into the east hall wall
        m.box(WHITE, 1390, sx_c - 200, sy_c - 20, sy_c + 20, sz_c - 20, sz_c + 20, uv_scale=100.0)
        m.box(STEEL, 1390, 1425, sy_c - 48, sy_c + 48, sz_c - 48, sz_c + 48, uv_scale=80.0)

    # ---- Static Rocket Engine Test Cell (rear-east corner, X = 420..1280, Y = 1620..2060) ----
    m.box(CONCRETE, 420, 1280, 1480, 1860, 26, 620, uv_scale=250.0)
    m.box(BLACK, 540, 1160, 1560, 1870, 80, 540, uv_scale=200.0)
    # Steel thrust frame + twin vertical exhaust stacks
    m.box(STEEL, 520, 1180, 1500, 1800, 620, 740, uv_scale=180.0)
    for ex in (660, 1040):
        m.cyl(RUST, r=65, z0=620, z1=1180, cx=ex, cy=1720, segs=14)
    return m


# ==========================================================================
# Uranium Enrichment Plant (separate building) — Site / T1 / T2
# ==========================================================================
def _drum_dock(m, x0, x1, y0, y1, door_c, trefoil_c=None):
    """Drum receiving dock against a wall at y1 (wall faces -Y): dock, bumpers, rail, canopy,
    roll-up door, 2 drum pallets."""
    m.box(CONCRETE, x0, x1, y0, y1, 26, 146, uv_scale=200.0)
    m.box(STEEL, x0, x1, y0 - 6, y0 + 2, 130, 148, uv_scale=80.0)
    span = x1 - x0
    for bx in (x0 + span * 0.25, x0 + span * 0.75):
        m.box(BLACK, bx - 30, bx + 30, y0 - 18, y0, 60, 130, uv_scale=40.0)
    for py in (y0 + 30, (y0 + y1) / 2.0, y1 - 50):
        m.cyl(YELLOW, r=5, z0=146, z1=250, cx=x0 + 16, cy=py, segs=8)
    m.member(YELLOW, (x0 + 16, y0 + 30, 250), (x0 + 16, y1 - 50, 250), t=8.0, uv_scale=40.0)
    m.box(STEEL, door_c - 160, door_c + 160, y1 - 6, y1, 146, 560, uv_scale=120.0)
    for dz in range(176, 560, 36):
        m.box(STEEL, door_c - 160, door_c + 160, y1 - 10, y1 - 6, dz, dz + 6, uv_scale=60.0)
    for jx in (door_c - 180, door_c + 180):
        m.box(YELLOW, jx - 18, jx + 18, y1 - 12, y1, 146, 580, uv_scale=60.0)
    m.box(STEEL, x0, x1, y0 + 60, y1, 640, 665, uv_scale=120.0)
    for tx in (x0 + 40, x1 - 40):
        m.member(STEEL, (tx, y1, 940), (tx, y0 + 70, 665), t=8.0, uv_scale=40.0)
    for px in (x0 + 120, x1 - 120):
        _drum_pallet(m, px, y0 + 100, 146.0, placards=False)
    if trefoil_c is not None:
        _trefoil(m, (trefoil_c, y1, 790.0), (1, 0, 0), (0, 0, 1), (0, -1, 0), 110.0)


def _air_handler(m, cx, cy, z0, w=300.0, d=260.0):
    m.box(STEEL, cx - w / 2, cx + w / 2, cy - d / 2, cy + d / 2, z0, z0 + 170, uv_scale=100.0)
    for fx in (cx - w * 0.24, cx + w * 0.24):
        m.cyl(STEEL, r=58, z0=z0 + 170, z1=z0 + 200, cx=fx, cy=cy, segs=14, caps=False)
        m.cyl(BLACK, r=54, z0=z0 + 175, z1=z0 + 182, cx=fx, cy=cy, segs=14)


def _vent_stack(m, cx, cy, z0, z1, r=60.0):
    m.cyl(STEEL, r=r, z0=z0, z1=z1, cx=cx, cy=cy, segs=14)
    m.cyl(YELLOW, r=r + 5, z0=z1 - 90, z1=z1 - 60, cx=cx, cy=cy, segs=14, caps=False)
    m.cyl(STEEL, r=r + 8, z0=z0, z1=z0 + 40, cx=cx, cy=cy, segs=14)


def _autoclave(m, cx, cy, cz=170.0, r=110.0, length=360.0):
    """UF6 feed/withdrawal autoclave: horizontal pressure vessel (along Y) on saddles."""
    m.tank_horiz(WHITE, cx, cy, cz, r=r, length=length, axis='y', segs=22, band_mat=YELLOW)
    for sy in (-1, 1):
        m.box(STEEL, cx - r + 10, cx + r - 10, cy + sy * length * 0.33 - 18, cy + sy * length * 0.33 + 18,
              26, cz - r * 0.55, uv_scale=60.0)
    # Bolted closure flange on the -Y end
    m.box(STEEL, cx - r * 0.6, cx + r * 0.6, cy - length / 2 - r * 0.62, cy - length / 2 - r * 0.5,
          cz - r * 0.6, cz + r * 0.6, uv_scale=40.0)


def _cask_portal_crane(m, x0, x1, y0, y1, h=700.0, z0=40.0):
    for x in (x0, x1):
        for y in (y0, y1):
            m.member(YELLOW, (x, y, z0), (x, y, z0 + h), t=40.0, uv_scale=80.0)
        m.box(YELLOW, x - 30, x + 30, y0 - 20, y1 + 20, z0 + h, z0 + h + 60, uv_scale=100.0)
    for y in (y0, y1):
        m.box(YELLOW, x0 - 30, x1 + 30, y - 20, y + 20, z0 + h, z0 + h + 60, uv_scale=100.0)
    xm, ym = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    m.box(STEEL, xm - 70, xm + 70, y0 - 10, y1 + 10, z0 + h + 60, z0 + h + 90, uv_scale=80.0)
    m.box(STEEL, xm - 50, xm + 50, ym - 50, ym + 50, z0 + h - 60, z0 + h, uv_scale=60.0)
    for dx in (-25, 25):
        m.member(STEEL, (xm + dx, ym, z0 + h - 60), (xm + dx, ym, z0 + 380), t=6.0, uv_scale=30.0)
    m.box(BLACK, xm - 40, xm + 40, ym - 20, ym + 20, z0 + 340, z0 + 380, uv_scale=40.0)


CEN_HALL = (-1700.0, 1300.0, 300.0, 1500.0, 1000.0)   # x0, x1, y0, y1, height


def build_centrifuge_site():
    m = Mesh()
    _apron_with_curb(m, mat=GRAVEL, thick=24.0)
    m.box(CONCRETE, -660, 660, -PAD, -900, 24.0, 30.0, uv_scale=300.0)
    _security_fence(m, PAD - 80, z=24.0, gate_half_w=620.0)
    x0, x1, y0, y1, _h = CEN_HALL
    # Cascade-hall slab + rising reinforced-concrete walls with rebar starters
    m.box(CONCRETE, x0, x1, y0, y1, 24, 58, uv_scale=350.0)
    m.box(CONCRETE, x0, x1, y1 - 45, y1, 58, 450, uv_scale=250.0)
    m.box(CONCRETE, x0, x0 + 45, y0, y1 - 45, 58, 300, uv_scale=250.0)
    m.box(CONCRETE, x0 + 45, -600, y0, y0 + 45, 58, 250, uv_scale=250.0)
    for x in range(int(x0) + 30, int(x1) - 10, 60):
        m.member(STEEL, (x, y1 - 22, 450), (x, y1 - 22, 560), t=4.0, uv_scale=40.0)
    for y in range(int(y0) + 30, int(y1) - 60, 60):
        m.member(STEEL, (x0 + 22, y, 300), (x0 + 22, y, 410), t=4.0, uv_scale=40.0)
    for x in range(int(x0) + 80, -620, 60):
        m.member(STEEL, (x, y0 + 22, 250), (x, y0 + 22, 350), t=4.0, uv_scale=40.0)
    # Plywood formwork + raking props on the front wall
    m.box(RUST, x0 + 45, -600, y0 - 25, y0, 58, 420, uv_scale=150.0)
    for x in (-1500.0, -1100.0, -750.0):
        m.member(STEEL, (x, y0 - 12, 380), (x, y0 - 300, 58), t=10.0, uv_scale=40.0)
    # Precast columns already standing along the east half of the front line
    for x in (-300.0, 300.0, 900.0):
        m.box(CONCRETE, x - 30, x + 30, y0, y0 + 60, 58, 1000, uv_scale=150.0)
    # UF6 autoclave delivered on timber cribbing (east yard)
    for cy in (760.0, 1040.0):
        for k in range(3):
            m.box(RUST, 1500, 1680, cy - 40 + 0, cy + 40, 24 + k * 12, 34 + k * 12, uv_scale=60.0)
    m.tank_horiz(WHITE, 1590.0, 900.0, 170.0, r=110.0, length=360.0, axis='y', segs=22, band_mat=YELLOW)
    # Precast wall panels on dunnage
    for dx in (1200, 1660):
        m.box(RUST, dx, dx + 40, -600, -260, 24, 34, uv_scale=60.0)
    for i in range(4):
        z = 34 + i * 28
        m.box(CONCRETE, 1150, 1750, -600, -260, z, z + 25, uv_scale=200.0)
    _tower_crane(m, cx=-1200.0, cy=-700.0, z0=24.0, mast_h=1850.0, jib_angle_deg=35.0)
    _site_trailer(m, x0=800.0, y0=-1520.0, z0=24.0, w=800.0, d=340.0, h=300.0)
    _shipping_container(m, x0=-1720.0, y0=-1580.0, z0=24.0, mat=RUST, axis='x')
    for i in range(4):
        by = -1020.0 + i * 95.0
        m.box(RUST, 720, 1580, by, by + 46, 42, 98, uv_scale=150.0)
    return m


def build_centrifuge_t1():
    m = Mesh()
    _apron_with_curb(m, mat=CONCRETE, thick=26.0)
    _security_fence(m, PAD - 80, z=26.0, gate_half_w=620.0)
    x0, x1, y0, y1, h = CEN_HALL

    # ---- Main cascade hall (30 x 12 x 10 m, windowless reinforced concrete) ----
    _centrifuge_hall(m, x0, x1, y0, y1, 26.0, h)
    for lx in (500.0, 860.0):
        _louver(m, lx, lx + 260, y0 - 22, 600, 900)
    for ax in (-1300.0, -600.0, 100.0, 800.0):
        _air_handler(m, ax, 900.0, h)
    for hy in (620.0, 1180.0):
        m.member(STEEL, (x0 + 100, hy, h + 30), (x1 - 100, hy, h + 30), t=18.0, uv_scale=60.0)
    _vent_stack(m, 1100.0, 1350.0, h, 1800.0)

    # ---- Drum receiving dock (front-west of the gate lane) ----
    _drum_dock(m, -1500.0, -500.0, -160.0, y0, door_c=-1000.0, trefoil_c=-1000.0)

    # ---- Glazed control annex (front-east of the gate lane) ----
    m.box(WHITE, 300, 1100, 60, y0, 26, 440, uv_scale=200.0)
    m.box(STEEL, 290, 1110, 50, y0, 440, 462, uv_scale=150.0)
    m.box(GLASS, 560, 1050, 52, 60, 220, 360, uv_scale=100.0)
    m.box(STEEL, 400, 520, 52, 60, 26, 250, uv_scale=60.0)
    m.box(BLACK, 415, 505, 46, 52, 32, 240, uv_scale=60.0)
    m.box(STEEL, 360, 560, -80, 60, 270, 290, uv_scale=80.0)
    m.cyl(WHITE, r=10, z0=462, z1=900, cx=1040, cy=180, segs=8)          # telemetry mast
    _trefoil(m, (200.0, y0 - 22.0, 600.0), (1, 0, 0), (0, 0, 1), (0, -1, 0), 60.0)

    # ---- UF6 feed & withdrawal autoclaves (east yard) piped into the hall ----
    for cy in (640.0, 1160.0):
        _autoclave(m, 1590.0, cy)
        m.box(STEEL, x1, 1480, cy - 15, cy + 15, 230, 260, uv_scale=40.0)

    # ---- Enriched-cask staging pad with portal crane (front-east) ----
    m.box(CONCRETE, 1100, 1800, -900, -200, 26, 40, uv_scale=200.0)
    _uranium_cask(m, 1450.0, -550.0, 40.0)
    _cask_portal_crane(m, 1140.0, 1760.0, -820.0, -280.0)

    # ---- Power substation (front-west) + gate guardhouse (front-right) ----
    _substation(m, -1800.0, -1600.0)
    m.box(WHITE, 720, 1060, -1860, -1580, 26, 300, uv_scale=200.0)
    m.box(STEEL, 695, 1085, -1885, -1555, 300, 328, uv_scale=180.0)
    m.box(GLASS, 760, 1020, -1866, -1845, 145, 245, uv_scale=80.0)
    return m


def build_centrifuge_t2():
    """T2 = more cascades (faster enrichment): 2nd cascade hall, rear dry coolers, 2nd stack."""
    m = build_centrifuge_t1()
    x0, x1, y0, y1, h = CEN_HALL
    # ---- Second cascade hall (front-west) ----
    hx0, hx1, hy0, hy1, hh = -1800.0, -800.0, -1050.0, -400.0, 860.0
    _centrifuge_hall(m, hx0, hx1, hy0, hy1, 26.0, hh)
    m.box(STEEL, -1720, -1580, hy0 - 10, hy0, 26, 290, uv_scale=60.0)
    m.box(BLACK, -1705, -1595, hy0 - 16, hy0 - 10, 32, 280, uv_scale=60.0)
    _trefoil(m, (-1250.0, hy0 - 22.0, 520.0), (1, 0, 0), (0, 0, 1), (0, -1, 0), 100.0)
    _louver(m, -1000, -840, hy0 - 22, 560, 780)
    for cx0 in (-1760.0, -1440.0):
        m.box(STEEL, cx0, cx0 + 300, -980, -620, hh, hh + 260, uv_scale=100.0)
        _louver(m, cx0 + 20, cx0 + 280, -980, hh + 30, hh + 230)
        m.cyl(STEEL, r=120, z0=hh + 260, z1=hh + 340, cx=cx0 + 150, cy=-800, segs=18, caps=False)
        m.cyl(BLACK, r=114, z0=hh + 280, z1=hh + 290, cx=cx0 + 150, cy=-800, segs=18)
    _air_handler(m, -960.0, -720.0, hh, w=240.0, d=220.0)
    # Process-pipe bridge from hall 2 into the main hall (west of the dock)
    for px in (-1665.0, -1625.0):
        m.box(STEEL, px - 15, px + 15, hy1 - 10, y0 + 10, 700, 730, uv_scale=60.0)
    m.member(STEEL, (-1645, -100, 26), (-1645, -100, 700), t=20.0, uv_scale=40.0)
    m.box(STEEL, -1690, -1600, -115, -85, 690, 700, uv_scale=40.0)
    # ---- Rear dry-cooler bank ----
    for ux in (-1500.0, -800.0, -100.0, 600.0):
        m.box(STEEL, ux, ux + 500, 1560, 1820, 26, 280, uv_scale=120.0)
        _louver(m, ux + 20, ux + 480, 1560, 60, 250)
        for fx in (ux + 125, ux + 375):
            m.cyl(STEEL, r=95, z0=280, z1=320, cx=fx, cy=1690, segs=16, caps=False)
            m.cyl(BLACK, r=90, z0=290, z1=298, cx=fx, cy=1690, segs=16)
    for ux in (-1250.0, 850.0):
        m.member(STEEL, (ux, 1560, 200), (ux, y1, 200), t=24.0, uv_scale=40.0)
    # ---- Extra rooftop gear + second vent stack ----
    _vent_stack(m, -1500.0, 1350.0, h, 1800.0)
    for ax in (-950.0, 450.0):
        _air_handler(m, ax, 450.0, h, w=240.0, d=200.0)
    return m


CARGO_MESHES = {"SM_AMC_Missile", "SM_AMC_UraniumOreDrums", "SM_AMC_UraniumCask"}

BUILDERS = {
    "SM_AMC_Missile": build_missile,
    "SM_AMC_UraniumOreDrums": build_uranium_ore,
    "SM_AMC_UraniumCask": build_uranium_cask,
    "SM_AMC_MissilePad_Site": build_pad_site,
    "SM_AMC_MissilePad_T1": build_pad_t1,
    "SM_AMC_MissilePad_T2": build_pad_t2,
    "SM_AMC_MissileFactory_Site": build_factory_site,
    "SM_AMC_MissileFactory_T1": build_factory_t1,
    "SM_AMC_MissileFactory_T2": build_factory_t2,
    "SM_AMC_Centrifuge_Site": build_centrifuge_site,
    "SM_AMC_Centrifuge_T1": build_centrifuge_t1,
    "SM_AMC_Centrifuge_T2": build_centrifuge_t2,
}


def main(argv):
    names = argv[1:] or list(BUILDERS)
    rc = 0
    for name in names:
        info = BUILDERS[name]().write(OUT_DIR / f"{name}.obj", name, flip_y=(name not in CARGO_MESHES))
        if info["signed_volume_cm3"] <= 0 or info["degenerate_tris_skipped"]:
            print(f"  !! CHECK FAILED for {name} (vol={info['signed_volume_cm3']}, deg={info['degenerate_tris_skipped']})")
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
