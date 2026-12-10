#!/usr/bin/env python3
"""Metal4 artwork for the approved eye sketch.

Layer 46 only. Same figure as gds/eye_sketch.png: arched brow, almond,
square pupil with the upper-right corner filled, three lash ticks, and an
arrow pointing north at uio[6] and uio[7]. Polygons are cut back from
routed Metal4 so the gap stays at least 1 um. merge_eye.py copies them
into the top cell after routing.
"""

import os

import gdstk

LAYER_M4 = (46, 0)
ORIGIN = (0.0, 0.0)

# M4.2a is 0.28 um, M4.2b is 0.3 um. Cut further so the real gap stays >= 1 um.
CLEARANCE_UM = 1.6
MIN_WIDTH_UM = 1.0
MIN_AREA_UM2 = 0.2

DIE_W = 346.64
PIX = 13.0
NCOL = 22
X0 = (DIE_W - NCOL * PIX) / 2.0
Y0 = 30.0

# North-edge pin metal from the 1x1 LEF.
SENSE_B = (207.33, 207.63)
SENSE_A = (214.61, 214.91)
PIN_Y0 = 159.72


def _ref_gds():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(
        here, "..", "_ci_gds", "tt_submission", "tt_submission", "tt_um_eye_spi.gds"
    )
    if not os.path.isfile(path):
        raise SystemExit(f"routed GDS not found: {path}")
    return path


def _rect(x0, y0, x1, y1):
    return gdstk.rectangle((x0, y0), (x1, y1))


def eye_artwork():
    rows = {
        7: range(8, 14),
        6: range(5, 17),
        5: range(3, 19),
        4: range(0, 22),
        3: range(0, 22),
        2: range(3, 19),
        1: range(4, 18),
        0: range(6, 16),
    }
    hole = {(c, r) for c in range(9, 14) for r in range(2, 5)}
    hole.discard((13, 4))  # upper-right notch stays metal

    parts = []
    for row, cols in rows.items():
        for col in cols:
            if (col, row) in hole:
                continue
            x = X0 + col * PIX
            y = Y0 + row * PIX
            parts.append(_rect(x, y, x + PIX, y + PIX))

    def tick(col0, col1, y, h=8.0):
        parts.append(_rect(X0 + col0 * PIX, y, X0 + col1 * PIX, y + h))

    tick(4, 6, Y0 - 16)
    tick(9, 14, Y0 - 18)
    tick(16, 18, Y0 - 24)

    tip_x = (SENSE_B[0] + SENSE_A[1]) / 2.0
    tip_y = PIN_Y0 - 2.7
    parts.append(
        gdstk.Polygon(
            [(tip_x, tip_y), (tip_x - 14.0, tip_y - 14.0), (tip_x + 14.0, tip_y - 14.0)]
        )
    )
    brow_top = Y0 + 8 * PIX
    parts.append(_rect(tip_x - 3.4, brow_top + 4.0, tip_x + 3.4, tip_y - 14.0))
    return gdstk.boolean(parts, [], "or")


def functional_metal(path):
    lib = gdstk.read_gds(path)
    top = lib.top_level()[0]
    polys = top.get_polygons(apply_repetitions=True, include_paths=True)
    if any(p.layer == 81 for p in polys):
        raise SystemExit("routed GDS contains Metal5; this stack should not")
    return [p for p in polys if p.layer == LAYER_M4[0]]


def _snap(polys):
    out = []
    step = 0.005
    for poly in polys:
        pts = []
        for x, y in poly.points:
            pts.append((round(x / step) * step, round(y / step) * step))
        cleaned = []
        for pt in pts:
            if not cleaned or pt != cleaned[-1]:
                cleaned.append(pt)
        if len(cleaned) >= 3 and cleaned[0] == cleaned[-1]:
            cleaned.pop()
        if len(cleaned) < 3:
            continue
        snapped = gdstk.Polygon(cleaned, layer=LAYER_M4[0], datatype=LAYER_M4[1])
        if abs(snapped.area()) < MIN_AREA_UM2:
            continue
        if snapped.area() < 0:
            snapped = gdstk.Polygon(
                list(reversed(cleaned)), layer=LAYER_M4[0], datatype=LAYER_M4[1]
            )
        out.append(snapped)
    return out


def clip_to_metal(art, metal):
    keepout = gdstk.offset(
        metal, CLEARANCE_UM, join="round", tolerance=0.08, use_union=True
    )
    cut = gdstk.boolean(art, keepout, "not")
    if not cut:
        raise SystemExit("artwork was entirely covered by Metal4 keepout")
    half = MIN_WIDTH_UM / 2.0
    opened = gdstk.offset(cut, -half, join="round", tolerance=0.08, use_union=True)
    if not opened:
        raise SystemExit("artwork collapsed when thin pieces were removed")
    opened = gdstk.offset(opened, half, join="round", tolerance=0.05, use_union=True)
    opened = gdstk.offset(opened, 0.15, join="round", tolerance=0.05, use_union=True)
    opened = gdstk.offset(opened, -0.15, join="round", tolerance=0.05, use_union=True)
    opened = [p for p in opened if abs(p.area()) >= MIN_AREA_UM2]
    guard = gdstk.offset(opened, 1.0, join="round", tolerance=0.05, use_union=True)
    if gdstk.boolean(guard, metal, "and"):
        raise SystemExit("artwork is within 1 um of functional Metal4")
    return _snap(opened)


def write_gds(path, polys):
    lib = gdstk.Library(unit=1e-6, precision=1e-9)
    cell = lib.new_cell("eye_art")
    for poly in polys:
        cell.add(gdstk.Polygon(poly.points, layer=LAYER_M4[0], datatype=LAYER_M4[1]))
    lib.write_gds(path)
    # gdstk can fracture on write. Drop anything under the Metal4 area rule.
    lib = gdstk.read_gds(path)
    cell = lib.top_level()[0]
    kept = [p for p in cell.polygons if p.layer == 46 and abs(p.area()) >= 0.15]
    if len(kept) != len(cell.polygons):
        lib = gdstk.Library(unit=1e-6, precision=1e-9)
        cell = lib.new_cell("eye_art")
        for poly in kept:
            cell.add(gdstk.Polygon(poly.points, layer=46, datatype=0))
        lib.write_gds(path)
    return kept


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    metal = functional_metal(_ref_gds())
    clipped = clip_to_metal(eye_artwork(), metal)
    kept = write_gds(os.path.join(here, "eye_art.gds"), clipped)
    area = sum(abs(p.area()) for p in kept)
    print(f"wrote {len(kept)} Metal4 polygons, area {area:.0f} um^2")


if __name__ == "__main__":
    main()
