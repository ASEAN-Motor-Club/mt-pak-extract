"""Clone the Atlas 6x2 Semi blueprint into the Schnibbel variant by same-length byte rename.

Cooked blueprints cannot be re-serialised (no schema in Mappings.usmap), so the only
route is byte replacement with strings of identical length; every serialised offset
after a changed length would shift.

  Atlas_6x2_Semi    (14) -> Schnibbelmobil  (14)
  6x2_Semi_Frame    (14) -> Schnibbel_Body  (14)

usage: clone_bp.py <repo dir with the extracted files> <out dir>
"""
import sys, os, shutil

src_dir, out_dir = sys.argv[1], sys.argv[2]
os.makedirs(out_dir, exist_ok=True)

PAIRS = [
    (b"/Game/Cars/Models/Atlas/Atlas_6x2_Semi", b"/Game/Cars/Models/Atlas/Schnibbelmobil"),
    (b"/Game/Cars/Models/Atlas/6x2_Semi_Frame", b"/Game/Cars/Models/Atlas/Schnibbel_Body"),
    (b"Default__Atlas_6x2_Semi_C", b"Default__Schnibbelmobil_C"),
    (b"Atlas_6x2_Semi_C", b"Schnibbelmobil_C"),
    (b"Atlas_6x2_Semi", b"Schnibbelmobil"),
]

for old, new in PAIRS:
    assert len(old) == len(new), (old, new, len(old), len(new))

for ext in (".uasset", ".uexp"):
    data = open(os.path.join(src_dir, "Atlas_6x2_Semi" + ext), "rb").read()
    original_len = len(data)
    counts = {}
    for old, new in PAIRS:
        n = data.count(old)
        counts[old.decode()] = n
        data = data.replace(old, new)
    assert len(data) == original_len, "length changed for %s" % ext
    left = data.count(b"Atlas_6x2_Semi")
    dest = os.path.join(out_dir, "Schnibbelmobil" + ext)
    open(dest, "wb").write(data)
    print("%s -> %s  (%d bytes, unchanged)  replacements %s  leftover %d"
          % (ext, dest, len(data), counts, left))

# keep the LUT reference intact - prove it survived
data = open(os.path.join(out_dir, "Schnibbelmobil.uexp"), "rb").read()
print("DirtBodyIndex LUT refs intact:", data.count(b"DirtBodyIndexLUT"))
