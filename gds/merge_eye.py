#!/usr/bin/env python3
"""Stamp the eye onto the routed GDS.

Metal4 (layer 46, datatype 0) is the top metal on this GF180 tile.
Metal5 is not drawn. The eye and arrow are cut around routes, stripes,
pins, and labels.
"""

import glob
import os
import sys

import gdstk

from gen_eye import LAYER_M4, ORIGIN, clip_to_metal, eye_artwork


def merge_gds(path):
    lib = gdstk.read_gds(path)
    tops = lib.top_level()
    if len(tops) != 1:
        raise SystemExit(f"{path}: expected one top cell, found {len(tops)}")
    top = tops[0]
    routed = top.get_polygons(apply_repetitions=True, include_paths=True)
    if any(p.layer == 81 for p in routed):
        raise SystemExit(f"{path}: unexpected Metal5 already in the layout")
    metal = [p for p in routed if p.layer == LAYER_M4[0]]
    shapes = clip_to_metal(eye_artwork(), metal)
    ox, oy = ORIGIN
    for shape in shapes:
        pts = [(x + ox, y + oy) for x, y in shape.points]
        top.add(gdstk.Polygon(pts, layer=LAYER_M4[0], datatype=LAYER_M4[1]))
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
    paths = sys.argv[1:] or default_paths()
    if not paths:
        raise SystemExit("no routed GDS found to stamp")
    for path in paths:
        merge_gds(path)


if __name__ == "__main__":
    main()
