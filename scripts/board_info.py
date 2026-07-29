"""Compact summary of a .kicad_pcb — outline, nets, footprints, zones, tracks.

Run under the Windows KiCad interpreter:
    "$KICAD_PY" board_info.py board.kicad_pcb
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import pcbnew


def mm(value: int) -> float:
    return pcbnew.ToMM(value)


def describe_outline(board: pcbnew.BOARD) -> str:
    """Board extents. Uses the built-in bbox, which handles arcs and circles."""
    box = board.GetBoardEdgesBoundingBox()
    if box.GetWidth() == 0 and box.GetHeight() == 0:
        return "  (no Edge.Cuts outline)"
    shapes = Counter(
        type(d).__name__
        for d in board.GetDrawings()
        if hasattr(d, "GetLayer") and d.GetLayer() == pcbnew.Edge_Cuts
    )
    kinds = ", ".join(f"{n}x{k}" for k, n in sorted(shapes.items())) or "none"
    return (
        f"  {mm(box.GetWidth()):.3f} x {mm(box.GetHeight()):.3f} mm"
        f"  origin ({mm(box.GetX()):.3f}, {mm(box.GetY()):.3f})\n"
        f"  Edge.Cuts items: {kinds}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--footprints", action="store_true", help="list every footprint")
    parser.add_argument("--nets", action="store_true", help="list every net")
    args = parser.parse_args()

    board = pcbnew.LoadBoard(str(args.board))

    print(f"board: {args.board}")
    print(f"kicad: {pcbnew.GetBuildVersion()}")
    print(f"layers: {board.GetCopperLayerCount()} copper")
    print("outline:")
    print(describe_outline(board))

    nets = [n for n in board.GetNetsByName().keys() if str(n)]
    print(f"\nnets: {len(nets)}")
    if args.nets:
        for name in sorted(str(n) for n in nets):
            print(f"  {name}")

    footprints = list(board.GetFootprints())
    print(f"\nfootprints: {len(footprints)}")
    if args.footprints:
        for fp in sorted(footprints, key=lambda f: f.GetReference()):
            pos = fp.GetPosition()
            side = "F" if fp.GetLayer() == pcbnew.F_Cu else "B"
            print(
                f"  {fp.GetReference():<8} {fp.GetValue():<20} {side} "
                f"({mm(pos.x):.2f}, {mm(pos.y):.2f}) {fp.GetFPIDAsString()}"
            )
    else:
        by_prefix = Counter("".join(c for c in f.GetReference() if c.isalpha()) for f in footprints)
        if by_prefix:
            print("  " + ", ".join(f"{p}:{n}" for p, n in sorted(by_prefix.items())))

    zones = list(board.Zones())
    print(f"\nzones: {len(zones)}")
    for zone in zones:
        net = zone.GetNetname() or "<UNNETTED — likely a bug>"
        area = pcbnew.ToMM(pcbnew.ToMM(zone.GetFilledArea()))
        print(
            f"  {board.GetLayerName(zone.GetLayer()):<10} net={net:<12} "
            f"filled={zone.IsFilled()} area={area:.1f} mm2"
        )

    tracks = list(board.GetTracks())
    vias = [t for t in tracks if isinstance(t, pcbnew.PCB_VIA)]
    print(f"\ntracks: {len(tracks) - len(vias)} segments, {len(vias)} vias")

    # KiCad 10 requires the visible-only flag explicitly.
    unconnected = board.GetConnectivity().GetUnconnectedCount(False)
    print(f"unconnected ratsnest items: {unconnected}")


if __name__ == "__main__":
    main()
