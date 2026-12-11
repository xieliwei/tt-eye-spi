#!/usr/bin/env python3
"""Metal4 artwork for the eye.

Layer 46 only. Same figure as gds/eye_sketch.png: arched brow, almond,
square pupil with the upper-right corner filled, three lash ticks, and an
arrow pointing north at uio[6] and uio[7]. merge_eye.py clips it against
the Metal4 of each routed build and copies it into the top cell, so the
gap to routed metal is at least 1.5 um whatever the router did.

gds/eye_art.gds and gds/eye_metal4.png are the result for one build and
are not read by the flow.
"""

import os

import gdstk

LAYER_M4 = (46, 0)
ORIGIN = (0.0, 0.0)

# M4.2a is 0.28 um and M4.2b is 0.3 um. clip_to_metal keeps 1.5 um.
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


# 1 um streets between pixels. A solid block wider than 30 um needs slots (MSLOT4.1).
INSET = 1.0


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
            x = X0 + col * PIX + INSET
            y = Y0 + row * PIX + INSET
            parts.append(_rect(x, y, x + PIX - 2 * INSET, y + PIX - 2 * INSET))

    def tick(col0, col1, y, h=8.0):
        parts.append(_rect(X0 + col0 * PIX + INSET, y, X0 + col1 * PIX - INSET, y + h))

    tick(4, 6, Y0 - 16)
    tick(9, 14, Y0 - 18)
    tick(16, 18, Y0 - 24)

    # Stepped head, all 90 degree corners. Tip stays 2.7 um under the pin metal.
    tip_x = (SENSE_B[0] + SENSE_A[1]) / 2.0
    tip_y = PIN_Y0 - 2.7
    parts.append(_rect(tip_x - 12.0, tip_y - 16.0, tip_x + 12.0, tip_y - 11.0))
    parts.append(_rect(tip_x - 7.0, tip_y - 11.0, tip_x + 7.0, tip_y - 6.0))
    parts.append(_rect(tip_x - 3.5, tip_y - 6.0, tip_x + 3.5, tip_y))
    brow_top = Y0 + 8 * PIX
    parts.append(_rect(tip_x - 3.5, brow_top + 4.0, tip_x + 3.5, tip_y - 16.0))
    return parts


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


def _rects_from_mask(mask, res, ox, oy):
    """Merge horizontal runs of a manhattan mask into rectangles."""
    ny, nx = mask.shape
    rects = []
    for y in range(ny):
        x = 0
        while x < nx:
            if not mask[y, x]:
                x += 1
                continue
            x1 = x + 1
            while x1 < nx and mask[y, x1]:
                x1 += 1
            rects.append((ox + x * res, oy + y * res, ox + x1 * res, oy + (y + 1) * res))
            x = x1
    # Stack identical vertical neighbors into taller rects.
    merged = []
    used = [False] * len(rects)
    by_key = {}
    for i, (x0, y0, x1, y1) in enumerate(rects):
        by_key.setdefault((x0, x1, y0), []).append(i)
    for i, (x0, y0, x1, y1) in enumerate(rects):
        if used[i]:
            continue
        y_top = y1
        while True:
            nxt = by_key.get((x0, x1, y_top))
            if not nxt or used[nxt[0]]:
                break
            used[nxt[0]] = True
            y_top = rects[nxt[0]][3]
        used[i] = True
        merged.append(_rect(x0, y0, x1, y_top))
    return merged


def clip_to_metal(art, metal):
    # 0.5 um grid. Square keepout, so every corner stays 90 degrees.
    res = 0.5
    ox, oy = 0.0, 0.0
    nx = int(DIE_W / res) + 2
    ny = int(160.72 / res) + 2
    try:
        import numpy as np
    except ImportError:
        raise SystemExit("numpy is required to clip the eye")

    def paint(polys):
        # Whole cells the geometry touches. A 0.28 um wire can miss a cell center.
        mask = np.zeros((ny, nx), dtype=np.uint8)
        for poly in polys:
            (x0, y0), (x1, y1) = poly.bounding_box()
            ix0 = max(0, int(x0 / res))
            ix1 = min(nx, int(x1 / res) + 1)
            iy0 = max(0, int(y0 / res))
            iy1 = min(ny, int(y1 / res) + 1)
            mask[iy0:iy1, ix0:ix1] = 1
        return mask

    def dilate(mask, radius):
        ys, xs = np.where(mask)
        out = mask.copy()
        for y, x in zip(ys.tolist(), xs.tolist()):
            y0 = max(0, y - radius)
            y1 = min(ny, y + radius + 1)
            x0 = max(0, x - radius)
            x1 = min(nx, x + radius + 1)
            out[y0:y1, x0:x1] = 1
        return out

    metal_mask = dilate(paint(metal), 3)  # 1.5 um square keepout
    art_mask = paint(art)
    art_mask[metal_mask == 1] = 0
    # 2x2 opening drops anything thinner than 1 um and stays on the grid.
    opened = np.zeros_like(art_mask)
    yy, xx = np.where(art_mask)
    for y, x in zip(yy.tolist(), xx.tolist()):
        if y + 1 < ny and x + 1 < nx and art_mask[y : y + 2, x : x + 2].all():
            opened[y : y + 2, x : x + 2] = 1
    opened[metal_mask == 1] = 0
    rects = _rects_from_mask(opened, res, ox, oy)
    polys = [p for p in rects if abs(p.area()) >= MIN_AREA_UM2]
    if not polys:
        raise SystemExit("artwork was entirely covered by Metal4 keepout")
    guard = gdstk.offset(polys, 1.0, join="miter", tolerance=0.01, use_union=True)
    if gdstk.boolean(guard, metal, "and"):
        raise SystemExit("artwork is within 1 um of functional Metal4")
    return _snap(polys)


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
