"""
Minimal DSL for generating Power Apps Source Code YAML ("paste" format).

Every screen of DSV Customer Intelligence is generated from Python so that the
shared shell (sidebar, header, banners, dialogs) is identical on every screen,
control names are guaranteed unique, and the output can be validated
mechanically (see tools/validate.py).

Formulas are written as Power Fx text WITHOUT the leading "="; the emitter adds
it. Use the token %P% for the screen's control-name prefix.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Control type identifiers (Power Apps Source Code YAML, classic controls)
# ---------------------------------------------------------------------------
LABEL = "Label@2.5.1"
BUTTON = "Classic/Button@2.2.0"
TEXTINPUT = "Classic/TextInput@2.3.2"
DROPDOWN = "Classic/DropDown@2.3.1"
DATEPICKER = "Classic/DatePicker@2.6.0"
TOGGLE = "Classic/Toggle@2.1.0"
IMAGE = "Image@2.2.3"
GALLERY = "Gallery@2.15.0"
CONTAINER = "GroupContainer@1.5.0"  # current version per Power Apps Studio (02/12/2026)
TIMER = "Timer@2.1.0"

FONT = "Font.'Segoe UI'"


class Ctl:
    """A control node."""

    def __init__(self, name, ctype, props=None, children=None, variant=None):
        self.name = name
        self.ctype = ctype
        self.props = dict(props or {})
        self.children = [c for c in (children or []) if c is not None]
        self.variant = variant


def sub(text, p):
    return text.replace("%P%", p)


# ---------------------------------------------------------------------------
# YAML emitter
# ---------------------------------------------------------------------------
_SAFE_PLAIN = re.compile(r"^=[A-Za-z0-9_.()+\-*/<>!&|, ]*$")


def _split_top(args):
    parts, depth, cur, i, q = [], 0, "", 0, False
    while i < len(args):
        ch = args[i]
        if ch == '"':
            q = not q
        elif not q and ch in "({[":
            depth += 1
        elif not q and ch in ")}]":
            depth -= 1
        if ch == "," and depth == 0 and not q:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    parts.append(cur)
    return parts


# Collections that are only ever filled with ClearCollect (never Collect/Patch/Remove/Clear). App Checker
# reports each one ("collection is never updated – use a variable"). tools/build.py determines the set from the
# generated app and fix_fx() then writes Set(name, ...) instead of ClearCollect(name, ...).
READONLY_COLS = set()


def to_vars(text):
    """ClearCollect(colX, a) -> Set(colX, a); ClearCollect(colX, r1, r2) -> Set(colX, Table(r1, r2))."""
    if not READONLY_COLS:
        return text
    out, i = [], 0
    pat = re.compile(r"\bClearCollect\(\s*(col\w+)\s*,")
    while True:
        m = pat.search(text, i)
        if not m:
            out.append(text[i:])
            return "".join(out)
        if m.group(1) not in READONLY_COLS:
            out.append(text[i:m.end()])
            i = m.end()
            continue
        k, depth, q = m.end(), 1, False
        while depth:
            ch = text[k]
            if ch == '"':
                q = not q
            elif not q and ch in "({[":
                depth += 1
            elif not q and ch in ")}]":
                depth -= 1
            k += 1
        args = _split_top(text[m.end():k - 1])
        body = args[0] if len(args) == 1 else "Table(" + ",".join(args).lstrip() + ")"
        out.append(text[i:m.start()] + f"Set({m.group(1)}," + to_vars(body) + ")")
        i = k


def fix_fx(text):
    """All emitted formulas: read-only collections as variables, then the SortByColumns fix."""
    return _fix_sort(to_vars(text))


def _fix_sort(text):
    """Studio-confirmed fix-ups applied to every emitted formula.

    SortByColumns only accepts column names as text ("col"), even where AddColumns/GroupBy/ShowColumns
    accept bare identifiers (Studio error PA ErrInvalidName, 02/12/2026). Bare column-name arguments are
    therefore quoted; SortOrder.* arguments are left alone."""
    out, i = [], 0
    key = "SortByColumns("
    while True:
        j = text.find(key, i)
        if j < 0:
            out.append(text[i:])
            return "".join(out)
        out.append(text[i:j + len(key)])
        k, depth, q = j + len(key), 1, False
        while depth:
            ch = text[k]
            if ch == '"':
                q = not q
            elif not q and ch in "({[":
                depth += 1
            elif not q and ch in ")}]":
                depth -= 1
            k += 1
        args = _split_top(text[j + len(key):k - 1])
        fixed = [_fix_sort(args[0])]
        for a in args[1:]:
            m = re.fullmatch(r"(\s*)([A-Za-z_][A-Za-z0-9_]*)(\s*)", a)
            if m and not m.group(2).startswith("SortOrder"):
                a = f'{m.group(1)}"{m.group(2)}"{m.group(3)}'
            fixed.append(a)
        out.append(",".join(fixed) + ")")
        i = k


PT_PER_PX = 0.85  # Power Apps font Size is in points. 0.75 = exact px size; 0.85 = ~13 % larger for readability
                  # (requested 02/12/2026). tools/validate.py checks every label height against this factor.


def px_to_pt(value):
    """Convert a design font size in px to Power Apps points. Handles plain numbers and the header's
    responsive If(App.Width < n, a, b) form."""
    v = str(value).strip()
    conv = lambda m: f"{round(float(m) * PT_PER_PX, 1):g}"
    if re.fullmatch(r"\d+(\.\d+)?", v):
        return conv(v)
    m = re.fullmatch(r"If\(App\.Width < (\d+), (\d+(?:\.\d+)?), (\d+(?:\.\d+)?)\)", v)
    if m:
        return f"If(App.Width < {m.group(1)}, {conv(m.group(2))}, {conv(m.group(3))})"
    return v


def _match_back(text, j):
    """Start index of the primary expression ending at text[j] (inclusive)."""
    k = j
    if text[k] == ")":
        depth = 0
        while k >= 0:
            if text[k] == ")":
                depth += 1
            elif text[k] == "(":
                depth -= 1
                if depth == 0:
                    break
            k -= 1
        k -= 1
        while k >= 0 and (text[k].isalnum() or text[k] in "_."):
            k -= 1
        return k + 1
    while k >= 0 and (text[k].isalnum() or text[k] in "_.@"):
        k -= 1
    return k + 1


def _match_fwd(text, i):
    """End index (exclusive) of the primary expression starting at text[i]."""
    k = i
    while k < len(text) and (text[k].isalnum() or text[k] in "_.@"):
        k += 1
    if k < len(text) and text[k] == "(":
        depth = 0
        while k < len(text):
            if text[k] == "(":
                depth += 1
            elif text[k] == ")":
                depth -= 1
                if depth == 0:
                    return k + 1
            k += 1
    return k


def safe_divisions(text):
    """Rewrite every `a / b` whose divisor is not a numeric literal to
    `If(Coalesce(b, 0) = 0, 0, a / b)`. Guarantees that no formula can raise "division by zero", including
    Studio's design-time evaluation of gallery templates with blank ThisItem values (Runtime errors,
    App checker 02/12/2026). String literals and // comments are left untouched."""
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            j = i + 1
            while j < n:
                if text[j] == '"':
                    if j + 1 < n and text[j + 1] == '"':
                        j += 2
                        continue
                    break
                j += 1
            out.append(text[i:j + 1])
            i = j + 1
            continue
        if text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(text[i:j])
            i = j
            continue
        if ch == "/":
            # left operand: last primary already emitted
            done = "".join(out)
            lj = len(done) - 1
            while lj >= 0 and done[lj] == " ":
                lj -= 1
            ri = i + 1
            while ri < n and text[ri] == " ":
                ri += 1
            if lj >= 0 and ri < n and (done[lj].isalnum() or done[lj] in "_)") and \
                    (text[ri].isalpha() or text[ri] in "_("):
                ls = _match_back(done, lj)
                re_ = _match_fwd(text, ri)
                left, right = done[ls:lj + 1], text[ri:re_]
                right = safe_divisions(right)
                if not re.fullmatch(r"\d+(\.\d+)?", right):
                    out = [done[:ls], f"If(Coalesce({right}, 0) = 0, 0, {left} / {right})"]
                    i = re_
                    continue
        out.append(ch)
        i += 1
    return "".join(out)


def _emit_value(key, value, ind):
    if key == "Size":
        value = px_to_pt(value)
    s = "=" + safe_divisions(fix_fx(str(value).strip("\n")))
    pad = " " * ind
    if "\n" not in s and _SAFE_PLAIN.match(s) and ": " not in s and not s.endswith(":"):
        return [f"{pad}{key}: {s}"]
    out = [f"{pad}{key}: |-"]
    for line in s.split("\n"):
        out.append((pad + "  " + line).rstrip() if line.strip() else "")
    return out


def _emit_control(c: Ctl, ind):
    pad = " " * ind
    lines = [f"{pad}- {c.name}:", f"{pad}    Control: {c.ctype}"]
    if c.variant:
        lines.append(f"{pad}    Variant: {c.variant}")
    if c.props:
        lines.append(f"{pad}    Properties:")
        for k, v in c.props.items():
            lines += _emit_value(k, v, ind + 6)
    if c.children:
        lines.append(f"{pad}    Children:")
        for ch in c.children:
            lines += _emit_control(ch, ind + 6)
    return lines


def emit_screen(name, props, children):
    lines = ["Screens:", f"  {name}:", "    Properties:"]
    for k, v in props.items():
        lines += _emit_value(k, v, 6)
    lines.append("    Children:")
    for ch in children:
        lines += _emit_control(ch, 6)
    return "\n".join(lines) + "\n"


def walk(ctl):
    yield ctl
    for ch in ctl.children:
        yield from walk(ch)


# ---------------------------------------------------------------------------
# Primitive builders
# ---------------------------------------------------------------------------
def lbl(name, text, color="varT.text", size=13, weight="FontWeight.Normal", auto=False, **kw):
    """auto=True: the label grows with its wrapped text (AutoHeight); `Height` is then only the one-line fallback.
    Containers holding such labels compute their Height from the label's real Height (see box())."""
    props = {
        "Text": text,
        "Color": color,
        "Size": str(size),
        "Font": FONT,
        "FontWeight": weight,
        "VerticalAlign": "VerticalAlign.Middle",
        "PaddingLeft": "0",
        "PaddingRight": "0",
        "PaddingTop": "0",
        "PaddingBottom": "0",
    }
    props.update(kw)
    if auto:
        props.update({"AutoHeight": "true", "Wrap": "true", "VerticalAlign": "VerticalAlign.Top"})
        props.setdefault("FillPortions", "0")  # in a vertical stack; a value label in a row passes FillPortions 1
    return Ctl(name, LABEL, props)


def svg_icon_uri(icon_expr, color_expr, stroke="1.75"):
    """Power Fx expression producing a data-URI for a Lucide-style outline icon."""
    return (
        "\"data:image/svg+xml;utf8,\" & EncodeUrl(\"<svg xmlns='http://www.w3.org/2000/svg' "
        "width='24' height='24' viewBox='0 0 24 24' fill='none' stroke='\" & "
        f"{color_expr} & \"' stroke-width='{stroke}' stroke-linecap='round' stroke-linejoin='round'>\" & "
        f"{icon_expr} & \"</svg>\")"
    )


def icon(name, icon_key, color="varT.hText2", size=18, tooltip=None, onselect=None, **kw):
    expr = f"Ico.{icon_key}" if re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", icon_key) else icon_key
    props = {
        "Image": svg_icon_uri(expr, color),
        "ImagePosition": "ImagePosition.Fit",
        "Width": str(size),
        "Height": str(size),
        "PaddingTop": "0",
        "PaddingBottom": "0",
        "PaddingLeft": "0",
        "PaddingRight": "0",
    }
    if tooltip:
        props["Tooltip"] = tooltip
    if onselect:
        props["OnSelect"] = onselect
        props["FocusedBorderThickness"] = "0"
    props.update(kw)
    return Ctl(name, IMAGE, props)


def spinner(name, size=16, **kw):
    img = (
        "\"data:image/svg+xml;utf8,\" & EncodeUrl(\"<svg xmlns='http://www.w3.org/2000/svg' width='24' height='24' "
        "viewBox='0 0 24 24' fill='none'><circle cx='12' cy='12' r='9' stroke='\" & varT.hBorder & \"' stroke-width='2.5'/>"
        "<path d='M21 12a9 9 0 0 0-9-9' stroke='\" & varT.hAccent & \"' stroke-width='2.5' stroke-linecap='round'>"
        "<animateTransform attributeName='transform' type='rotate' from='0 12 12' to='360 12 12' dur='0.9s' "
        "repeatCount='indefinite'/></path></svg>\")"
    )
    props = {"Image": img, "ImagePosition": "ImagePosition.Fit", "Width": str(size), "Height": str(size)}
    props.update(kw)
    return Ctl(name, IMAGE, props)


def dot(name, color_expr, size=8, **kw):
    img = (
        "\"data:image/svg+xml;utf8,\" & EncodeUrl(\"<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10' "
        f"viewBox='0 0 10 10'><circle cx='5' cy='5' r='4' fill='\" & {color_expr} & \"'/></svg>\")"
    )
    props = {"Image": img, "ImagePosition": "ImagePosition.Fit", "Width": str(size), "Height": str(size)}
    props.update(kw)
    return Ctl(name, IMAGE, props)


def box(name, children=None, direction="Vertical", gap=0, pad=(0, 0, 0, 0), fill="RGBA(0,0,0,0)",
        radius=0, border=None, align="LayoutAlignItems.Stretch", justify="LayoutJustifyContent.Start",
        wrap=False, scroll=False, shadow="DropShadow.None", **kw):
    """Auto-layout container. pad = (top, right, bottom, left)."""
    props = {
        "LayoutDirection": f"LayoutDirection.{direction}",
        "LayoutAlignItems": align,
        "LayoutJustifyContent": justify,
        "LayoutGap": str(gap),
        "PaddingTop": str(pad[0]),
        "PaddingRight": str(pad[1]),
        "PaddingBottom": str(pad[2]),
        "PaddingLeft": str(pad[3]),
        "Fill": fill,
        "DropShadow": shadow,
        "RadiusTopLeft": str(radius),
        "RadiusTopRight": str(radius),
        "RadiusBottomLeft": str(radius),
        "RadiusBottomRight": str(radius),
        "BorderColor": border or "RGBA(0,0,0,0)",
        "BorderThickness": "1" if border else "0",
    }
    if wrap:
        props["LayoutWrap"] = "true"
    if scroll:
        props["LayoutOverflowY"] = "LayoutOverflow.Scroll"
    props.update(kw)
    # Studio treats a missing FillPortions as 1 (the child then stretches). A child with a fixed size along
    # the layout direction must therefore get FillPortions=0 explicitly (confirmed in Studio 02/12/2026).
    #
    # Studio also applies defaults to every auto-layout child: LayoutMinWidth=150 and LayoutMinHeight=40
    # (read from a Studio-saved .msapp, Controls/*.json DynamicProperties, 02/12/2026). Those minimums
    # override smaller Width/Height values, so every child gets explicit minimums of 0 unless a minimum was
    # set on purpose (e.g. LayoutMinWidth for responsive wrapping).
    size_key = "Width" if direction == "Horizontal" else "Height"
    item_align = {"LayoutAlignItems.Center": "AlignInContainer.Center", "LayoutAlignItems.Start": "AlignInContainer.Start",
                  "LayoutAlignItems.End": "AlignInContainer.End"}.get(align)
    for ch in (children or []):
        if ch is None:
            continue
        # A container child of a Center/Start/End row was rendered stretched to the row height (segmented control
        # in Indstillinger: 42 px box drawn 56 px, 02/12/2026). The alignment is therefore set explicitly.
        if item_align and ch.ctype == CONTAINER:
            ch.props.setdefault("AlignInContainer", item_align)
        if "FillPortions" not in ch.props:
            ch.props["FillPortions"] = "0" if size_key in ch.props else "1"
        ch.props.setdefault("LayoutMinWidth", "0")
        ch.props.setdefault("LayoutMinHeight", "0")
    # A container without Height defaults to 200 px in Studio. A vertical stack whose children all have a
    # fixed height gets its exact content height: a number when everything is fixed, otherwise a formula over
    # the children's real heights (auto-height labels, nested stacks) and visibility.
    # Height="auto" on a horizontal (non-stretch) row = tallest child + padding.
    kids = [c for c in (children or []) if c is not None]
    grows = False
    if direction == "Vertical" and "Height" not in props and not scroll:  # scroll areas fill the screen
        h = content_height(kids, gap, pad)
        if h is not None:
            props["Height"] = h
            grows = not h.isdigit()
    elif props.get("Height") == "auto" and wrap:
        # Exact line count for the real minimum widths (greedy wrapping, as Studio does). All lines must be the
        # same height: Studio shares a wrapping row's height equally between its lines (measured 02/12/2026).
        assert not any("Visible" in c.props for c in kids), f"{name}: hidden items change the line count"
        hs = {str(c.props.get("Height")) for c in kids}
        assert len(hs) == 1 and hs.pop().isdigit(), f"{name}: wrapping items need one fixed height ({hs})"
        props["Height"] = wrap_exact([min_width(c) for c in kids], int(kids[0].props["Height"]), gap,
                                     f"(Self.Width - {pad[1] + pad[3]})", pad[0] + pad[2])
        grows = True
    elif props.get("Height") == "auto":
        assert direction == "Horizontal" and align != "LayoutAlignItems.Stretch", name
        parts = [child_height(c) for c in kids if "Height" in c.props]
        props["Height"] = f"Max({', '.join(parts)}) + {pad[0] + pad[2]}"
        grows = True
    c = Ctl(name, CONTAINER, props, children, variant="AutoLayout")
    c.grows = grows
    return c


def grows(c):
    """True for content whose height follows its text: auto-height labels and stacks/rows containing them."""
    return c.props.get("AutoHeight") == "true" or getattr(c, "grows", False)


def min_width(c):
    """The width an item needs on a line: its fixed Width, else its LayoutMinWidth."""
    if c.props.get("FillPortions") == "0" and str(c.props.get("Width", "")).isdigit():
        return int(c.props["Width"])
    mw = str(c.props.get("LayoutMinWidth", "0"))
    assert mw.isdigit(), (c.name, mw)
    return int(mw)


def wrap_lines(widths, gap, avail):
    """Number of lines when items of these minimum widths are wrapped greedily into `avail` px."""
    lines, used = 1, -1
    for w in widths:
        need = w if used < 0 else used + gap + w
        if used >= 0 and need > avail:
            lines, used = lines + 1, w
        else:
            used = need
    return lines


def wrap_exact(widths, itemh, gap, width_expr, extra=0):
    """Height formula of a wrapping row: exact line count for every available width (step function)."""
    cands = sorted({sum(widths[i:j + 1]) + gap * (j - i) for i in range(len(widths)) for j in range(i, len(widths))},
                   reverse=True)
    steps = []
    for c in cands:
        n = wrap_lines(widths, gap, c)
        if steps and steps[-1][1] == n:
            steps[-1] = (c, n)  # same line count: extend the step down to this width
        else:
            steps.append((c, n))
    last = len(widths)
    conds = ", ".join(f"wW >= {c}, {n}" for c, n in steps if n != last)
    lines = f"If({conds}, {last})" if conds else str(last)
    return (f"With({{wW: {width_expr}}}, With({{wL: {lines}}}, wL * {itemh} + (wL - 1) * {gap} + {extra}))")


def child_height(c):
    """A child's height as a number or as a reference to its real (rendered) height."""
    h = str(c.props.get("Height", ""))
    return h if h.isdigit() and not grows(c) else f"{c.name}.Height"


def content_height(kids, gap, pad):
    """Height of a vertical stack: None if a child flexes (FillPortions 1) or depends on its parent's height."""
    if not kids or any(c.props.get("FillPortions") != "0" or "Height" not in c.props
                       or "Parent." in str(c.props["Height"]) for c in kids):
        return None
    if all(child_height(c).isdigit() and "Visible" not in c.props for c in kids):
        return str(sum(int(c.props["Height"]) for c in kids) + gap * (len(kids) - 1) + pad[0] + pad[2])
    terms = []
    for c in kids:
        t = f"{child_height(c)} + {gap}" if gap else child_height(c)
        terms.append(f"If({c.name}.Visible, {t}, 0)" if "Visible" in c.props else t)
    return f"Max(0, {' + '.join(terms)} - {gap}) + {pad[0] + pad[2]}"


def mbox(name, children=None, fill="RGBA(0,0,0,0)", radius=0, border=None, shadow="DropShadow.None", **kw):
    """Manual-layout container (used for progress bars, badges, overlays)."""
    props = {
        "Fill": fill,
        "DropShadow": shadow,
        "RadiusTopLeft": str(radius),
        "RadiusTopRight": str(radius),
        "RadiusBottomLeft": str(radius),
        "RadiusBottomRight": str(radius),
        "BorderColor": border or "RGBA(0,0,0,0)",
        "BorderThickness": "1" if border else "0",
    }
    props.update(kw)
    return Ctl(name, CONTAINER, props, children, variant="ManualLayout")


def btn(name, text, onselect, kind="primary", **kw):
    if kind == "primary":
        fill, color, hover, border = "varT.accent", "varT.onAccent", "varT.accentHover", "varT.accent"
    elif kind == "danger":
        fill, color, hover, border = "varT.err", "varT.onAccent", "varT.err", "varT.err"
    else:  # secondary / ghost
        fill, color, hover, border = "varT.card2", "varT.text", "varT.hover", "varT.border"
    props = {
        "Text": text,
        "OnSelect": onselect,
        "Fill": fill,
        "Color": color,
        "HoverFill": hover,
        "HoverColor": color,
        "PressedFill": hover,
        "PressedColor": color,
        "BorderColor": border,
        "HoverBorderColor": border,
        "BorderThickness": "1",
        "DisabledFill": "varT.card2",
        "DisabledColor": "varT.muted",
        "DisabledBorderColor": "varT.border",
        # no focus frame after a click (user request 03/12/2026): focused = normal border
        "FocusedBorderColor": border,
        "FocusedBorderThickness": "1",
        "Font": FONT,
        "FontWeight": "FontWeight.Semibold",
        "Size": "12",
        "RadiusTopLeft": "10",
        "RadiusTopRight": "10",
        "RadiusBottomLeft": "10",
        "RadiusBottomRight": "10",
        "Height": "36",
        "PaddingLeft": "12",
        "PaddingRight": "12",
    }
    props.update(kw)
    return Ctl(name, BUTTON, props)


def ghost_overlay(name, onselect, tooltip='""', radius=10, **kw):
    """Transparent click target placed on top of a visual row/card."""
    props = {
        "Text": '""',
        "OnSelect": onselect,
        "Tooltip": tooltip,
        "Fill": "RGBA(0,0,0,0)",
        "HoverFill": "varT.overlayHover",
        "PressedFill": "varT.overlayHover",
        "BorderColor": "RGBA(0,0,0,0)",
        "HoverBorderColor": "RGBA(0,0,0,0)",
        # no focus frame around cards and rows after a click
        "FocusedBorderColor": "RGBA(0,0,0,0)",
        "FocusedBorderThickness": "0",
        "BorderThickness": "0",
        "DisabledFill": "RGBA(0,0,0,0)",
        "DisabledBorderColor": "RGBA(0,0,0,0)",
        "RadiusTopLeft": str(radius),
        "RadiusTopRight": str(radius),
        "RadiusBottomLeft": str(radius),
        "RadiusBottomRight": str(radius),
        "X": "0",
        "Y": "0",
        "Width": "Parent.Width",
        "Height": "Parent.Height",
    }
    props.update(kw)
    return Ctl(name, BUTTON, props)


def text_input(name, default, hint, **kw):
    props = {
        "Default": default,
        "HintText": hint,
        "Fill": "varT.input",
        "Color": "varT.text",
        "HoverFill": "varT.input",
        "BorderColor": "varT.border",
        "HoverBorderColor": "varT.accent",
        "FocusedBorderColor": "varT.border",
        "FocusedBorderThickness": "1",
        "BorderThickness": "1",
        "Font": FONT,
        "Size": "12",
        "Height": "36",
        "RadiusTopLeft": "10",
        "RadiusTopRight": "10",
        "RadiusBottomLeft": "10",
        "RadiusBottomRight": "10",
        "PaddingLeft": "12",
    }
    props.update(kw)
    return Ctl(name, TEXTINPUT, props)


def dropdown(name, items, default, **kw):
    props = {
        "Items": items,
        "Default": default,
        "Fill": "varT.input",
        "Color": "varT.text",
        "HoverFill": "varT.hover",
        "BorderColor": "varT.border",
        "HoverBorderColor": "varT.accent",
        "FocusedBorderColor": "varT.border",
        "BorderThickness": "1",
        "ChevronBackground": "varT.input",
        "ChevronFill": "varT.text2",
        "ChevronHoverBackground": "varT.hover",
        "ChevronHoverFill": "varT.text",
        "SelectionFill": "varT.sel",
        "SelectionColor": "varT.onSel",
        "PressedFill": "varT.hover",
        "Font": FONT,
        "Size": "12",
        "Height": "36",
        "PaddingLeft": "10",
    }
    props.update(kw)
    return Ctl(name, DROPDOWN, props)


def datepicker(name, default, **kw):
    props = {
        "DefaultDate": default,
        "Format": '"dd/mm/yyyy"',
        "Language": '"da-DK"',
        "StartOfWeek": "StartOfWeek.Monday",
        "Fill": "varT.input",
        "Color": "varT.text",
        "BorderColor": "varT.border",
        "FocusedBorderColor": "varT.border",
        "BorderThickness": "1",
        "IconFill": "varT.text2",
        "IconBackground": "varT.input",
        "DateTimeZone": "DateTimeZone.Local",
        "Font": FONT,
        "Size": "12",
        "Height": "36",
        "PaddingLeft": "10",
    }
    props.update(kw)
    return Ctl(name, DATEPICKER, props)


def toggle(name, default, **kw):
    props = {
        "Default": default,
        "TrueFill": "varT.accent",
        "FalseFill": "varT.border",
        "HandleFill": "varT.card",
        "TrueText": '"Til"',
        "FalseText": '"Fra"',
        "Color": "varT.text2",
        "Font": FONT,
        "Size": "12",
        "Height": "32",
        "Width": "120",
    }
    props.update(kw)
    return Ctl(name, TOGGLE, props)


def gallery(name, items, template_size, children, variant="Vertical", **kw):
    props = {
        "Items": items,
        "TemplateSize": str(template_size),
        "TemplatePadding": "0",
        "TemplateFill": "RGBA(0,0,0,0)",
        "ShowScrollbar": "true",
        "Transition": "Transition.None",
        "BorderThickness": "0",
        "FocusedBorderThickness": "0",
        "Fill": "RGBA(0,0,0,0)",
    }
    props.update(kw)
    return Ctl(name, GALLERY, props, children, variant=variant)


def hidden_button(name, onselect):
    return Ctl(name, BUTTON, {"Text": '"load"', "OnSelect": onselect, "Visible": "false",
                              "X": "0", "Y": "0", "Width": "10", "Height": "10"})


def timer(name, duration, start, on_end):
    return Ctl(name, TIMER, {
        "Duration": duration,
        "Repeat": "true",
        "AutoStart": "false",
        "Start": start,
        "OnTimerEnd": on_end,
        "Visible": "false",
        "X": "0", "Y": "0", "Width": "10", "Height": "10",
    })


# ---------------------------------------------------------------------------
# Layout helpers (formula strings)
# ---------------------------------------------------------------------------
def wrap_height(n, minw, itemh, gap=12, edge=0):
    """Height of a wrapping auto-layout row with n items of minimum width minw. `edge` is the row's inner
    margin on every side (used so that the 1 px border of a child at the edge is not clipped)."""
    w = f"(Self.Width - {2 * edge})" if edge else "Self.Width"
    return (
        f"With({{per: Max(1, Min({n}, RoundDown(({w} + {gap}) / ({minw} + {gap}), 0)))}}, "
        f"RoundUp({n} / per, 0) * {itemh} + (RoundUp({n} / per, 0) - 1) * {gap} + {2 * edge})"
    )


def NUM(expr, fmt="0.0"):
    """Number formatted with invariant culture for SVG coordinates."""
    return f"Text({expr}, \"{fmt}\", \"en-US\")"
