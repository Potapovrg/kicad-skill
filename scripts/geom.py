"""Schematic geometry: where a placed symbol's pins land, and how to wire them.

Two jobs the old stub-and-label generator never had to do:

1. **Placement with rotation and mirroring.** A symbol may now be turned so its
   pins face their partners. The transform is

       sheet = (X, Y) + S . R(-rot) . F . (px, py)

   where (px, py) is the library coordinate, F = [[1, 0], [0, -1]] is the
   library's Y-up -> sheet Y-down flip, R is the ordinary CCW rotation matrix,
   and S is the mirror -- applied **in sheet space, after the rotation**:

       S = [[1, 0], [0,  1]]   unmirrored
       S = [[1, 0], [0, -1]]   (mirror x)   -- negates sheet y
       S = [[-1, 0], [0, 1]]   (mirror y)   -- negates sheet x

   The ordering matters: mirror the library coordinates instead and `(mirror y)`
   comes out wrong at every rotation. Verified by matching computed pin
   positions against the wire endpoints of every KiCad 10 demo schematic; rot=0
   unmirrored reduces to (X+px, Y-py).

2. **Orthogonal routing.** Wires always leave a pin along the pin's own axis
   before turning, so a route can never dive back through the symbol body.
   Junctions are not decided per route — they fall out of a global pass over
   the finished segment list, which is the only way to get T-taps right.
"""

import math

import symlib
from sexpr import Sym, find, find_all, val

GRID = 1.27          # 50 mil; every endpoint must land on it
ESC = 2.54           # how far a wire leaves a pin before it is allowed to turn


def snap(v):
    return round(round(v / GRID) * GRID, 4)


def snap_pt(p):
    return (snap(p[0]), snap(p[1]))


def key(p):
    """Hashable, comparison-safe form of a point."""
    return (round(p[0], 3), round(p[1], 3))


# ---------------------------------------------------------------------------
# Placement
# ---------------------------------------------------------------------------

#: sheet-space mirror matrices, as (a, b, c, d) for [[a, b], [c, d]]
_MIRROR = {
    None: (1, 0, 0, 1),
    "x": (1, 0, 0, -1),
    "y": (-1, 0, 0, 1),
}


class Placement:
    """A symbol's position and orientation, and the transform that follows."""

    __slots__ = ("x", "y", "rot", "mirror", "_m")

    def __init__(self, x, y, rot=0, mirror=None):
        if mirror not in _MIRROR:
            raise ValueError(f"mirror must be None, 'x' or 'y', not {mirror!r}")
        rot = int(rot) % 360
        if rot % 90:
            raise ValueError(f"rotation must be a multiple of 90, not {rot}")
        self.x, self.y, self.rot, self.mirror = float(x), float(y), rot, mirror
        c = round(math.cos(math.radians(rot)))
        s = round(math.sin(math.radians(rot)))
        # R(-rot) . F, with F = [[1, 0], [0, -1]] folding in the Y-up -> Y-down flip.
        r0, r1, r2, r3 = c, -s, -s, -c
        s0, s1, s2, s3 = _MIRROR[mirror]
        self._m = (s0 * r0 + s1 * r2, s0 * r1 + s1 * r3,
                   s2 * r0 + s3 * r2, s2 * r1 + s3 * r3)

    def vec(self, dx, dy):
        """Transform a library-space direction into sheet space (no translation)."""
        a, b, c, d = self._m
        return (a * dx + b * dy, c * dx + d * dy)

    def pt(self, px, py):
        """Transform a library-space point onto the sheet."""
        dx, dy = self.vec(px, py)
        return (round(self.x + dx, 4), round(self.y + dy, 4))

    def pin(self, p):
        """Sheet coordinate of a symlib.Pin's connection point."""
        return self.pt(*p.tip)

    def out(self, p):
        """Unit vector, in sheet space, pointing away from the symbol body.

        A pin's library `angle` points *into* the body, so the outward library
        direction is angle+180 -- i.e. (-cos a, -sin a) -- and then transforms
        like any other vector.
        """
        a = math.radians(p.angle)
        dx, dy = self.vec(-math.cos(a), -math.sin(a))
        return (round(dx, 6) + 0.0, round(dy, 6) + 0.0)


_BOX_CACHE = {}


def body_box(lib_id, pl):
    """Axis-aligned box of a placed symbol's drawn body, in sheet mm.

    Built from the symbol's graphics, not its pins: a wire may legitimately end
    on a pin, but it must never cross the body, and text must never land on it.
    Returns None for symbols that draw nothing (the power symbols do).
    """
    if lib_id not in _BOX_CACHE:
        sym = symlib.get(lib_id)
        src = sym.base.node if sym.base is not None else sym.node
        pts = []
        for unit in find_all(src, Sym("symbol")):
            for r in find_all(unit, Sym("rectangle")):
                for c in (find(r, Sym("start")), find(r, Sym("end"))):
                    pts.append((float(c[1]), float(c[2])))
            for poly in find_all(unit, Sym("polyline")):
                for xy in find_all(find(poly, Sym("pts")), Sym("xy")):
                    pts.append((float(xy[1]), float(xy[2])))
            for circ in find_all(unit, Sym("circle")):
                c, rad = find(circ, Sym("center")), float(val(circ, Sym("radius"), 0))
                pts += [(float(c[1]) - rad, float(c[2]) - rad),
                        (float(c[1]) + rad, float(c[2]) + rad)]
            for arc in find_all(unit, Sym("arc")):
                for k in ("start", "mid", "end"):
                    p = find(arc, Sym(k))
                    if p:
                        pts.append((float(p[1]), float(p[2])))
        _BOX_CACHE[lib_id] = pts
    pts = _BOX_CACHE[lib_id]
    if not pts:
        return None
    corners = [pl.pt(px, py) for px, py in pts]
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def seg_hits_box(seg, box, margin=0.01):
    """Does an orthogonal segment pass through the interior of `box`?"""
    x0, y0, x1, y1 = box[0] + margin, box[1] + margin, box[2] - margin, box[3] - margin
    if x1 <= x0 or y1 <= y0:
        return False
    (ax, ay), (bx, by) = seg
    if abs(ay - by) < 1e-6:
        return y0 < ay < y1 and min(ax, bx) < x1 and max(ax, bx) > x0
    if abs(ax - bx) < 1e-6:
        return x0 < ax < x1 and min(ay, by) < y1 and max(ay, by) > y0
    return False


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def step(p, d, dist):
    return (round(p[0] + d[0] * dist, 4), round(p[1] + d[1] * dist, 4))


def is_h(d):
    return abs(d[0]) > 0.5


def simplify(pts):
    """Drop repeated points and merge runs of collinear ones.

    A collinear middle point is only redundant if the polyline actually passes
    *through* it. Where the route doubles back -- which is what an escape stub
    off a pin looks like when the partner lies behind the pin -- the point is
    load-bearing, and dropping it would send the wire straight through the
    symbol body.
    """
    out = []
    for p in pts:
        p = (round(p[0], 4), round(p[1], 4))
        if out and key(out[-1]) == key(p):
            continue
        out.append(p)
    i = 1
    while i < len(out) - 1:
        a, b, c = out[i - 1], out[i], out[i + 1]
        axis = None
        if abs(a[0] - b[0]) < 1e-6 and abs(b[0] - c[0]) < 1e-6:
            axis = 1
        elif abs(a[1] - b[1]) < 1e-6 and abs(b[1] - c[1]) < 1e-6:
            axis = 0
        through = axis is not None and (
            min(a[axis], c[axis]) - 1e-6 <= b[axis] <= max(a[axis], c[axis]) + 1e-6)
        if through:
            del out[i]
        else:
            i += 1
    return out


def segments(pts):
    """Polyline -> list of (a, b) segments."""
    pts = simplify(pts)
    return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]


def _leaves_along(frm, to, d):
    """Does the step frm->to go the way the pin faces (or nowhere at all)?"""
    dx, dy = to[0] - frm[0], to[1] - frm[1]
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return True
    return dx * d[0] + dy * d[1] > 1e-6 and abs(dx * d[1] - dy * d[0]) < 1e-6


def route(a, adir, b, bdir, via=None):
    """Orthogonal polyline from pin tip `a` to pin tip `b`.

    Preference order: a single straight wire, then a single elbow, then a Z with
    both ends escaping along their own pin axis. Whatever is chosen, the wire
    always leaves each pin the way the pin faces, so it can never dive back
    through the symbol body. `via` forces the elbow onto a given x.
    """
    a, b = (round(a[0], 4), round(a[1], 4)), (round(b[0], 4), round(b[1], 4))
    if key(a) == key(b):
        return []

    if via is not None:
        return simplify([a, (via, a[1]), (via, b[1]), b])

    # Straight: the pins already face each other along a shared axis.
    if _leaves_along(a, b, adir) and _leaves_along(b, a, bdir):
        if abs(a[0] - b[0]) < 1e-6 or abs(a[1] - b[1]) < 1e-6:
            return [a, b]

    # One elbow: leave `a` the way it faces, arrive at `b` the way it faces.
    for elbow in ((b[0], a[1]), (a[0], b[1])):
        if _leaves_along(a, elbow, adir) and _leaves_along(b, elbow, bdir):
            return simplify([a, elbow, b])

    # Neither elbow works: escape both pins first, then join with an elbow.
    a2, b2 = step(a, adir, ESC), step(b, bdir, ESC)
    elbow = (b2[0], a2[1]) if is_h(adir) else (a2[0], b2[1])
    return simplify([a, a2, elbow, b2, b])


def trunk(taps, axis, coord, esc=ESC):
    """A straight trunk with a perpendicular drop from each tap.

    `taps` is a list of (tip, outward_direction). `axis` is "h" (trunk runs
    horizontally at y=`coord`) or "v" (vertically at x=`coord`). A tap already
    pointing at the trunk drops straight onto it; one pointing along it escapes
    first and then turns. Returns a list of polylines -- the drops, plus the
    trunk itself spanning every landing point.
    """
    if axis not in ("h", "v"):
        raise ValueError(f"axis must be 'h' or 'v', not {axis!r}")
    along, across = (0, 1) if axis == "h" else (1, 0)

    polys, landings = [], []
    for tip, d in taps:
        tip = (round(tip[0], 4), round(tip[1], 4))
        if (is_h(d) and axis == "v") or (not is_h(d) and axis == "h"):
            # Pointing at the trunk: drop straight on.
            land = list(tip)
            land[across] = coord
            land = (round(land[0], 4), round(land[1], 4))
            polys.append(simplify([tip, land]))
        else:
            # Pointing along the trunk: escape, then turn onto it.
            mid = step(tip, d, esc)
            land = list(mid)
            land[across] = coord
            land = (round(land[0], 4), round(land[1], 4))
            polys.append(simplify([tip, mid, land]))
        landings.append(land)

    lo = min(l[along] for l in landings)
    hi = max(l[along] for l in landings)
    if hi - lo > 1e-6:
        ends = [[0, 0], [0, 0]]
        for e, v in zip(ends, (lo, hi)):
            e[along], e[across] = v, coord
        polys.append([tuple(ends[0]), tuple(ends[1])])
    return [p for p in polys if len(p) > 1]


# ---------------------------------------------------------------------------
# Junctions
# ---------------------------------------------------------------------------

def on_segment(p, seg):
    """Is `p` strictly between the endpoints of the orthogonal segment `seg`?"""
    (x1, y1), (x2, y2) = seg
    x, y = p
    if abs(x1 - x2) < 1e-6:                       # vertical
        return abs(x - x1) < 1e-6 and min(y1, y2) + 1e-6 < y < max(y1, y2) - 1e-6
    if abs(y1 - y2) < 1e-6:                       # horizontal
        return abs(y - y1) < 1e-6 and min(x1, x2) + 1e-6 < x < max(x1, x2) - 1e-6
    return False


def junctions(segs, pins=()):
    """Points KiCad needs a junction dot on.

    Three rules: three or more wire ends meeting at a point; a wire end landing
    part-way along another wire (a T-tap); and a *pin* landing part-way along a
    wire -- a pin at a wire's end connects on its own, but one touching the
    middle of a wire does not, and silently forms no net.

    A plain crossing -- two segments passing over each other with no endpoint
    involved -- is not a connection and must never get a dot.
    """
    ends = {}
    for a, b in segs:
        for p in (a, b):
            ends.setdefault(key(p), [p, 0])[1] += 1

    out = set()
    for k, (p, n) in ends.items():
        if n >= 3 or any(on_segment(p, s) for s in segs):
            out.add(k)
    for p in pins:
        if any(on_segment(p, s) for s in segs):
            out.add(key(p))
    return sorted(out)


def crossings(segs):
    """Segment pairs that cross where no connection is intended.

    A T-tap lands on a junction and is a connection, not a crossing, so
    junction points are excluded -- otherwise every trunk drop would be counted
    as readability debt.
    """
    dots = set(junctions(segs))
    ends = [{key(a), key(b)} for a, b in segs]
    hits = []
    for i, (a, b) in enumerate(segs):
        for j in range(i + 1, len(segs)):
            c, d = segs[j]
            if ends[i] & ends[j]:
                continue
            h, v = (a, b), (c, d)
            if abs(a[0] - b[0]) < 1e-6:
                h, v = v, h
            if abs(h[0][1] - h[1][1]) > 1e-6 or abs(v[0][0] - v[1][0]) > 1e-6:
                continue                          # parallel, or both same axis
            x, y = v[0][0], h[0][1]
            if key((x, y)) in dots:
                continue
            if (min(h[0][0], h[1][0]) - 1e-6 < x < max(h[0][0], h[1][0]) + 1e-6 and
                    min(v[0][1], v[1][1]) - 1e-6 < y < max(v[0][1], v[1][1]) + 1e-6):
                hits.append(((x, y), i, j))
    return hits
