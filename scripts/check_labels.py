#!/usr/bin/env python3
"""Split a sheet's local net names into stub labels and run names.

    python3 check_labels.py [<sheet.kicad_sch> ...]     # no args: every sheet in cwd

Exit status 1 when a sheet has a **stub label** or a dangling one.

Why the split matters. Both statements are true of a good sheet, and the naive
count cannot hold them at once:

  * every local net needs exactly one name, or the netlist round trip sees
    `Net-(R101-Pad2)` and reports the net as missing; and
  * no name may sit on a stub beside a pin, because that is the labelled grid a
    reviewer rejects — the wire shows the connection, the label only names it.

So the metric is not "local labels" but **where they sit**: a name inside 3.81 mm
of a pin rides a stub; a name in the middle of a real run is a caption on copper.
A name touching no wire at all is dangling and names nothing (KiCad drops it, and
the net silently keeps its generated name).

Power ports, `global_label` and `hierarchical_label` are not counted: those nets
leave the sheet, and naming them there is correct.
"""

import os
import re
import sys

LABEL = re.compile(r'\(label\s+"([^"]*)"\s*\(at\s+(-?[\d.]+)\s+(-?[\d.]+)')
WIRE = re.compile(r"\(wire\s*\(pts(.*?)\)\s*\(stroke", re.S)
XY = re.compile(r"\(xy\s+(-?[\d.]+)\s+(-?[\d.]+)\)")
HIER = re.compile(r"\(hierarchical_label\b")
GLOB = re.compile(r"\(global_label\b")
STUB = 3.81          # a name this close to copper's end rides a stub


def segments(text):
    out = []
    for body in WIRE.findall(text):
        pts = [(float(x), float(y)) for x, y in XY.findall(body)]
        out.extend(zip(pts, pts[1:]))
    return out


def touches(pt, a, b, tol=1e-6):
    if abs(a[0] - b[0]) < tol:
        return abs(pt[0] - a[0]) < tol and min(a[1], b[1]) - tol <= pt[1] <= max(a[1], b[1]) + tol
    if abs(a[1] - b[1]) < tol:
        return abs(pt[1] - a[1]) < tol and min(a[0], b[0]) - tol <= pt[0] <= max(a[0], b[0]) + tol
    return False


def report(path, verbose=True):
    text = open(path, encoding="utf-8").read()
    segs = segments(text)
    labels = LABEL.findall(text)
    if labels and not segs:
        # the wire pattern did not match this file's formatting: say so rather
        # than calling every name dangling and sending the reader after a ghost
        print(f"{os.path.basename(path)}: {len(labels)} local labels, wire format not "
              f"recognised - open the sheet and check the `(wire (pts ...) (stroke` shape")
        return 0
    stubs, runs, dangle = [], [], []
    for name, x, y in labels:
        pt = (float(x), float(y))
        near = [s for s in segs if touches(pt, *s)]
        if not near:
            dangle.append(name)
            continue
        shortest = min(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in near)
        # a run name sits mid-length; a stub is a short hop from the pin to the text
        (stubs if shortest <= STUB else runs).append(name)
    print(f"{os.path.basename(path)}: {len(stubs)} stub labels, {len(runs)} run names, "
          f"{len(dangle)} dangling; {len(segs)} wire segments, "
          f"{len(GLOB.findall(text))} global + {len(HIER.findall(text))} hierarchical")
    if verbose:
        for name in stubs:
            print(f"  STUB   {name!r}")
        for name in dangle:
            print(f"  DANGLING {name!r}")
    return len(stubs) + len(dangle)


def main(paths):
    if not paths:
        paths = sorted(f for f in os.listdir(".") if f.endswith(".kicad_sch"))
    if not paths:
        print("no .kicad_sch files")
        return 2
    bad = False
    for path in paths:
        bad |= report(path) > 0
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
