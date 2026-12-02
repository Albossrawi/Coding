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


def fix_fx(text):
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
        fixed = [fix_fx(args[0])]
        for a in args[1:]:
            m = re.fullmatch(r"(\s*)([A-Za-z_][A-Za-z0-9_]*)(\s*)", a)
            if m and not m.group(2).startswith("SortOrder"):
                a = f'{m.group(1)}"{m.group(2)}"{m.group(3)}'
            fixed.append(a)
        out.append(",".join(fixed) + ")")
        i = k


PT_PER_PX = 0.75  # Power Apps font Size is in points; the design (and the HTML preview) is specified in px.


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


def _emit_value(key, value, ind):
    if key == "Size":
        value = px_to_pt(value)
    s = "=" + fix_fx(str(value).strip("\n"))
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
def lbl(name, text, color="varT.text", size=13, weight="FontWeight.Normal", **kw):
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
    for ch in (children or []):
        if ch is None:
            continue
        if "FillPortions" not in ch.props:
            ch.props["FillPortions"] = "0" if size_key in ch.props else "1"
        ch.props.setdefault("LayoutMinWidth", "0")
        ch.props.setdefault("LayoutMinHeight", "0")
    # A container without Height defaults to 200 px in Studio. A vertical stack whose children all have a
    # fixed numeric height gets its exact content height.
    if direction == "Vertical" and "Height" not in props:
        kids = [c for c in (children or []) if c is not None]
        if kids and all(c.props.get("FillPortions") == "0" and str(c.props.get("Height", "")).isdigit()
                        and "Visible" not in c.props for c in kids):
            total = sum(int(c.props["Height"]) for c in kids) + gap * (len(kids) - 1) + pad[0] + pad[2]
            props["Height"] = str(total)
    return Ctl(name, CONTAINER, props, children, variant="AutoLayout")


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
        "FocusedBorderColor": "varT.accent",
        "FocusedBorderThickness": "2",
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
        "FocusedBorderColor": "varT.accent",
        "FocusedBorderThickness": "1",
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
        "FocusedBorderColor": "varT.accent",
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
        "FocusedBorderColor": "varT.accent",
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
        "FocusedBorderColor": "varT.accent",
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
def wrap_height(n, minw, itemh, gap=12):
    """Height of a wrapping auto-layout row with n items of minimum width minw."""
    return (
        f"With({{per: Max(1, Min({n}, RoundDown((Self.Width + {gap}) / ({minw} + {gap}), 0)))}}, "
        f"RoundUp({n} / per, 0) * {itemh} + (RoundUp({n} / per, 0) - 1) * {gap})"
    )


def NUM(expr, fmt="0.0"):
    """Number formatted with invariant culture for SVG coordinates."""
    return f"Text({expr}, \"{fmt}\", \"en-US\")"
