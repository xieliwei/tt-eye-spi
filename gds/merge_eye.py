#!/usr/bin/env python3
"""Stamp the eye onto the routed GDS.

Metal4 (layer 46, datatype 0) is the top metal available to a GF180 Tiny
Tapeout user tile. Metal5 is not drawn. The polygons land in a gap that the
router left empty, clear of the power stripes, pin metal, and labels.
"""

import glob
import os
import sys

import gdstk

from gen_eye import LAYER_M4, ORIGIN

# M4.2b asks for 0.3 um next to wide Metal4. Keep a full micron.
CLEARANCE_UM = 1.0


def eye_shapes():
    art = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eye_art.gds")
    lib = gdstk.read_gds(art)
    cell = lib.top_level()[0]
    ox, oy = ORIGIN
    shapes = []
    for poly in cell.polygons:
        if (poly.layer, poly.datatype) != LAYER_M4:
            continue
        moved = gdstk.Polygon(
            [(x + ox, y + oy) for x, y in poly.points],
            layer=LAYER_M4[0],
            datatype=LAYER_M4[1],
        )
        shapes.append(moved)
    if len(shapes) < 2:
        raise SystemExit(f"{art}: expected a Metal4 outline and pupil")
    return shapes


def merge_gds(path, shapes):
    lib = gdstk.read_gds(path)
    tops = lib.top_level()
    if len(tops) != 1:
        raise SystemExit(f"{path}: expected one top cell, found {len(tops)}")
    top = tops[0]
    existing = [
        p
        for p in top.get_polygons(apply_repetitions=True, include_paths=True)
        if p.layer == LAYER_M4[0]
    ]
    metal5 = [
        p
        for p in top.get_polygons(apply_repetitions=True, include_paths=True)
        if p.layer == 81
    ]
    if metal5:
        raise SystemExit(f"{path}: unexpected Metal5 already in the layout")
    grown = gdstk.offset(shapes, CLEARANCE_UM, join="miter", tolerance=1e-3)
    if gdstk.boolean(grown, existing, "and"):
        raise SystemExit(
            f"{path}: eye is within {CLEARANCE_UM} um of existing Metal4"
        )
    for shape in shapes:
        top.add(shape)
    lib.write_gds(path)
    oas = os.path.splitext(path)[0] + ".oas"
    if os.path.isfile(oas):
        lib.write_oas(oas)
        print(f"stamped Metal4 eye into {path} and {oas}")
    else:
        print(f"stamped Metal4 eye into {path}")


def default_paths():
    found = glob.glob("tt_submission/*.gds") + glob.glob("runs/wokwi/final/gds/*.gds")
    # Unique, stable order. Same inode can show up twice if the dirs alias.
    paths = []
    seen = set()
    for path in found:
        key = os.path.abspath(path)
        if key in seen:
            continue
        seen.add(key)
        paths.append(path)
    return paths


def main():
    shapes = eye_shapes()
    paths = sys.argv[1:] or default_paths()
    if not paths:
        raise SystemExit("no routed GDS found to stamp")
    for path in paths:
        merge_gds(path, shapes)


if __name__ == "__main__":
    main()
