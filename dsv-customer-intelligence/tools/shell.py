"""
Shared application shell and design components for DSV Customer Intelligence.

Each screen calls build_screen(), which wraps its content in the floating
sidebar + header shell. All shared visuals live here so that every screen
renders identically.
"""
import re

from pa import (Ctl, box, mbox, lbl, icon, spinner, dot, btn, ghost_overlay, gallery, hidden_button,
                timer, sub, emit_screen, FONT, LABEL)

NAV_SWITCH = (
    "Switch({k},\n"
    "    \"dash\", Navigate(scrDashboard, ScreenTransition.None),\n"
    "    \"fb\", Navigate(scrFeedback, ScreenTransition.None),\n"
    "    \"cc\", Navigate(scrCouriers, ScreenTransition.None),\n"
    "    \"bonus\", Navigate(scrBonus, ScreenTransition.None),\n"
    "    \"sms\", Navigate(scrSMS, ScreenTransition.None),\n"
    "    \"rpt\", Navigate(scrReports, ScreenTransition.None),\n"
    "    \"set\", Navigate(scrSettings, ScreenTransition.None)\n"
    ")"
)


def nav_to(key_expr):
    return NAV_SWITCH.replace("{k}", key_expr)


# ---------------------------------------------------------------------------
# Small components
# ---------------------------------------------------------------------------
def icon_tile(name, icon_key, color_hex="varT.hAccent", soft="varT.accentSoft", size=36, isize=18, **kw):
    """Rounded square with a soft background and a centred outline icon."""
    props = {"Width": str(size), "Height": str(size)}
    props.update(kw)
    return mbox(name, [
        icon(name + "Ico", icon_key, color_hex, isize,
             X=f"(Parent.Width - {isize}) / 2", Y=f"(Parent.Height - {isize}) / 2"),
    ], fill=soft, radius=10, **props)


def badge(name, text_expr, color_expr, soft_expr, width_expr=None, **kw):
    """Pill badge. Width follows the text length unless given."""
    w = width_expr or f"Len({text_expr}) * 6.6 + 22"
    props = {"Width": w, "Height": "24"}
    props.update(kw)
    return mbox(name, [
        lbl(name + "Txt", text_expr, color_expr, 11, "FontWeight.Semibold",
            Align="Align.Center", X="0", Y="0", Width="Parent.Width", Height="Parent.Height"),
    ], fill=soft_expr, radius=12, **props)


def progress(name, pct_expr, color_expr, height=8, **kw):
    """Progress bar built from two radius containers; the radius is in pixels so it never stretches.
    The filled part is never narrower than its own height, keeping the rounded end circular."""
    props = {"Height": str(height)}
    props.update(kw)
    return mbox(name, [
        mbox(name + "Fill", fill=color_expr, radius=height // 2,
             X="0", Y="0", Height="Parent.Height",
             Width=f"With({{p: Min(1, Max(0, {pct_expr}))}}, If(p <= 0, 0, Max(Parent.Height, Parent.Width * p)))",
             Visible=f"Min(1, Max(0, {pct_expr})) > 0"),
    ], fill="varT.track", radius=height // 2, **props)


FIELD_H = 60  # labelled input (filter bars, forms)
KPI_H = 110  # KPI card height; rows of KPI cards use wrap_height(n, 150, KPI_H)


def kpi_card(name, icon_key, title, value_expr, sub_expr, tone="accent", tooltip='""', loaded="locLoaded", delta=None):
    """delta = (text_expr, color_expr, tooltip_expr): change versus the previous period, right of the value."""
    hexc = {"accent": "varT.hAccent", "ok": "varT.hOk", "warn": "varT.hWarn", "err": "varT.hErr",
            "info": "varT.hInfo"}[tone]
    soft = {"accent": "varT.accentSoft", "ok": "varT.okSoft", "warn": "varT.warnSoft", "err": "varT.errSoft",
            "info": "varT.infoSoft"}[tone]
    return box(name, [
        box(name + "Top", [
            icon_tile(name + "Tile", icon_key, hexc, soft, size=28, isize=16,
                      AlignInContainer="AlignInContainer.Center"),
            lbl(name + "Title", f'"{title}"', "varT.text2", 12, FillPortions="1", Height="28",
                Tooltip=tooltip, Wrap="false"),
        ], "Horizontal", gap=8, Height="28", FillPortions="0", align="LayoutAlignItems.Center"),
        # 12 + 28 + 4 + 34 + 4 + 16 + 12 = 110 (KPI_H)
        box(name + "ValRow", [
            lbl(name + "Val", f'If(!{loaded}, "–", {value_expr})', "varT.text", 24, "FontWeight.Semibold",
                Height="34", FillPortions="1", Wrap="false"),
            lbl(name + "Delta", f'If(!{loaded}, "", {delta[0]})', delta[1], 11, "FontWeight.Semibold",
                Height="34", Width="80", FillPortions="0", Wrap="false", Align="Align.Right", Tooltip=delta[2]),
        ], "Horizontal", gap=4, Height="34", FillPortions="0") if delta else
        lbl(name + "Val", f'If(!{loaded}, "–", {value_expr})', "varT.text", 24, "FontWeight.Semibold",
            Height="34", FillPortions="0", Wrap="false"),
        lbl(name + "Sub", f'If(!{loaded}, "Henter data…", {sub_expr})', "varT.muted", 11,
            Height="16", FillPortions="0", Wrap="false"),
    ], gap=4, pad=(12, 14, 12, 14), fill="varT.cardA", radius=14, border="varT.border",
        FillPortions="1", LayoutMinWidth="150", Height=str(KPI_H), shadow="DropShadow.None")


def chart_hover(name, image_expr, src, tip, visible, filt="true", date_col="d"):
    """Chart image + a transparent strip of hover cells, one per calendar day, on the chart's slots
    (fx.area_chart / column_chart: plot area from x = 34 to width - 16, slot k centred on day k).
    An SVG image has no hover of its own, so the cells carry the tooltip (tip: Power Fx over `r`, the day's
    row, and ThisItem.d; r is blank on days without data) and highlight the day under the mouse."""
    name += "Chart"  # the card itself carries the plain name
    pts = f"Filter({src}, {filt})"
    slots = f"Max(1, DateDiff(Min({pts}, {date_col}), Max({pts}, {date_col}), TimeUnit.Days) + 1)"
    return mbox(name, [
        Ctl(name + "Img", "Image@2.2.3", {"Image": image_expr, "ImagePosition": "ImagePosition.Fit",
                                          "X": "0", "Y": "0", "Width": "Parent.Width", "Height": "Parent.Height"}),
        gallery(name + "Hov", f"ForAll(Sequence({slots}, 0), {{d: DateAdd(Min({pts}, {date_col}), Value, TimeUnit.Days)}})",
                f"Self.Width / {slots}", [
            ghost_overlay(name + "Cell", "false",
                          f"With({{r: LookUp({src}, {date_col} = ThisItem.d && {filt})}}, "
                          f'Text(ThisItem.d, "dd/mm/yyyy") & ": " & ({tip}))', 4,
                          Width="Parent.TemplateWidth", Height="Parent.TemplateHeight", TabIndex="-1"),
        ], variant="Horizontal", ShowScrollbar="false", X="34", Y="8", Width="Parent.Width - 50",
            Height="Parent.Height - 30"),
    ], FillPortions="1", Visible=visible)


def card(name, title, icon_key, children, height, minw=None, actions=None, subtitle=None, **kw):
    """Section card with icon header."""
    header_children = [
        icon(name + "HIco", icon_key, "varT.hAccent", 18, AlignInContainer="AlignInContainer.Center"),
        lbl(name + "HTitle", f'"{title}"' if not title.startswith("=") else title[1:], "varT.text", 15,
            "FontWeight.Semibold", FillPortions="1", Height="24"),
    ]
    if actions:
        header_children += actions
    hdr = box(name + "Hdr", header_children, "Horizontal", gap=10, Height="28", FillPortions="0",
              align="LayoutAlignItems.Center")
    kids = [hdr]
    if subtitle:
        kids.append(lbl(name + "HSub", subtitle, "varT.muted", 11, Height="16", auto=True))
    kids += children
    props = {"FillPortions": "0" if minw is None else "1"}
    if height is not None:  # None: box() computes the height from the (fixed or growing) content
        props["Height"] = str(height)
    if minw:
        props["LayoutMinWidth"] = str(minw)
    props.update(kw)
    c = box(name, kids, gap=10, pad=(14, 14, 14, 14), fill="varT.cardA", radius=14,
            border="varT.border", **props)
    assert "Height" in c.props, f"{name}: content height could not be computed (flexible child?)"
    return c


def banner(name, visible, text_expr, tone="warn", icon_key="alert", action=None):
    colors = {
        "warn": ("varT.warn", "varT.hWarn", "varT.warnSoft"),
        "err": ("varT.err", "varT.hErr", "varT.errSoft"),
        "info": ("varT.info", "varT.hInfo", "varT.infoSoft"),
        "ok": ("varT.ok", "varT.hOk", "varT.okSoft"),
    }[tone]
    kids = [
        icon(name + "Ico", icon_key, colors[1], 18, AlignInContainer="AlignInContainer.Center"),
        lbl(name + "Txt", text_expr, "varT.text", 12, Height="20", auto=True, FillPortions="1"),
    ]
    if action:
        kids.append(action)
    # grows with the text when the window is narrow (auto-height label)
    return box(name, kids, "Horizontal", gap=10, pad=(6, 12, 6, 12), fill=colors[2], radius=12,
               border=colors[0], Height=f"Max(48, {name}Txt.Height + 16)", FillPortions="0", Visible=visible,
               align="LayoutAlignItems.Center")


def loading_banner(name, visible, text_expr):
    return box(name, [
        spinner(name + "Spin", 18, AlignInContainer="AlignInContainer.Center"),
        lbl(name + "Txt", text_expr, "varT.text2", 12, FillPortions="1", Height="32"),
    ], "Horizontal", gap=10, pad=(6, 12, 6, 12), fill="varT.accentSoft", radius=12, border="varT.border",
        Height="44", FillPortions="0", Visible=visible, align="LayoutAlignItems.Center")


def empty_state(name, visible, title_expr, sub_expr, icon_key="inbox", **kw):
    props = {"Visible": visible, "Height": "120", "FillPortions": "0"}
    props.update(kw)
    if str(props["Height"]).isdigit():  # 16 + 28 + 6 + 20 + 6 + text + 16
        props["Height"] = f"Max({props['Height']}, 92 + {name}S.Height)"
    return box(name, [
        icon(name + "Ico", icon_key, "varT.hMuted", 28, AlignInContainer="AlignInContainer.Center"),
        lbl(name + "T", title_expr, "varT.text2", 13, "FontWeight.Semibold", Align="Align.Center",
            Height="20", FillPortions="0"),
        lbl(name + "S", sub_expr, "varT.muted", 11, Align="Align.Center", Height="16", auto=True),
    ], gap=6, pad=(16, 16, 16, 16), align="LayoutAlignItems.Stretch", justify="LayoutJustifyContent.Center",
        **props)


def field_label(name, text):
    return lbl(name, f'"{text}"', "varT.text2", 11, "FontWeight.Semibold", Height="16", FillPortions="0")


def field(name, label_text, control, minw=150, width=None):
    """Labelled input in a vertical stack (used in filter bars and forms)."""
    control.props.setdefault("AccessibleLabel", f'"{label_text}"')
    props = {"Height": str(FIELD_H), "LayoutMinWidth": str(minw)}
    if width:
        props["FillPortions"] = "0"
        props["Width"] = str(width)
    else:
        props["FillPortions"] = "1"
    # 16 label + 4 gap + 36 input + 2 bottom margin (+2 spare); 2 px side margins keep the input border visible
    return box(name, [field_label(name + "L", label_text), control], gap=4, pad=(0, 2, 2, 2), **props)


def kv_row(name, key_text, value_expr, h=22):
    """Key/value row; the value wraps onto more lines when the window is narrow and the row grows with it."""
    return box(name, [
        lbl(name + "K", f'"{key_text}"', "varT.muted", 12, Width="150", FillPortions="0", Height=str(h),
            VerticalAlign="VerticalAlign.Top", PaddingTop="2"),
        lbl(name + "V", value_expr, "varT.text", 12, FillPortions="1", Height=str(h), auto=True, PaddingTop="2"),
    ], "Horizontal", gap=8, Height="auto", FillPortions="0", align="LayoutAlignItems.Start")


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
def sidebar(p, key, guard):
    if guard == "false":
        nav_onselect = f"If(ThisItem.key <> \"{key}\", {nav_to('ThisItem.key')})"
    else:
        nav_onselect = (
            f"If(ThisItem.key <> \"{key}\",\n"
            f"    If({guard},\n"
            "        UpdateContext({locLeaveTo: ThisItem.key, locShowLeave: true}),\n"
            f"        {nav_to('ThisItem.key')}\n"
            "    )\n"
            ")"
        )
    # Navy DSV sidebar: uses the side* tokens (white/light text on DSV navy). Compact 38 px rows.
    nav_gallery = gallery(f"{p}Nav", "NavItems", 42, [
        mbox(f"{p}NavBg", [], fill=f'If(ThisItem.key = "{key}", varT.sideSel, RGBA(0,0,0,0))', radius=10,
             X="0", Y="2", Width="Parent.TemplateWidth", Height="38"),
        mbox(f"{p}NavMark", [], fill="varT.sideMark", radius=2, X="0", Y="11", Width="3", Height="20",
             Visible=f'ThisItem.key = "{key}"'),
        Ctl(f"{p}NavIco", "Image@2.2.3", {
            "Image": (
                "\"data:image/svg+xml;utf8,\" & EncodeUrl(\"<svg xmlns='http://www.w3.org/2000/svg' width='24' "
                "height='24' viewBox='0 0 24 24' fill='none' stroke='\" & "
                f"If(ThisItem.key = \"{key}\", varT.hSideOnSel, varT.hSideText2) & \"' stroke-width='1.75' "
                "stroke-linecap='round' stroke-linejoin='round'>\" & ThisItem.icon & \"</svg>\")"
            ),
            "ImagePosition": "ImagePosition.Fit",
            "X": "If(varSideOpenEff, 14, (Parent.TemplateWidth - 20) / 2)",
            "Y": "11",
            "Width": "20",
            "Height": "20",
        }),
        lbl(f"{p}NavLbl", "ThisItem.label", f'If(ThisItem.key = "{key}", varT.sideOnSel, varT.sideText2)', 13,
            f'If(ThisItem.key = "{key}", FontWeight.Semibold, FontWeight.Normal)',
            X="46", Y="2", Width="Parent.TemplateWidth - 52", Height="38", Visible="varSideOpenEff"),
        ghost_overlay(f"{p}NavHit", nav_onselect, "ThisItem.label", 10, Y="2", Height="38",
                      Width="Parent.TemplateWidth", HoverFill="varT.sideHover", PressedFill="varT.sideHover"),
    ], FillPortions="1", ShowScrollbar="false", TemplatePadding="0")

    brand = box(f"{p}Brand", [
        mbox(f"{p}Logo", [
            lbl(f"{p}LogoTxt", '"DSV"', "varT.brandText", 14, "FontWeight.Bold", Align="Align.Center",
                X="0", Y="0", Width="Parent.Width", Height="Parent.Height"),
        ], fill="varT.brand", radius=10, Width="40", Height="40", AlignInContainer="AlignInContainer.Center"),
        box(f"{p}BrandTxt", [
            lbl(f"{p}BrandT1", '"Customer Intelligence"', "varT.sideText", 13, "FontWeight.Semibold", Height="20"),
            lbl(f"{p}BrandT2", '"Last Mile Operations"', "varT.sideMuted", 11, Height="16"),
        ], gap=0, FillPortions="1", Visible="varSideOpenEff", justify="LayoutJustifyContent.Center"),
    ], "Horizontal", gap=10, pad=(4, 4, 4, 4), Height="52", FillPortions="0",
        align="LayoutAlignItems.Center",
        LayoutJustifyContent="If(varSideOpenEff, LayoutJustifyContent.Start, LayoutJustifyContent.Center)")

    toggle_row = mbox(f"{p}SideTgl", [
        icon(f"{p}SideTglIco", 'If(varSideOpen, Ico.chevronsLeft, Ico.chevronsRight)', "varT.hSideMuted", 18,
             X="If(varSideOpenEff, 14, (Parent.Width - 18) / 2)", Y="10"),
        lbl(f"{p}SideTglLbl", '"Skjul menu"', "varT.sideMuted", 12, X="44", Y="0", Width="Parent.Width - 48",
            Height="Parent.Height", Visible="varSideOpenEff"),
        ghost_overlay(f"{p}SideTglHit", "Set(varSideOpen, !varSideOpen)",
                      'If(varSideOpen, "Skjul menu", "Udvid menu")', 10, HoverFill="varT.sideHover",
                      PressedFill="varT.sideHover"),
    ], Height="38", FillPortions="0", Visible="App.Width >= 768")

    return box(f"{p}Side", [
        brand,
        Ctl(f"{p}SideSep", "Rectangle@2.3.0", {"Fill": "varT.sideBorder", "Height": "1", "FillPortions": "0"}),
        nav_gallery,
        toggle_row,
    ], gap=8, pad=(12, 10, 10, 10), fill="varT.side", radius=16, border="varT.sideBorder",
        Width="If(varSideOpenEff, 228, 64)", FillPortions="0", AlignInContainer="AlignInContainer.Stretch",
        shadow="DropShadow.Light")


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
def header(p, title, busy_msg, pause_expr, auto=True):
    status_text = (
        f'If(locBusy, {busy_msg}, !IsBlank(locError), "Seneste opdatering mislykkedes", '
        'IsBlank(locLastRefresh), "Ikke indlæst endnu", "Opdateret " & Text(locLastRefresh, "hh:mm"))'
    )
    status_tip = (
        'If(IsBlank(locLastRefresh), "Ingen gennemført indlæsning endnu", '
        '"Seneste gennemførte indlæsning: " & Text(locLastRefresh, "dd/mm/yyyy hh:mm"))'
    )
    auto_on = f"varCfg.RefreshEnabled && !({pause_expr})"
    auto_tip = (
        f'If(!varCfg.RefreshEnabled, "Automatisk opdatering er slået fra (Indstillinger)", ({pause_expr}), '
        '"Automatisk opdatering er sat på pause, mens du arbejder", '
        '"Automatisk opdatering hvert " & varCfg.RefreshMinutes & ". minut")'
    )
    return box(f"{p}Hdr", [
        mbox(f"{p}HdrLogo", [
            lbl(f"{p}HdrLogoTxt", '"DSV"', "varT.hdrLogoText", 12, "FontWeight.Bold", Align="Align.Center",
                X="0", Y="0", Width="Parent.Width", Height="Parent.Height"),
        ], fill="varT.hdrLogo", radius=8, Width="40", Height="28", Visible="!varSideOpenEff && App.Width >= 480",
            AlignInContainer="AlignInContainer.Center"),
        box(f"{p}HdrTitles", [
            lbl(f"{p}HdrCrumb", '"Customer Intelligence  ·  Last Mile Operations"', "varT.muted", 11,
                Height="16", Visible="App.Width >= 600"),
            lbl(f"{p}HdrTitle", f'"{title}"', "varT.text", "If(App.Width < 600, 18, 22)", "FontWeight.Semibold",
                Height="34"),
        ], gap=0, FillPortions="1", justify="LayoutJustifyContent.Center", LayoutMinWidth="120",
            Height="50"),  # 16 breadcrumb + 34 title; explicit because the breadcrumb can be hidden
        box(f"{p}HdrStatus", [
            spinner(f"{p}HdrSpin", 14, Visible="locBusy", AlignInContainer="AlignInContainer.Center"),
            dot(f"{p}HdrDot", 'If(!IsBlank(locError), varT.hErr, locIncomplete, varT.hWarn, varT.hOk)', 8,
                Visible="!locBusy && !IsBlank(locLastRefresh)", AlignInContainer="AlignInContainer.Center"),
            lbl(f"{p}HdrStatusTxt", status_text, "varT.text2", 11, FillPortions="1", Height="28", Wrap="false",
                Tooltip=status_tip),
        ], "Horizontal", gap=8, pad=(0, 12, 0, 12), fill="varT.card2", radius=14, border="varT.border",
            Width="If(App.Width < 600, 132, 196)", Height="30", FillPortions="0", Visible="App.Width >= 480",
            align="LayoutAlignItems.Center", AlignInContainer="AlignInContainer.Center"),
        mbox(f"{p}HdrAuto", [
            icon(f"{p}HdrAutoIco", f'If({auto_on}, Ico.zap, Ico.pause)',
                 f'If({auto_on}, varT.hOk, varT.hMuted)', 16, X="8", Y="8", Tooltip=auto_tip),
        ], Width="32", Height="32", AlignInContainer="AlignInContainer.Center", Visible="App.Width >= 600")
        if auto else None,  # screens without automatic refresh show no auto-refresh indicator
        mbox(f"{p}HdrRefresh", [
            icon(f"{p}HdrRefreshIco", "refresh", "varT.hText2", 18, X="7", Y="7"),
            ghost_overlay(f"{p}HdrRefreshHit", f"If(!locBusy, Select({p}BtnLoad))", '"Opdater nu"', 10,
                          DisplayMode="If(locBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
        ], Width="32", Height="32", AlignInContainer="AlignInContainer.Center"),
        mbox(f"{p}HdrTheme", [
            icon(f"{p}HdrThemeIco", "If(varDark, Ico.sun, Ico.moon)", "varT.hText2", 18, X="7", Y="7"),
            ghost_overlay(f"{p}HdrThemeHit", "Set(varDark, !varDark); Set(varT, If(varDark, ThemeDark, ThemeLight))",
                          'If(varDark, "Skift til lyst tema", "Skift til mørkt tema")', 10),
        ], Width="32", Height="32", AlignInContainer="AlignInContainer.Center"),
        Ctl(f"{p}HdrSep", "Rectangle@2.3.0", {"Fill": "varT.border", "Width": "1", "Height": "28",
                                              "FillPortions": "0", "AlignInContainer": "AlignInContainer.Center",
                                              "Visible": "App.Width >= 900"}),
        lbl(f"{p}HdrUser", "varUserName", "varT.text2", 12, Align="Align.Right", Width="220", Height="32", Wrap="false",
            FillPortions="0", Visible="App.Width >= 900", Tooltip="varUserEmail"),
        mbox(f"{p}HdrAvatar", [
            lbl(f"{p}HdrAvatarTxt", "varUserInitials", "varT.onAccent", 11, "FontWeight.Semibold",
                Align="Align.Center", X="0", Y="0", Width="Parent.Width", Height="Parent.Height",
                Tooltip="varUserName"),
        ], fill="varT.accent", radius=16, Width="32", Height="32", AlignInContainer="AlignInContainer.Center"),
    ], "Horizontal", gap=10, pad=(8, 16, 8, 16), fill="varT.cardA", radius=14, border="varT.border",
        Height="68", FillPortions="0", align="LayoutAlignItems.Center")  # 8 + 50 titles + 8 = 66


def leave_dialog(p, on_leave_cleanup=""):
    """Confirmation dialog shown when navigating away with unsaved work."""
    leave = (
        "UpdateContext({locShowLeave: false});\n"
        f"{on_leave_cleanup}"
        f"{nav_to('locLeaveTo')}"
    )
    return mbox(f"{p}Leave", [
        Ctl(f"{p}LeaveScrim", "Rectangle@2.3.0", {"Fill": "varT.scrim", "X": "0", "Y": "0", "Width": "Parent.Width",
                                                  "Height": "Parent.Height"}),
        box(f"{p}LeaveCard", [
            box(f"{p}LeaveTop", [
                icon_tile(f"{p}LeaveTile", "alert", "varT.hWarn", "varT.warnSoft"),
                lbl(f"{p}LeaveTitle", '"Ugemte ændringer"', "varT.text", 16, "FontWeight.Semibold",
                    FillPortions="1", Height="36"),
            ], "Horizontal", gap=12, Height="36", FillPortions="0", align="LayoutAlignItems.Center"),
            lbl(f"{p}LeaveMsg", '"Du har ændringer, der ikke er gemt eller indsendt. Hvis du forlader siden, '
                'går ændringerne tabt."', "varT.text2", 13, Wrap="true", Height="44", FillPortions="0"),
            box(f"{p}LeaveBtns", [
                btn(f"{p}LeaveStay", '"Bliv på siden"', "UpdateContext({locShowLeave: false})", "secondary",
                    FillPortions="1"),
                btn(f"{p}LeaveGo", '"Forlad uden at gemme"', leave, "danger", FillPortions="1"),
            ], "Horizontal", gap=10, Height="36", FillPortions="0"),
        ], gap=16, pad=(20, 20, 20, 20), fill="varT.card", radius=16, border="varT.border",
            X="(Parent.Width - Self.Width) / 2", Y="(Parent.Height - Self.Height) / 2",
            Width="Min(440, Parent.Width - 32)", Height="176", shadow="DropShadow.Bold"),
    ], X="0", Y="0", Width="Parent.Width", Height="Parent.Height", Visible="locShowLeave")


# ---------------------------------------------------------------------------
# Screen assembly
# ---------------------------------------------------------------------------
def build_screen(name, p, key, title, busy_msg, body_children, overlays=(), onvisible="", load="",
                 guard="false", pause="false", has_leave_dialog=False, leave_cleanup="", auto_refresh=False):
    """Assemble a complete screen.

    load       : formula for the hidden <p>BtnLoad button (the screen's data loader).
    onvisible  : screen OnVisible formula.
    guard      : expression that is true when leaving the screen would lose unsaved work.
    pause      : expression that is true when automatic refresh must pause.
    auto_refresh: only screens where new data matters during the day (Dashboard, SMS-kontrol) reload on a timer;
                  the others load on open, when older than CacheMinutes, and with the refresh button.
    """
    body = box(f"{p}Body", body_children, gap=12, pad=(2, 2, 24, 2), scroll=True, FillPortions="1")
    main = box(f"{p}Main", [header(p, title, busy_msg, pause, auto_refresh), body], gap=12, FillPortions="1",
               LayoutMinWidth="280")
    root = box(f"{p}Root", [sidebar(p, key, guard), main], "Horizontal", gap=12,
               pad=("If(App.Width < 600, 8, 12)",) * 4, X="0", Y="0", Width="Parent.Width",
               Height="Parent.Height")
    tmr = timer(f"{p}Timer", "Max(1, Min(30, Coalesce(varCfg.RefreshMinutes, 15))) * 60000",
                f"locActive && varCfg.RefreshEnabled && !locBusy && !({pause})",
                f"If(!locBusy && !({pause}), Select({p}BtnLoad))")
    children = [root] + list(overlays)
    if has_leave_dialog:
        children.append(leave_dialog(p, leave_cleanup))
    children += [hidden_button(f"{p}BtnLoad", load)] + ([tmr] if auto_refresh else [])
    if not has_leave_dialog:  # locShowLeave is only read by the leave dialog
        onvisible = onvisible.replace("UpdateContext({locActive: true, locShowLeave: false});",
                                      "UpdateContext({locActive: true});")
    props = {
        "Fill": "varT.bg",
        "OnVisible": onvisible,
        "OnHidden": "UpdateContext({locActive: false})",
    }
    return name, props, children


ICON_LABELS = {
    "dash": "Dashboard", "smile": "Tilfredshed", "truck": "Vognmand", "award": "Bonus", "sms": "SMS",
    "report": "Rapport", "settings": "Indstillinger", "refresh": "Opdater", "sun": "Lyst tema", "moon": "Mørkt tema",
    "user": "Bruger", "users": "Kunder", "star": "Tilfredshed", "message": "Besked", "check": "Gennemført",
    "clock": "Afventer", "alert": "Advarsel", "alertCircle": "Fejl", "x": "Luk", "search": "Søg", "filter": "Filter",
    "calendar": "Kalender", "pin": "Depot", "warehouse": "Depot", "route": "Rute", "package": "Forsendelse",
    "chevronLeft": "Tilbage", "chevronsLeft": "Skjul menu", "chevronsRight": "Udvid menu", "trend": "Udvikling",
    "bars": "Fordeling", "pie": "Fordeling", "inbox": "Indbakke", "send": "Indsendt", "copy": "Dublet",
    "unlink": "Ikke matchet", "scan": "D-scan", "external": "Åbn", "reset": "Nulstil", "save": "Gem",
    "palette": "Udseende", "shield": "Sikkerhed", "database": "Data", "info": "Information", "coins": "Beløb",
    "target": "Mål", "filePlus": "Opret rapport", "eye": "Forhåndsvisning", "history": "Historik", "phone": "Telefon",
    "hash": "Antal", "activity": "Aktivitet", "zap": "Automatisk opdatering", "pause": "Pause", "lock": "Låst",
    "layout": "Layout",
}


def _literal_text(expr):
    """Return the plain text of a simple string literal formula like "Titel", else None."""
    m = re.fullmatch(r'"([^"]*)"', (expr or "").strip())
    return m.group(1) if m else None


SCROLLBAR_LANE = 20  # px kept free at the right of scrolling galleries (12 px still let the scrollbar cover the last digit, 11/12/2026)


def _scrollbar_lane(children):
    for ch in children:
        if ch is None:
            continue
        for k in ("X", "Width"):
            if k in ch.props and "Parent.TemplateWidth" in ch.props[k]:
                ch.props[k] = ch.props[k].replace("Parent.TemplateWidth", f"(Parent.TemplateWidth - {SCROLLBAR_LANE})")


def _table_head_lane(ctls):
    """Column headers above a scrolling table: same lane as the rows below them."""
    for c in ctls:
        if c is None:
            continue
        if c.name.endswith("Head") and c.variant == "ManualLayout":
            for ch in c.children:
                for k in ("X", "Width"):
                    if k in ch.props:
                        ch.props[k] = ch.props[k].replace("(Parent.Width - 32)", f"(Parent.Width - 32 - {SCROLLBAR_LANE})")
        _table_head_lane(c.children)


def apply_accessibility(ctls, title="Indhold"):
    """Accessibility pass over the whole control tree (App checker rules, measured 02/12/2026):
    * acc-TabIndexShouldBeDefinedForInteractiveControl / acc-FocusBorderShouldBeVisible: decorative controls
      (Label, Image, Rectangle) are removed from the keyboard tab order (TabIndex -1). All clicks go through
      buttons, which keep TabIndex 0 and a visible focus border.
    * acc-AccessibleLabelNeeded: images, lines, galleries and inputs get a Danish accessible label, taken from
      the field caption, the card title, the tooltip or the icon meaning."""
    for c in ctls:
        if c is None:
            continue
        t = c.ctype.split("@")[0]
        props = c.props
        # remember the nearest card/section title for charts and lists inside it
        child_title = title
        for ch in c.children:
            if ch is not None and ch.name.endswith(("Hdr", "H")):
                for g in ch.children:
                    if g is not None and g.name.endswith(("HTitle", "HT")):
                        txt = _literal_text(g.props.get("Text"))
                        if txt:
                            child_title = txt
        if t in ("Label", "Image", "Rectangle"):
            props.setdefault("TabIndex", "-1")
        if t == "Label" and "Tooltip" not in props and props.get("Wrap") != "true" and props.get("AutoHeight") != "true":
            # A one-line label is cut off when the window is narrow: hovering shows the full text.
            txt = props.get("Text", "")
            lit = _literal_text(txt)
            if txt and (lit is None or len(lit) > 24):
                props["Tooltip"] = "Self.Text"
        if t == "Image":
            if "AccessibleLabel" not in props:
                if props.get("Tooltip"):
                    props["AccessibleLabel"] = props["Tooltip"]
                elif "ThisItem.icon" in props.get("Image", ""):
                    props["AccessibleLabel"] = "ThisItem.label"
                elif c.name.endswith("Img") or c.name.endswith("Donut"):
                    props["AccessibleLabel"] = f'"Diagram: {title}"'
                else:
                    m = re.search(r"Ico\.(\w+)", props.get("Image", ""))
                    if m:
                        props["AccessibleLabel"] = f'"{ICON_LABELS.get(m.group(1), "Ikon")}"'
                    elif "animateTransform" in props.get("Image", ""):
                        props["AccessibleLabel"] = '"Indlæser"'
                    else:
                        props["AccessibleLabel"] = '"Statusindikator"'
        elif t == "Rectangle":
            props.setdefault("AccessibleLabel", '"Baggrund"' if "Scrim" in c.name else '"Skillelinje"')
        elif t == "Gallery":
            props.setdefault("TabIndex", "0")
            props.setdefault("FocusedBorderThickness", "1")
            props.setdefault("FocusedBorderColor", "varT.border")
            if props.get("ShowScrollbar", "true") == "true":
                _scrollbar_lane(c.children)
            props.setdefault("AccessibleLabel", '"Navigation"' if c.name.endswith("Nav") else f'"Liste: {title}"')
        elif t.startswith("Classic/") and t != "Classic/Button":
            props.setdefault("AccessibleLabel", props.get("HintText") or f'"{title}"')
            props.setdefault("TabIndex", "0")
            if t == "Classic/TextInput" and props.get("FocusedBorderThickness") in (None, "0"):
                props["FocusedBorderThickness"] = "1"
        apply_accessibility(c.children, child_title)


def render(name, props, children, p):
    apply_accessibility(children)
    _table_head_lane(children)
    text = emit_screen(name, props, children)
    text = text.replace("varSideOpenEff", "(varSideOpen && App.Width >= 768)")
    return sub(text, p)
