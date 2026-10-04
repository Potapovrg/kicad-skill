"""Read KiCad symbol libraries: locate symbols, extract pin geometry.

The generator places net-label stubs on pins, so it needs each pin's exact
position in symbol space plus its orientation.
"""

import math
import os

from sexpr import Sym, find_all, parse_all, val

_NATIVE_SYMBOLS = "/usr/share/kicad/symbols"
_WINDOWS_SYMBOLS = "/mnt/c/Program Files/KiCad/10.0/share/kicad/symbols"
KICAD_SHARE = os.environ.get("KICAD_SYMBOL_DIR") or (
    _NATIVE_SYMBOLS if os.path.isdir(_NATIVE_SYMBOLS) else _WINDOWS_SYMBOLS
)

_LIB_CACHE = {}


class Pin:
    __slots__ = ("number", "name", "etype", "x", "y", "angle", "length")

    def __init__(self, number, name, etype, x, y, angle, length):
        self.number, self.name, self.etype = number, name, etype
        self.x, self.y, self.angle, self.length = x, y, angle, length

    @property
    def tip(self):
        """Connection point, in symbol space.

        In KiCad symbol files a pin's `(at ...)` IS the electrical connection
        point; `length` only describes how far the graphic reaches back toward
        the body. Do not offset by length.
        """
        return (round(self.x, 4), round(self.y, 4))

    def __repr__(self):
        return f"<Pin {self.number} {self.name} {self.etype} at {self.tip}>"


class Symbol:
    def __init__(self, lib_id, node, base=None):
        self.lib_id = lib_id
        self.node = node
        self.base = base
        # A derived symbol ("extends") carries no graphics or pins of its own;
        # it inherits them wholesale from its parent and only overrides properties.
        self.pins = list(base.pins) if base is not None else []
        for unit in find_all(node, Sym("symbol")):
            for p in find_all(unit, Sym("pin")):
                etype = str(p[1])
                at = next(x for x in p if isinstance(x, list) and x[0] == Sym("at"))
                length = float(val(p, Sym("length"), 2.54))
                name_node = next(
                    x for x in p if isinstance(x, list) and x[0] == Sym("name")
                )
                num_node = next(
                    x for x in p if isinstance(x, list) and x[0] == Sym("number")
                )
                self.pins.append(
                    Pin(
                        str(num_node[1]),
                        str(name_node[1]),
                        etype,
                        float(at[1]),
                        float(at[2]),
                        float(at[3]) if len(at) > 3 else 0.0,
                        length,
                    )
                )

    def pin(self, number):
        for p in self.pins:
            if p.number == str(number):
                return p
        raise KeyError(f"{self.lib_id}: no pin {number} (have {[p.number for p in self.pins]})")

    def pin_by_name(self, name):
        hits = [p for p in self.pins if p.name == name]
        if not hits:
            raise KeyError(
                f"{self.lib_id}: no pin named {name!r} "
                f"(have {sorted(p.name for p in self.pins)})"
            )
        if len(hits) > 1:
            raise KeyError(f"{self.lib_id}: pin name {name!r} is ambiguous ({len(hits)} pins)")
        return hits[0]

    def pins_by_name(self, name):
        return [p for p in self.pins if p.name == name]

    def prop(self, key, default=None):
        for p in find_all(self.node, Sym("property")):
            if p[1] == key:
                return p[2]
        return default


def load_lib(path):
    if path not in _LIB_CACHE:
        with open(path, encoding="utf-8") as fh:
            _LIB_CACHE[path] = parse_all(fh.read())
    return _LIB_CACHE[path]


LOCAL_LIBS = {}


def register_local(nickname, path):
    LOCAL_LIBS[nickname] = path


def get(lib_id):
    """Fetch a Symbol by 'Lib:Name'."""
    nick, name = lib_id.split(":", 1)
    path = LOCAL_LIBS.get(nick) or os.path.join(KICAD_SHARE, f"{nick}.kicad_sym")
    if not os.path.exists(path):
        raise FileNotFoundError(f"no symbol library {nick!r} at {path}")
    lib = load_lib(path)
    for s in find_all(lib, Sym("symbol")):
        if s[1] == name:
            parent_name = val(s, Sym("extends"))
            base = get(f"{nick}:{parent_name}") if parent_name else None
            return Symbol(lib_id, s, base)
    have = sorted(str(s[1]) for s in find_all(lib, Sym("symbol")))
    raise KeyError(f"{lib_id}: not in {path}. Nearby: {[h for h in have if name[:4] in h][:8]}")


def symbol_node(lib_id):
    """The raw symbol definition, for embedding into a schematic's lib_symbols."""
    return get(lib_id).node


if __name__ == "__main__":
    import sys

    for lib_id in sys.argv[1:]:
        s = get(lib_id)
        print(f"=== {lib_id} ===")
        for p in sorted(s.pins, key=lambda p: (len(p.number), p.number)):
            print(f"   {p.number:>4}  {p.name:14} {p.etype:16} tip={p.tip} rot={p.angle:g}")
