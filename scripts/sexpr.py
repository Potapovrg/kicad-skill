"""Minimal S-expression reader/writer for KiCad files.

Lists become python lists; atoms become `Sym` (bare token) or `str` (quoted string).
Keeping the two distinct is what lets us round-trip `(hide yes)` vs `(name "yes")`.
"""


class Sym(str):
    """A bare, unquoted S-expression token."""
    __slots__ = ()


def parse(text, pos=0):
    """Parse one S-expression starting at `pos`. Returns (value, next_pos)."""
    n = len(text)
    while pos < n and text[pos] in " \t\r\n":
        pos += 1
    if pos >= n:
        raise ValueError("unexpected end of input")

    if text[pos] == "(":
        pos += 1
        out = []
        while True:
            while pos < n and text[pos] in " \t\r\n":
                pos += 1
            if pos >= n:
                raise ValueError("unterminated list")
            if text[pos] == ")":
                return out, pos + 1
            val, pos = parse(text, pos)
            out.append(val)

    if text[pos] == '"':
        pos += 1
        buf = []
        while text[pos] != '"':
            if text[pos] == "\\":
                esc = text[pos + 1]
                buf.append({"n": "\n", "t": "\t"}.get(esc, esc))
                pos += 2
            else:
                buf.append(text[pos])
                pos += 1
        return "".join(buf), pos + 1

    start = pos
    while pos < n and text[pos] not in " \t\r\n()":
        pos += 1
    return Sym(text[start:pos]), pos


def parse_all(text):
    """Parse the single top-level expression of a KiCad file."""
    val, _ = parse(text, 0)
    return val


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def dumps(node, indent=0):
    """Serialise back to KiCad's tab-indented style."""
    pad = "\t" * indent
    if isinstance(node, Sym):
        return pad + str(node)
    if isinstance(node, str):
        return pad + quote(node)
    if isinstance(node, (int, float)):
        return pad + fmt_num(node)

    # A list. Render on one line when it holds no sub-lists and stays short.
    if not any(isinstance(x, list) for x in node):
        inner = " ".join(dumps(x, 0) for x in node)
        if len(inner) < 100:
            return pad + "(" + inner + ")"

    parts = []
    head = node[0] if node else None
    if head is not None and not isinstance(head, list):
        first = dumps(head, 0)
        rest = []
        i = 1
        # keep leading scalars on the head line
        while i < len(node) and not isinstance(node[i], list):
            rest.append(dumps(node[i], 0))
            i += 1
        parts.append(pad + "(" + " ".join([first] + rest))
        for x in node[i:]:
            parts.append(dumps(x, indent + 1))
    else:
        parts.append(pad + "(")
        for x in node:
            parts.append(dumps(x, indent + 1))
    parts.append(pad + ")")
    return "\n".join(parts)


def fmt_num(v):
    """KiCad writes numbers without trailing zeros but keeps a bare int as int."""
    if isinstance(v, int):
        return str(v)
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-") else "0"


def find(node, key):
    """First direct child list whose head is `key`."""
    for x in node:
        if isinstance(x, list) and x and x[0] == key:
            return x
    return None


def find_all(node, key):
    return [x for x in node if isinstance(x, list) and x and x[0] == key]


def val(node, key, default=None):
    """Value of `(key value)` among direct children."""
    hit = find(node, key)
    return hit[1] if hit and len(hit) > 1 else default
