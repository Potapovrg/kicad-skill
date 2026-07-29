"""Add filled copper zones on a named net to the outer layers.

Fails loudly if the net does not exist — an unnetted pour looks correct in
exports but is electrically dead. See references/gotchas.md.

    "$KICAD_PY" add_ground_planes.py board.kicad_pcb --net GND
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pcbnew


def vec_mm(x_mm: float, y_mm: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm))


def resolve_net(board: pcbnew.BOARD, name: str) -> pcbnew.NETINFO_ITEM:
    net = board.FindNet(name)
    if net is None:
        known = sorted(str(n) for n in board.GetNetsByName().keys() if str(n))
        raise SystemExit(
            f"no net named {name!r} on this board.\n"
            f"known nets: {', '.join(known) if known else '(none — board has no netlist)'}"
        )
    return net


def board_bbox_mm(board: pcbnew.BOARD) -> tuple[float, float, float, float]:
    """Edge.Cuts extents. GetBoardEdgesBoundingBox handles arcs and circles correctly."""
    box = board.GetBoardEdgesBoundingBox()
    if box.GetWidth() == 0 or box.GetHeight() == 0:
        raise SystemExit("board has no Edge.Cuts outline; add one before pouring zones")
    left, top = pcbnew.ToMM(box.GetX()), pcbnew.ToMM(box.GetY())
    return left, top, left + pcbnew.ToMM(box.GetWidth()), top + pcbnew.ToMM(box.GetHeight())


def remove_zones_on_net(board: pcbnew.BOARD, net_name: str, layers: set[int]) -> int:
    removed = 0
    for zone in list(board.Zones()):
        if zone.GetNetname() == net_name and zone.GetLayer() in layers:
            board.Remove(zone)
            removed += 1
    return removed


def add_zone(
    board: pcbnew.BOARD,
    layer: int,
    net: pcbnew.NETINFO_ITEM,
    bbox: tuple[float, float, float, float],
    inset: float,
    clearance: float,
    min_thickness: float,
    thermal: bool,
) -> None:
    left, top, right, bottom = bbox
    zone = pcbnew.ZONE(board)
    zone.SetLayer(layer)
    zone.SetNet(net)
    zone.SetAssignedPriority(0)
    zone.SetLocalClearance(pcbnew.FromMM(clearance))
    zone.SetMinThickness(pcbnew.FromMM(min_thickness))
    zone.SetPadConnection(
        pcbnew.ZONE_CONNECTION_THERMAL if thermal else pcbnew.ZONE_CONNECTION_FULL
    )
    zone.SetThermalReliefGap(pcbnew.FromMM(0.25))
    zone.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.30))
    zone.SetFillMode(pcbnew.ZONE_FILL_MODE_POLYGONS)
    for corner in (
        (left + inset, top + inset),
        (right - inset, top + inset),
        (right - inset, bottom - inset),
        (left + inset, bottom - inset),
    ):
        zone.AppendCorner(vec_mm(*corner), -1)
    board.Add(zone)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--net", default="GND")
    parser.add_argument("--inset-mm", type=float, default=0.6, help="pull-back from board edge")
    parser.add_argument("--clearance-mm", type=float, default=0.2)
    parser.add_argument("--min-thickness-mm", type=float, default=0.2)
    parser.add_argument("--thermal", action="store_true", help="thermal relief instead of solid")
    parser.add_argument(
        "--layer", action="append", default=[], help="layer name; repeatable (default F.Cu + B.Cu)"
    )
    args = parser.parse_args()

    board = pcbnew.LoadBoard(str(args.board))
    net = resolve_net(board, args.net)
    bbox = board_bbox_mm(board)

    if args.layer:
        layers = []
        for name in args.layer:
            layer = board.GetLayerID(name)
            if layer < 0:
                raise SystemExit(f"unknown layer {name!r}")
            layers.append(layer)
    else:
        layers = [pcbnew.F_Cu, pcbnew.B_Cu]

    removed = remove_zones_on_net(board, args.net, set(layers))
    for layer in layers:
        add_zone(
            board,
            layer,
            net,
            bbox,
            args.inset_mm,
            args.clearance_mm,
            args.min_thickness_mm,
            args.thermal,
        )

    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(str(args.board), board)

    poured = ", ".join(board.GetLayerName(layer) for layer in layers)
    print(f"replaced {removed} zone(s); poured {args.net} on {poured}")
    for zone in board.Zones():
        if zone.GetNetname() == args.net:
            area = pcbnew.ToMM(pcbnew.ToMM(zone.GetFilledArea()))
            print(f"  {board.GetLayerName(zone.GetLayer()):<8} {area:.1f} mm2")


if __name__ == "__main__":
    main()
