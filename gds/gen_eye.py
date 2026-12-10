#!/usr/bin/env python3
"""Decorative Metal4 eye for the GF180 1x1 tile.

User tiles on this shuttle route up to Metal4 (GDS 46/0). Metal5 is not in
the stack: precheck rejects it, and the routed GDS has none. merge_eye.py
copies these Metal4 polygons into the top cell after routing. ORIGIN is the
lower-left corner, in microns, on the tile.
"""

import os

import gdstk

CELL = "eye_art"
LAYER_M4 = (46, 0)
LAYER_PR = (0, 0)

# Octagon, 22 x 12 um. Stroke is a 1.4 um offset (M4.1 minimum is 0.28).
OUTER = [
    (3.5, 0.0),
    (18.5, 0.0),
    (22.0, 3.5),
    (22.0, 8.5),
    (18.5, 12.0),
    (3.5, 12.0),
    (0.0, 8.5),
    (0.0, 3.5),
]
STROKE = 1.4
# Pupil, clear of the inner edge by well over M4.2a (0.28 um).
PUPIL = ((9.3, 4.3), (12.7, 7.7))
WIDTH = 22.0
HEIGHT = 12.0

# Sits in the Metal4 gap between the VGND stripe at x=140.39 and the next
# VPWR stripe at x=174.36. Checked against the e93b583 GDS.
ORIGIN = (145.0, 49.0)


def snap(v):
    return round(v / 0.0005) * 0.0005


def ring_quads():
    outer = gdstk.Polygon(OUTER)
    inner_poly = gdstk.offset(outer, -STROKE, join="miter", tolerance=1e-4)[0]
    inner = [(snap(p[0]), snap(p[1])) for p in inner_poly.points]
    # gdstk lists the inset octagon starting on the right edge. Rotate so
    # index 0 is the inner bottom-left, matching OUTER[0].
    start = min(range(len(inner)), key=lambda i: (inner[i][1], inner[i][0]))
    inner = inner[start:] + inner[:start]
    if len(inner) != len(OUTER):
        raise SystemExit(f"expected 8 inner corners, got {len(inner)}")

    quads = []
    n = len(OUTER)
    for i in range(n):
        quad = [
            OUTER[i],
            OUTER[(i + 1) % n],
            inner[(i + 1) % n],
            inner[i],
        ]
        poly = gdstk.Polygon(quad)
        if poly.area() < 0:
            quad = list(reversed(quad))
            poly = gdstk.Polygon(quad)
        if poly.area() < 0.1444:
            raise SystemExit(f"quad {i} area {poly.area()} below M4.3")
        quads.append(quad)
    return quads


def check(quads):
    shapes = [gdstk.Polygon(q) for q in quads]
    pupil = gdstk.rectangle(PUPIL[0], PUPIL[1])
    if gdstk.boolean(shapes, [pupil], "and"):
        raise SystemExit("pupil hits the outline")
    if gdstk.boolean(gdstk.offset(pupil, 0.5), shapes, "and"):
        raise SystemExit("pupil is closer than 0.5 um to the outline")

    # Inner corners sit on the STROKE inset, so they are inside the outer
    # octagon and inside an inset that is just short of the stroke.
    outer = gdstk.Polygon(OUTER)
    inner_pts = [(x, y) for quad in quads for x, y in quad[2:]]
    inside = gdstk.inside(inner_pts, [outer])
    if not all(inside):
        raise SystemExit("inner corner fell outside the outer eye")
    eroded = gdstk.offset(outer, -(STROKE - 0.02), join="miter", tolerance=1e-4)
    if not all(gdstk.inside(inner_pts, eroded)):
        raise SystemExit(f"stroke thinner than {STROKE} um")


def write_gds(path, quads):
    lib = gdstk.Library(unit=1e-6, precision=1e-9)
    cell = lib.new_cell(CELL)
    cell.add(gdstk.rectangle((0, 0), (WIDTH, HEIGHT), layer=LAYER_PR[0], datatype=LAYER_PR[1]))
    for quad in quads:
        cell.add(gdstk.Polygon(quad, layer=LAYER_M4[0], datatype=LAYER_M4[1]))
    cell.add(
        gdstk.rectangle(
            PUPIL[0], PUPIL[1], layer=LAYER_M4[0], datatype=LAYER_M4[1]
        )
    )
    lib.write_gds(path)


def write_lef(path, quads):
    def fmt(pairs):
        return " ".join(f"{x:.4f} {y:.4f}" for x, y in pairs)

    lines = [
        "VERSION 5.7 ;",
        "  NOWIREEXTENSIONATPIN ON ;",
        '  DIVIDERCHAR "/" ;',
        '  BUSBITCHARS "[]" ;',
        "UNITS",
        "  DATABASE MICRONS 2000 ;",
        "END UNITS",
        f"MACRO {CELL}",
        "  CLASS COVER ;",
        f"  FOREIGN {CELL} ;",
        "  ORIGIN 0.000 0.000 ;",
        f"  SIZE {WIDTH:.3f} BY {HEIGHT:.3f} ;",
        "  OBS",
        "    LAYER Metal4 ;",
    ]
    for quad in quads:
        lines.append(f"      POLYGON {fmt(quad)} ;")
    x0, y0 = PUPIL[0]
    x1, y1 = PUPIL[1]
    lines.append(f"      RECT {x0:.4f} {y0:.4f} {x1:.4f} {y1:.4f} ;")
    lines += [
        "    END",
        f"END {CELL}",
        "END LIBRARY",
        "",
    ]
    with open(path, "w", newline="\n") as fh:
        fh.write("\n".join(lines))


def check_against_routed(quads):
    ref = os.path.join(
        os.path.dirname(__file__),
        "..",
        "_ci_gds",
        "tt_submission",
        "tt_submission",
        "tt_um_eye_spi.gds",
    )
    if not os.path.isfile(ref):
        print("no routed GDS to check; skipped")
        return
    lib = gdstk.read_gds(ref)
    top = lib.top_level()[0]
    routed = [
        p
        for p in top.get_polygons(apply_repetitions=True, include_paths=True)
        if p.layer == 46 and p.datatype in (0, 10)
    ]
    ox, oy = ORIGIN
    eye = []
    for quad in quads:
        eye.append(gdstk.Polygon([(x + ox, y + oy) for x, y in quad]))
    eye.append(
        gdstk.rectangle((PUPIL[0][0] + ox, PUPIL[0][1] + oy), (PUPIL[1][0] + ox, PUPIL[1][1] + oy))
    )
    # M4.2b wants 0.3 um to wide metal. Keep a full micron.
    grown = gdstk.offset(eye, 1.0, join="miter", tolerance=1e-3)
    hit = gdstk.boolean(grown, routed, "and")
    if hit:
        raise SystemExit("eye is within 1 um of existing Metal4")
    print("clearance ok against routed Metal4")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    quads = ring_quads()
    check(quads)
    check_against_routed(quads)
    write_gds(os.path.join(here, "eye_art.gds"), quads)
    write_lef(os.path.join(here, "eye_art.lef"), quads)
    print(f"wrote eye_art at origin {ORIGIN}")


if __name__ == "__main__":
    main()
