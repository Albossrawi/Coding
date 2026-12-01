"""
Build preview/demo.html – an interactive HTML design replica of the Power Apps screens.

The colour tokens and icons are read from App_Formulas.powerfx.txt so the preview always uses
exactly the same design tokens as the app. All data in the preview is synthetic.

    python3 tools/build_preview.py
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def record(src, name):
    m = re.search(name + r"\s*=\s*\{(.*?)\n\};", src, re.S)
    out = {}
    for k, v in re.findall(r'^\s*(\w+)\s*:\s*(.+?),?\s*$', m.group(1), re.M):
        cv = re.match(r'ColorValue\("(#[0-9A-Fa-f]+)"\)', v)
        if cv:
            out[k] = cv.group(1)
        elif v.startswith('"'):
            out[k] = json.loads(v.rstrip(","))
    return out


def main():
    src = open(os.path.join(ROOT, "App_Formulas.powerfx.txt"), encoding="utf-8").read()
    themes = {"dark": record(src, "ThemeDark"), "light": record(src, "ThemeLight")}
    icons = record(src, "Ico")
    tpl = open(os.path.join(HERE, "preview_template.html"), encoding="utf-8").read()
    html = tpl.replace("__THEMES__", json.dumps(themes)).replace("__ICONS__", json.dumps(icons, ensure_ascii=False))
    os.makedirs(os.path.join(ROOT, "preview"), exist_ok=True)
    with open(os.path.join(ROOT, "preview", "demo.html"), "w", encoding="utf-8") as f:
        f.write(html)
    print(f"preview/demo.html written ({len(html):,} bytes, {len(icons)} icons, {len(themes['dark'])} tokens)")


if __name__ == "__main__":
    main()
