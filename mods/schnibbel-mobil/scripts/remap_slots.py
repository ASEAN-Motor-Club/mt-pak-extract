"""Remap the Schnibbelmobil OBJ onto the vanilla Atlas 6x2 body material slots.

The vanilla mesh 6x2_Semi_Frame.uasset carries two body slots the blueprint knows
about (BodyMaterialNames = Body_01, Body_02) plus the fixed light materials:

    Body_01 -> /Game/Cars/Materials/Body/M_Body        (paintable)
    Body_02 -> /Game/Cars/Materials/Palette/M_Palette  (colour-by-UV atlas)

Our mesh came out of the game's own assets, so its per-object materials already map
onto those two families: anything named *Palette* is atlas-coloured, everything else
is bodywork.

usage: remap_slots.py in.obj out.obj
"""
import sys
import re
from collections import OrderedDict

src, dst = sys.argv[1], sys.argv[2]

PALETTE_HINTS = ("palette", "pallete")

# read
lines = open(src).read().splitlines()
verts, uvs, faces = [], [], []
mat_order = []
cur = None
for ln in lines:
    if ln.startswith("v "):
        verts.append(ln)
    elif ln.startswith("vt "):
        uvs.append(ln)
    elif ln.startswith("usemtl "):
        cur = ln.split(None, 1)[1].strip()
        if cur not in mat_order:
            mat_order.append(cur)
    elif ln.startswith("f "):
        faces.append((cur, ln))

def slot_for(matname):
    m = (matname or "").lower()
    if any(h in m for h in PALETTE_HINTS):
        return "Body_02"
    return "Body_01"

counts = OrderedDict((s, 0) for s in ("Body_01", "Body_02"))
out = ["# Schnibbelmobil for Motor Town - remapped onto Atlas 6x2 body slots",
       "# source materials: " + ", ".join(mat_order)]
out += verts
out += uvs
# group faces by slot, Body_01 first - slot order in the OBJ decides material index
grouped = OrderedDict((k, []) for k in ("Body_01", "Body_02"))
for mat, ln in faces:
    s = slot_for(mat)
    counts[s] += 1
    grouped[s].append(ln)
for s, fl in grouped.items():
    out.append("usemtl %s" % s)
    out.extend(fl)

open(dst, "w").write("\n".join(out) + "\n")
print("WROTE", dst)
print("vertices", len(verts), "uvs", len(uvs), "faces", len(faces))
print("slot face counts:", dict(counts))
print("source material -> slot:")
for m in mat_order:
    print("   %-24s -> %s" % (m, slot_for(m)))
