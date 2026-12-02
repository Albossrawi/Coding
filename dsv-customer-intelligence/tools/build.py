"""
Build all screen YAML files and OnVisible Power Fx files.

    python3 tools/build.py

Outputs:
    screens/0N_<screen>_Paste.yaml
    onvisible/0N_<screen>_OnVisible.powerfx.txt
"""
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import re  # noqa: E402
import pa  # noqa: E402
from shell import render  # noqa: E402
from pa import fix_fx  # noqa: E402

SCREENS = [
    ("01", "scrDashboard", "scr_dashboard"),
    ("02", "scrFeedback", "scr_feedback"),
    ("03", "scrCouriers", "scr_couriers"),
    ("04", "scrBonus", "scr_bonus"),
    ("05", "scrSMS", "scr_sms"),
    ("06", "scrReports", "scr_reports"),
    ("07", "scrSettings", "scr_settings"),
]


def readonly_collections():
    """Pass 1: generate every screen in memory and find the collections that are only ever filled with
    ClearCollect. They are emitted as variables (Set) in pass 2 (App Checker: 'collection never updated')."""
    pa.READONLY_COLS = set()
    texts = []
    for _, scr, mod in SCREENS:
        m = importlib.import_module(mod)
        name, props, children, onvisible, load, extra = m.build()
        texts.append(render(name, props, children, m.P))
        texts += [onvisible, load] + list((extra or {}).values())
    for f in ("App_OnStart.powerfx.txt", "App_Formulas.powerfx.txt", "App_StartScreen.powerfx.txt"):
        texts.append(open(os.path.join(ROOT, f), encoding="utf-8").read())
    code = "\n".join(texts)
    names = set(re.findall(r"\bClearCollect\(\s*(col\w+)", code))
    return {n for n in names
            if not re.search(rf"\b(?:Collect|Clear|Patch|Remove|RemoveIf|UpdateIf)\(\s*{n}\b", code)}


def main(only=None):
    pa.READONLY_COLS = readonly_collections()
    print(f"{len(pa.READONLY_COLS)} read-only collections emitted as variables")
    os.makedirs(os.path.join(ROOT, "screens"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "onvisible"), exist_ok=True)
    for num, scr, mod in SCREENS:
        if only and scr not in only:
            continue
        try:
            m = importlib.import_module(mod)
        except ModuleNotFoundError as e:
            if e.name == mod:
                print(f"skip {scr} (module {mod} missing)")
                continue
            raise
        name, props, children, onvisible, load, extra = m.build()
        p = m.P
        yaml_text = render(name, props, children, p)
        short = scr[3:]
        with open(os.path.join(ROOT, "screens", f"{num}_{scr}_Paste.yaml"), "w", encoding="utf-8") as f:
            f.write(yaml_text)
        with open(os.path.join(ROOT, "onvisible", f"{num}_{scr}_OnVisible.powerfx.txt"), "w",
                  encoding="utf-8") as f:
            f.write(f"// =============================================================================\n")
            f.write(f"// {scr}.OnVisible\n")
            f.write(f"// Already included in screens/{num}_{scr}_Paste.yaml. Kept here for review and\n")
            f.write(f"// for re-pasting into an existing screen.\n")
            f.write(f"// =============================================================================\n")
            f.write(fix_fx(onvisible.replace("%P%", p)) + "\n\n")
            f.write(f"// =============================================================================\n")
            f.write(f"// {p}BtnLoad.OnSelect — the screen's data loader (hidden button).\n")
            f.write(f"// Called from OnVisible, the header refresh icon and {p}Timer.OnTimerEnd.\n")
            f.write(f"// =============================================================================\n")
            f.write(fix_fx(load.replace("%P%", p)) + "\n")
            for key, formula in (extra or {}).items():
                f.write(f"\n// =============================================================================\n")
                f.write(f"// {p}{key}.OnSelect\n")
                f.write(f"// =============================================================================\n")
                f.write(fix_fx(formula.replace("%P%", p)) + "\n")
        print(f"built {scr}: {yaml_text.count(chr(10))} lines")


if __name__ == "__main__":
    main(sys.argv[1:] or None)
