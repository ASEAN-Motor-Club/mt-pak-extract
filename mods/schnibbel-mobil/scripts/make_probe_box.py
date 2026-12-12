#!/usr/bin/env python3
"""Write a minimal 2 m box OBJ for pipeline probes.

The box is deliberately trivial: 8 vertices, 6 quads, one material slot. Shipped as
the variant body it proves the class -> row -> mesh path resolves and that the cook
produces a package the client accepts, independently of the real body mesh.

    python3 make_probe_box.py [out.obj]
"""
import sys

VERTS = [
    (-100, 0, -100), (100, 0, -100), (100, 0, 100), (-100, 0, 100),
    (-100, 100, -100), (100, 100, -100), (100, 100, 100), (-100, 100, 100),
]
FACES = [(1, 2, 3, 4), (5, 8, 7, 6), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 8, 4), (4, 8, 5, 1)]


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "probe_box.obj"
    lines = ["# linux-cook platform probe", "usemtl Body_01"]
    lines += ["v %d %d %d" % v for v in VERTS]
    lines += ["vt 0 0", "vt 1 0", "vt 1 1", "vt 0 1"]
    lines += ["f " + " ".join("%d/%d" % (i, ((i - 1) % 4) + 1) for i in f) for f in FACES]
    with open(out, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
