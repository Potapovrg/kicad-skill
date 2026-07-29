"""Create a blank .kicad_pcb with a rectangular Edge.Cuts outline.

A scratch target for testing scripts and DRC. Real boards should come from a
schematic so that they carry a netlist — see references/gotchas.md on why nets
synthesised in a script do not reliably persist.

    "$KICAD_PY" new_board.py test.kicad_pcb --width 50 --height 30
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pcbnew


def vec_mm(x_mm: float, y_mm: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm))


def add_outline(
    board: pcbnew.BOARD, x: float, y: float, width: float, height: float, line_mm: float
) -> None:
    corners = [
        (x, y),
        (x + width, y),
        (x + width, y + height),
        (x, y + height),
        (x, y),
    ]
    for start, end in zip(corners, corners[1:]):
        segment = pcbnew.PCB_SHAPE(board)
        segment.SetShape(pcbnew.SHAPE_T_SEGMENT)
        segment.SetLayer(pcbnew.Edge_Cuts)
        segment.SetStart(vec_mm(*start))
        segment.SetEnd(vec_mm(*end))
        segment.SetWidth(pcbnew.FromMM(line_mm))
        board.Add(segment)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--width", type=float, default=50.0, help="mm")
    parser.add_argument("--height", type=float, default=30.0, help="mm")
    parser.add_argument("--origin-x", type=float, default=100.0, help="mm")
    parser.add_argument("--origin-y", type=float, default=100.0, help="mm")
    parser.add_argument("--line-width-mm", type=float, default=0.1)
    parser.add_argument("--copper-layers", type=int, default=2)
    parser.add_argument("--force", action="store_true", help="overwrite an existing file")
    args = parser.parse_args()

    if args.board.exists() and not args.force:
        raise SystemExit(f"{args.board} exists; pass --force to overwrite")

    board = pcbnew.BOARD()
    board.SetCopperLayerCount(args.copper_layers)
    add_outline(
        board, args.origin_x, args.origin_y, args.width, args.height, args.line_width_mm
    )

    out = args.board.resolve()
    board.SetFileName(str(out))
    pcbnew.SaveBoard(str(out), board)

    box = board.GetBoardEdgesBoundingBox()
    print(
        f"wrote {args.board}: "
        f"{pcbnew.ToMM(box.GetWidth()):.3f} x {pcbnew.ToMM(box.GetHeight()):.3f} mm, "
        f"{args.copper_layers} copper layers"
    )


if __name__ == "__main__":
    main()
