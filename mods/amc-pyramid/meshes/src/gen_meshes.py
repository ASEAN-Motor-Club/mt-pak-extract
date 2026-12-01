#!/usr/bin/env python3
"""Generate 35m x 35m x 22m finished pyramid + 35m x 35m stepped construction site OBJs.

All coordinates in UE centimetres, base at Z = 0, centered on (0, 0).
Every sub-solid is closed and verified for positive signed volume (outward normals).
"""

import json
import os

OUT_DIR = "/opt/data/cache/scratch/pyramid_mesh_v2"
os.makedirs(OUT_DIR, exist_ok=True)


class ObjBuilder:
    def __init__(self):
        self.verts = []
        self.uvs = []
        self.faces_by_mat = {}  # mat -> list of ((v1,vt1), (v2,vt2), (v3,vt3))

    def _add_tri(self, mat, p0, p1, p2, uv0, uv1, uv2):
        # 1-based OBJ indices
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

    def add_box(self, mat, x0, x1, y0, y1, z0, z1, uv_scale=400.0):
        """Add a watertight axis-aligned box with outward-facing triangles."""
        c = [
            (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),  # 0..3 bottom
            (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),  # 4..7 top
        ]
        # Each quad defined CCW when viewed from outside (outward normal)
        quads = [
            # bottom (-Z): looking from -Z, CCW is 0->3->2->1
            (0, 3, 2, 1, lambda p: (p[0] / uv_scale, p[1] / uv_scale)),
            # top (+Z): looking from +Z, CCW is 4->5->6->7
            (4, 5, 6, 7, lambda p: (p[0] / uv_scale, p[1] / uv_scale)),
            # -Y face: looking from -Y, CCW is 0->1->5->4
            (0, 1, 5, 4, lambda p: (p[0] / uv_scale, p[2] / uv_scale)),
            # +Y face: looking from +Y, CCW is 2->3->7->6
            (2, 3, 7, 6, lambda p: (p[0] / uv_scale, p[2] / uv_scale)),
            # -X face: looking from -X, CCW is 3->0->4->7
            (3, 0, 4, 7, lambda p: (p[1] / uv_scale, p[2] / uv_scale)),
            # +X face: looking from +X, CCW is 1->2->6->5
            (1, 2, 6, 5, lambda p: (p[1] / uv_scale, p[2] / uv_scale)),
        ]
        vol = 0.0
        for a, b, d, e, uvfn in quads:
            pa, pb, pd, pe = c[a], c[b], c[d], c[e]
            self._add_tri(mat, pa, pb, pd, uvfn(pa), uvfn(pb), uvfn(pd))
            self._add_tri(mat, pa, pd, pe, uvfn(pa), uvfn(pd), uvfn(pe))
            vol += self._signed_vol(pa, pb, pd) + self._signed_vol(pa, pd, pe)
        assert vol > 0, f"Box winding inverted! vol={vol}"

    def add_pyramid(self, mat, half, height, uv_scale=400.0):
        """Add a watertight square pyramid centered at (0,0), base Z=0, apex Z=height."""
        v0 = (-half, -half, 0.0)
        v1 = ( half, -half, 0.0)
        v2 = ( half,  half, 0.0)
        v3 = (-half,  half, 0.0)
        apex = (0.0, 0.0, height)
        # Base (-Z outward): 0->3->2, 0->2->1
        uv_xy = lambda p: ((p[0] + half) / uv_scale, (p[1] + half) / uv_scale)
        tris = [
            (v0, v3, v2, uv_xy(v0), uv_xy(v3), uv_xy(v2)),
            (v0, v2, v1, uv_xy(v0), uv_xy(v2), uv_xy(v1)),
            # -Y side: 0->1->apex
            (v0, v1, apex, (0.0, 0.0), (2 * half / uv_scale, 0.0), (half / uv_scale, height / uv_scale)),
            # +X side: 1->2->apex
            (v1, v2, apex, (0.0, 0.0), (2 * half / uv_scale, 0.0), (half / uv_scale, height / uv_scale)),
            # +Y side: 2->3->apex
            (v2, v3, apex, (0.0, 0.0), (2 * half / uv_scale, 0.0), (half / uv_scale, height / uv_scale)),
            # -X side: 3->0->apex
            (v3, v0, apex, (0.0, 0.0), (2 * half / uv_scale, 0.0), (half / uv_scale, height / uv_scale)),
        ]
        vol = 0.0
        for p0, p1, p2, u0, u1, u2 in tris:
            self._add_tri(mat, p0, p1, p2, u0, u1, u2)
            vol += self._signed_vol(p0, p1, p2)
        assert vol > 0, f"Pyramid winding inverted! vol={vol}"

    def total_signed_volume(self):
        vol = 0.0
        for faces in self.faces_by_mat.values():
            for (i0, _), (i1, _), (i2, _) in faces:
                vol += self._signed_vol(self.verts[i0 - 1], self.verts[i1 - 1], self.verts[i2 - 1])
        return vol

    def write(self, obj_path, name):
        xs = [v[0] for v in self.verts]
        ys = [v[1] for v in self.verts]
        zs = [v[2] for v in self.verts]
        total_tris = sum(len(f) for f in self.faces_by_mat.values())
        vol = self.total_signed_volume()
        assert vol > 0, f"{name}: negative signed volume {vol}"
        with open(obj_path, "w") as f:
            f.write(f"# {name}\n")
            f.write(f"o {name}\n")
            for x, y, z in self.verts:
                f.write(f"v {x:.2f} {y:.2f} {z:.2f}\n")
            for u, v in self.uvs:
                f.write(f"vt {u:.4f} {v:.4f}\n")
            for mat, faces in self.faces_by_mat.items():
                f.write(f"usemtl {mat}\n")
                for (v0, u0), (v1, u1), (v2, u2) in faces:
                    f.write(f"f {v0}/{u0} {v1}/{u1} {v2}/{u2}\n")
        return {
            "name": name,
            "path": obj_path,
            "vertices": len(self.verts),
            "uvs": len(self.uvs),
            "triangles": total_tris,
            "materials": list(self.faces_by_mat.keys()),
            "signed_volume_cm3": round(vol, 1),
            "bounds_cm": {
                "x": [min(xs), max(xs)],
                "y": [min(ys), max(ys)],
                "z": [min(zs), max(zs)],
            },
        }


# 1. Finished 35m x 35m x 22m Pyramid
pyr = ObjBuilder()
pyr.add_pyramid("PyramidConcrete", half=1750.0, height=2200.0, uv_scale=400.0)
pyr_info = pyr.write(os.path.join(OUT_DIR, "SM_AMC_Pyramid_01.obj"), "SM_AMC_Pyramid_01")

# 2. 35m x 35m Construction Site:
#    - 35m x 35m x 0.4m concrete foundation slab
#    - 3 stepped lower courses of the pyramid (rising to 5.2m)
#    - 4 corner scaffolding towers (8m tall open-frame posts + beams + platforms)
#    - Perimeter construction barrier rails around 35m x 35m (with 10m truck gap on -Y side)
site = ObjBuilder()

# Concrete foundation slab (35m x 35m x 0.4m)
site.add_box("ConcreteMat", -1750, 1750, -1750, 1750, 0, 40)

# Stepped half-built pyramid courses
site.add_box("ConcreteMat", -1600, 1600, -1600, 1600, 40, 200)
site.add_box("ConcreteMat", -1350, 1350, -1350, 1350, 200, 360)
site.add_box("ConcreteMat", -1100, 1100, -1100, 1100, 360, 520)

# 4 corner scaffolding towers (open frame: 4 vertical poles, 3 horizontal rail tiers, 2 deck planks)
def add_scaffold_tower(cx, cy, size=240.0, height=800.0, pole=12.0):
    h = size / 2.0
    # 4 vertical poles
    for sx in (-1, 1):
        for sy in (-1, 1):
            px = cx + sx * (h - pole)
            py = cy + sy * (h - pole)
            site.add_box("ScaffoldMat", px - pole, px + pole, py - pole, py + pole, 40, height)
    # 3 horizontal ledger tiers (Z = 260, 520, 780)
    for tz in (260, 520, 780):
        # X-running rails
        for sy in (-1, 1):
            py = cy + sy * (h - pole)
            site.add_box("ScaffoldMat", cx - h, cx + h, py - 8, py + 8, tz - 8, tz + 8)
        # Y-running rails
        for sx in (-1, 1):
            px = cx + sx * (h - pole)
            site.add_box("ScaffoldMat", px - 8, px + 8, cy - h, cy + h, tz - 8, tz + 8)
    # 2 work deck platforms (Z = 260, 520)
    for tz in (260, 520):
        site.add_box("ScaffoldMat", cx - h + 12, cx + h - 12, cy - h + 12, cy + h - 12, tz, tz + 10)

for sx in (-1, 1):
    for sy in (-1, 1):
        add_scaffold_tower(sx * 1450.0, sy * 1450.0)

# Perimeter safety barrier posts + rails around the 35m x 35m edge
# (leave 10m wide opening at X in [-500, 500] on the -Y side for truck delivery)
edge = 1730.0
post_r = 8.0
post_h = 150.0
# +Y, -X, +X sides full; -Y side split into [-1730, -500] and [500, 1730]
# Posts every ~576cm
for px in (-1730, -1150, -575, 0, 575, 1150, 1730):
    site.add_box("ScaffoldMat", px - post_r, px + post_r, edge - post_r, edge + post_r, 40, post_h)
    if abs(px) >= 500:
        site.add_box("ScaffoldMat", px - post_r, px + post_r, -edge - post_r, -edge + post_r, 40, post_h)
for py in (-1150, -575, 0, 575, 1150):
    site.add_box("ScaffoldMat", -edge - post_r, -edge + post_r, py - post_r, py + post_r, 40, post_h)
    site.add_box("ScaffoldMat", edge - post_r, edge + post_r, py - post_r, py + post_r, 40, post_h)
# Top & mid rails
for rz in (95, 140):
    site.add_box("ScaffoldMat", -edge, edge, edge - 5, edge + 5, rz - 5, rz + 5)  # +Y
    site.add_box("ScaffoldMat", -edge, -500, -edge - 5, -edge + 5, rz - 5, rz + 5)  # -Y left
    site.add_box("ScaffoldMat", 500, edge, -edge - 5, -edge + 5, rz - 5, rz + 5)  # -Y right
    site.add_box("ScaffoldMat", -edge - 5, -edge + 5, -edge, edge, rz - 5, rz + 5)  # -X
    site.add_box("ScaffoldMat", edge - 5, edge + 5, -edge, edge, rz - 5, rz + 5)  # +X

site_info = site.write(os.path.join(OUT_DIR, "SM_AMC_Pyramid_01_Construction.obj"), "SM_AMC_Pyramid_01_Construction")

summary = {"pyramid": pyr_info, "construction_site": site_info}
with open(os.path.join(OUT_DIR, "validation.json"), "w") as f:
    json.dump(summary, f, indent=2)
print(json.dumps(summary, indent=2))
