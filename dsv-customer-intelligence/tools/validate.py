"""
Structural validation of the generated Power Apps YAML and Power Fx files.

    python3 tools/validate.py

This is STATIC validation only. It cannot replace opening the app in Power Apps
Studio (formula type checking, delegation warnings, runtime behaviour).

Checks:
  1. YAML parses; no duplicate keys; schema shape Screens > Screen > Properties/Children.
  2. Control types are from the supported set; Variant present where required.
  3. Control names are unique across the whole app.
  4. Every property value is a formula (starts with '=').
  5. Property names are known for the control type (catches typos).
  6. Power Fx lexical balance: (), {}, [], string quotes, 'quoted identifiers'.
  7. References: controls referenced exist on the SAME screen (no cross-screen refs);
     loc* context variables are assigned on the screen; var* globals are Set somewhere;
     col* collections are created somewhere; varT.* tokens and Ico.* icons exist.
"""
import glob
import math
import os
import re
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

COMMON = {"X", "Y", "Width", "Height", "Visible", "DisplayMode", "Tooltip", "FillPortions", "LayoutMinWidth",
          "LayoutMinHeight", "AlignInContainer", "TabIndex", "ContentLanguage"}
# Confirmed by Studio (PA2108, 02/12/2026): GroupContainer has no AccessibleLabel.
ACCESSIBLE = {"Label", "Classic/Button", "Classic/TextInput", "Classic/DropDown", "Classic/DatePicker", "Classic/Toggle",
              "Image", "Gallery", "Rectangle"}
KNOWN = {
    "Label": {"Text", "Color", "Size", "Font", "FontWeight", "VerticalAlign", "Align", "PaddingLeft", "PaddingRight",
              "PaddingTop", "PaddingBottom", "Fill", "Wrap", "AutoHeight", "OnSelect", "Italic", "Underline",
              "BorderColor", "BorderThickness", "Overflow", "LineHeight"},
    "Classic/Button": {"Text", "OnSelect", "Fill", "Color", "HoverFill", "HoverColor", "PressedFill", "PressedColor",
                       "BorderColor", "HoverBorderColor", "BorderThickness", "DisabledFill", "DisabledColor",
                       "DisabledBorderColor", "FocusedBorderColor", "FocusedBorderThickness", "Font", "FontWeight",
                       "Size", "RadiusTopLeft", "RadiusTopRight", "RadiusBottomLeft", "RadiusBottomRight",
                       "PaddingLeft", "PaddingRight", "PaddingTop", "PaddingBottom", "Align", "VerticalAlign",
                       "PressedBorderColor"},
    "Classic/TextInput": {"Default", "HintText", "Fill", "Color", "HoverFill", "BorderColor", "HoverBorderColor",
                          "FocusedBorderColor", "FocusedBorderThickness", "BorderThickness", "Font", "Size",
                          "RadiusTopLeft", "RadiusTopRight", "RadiusBottomLeft", "RadiusBottomRight", "PaddingLeft",
                          "PaddingRight", "OnChange", "DelayOutput", "Format", "Mode", "MaxLength", "Clear",
                          "Reset", "FontWeight", "VerticalAlign", "HoverColor"},
    "Classic/DropDown": {"Items", "Default", "Fill", "Color", "HoverFill", "BorderColor", "HoverBorderColor",
                         "FocusedBorderColor", "BorderThickness", "ChevronBackground", "ChevronFill",
                         "ChevronHoverBackground", "ChevronHoverFill", "SelectionFill", "SelectionColor",
                         "PressedFill", "Font", "Size", "PaddingLeft", "OnChange", "Reset", "AllowEmptySelection",
                         "HoverColor", "PressedColor"},
    # Confirmed by Power Apps Studio (PA2108): HoverBorderColor, CalendarHeaderFill, SelectedDateFill do not exist.
    "Classic/DatePicker": {"DefaultDate", "Format", "Language", "StartOfWeek", "Fill", "Color", "BorderColor",
                           "FocusedBorderColor", "BorderThickness", "IconFill", "IconBackground",
                           "DateTimeZone", "Font", "Size", "PaddingLeft",
                           "OnChange", "Reset", "StartYear", "EndYear", "IsEditable"},
    "Classic/Toggle": {"Default", "TrueFill", "FalseFill", "HandleFill", "TrueText", "FalseText", "Color", "Font",
                       "Size", "OnChange", "OnCheck", "OnUncheck", "Reset", "ShowLabel", "TrueHoverFill",
                       "FalseHoverFill"},
    "Image": {"Image", "ImagePosition", "PaddingTop", "PaddingBottom", "PaddingLeft", "PaddingRight", "OnSelect",
              "Fill", "HoverFill", "Transparency", "RadiusTopLeft", "RadiusTopRight", "RadiusBottomLeft",
              "RadiusBottomRight", "BorderColor", "BorderThickness"},
    "Gallery": {"Items", "TemplateSize", "TemplatePadding", "TemplateFill", "ShowScrollbar", "Transition",
                "BorderThickness", "Fill", "OnSelect", "Default", "WrapCount", "ShowNavigation", "BorderColor",
                "LoadingSpinner", "LoadingSpinnerColor", "DelayItemLoading", "FocusedBorderColor",
                "FocusedBorderThickness"},
    "GroupContainer": {"LayoutDirection", "LayoutAlignItems", "LayoutJustifyContent", "LayoutGap", "PaddingTop",
                       "PaddingRight", "PaddingBottom", "PaddingLeft", "Fill", "DropShadow", "RadiusTopLeft",
                       "RadiusTopRight", "RadiusBottomLeft", "RadiusBottomRight", "BorderColor", "BorderThickness",
                       "LayoutWrap", "LayoutOverflowY", "LayoutOverflowX", "BorderStyle"},
    "Timer": {"Duration", "Repeat", "AutoStart", "Start", "OnTimerEnd", "OnTimerStart", "AutoPause", "Reset"},
    "Rectangle": {"Fill", "OnSelect", "BorderColor", "BorderThickness"},
}
SCREEN_PROPS = {"Fill", "OnVisible", "OnHidden", "LoadingSpinner", "LoadingSpinnerColor", "ImagePosition",
                "BackgroundImage", "Width", "Height"}

errors = []
warnings = []


def err(msg):
    errors.append(msg)


class UniqueKeyLoader(yaml.SafeLoader):
    pass


def _construct_mapping(loader, node, deep=False):
    seen = set()
    for k, _ in node.value:
        key = loader.construct_object(k, deep=deep)
        if key in seen:
            raise yaml.constructor.ConstructorError(None, None, f"duplicate key {key!r}", k.start_mark)
        seen.add(key)
    return loader.construct_mapping(node, deep)


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def strip_strings(fx):
    """Remove string literals and comments; return (code, ok)."""
    out = []
    i = 0
    n = len(fx)
    while i < n:
        c = fx[i]
        if c == '"':
            j = i + 1
            while True:
                if j >= n:
                    return "".join(out), False
                if fx[j] == '"':
                    if j + 1 < n and fx[j + 1] == '"':
                        j += 2
                        continue
                    break
                j += 1
            out.append('""')
            i = j + 1
        elif fx.startswith("//", i):
            j = fx.find("\n", i)
            i = n if j < 0 else j
        elif fx.startswith("/*", i):
            j = fx.find("*/", i)
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out), True


def balance(fx, where):
    code, ok = strip_strings(fx)
    if not ok:
        err(f"{where}: unterminated string literal")
        return code
    if code.count("'") % 2:
        err(f"{where}: unbalanced single quotes")
    stack = []
    pairs = {")": "(", "}": "{", "]": "["}
    for ch in re.sub(r"'[^']*'", "''", code):
        if ch in "({[":
            stack.append(ch)
        elif ch in ")}]":
            if not stack or stack[-1] != pairs[ch]:
                err(f"{where}: unbalanced '{ch}'")
                return code
            stack.pop()
    if stack:
        err(f"{where}: unclosed '{stack[-1]}'")
    return code


def walk_controls(lst, screen, acc, parent_variant=None, parent_props=None):
    for item in lst:
        if not isinstance(item, dict) or len(item) != 1:
            err(f"{screen}: child must be a single-key mapping")
            continue
        name, body = next(iter(item.items()))
        ctype = body.get("Control", "")
        base = ctype.split("@")[0]
        if base not in KNOWN:
            err(f"{screen}/{name}: unsupported control type {ctype}")
        if "@" not in ctype:
            warnings.append(f"{screen}/{name}: control version not pinned")
        if base in ("GroupContainer", "Gallery") and "Variant" not in body:
            err(f"{screen}/{name}: {base} requires Variant")
        props = body.get("Properties", {}) or {}
        for k, v in props.items():
            if not isinstance(v, str) or not v.startswith("="):
                err(f"{screen}/{name}.{k}: value must be a formula starting with '='")
                continue
            allowed = KNOWN.get(base, set()) | COMMON | ({"AccessibleLabel"} if base in ACCESSIBLE else set())
            if k not in allowed:
                err(f"{screen}/{name}: unknown property {k} for {base}")
            acc["formulas"].append((f"{screen}/{name}.{k}", v[1:]))
        if props.get("LayoutWrap") == "=true" and props.get("LayoutAlignItems", "=LayoutAlignItems.Stretch") \
                != "=LayoutAlignItems.Stretch":
            err(f"{screen}/{name}: LayoutWrap with non-Stretch LayoutAlignItems (renders shifted/clipped in Studio)")
        if (parent_props or {}).get("LayoutWrap") == "=true" and props.get("AlignInContainer", "=AlignInContainer.SetByContainer") \
                not in ("=AlignInContainer.SetByContainer", "=AlignInContainer.Stretch"):
            # measured 02/12/2026: an unstretched item makes the lines of a wrapped row unequal (fields cut off)
            err(f"{screen}/{name}: item of a wrapping row must be stretched (AlignInContainer)")
        acc.setdefault("tree", {})[name] = (props, acc.get("_parent"), parent_props or {})
        if parent_variant == "AutoLayout":
            for k, dflt in (("FillPortions", "1"), ("LayoutMinWidth", "150"), ("LayoutMinHeight", "40")):
                if k not in props:
                    err(f"{screen}/{name}: auto-layout child without {k} (Studio default {dflt} would apply)")
        # A nested auto-layout container needs an explicit Height unless its height is decided by the parent:
        # flexible in a vertical parent (FillPortions > 0), or stretched by a horizontal parent.
        pp = parent_props or {}
        parent_horizontal = pp.get("LayoutDirection") == "=LayoutDirection.Horizontal"
        stretched = pp.get("LayoutAlignItems") == "=LayoutAlignItems.Stretch" and props.get(
            "AlignInContainer", "=AlignInContainer.SetByContainer") in ("=AlignInContainer.SetByContainer",
                                                                        "=AlignInContainer.Stretch")
        height_from_parent = (not parent_horizontal and props.get("FillPortions") not in (None, "=0")) or \
                             (parent_horizontal and stretched)
        if body.get("Variant") == "AutoLayout" and parent_variant == "AutoLayout" and "Height" not in props \
                and not height_from_parent:
            err(f"{screen}/{name}: fixed vertical container without Height (Studio default 200)")
        if base == "Label":
            h, sz = props.get("Height", "").lstrip("="), props.get("Size", "").lstrip("=")
            if h.isdigit() and re.fullmatch(r"\d+(\.\d+)?", sz):
                need = math.ceil(float(sz) * 4 / 3 * 1.25)  # pt -> px, 1.25 line height
                if int(h) < need:
                    err(f"{screen}/{name}: label Height {h} < {need} needed for font size {sz} pt")
        acc["names"].append(name)
        outer = acc.get("_parent")
        acc["_parent"] = name
        walk_controls(body.get("Children", []) or [], screen, acc, body.get("Variant"), props)
        acc["_parent"] = outer


def check_height_refs(screen, tree):
    """Heights computed from other controls' heights (growing texts, wrapping rows) must reference controls
    whose height is their own: not an ancestor, not stretched by a row, not inside a wrapping row, no cycles."""
    refs = {}
    for name, (props, parent, pprops) in tree.items():
        refs[name] = set(re.findall(r"\b(\w+)\.Height\b", strip_strings(props.get("Height", ""))[0])) - {"Self", "Parent"}
        for m in refs[name]:
            if m not in tree:
                err(f"{screen}/{name}: Height references unknown control {m}")
                continue
            a = parent
            while a:
                if a == m:
                    err(f"{screen}/{name}: Height references its ancestor {m} (circular layout)")
                a = tree[a][1] if a in tree else None
            mp, _, mpp = tree[m]
            stretched = (mpp.get("LayoutDirection") == "=LayoutDirection.Horizontal"
                         and mpp.get("LayoutAlignItems", "=LayoutAlignItems.Stretch") == "=LayoutAlignItems.Stretch"
                         and mp.get("AlignInContainer", "=AlignInContainer.SetByContainer")
                         in ("=AlignInContainer.SetByContainer", "=AlignInContainer.Stretch"))
            if stretched or mpp.get("LayoutWrap") == "=true":
                err(f"{screen}/{name}: Height references {m}, whose height is set by its row (stretched)")
    state = {}

    def visit(n, path):
        state[n] = 1
        for m in refs.get(n, ()):
            if state.get(m) == 1:
                err(f"{screen}: circular Height references {' -> '.join(path + [m])}")
            elif m in refs and not state.get(m):
                visit(m, path + [m])
        state[n] = 2
    for n in refs:
        if not state.get(n):
            visit(n, [n])


def tokens(code, pattern):
    return set(re.findall(pattern, code))


def main():
    files = sorted(glob.glob(os.path.join(ROOT, "screens", "*.yaml")))
    if not files:
        print("no screens found")
        return 1
    app_files = {os.path.basename(f): open(f, encoding="utf-8").read()
                 for f in glob.glob(os.path.join(ROOT, "App_*.txt"))}
    formulas_txt = app_files.get("App_Formulas.powerfx.txt", "")
    onstart = app_files.get("App_OnStart.powerfx.txt", "")
    for fname, txt in app_files.items():
        balance(txt, fname)

    def record_fields(name):
        m = re.search(name + r"\s*=\s*\{(.*?)\n\};", formulas_txt, re.S)
        return set(re.findall(r"^\s*([A-Za-z]\w*)\s*:", m.group(1), re.M)) if m else set()

    dark, light, ico = record_fields("ThemeDark"), record_fields("ThemeLight"), record_fields("Ico")
    if dark != light:
        err(f"ThemeDark/ThemeLight differ: {sorted(dark ^ light)}")
    named = set(re.findall(r"^([A-Za-z]\w*)\s*=", formulas_txt, re.M))

    screens = {}
    all_names = {}
    for f in files:
        txt = open(f, encoding="utf-8").read()
        try:
            doc = yaml.load(txt, Loader=UniqueKeyLoader)
        except yaml.YAMLError as e:
            err(f"{os.path.basename(f)}: YAML error {e}")
            continue
        if not isinstance(doc, dict) or list(doc) != ["Screens"] or len(doc["Screens"]) != 1:
            err(f"{os.path.basename(f)}: expected exactly one screen under 'Screens'")
            continue
        sname, sbody = next(iter(doc["Screens"].items()))
        acc = {"names": [], "formulas": []}
        for k, v in (sbody.get("Properties") or {}).items():
            if k not in SCREEN_PROPS:
                err(f"{sname}: unknown screen property {k}")
            acc["formulas"].append((f"{sname}.{k}", v[1:]))
        walk_controls(sbody.get("Children", []), sname, acc)
        check_height_refs(sname, acc.get("tree", {}))
        screens[sname] = acc
        for n in acc["names"] + [sname]:
            if n in all_names:
                err(f"duplicate control name {n} ({all_names[n]} and {sname})")
            all_names[n] = sname

    # Global symbol tables
    all_code = onstart + "\n" + "\n".join(fx for a in screens.values() for _, fx in a["formulas"])
    globals_set = tokens(all_code, r"\bSet\(\s*(var\w+)")
    collections_made = tokens(all_code, r"\b(?:ClearCollect|Collect|Set)\(\s*(col\w+)")

    for sname, acc in screens.items():
        own = set(acc["names"]) | {sname}
        screen_code = "\n".join(fx for _, fx in acc["formulas"])
        stripped_screen, _ = strip_strings(screen_code)
        ctx_assigned = tokens(stripped_screen, r"\b(loc\w+)\s*:")
        for where, fx in acc["formulas"]:
            code = balance(fx, where)
            code_ns = re.sub(r"'[^']*'", "", code)
            for ident in tokens(code_ns, r"\b([a-z][A-Za-z0-9]*)\b"):
                if ident in all_names and ident not in own and ident not in screens:
                    err(f"{where}: cross-screen reference to {ident} ({all_names[ident]})")
            for ident in tokens(code_ns, r"(?<![.\w])((?:dsh|fb|vgn|bn|sms|rpt|set)[A-Z]\w*)"):
                if ident not in own:
                    err(f"{where}: reference to unknown control {ident}")
            for v in tokens(code_ns, r"(?<![.\w])(loc[A-Z]\w*)"):
                if v not in ctx_assigned:
                    err(f"{where}: context variable {v} is never assigned on {sname}")
            for v in tokens(code_ns, r"(?<![.\w])(var[A-Z]\w*)"):
                if v not in globals_set:
                    err(f"{where}: global variable {v} is never Set")
            for c in tokens(code_ns, r"(?<![.\w])(col[A-Z]\w*)"):
                if c not in collections_made:
                    err(f"{where}: collection {c} is never created")
            for t in tokens(code_ns, r"\bvarT\.(\w+)"):
                if t not in dark:
                    err(f"{where}: unknown theme token varT.{t}")
            for t in tokens(code_ns, r"\bIco\.(\w+)"):
                if t not in ico:
                    err(f"{where}: unknown icon Ico.{t}")
            for t in tokens(code_ns, r"(?<![.\w'])([A-Z][A-Za-z]+)(?=\s*[.,);=&<>]|\s*$)"):
                pass  # named formulas are resolved by Studio; listed in report only
    print(f"Screens: {len(screens)}  Controls: {sum(len(a['names']) for a in screens.values())}  "
          f"Formulas: {sum(len(a['formulas']) for a in screens.values())}")
    print(f"Named formulas: {len(named)}  Theme tokens: {len(dark)}  Icons: {len(ico)}")
    for w in warnings[:20]:
        print("WARN", w)
    for e in errors:
        print("ERROR", e)
    print("RESULT:", "PASS" if not errors else f"FAIL ({len(errors)} errors)")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
