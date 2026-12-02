"""scrSettings — Indstillinger: appearance, refresh, quality rules, monthly bonus rules, system info."""
from pa import (box, mbox, lbl, icon, btn, gallery, hidden_button, dropdown, text_input, toggle, Ctl, ghost_overlay)
from shell import (build_screen, card, banner, loading_banner, field, icon_tile, kv_row, badge)
from fx import DT, AVG, DKK

P = "set"


def num(ctrl):
    return f'IfError(Value(Substitute(Trim({P}{ctrl}.Text), ",", "."), "en-US"), Blank())'


def is_int(ctrl):
    return f'IsMatch(Trim({P}{ctrl}.Text), "[0-9]+")'


def is_dec(ctrl):
    return f'IsMatch(Trim({P}{ctrl}.Text), "[0-9]+([.,][0-9]+)?")'


VALID_REFRESH = f'{is_int("TxtMinutes")} && {num("TxtMinutes")} >= 1 && {num("TxtMinutes")} <= 30'
VALID_QMIN = f'{is_int("TxtQMin")} && {num("TxtQMin")} >= 1 && {num("TxtQMin")} <= 1000'
VALID_QTHR = f'{is_dec("TxtQThr")} && {num("TxtQThr")} >= 1 && {num("TxtQThr")} <= 5'
VALID_BMIN = f'{is_int("TxtBMin")} && {num("TxtBMin")} >= 1 && {num("TxtBMin")} <= 1000'
VALID_BTHR = f'{is_dec("TxtBThr")} && {num("TxtBThr")} >= 1 && {num("TxtBThr")} < 5'
VALID_BAMT = f'{is_dec("TxtBAmt")} && {num("TxtBAmt")} >= 0 && {num("TxtBAmt")} <= 1000000'

DIRTY_REFRESH = (f'({P}TglRefresh.Value <> varCfg.RefreshEnabled || Trim({P}TxtMinutes.Text) <> Text(varCfg.RefreshMinutes))')
DIRTY_QUALITY = (f'(Trim({P}TxtQMin.Text) <> Text(varCfg.QualityMinReplies) || '
                 f'Trim({P}TxtQThr.Text) <> Text(varCfg.QualityThreshold, "[$-en-US]0.00", "da-DK"))')
DIRTY_BONUS = (f'(Trim({P}TxtBMin.Text) <> Text(locBMin) || '
               f'Trim({P}TxtBThr.Text) <> Text(locBThr, "[$-en-US]0.00", "da-DK") || '
               f'Trim({P}TxtBAmt.Text) <> Text(locBAmt, "[$-en-US]0", "da-DK"))')
GUARD = f"({DIRTY_REFRESH} || {DIRTY_QUALITY} || {DIRTY_BONUS})"

ONVISIBLE = """UpdateContext({locActive: true, locShowLeave: false});
If(
    IsBlank(locInit),
    UpdateContext(
        {
            locInit: true,
            locBusy: false,
            locIncomplete: false,
            locError: "",
            locSaving: false,
            locBMonthLabel: First(MonthOptions).Value,
            locBMonthKey: First(MonthOptions).key,
            locBMin: varCfg.BonusMinReplies,
            locBThr: varCfg.BonusThreshold,
            locBAmt: varCfg.BonusAmount,
            locBExists: false
        }
    );
    Select(%P%BtnLoad)
)"""

LOAD = """// Manual refresh only. Never overwrites unsaved input.
If(
    locBusy,
    false,
    """ + GUARD + """,
    Notify("Gem eller fortryd dine ændringer, før indstillingerne genindlæses.", NotificationType.Warning),
    UpdateContext({locBusy: true, locError: ""});
    IfError(
        With(
            {g: LookUp('DSV App Settings', Title = "Global")},
            If(
                IsBlank(g),
                Set(varCfg, DefaultCfg);
                Set(varCfgSource, "Standardværdier (ingen Global-post fundet)"),
                Set(
                    varCfg,
                    {
                        RefreshEnabled: Coalesce(g.RefreshEnabled, DefaultCfg.RefreshEnabled),
                        RefreshMinutes: Max(1, Min(30, Coalesce(g.RefreshMinutes, DefaultCfg.RefreshMinutes))),
                        QualityMinReplies: Max(1, Coalesce(g.QualityMinReplies, DefaultCfg.QualityMinReplies)),
                        QualityThreshold: Coalesce(g.QualityThreshold, DefaultCfg.QualityThreshold),
                        BonusMinReplies: Max(1, Coalesce(g.BonusMinReplies, DefaultCfg.BonusMinReplies)),
                        BonusThreshold: Coalesce(g.BonusThreshold, DefaultCfg.BonusThreshold),
                        BonusAmount: Coalesce(g.BonusAmount, DefaultCfg.BonusAmount)
                    }
                );
                Set(varCfgSource, "SharePoint: DSV App Settings / Global")
            );
            Set(varCfgLoadedAt, Now());
            Set(varCfgError, "")
        );
        Set(varCanEditSettings, DataSourceInfo('DSV App Settings', DataSourceInfo.EditPermission));
        Set(varCanReview, DataSourceInfo('Survey Responses', DataSourceInfo.EditPermission));
        Select(%P%BtnBonusLoad);
        UpdateContext({locLastRefresh: Now()}),
        UpdateContext({locError: FirstError.Message})
    );
    UpdateContext({locBusy: false})
)"""

BONUS_LOAD = """// Load the monthly override for the selected month (or show the Global/default rules)
IfError(
    With(
        {m: LookUp('DSV App Settings', Title = "Bonus-" & locBMonthKey)},
        UpdateContext(
            {
                locBExists: !IsBlank(m),
                locBMin: Coalesce(m.BonusMinReplies, varCfg.BonusMinReplies),
                locBThr: Coalesce(m.BonusThreshold, varCfg.BonusThreshold),
                locBAmt: Coalesce(m.BonusAmount, varCfg.BonusAmount)
            }
        )
    );
    Reset(%P%TxtBMin); Reset(%P%TxtBThr); Reset(%P%TxtBAmt),
    Notify("Bonusregler kunne ikke hentes: " & FirstError.Message, NotificationType.Error)
)"""

NO_PERM = 'Notify("Du har ikke rettighed til at ændre fælles indstillinger. Kontakt en administrator.", NotificationType.Error)'

SAVE_REFRESH = f"""If(
    !varCanEditSettings,
    {NO_PERM},
    !({VALID_REFRESH}),
    Notify("Opdateringsinterval skal være et helt antal minutter mellem 1 og 30.", NotificationType.Warning),
    UpdateContext({{locSaving: true}});
    With(
        {{nEnabled: {P}TglRefresh.Value, nMinutes: {num("TxtMinutes")}}},
        IfError(
            With(
                {{g: LookUp('DSV App Settings', Title = "Global")}},
                If(
                    IsBlank(g),
                    Patch('DSV App Settings', Defaults('DSV App Settings'), {{Title: "Global", RefreshEnabled: nEnabled, RefreshMinutes: nMinutes}}),
                    Patch('DSV App Settings', g, {{RefreshEnabled: nEnabled, RefreshMinutes: nMinutes}})
                )
            ),
            Notify("Indstillingen blev ikke gemt: " & FirstError.Message, NotificationType.Error),
            // Only after SharePoint confirmed the write: apply to the running app (timers read varCfg)
            Set(varCfg, Patch(varCfg, {{RefreshEnabled: nEnabled, RefreshMinutes: nMinutes}}));
            Set(varCfgSource, "SharePoint: DSV App Settings / Global");
            Notify("Automatisk opdatering er gemt og gælder nu for alle sider.", NotificationType.Success)
        )
    );
    UpdateContext({{locSaving: false}})
)"""

SAVE_QUALITY = f"""If(
    !varCanEditSettings,
    {NO_PERM},
    !({VALID_QMIN}),
    Notify("Minimum antal vurderinger skal være et helt tal mellem 1 og 1.000.", NotificationType.Warning),
    !({VALID_QTHR}),
    Notify("Tærsklen skal være et tal mellem 1 og 5, fx 4,00.", NotificationType.Warning),
    UpdateContext({{locSaving: true}});
    With(
        {{nMin: {num("TxtQMin")}, nThr: {num("TxtQThr")}}},
        IfError(
            With(
                {{g: LookUp('DSV App Settings', Title = "Global")}},
                If(
                    IsBlank(g),
                    Patch('DSV App Settings', Defaults('DSV App Settings'), {{Title: "Global", QualityMinReplies: nMin, QualityThreshold: nThr}}),
                    Patch('DSV App Settings', g, {{QualityMinReplies: nMin, QualityThreshold: nThr}})
                )
            ),
            Notify("Kvalitetsreglerne blev ikke gemt: " & FirstError.Message, NotificationType.Error),
            Set(varCfg, Patch(varCfg, {{QualityMinReplies: nMin, QualityThreshold: nThr}}));
            Notify("Kvalitetsreglerne er gemt. Kvalitetssignaler beregnes nu med de nye regler.", NotificationType.Success)
        )
    );
    UpdateContext({{locSaving: false}})
)"""

SAVE_BONUS = f"""If(
    !varCanEditSettings,
    {NO_PERM},
    !({VALID_BMIN}),
    Notify("Minimum gyldige vurderinger skal være et helt tal mellem 1 og 1.000.", NotificationType.Warning),
    !({VALID_BTHR}),
    Notify("Krævet gennemsnit skal være mindst 1 og under 5, fx 4,70.", NotificationType.Warning),
    !({VALID_BAMT}),
    Notify("Bonusbeløbet skal være et tal mellem 0 og 1.000.000 kr.", NotificationType.Warning),
    UpdateContext({{locSaving: true}});
    With(
        {{nMin: {num("TxtBMin")}, nThr: {num("TxtBThr")}, nAmt: {num("TxtBAmt")}, nTitle: "Bonus-" & locBMonthKey}},
        IfError(
            // Only the selected month's record is written; other months are never touched.
            With(
                {{cur: LookUp('DSV App Settings', Title = nTitle)}},
                If(
                    IsBlank(cur),
                    Patch('DSV App Settings', Defaults('DSV App Settings'), {{Title: nTitle, BonusMinReplies: nMin, BonusThreshold: nThr, BonusAmount: nAmt}}),
                    Patch('DSV App Settings', cur, {{BonusMinReplies: nMin, BonusThreshold: nThr, BonusAmount: nAmt}})
                )
            ),
            Notify("Bonusreglerne blev ikke gemt: " & FirstError.Message, NotificationType.Error),
            UpdateContext({{locBExists: true, locBMin: nMin, locBThr: nThr, locBAmt: nAmt}});
            Notify("Bonusregler for " & locBMonthLabel & " er gemt (" & nTitle & ").", NotificationType.Success)
        )
    );
    UpdateContext({{locSaving: false}})
)"""

UNDO = f"Reset({P}TglRefresh); Reset({P}TxtMinutes); Reset({P}TxtQMin); Reset({P}TxtQThr); Reset({P}TxtBMin); Reset({P}TxtBThr); Reset({P}TxtBAmt)"


def section(name, title, icon_key, subtitle, rows, height, admin=True, actions=None):
    kids = [
        box(name + "H", [
            icon_tile(name + "Tile", icon_key, AlignInContainer="AlignInContainer.Center"),
            box(name + "HT", [
                lbl(name + "HTitle", f'"{title}"', "varT.text", 15, "FontWeight.Semibold", Height="22"),
                lbl(name + "HSub", f'"{subtitle}"', "varT.muted", 11, Height="16", auto=True),
            ], gap=0, FillPortions="1"),
        ] + ([badge(name + "Lock", 'If(varCanEditSettings, "Fælles indstilling", "Kun læseadgang")',
                    "If(varCanEditSettings, varT.info, varT.muted)", "If(varCanEditSettings, varT.infoSoft, varT.card2)",
                    AlignInContainer="AlignInContainer.Center")] if admin else []),
            "Horizontal", gap=12, Height="auto", FillPortions="0", align="LayoutAlignItems.Center"),
    ] + rows
    if actions:
        # 2 px margin: a button border on the container edge is clipped
        kids.append(box(name + "Act", actions, "Horizontal", gap=8, pad=(2, 2, 2, 2), Height="36", FillPortions="0",
                        justify="LayoutJustifyContent.End"))
    # Height is computed by box() from the children's real heights (texts wrap on narrow windows).
    return box(name, kids, gap=14, pad=(16, 16, 16, 16), fill="varT.cardA", radius=16, border="varT.border",
               FillPortions="0")


def seg(name, options):
    """Segmented control: options = [(label, selected_expr, onselect, icon)]"""
    kids = []
    for i, (label, sel, onsel, ico) in enumerate(options):
        kids.append(mbox(f"{name}{i}", [
            icon(f"{name}{i}Ico", ico, f"If({sel}, varT.hOnSel, varT.hText2)", 14, X="10",
                 Y="(Parent.Height - 14) / 2"),  # centred on the real height, not an assumed one
            lbl(f"{name}{i}Lbl", f'"{label}"', f"If({sel}, varT.onSel, varT.text2)", 11,
                f"If({sel}, FontWeight.Semibold, FontWeight.Normal)", X="30", Y="0", Width="Parent.Width - 32",
                Height="Parent.Height", Wrap="false"),
            ghost_overlay(f"{name}{i}Hit", onsel, f'"{label}"', 6),
        ], fill=f"If({sel}, varT.sel, RGBA(0,0,0,0))", radius=6, FillPortions="1", Height="28"))
    # Compact 34 px switch, same height as the inputs; explicitly centred in its row (see pa.box)
    return box(name, kids, "Horizontal", gap=2, pad=(3, 3, 3, 3), fill="varT.card2", radius=8, border="varT.border",
               Width="210", Height="34", FillPortions="0", align="LayoutAlignItems.Center")


def setting_row(name, label, desc, control, ctl_width=160):
    """Title + description on the left, control on the right. A plain (non-wrapping) row: Studio renders
    LayoutWrap combined with LayoutAlignItems.Center incorrectly (content shifted/clipped, measured 02/12/2026).
    The settings columns are at least 420 px wide, which fits 160 px text + 16 px gap + up to 240 px control."""
    if control.ctype.split("@")[0] != "GroupContainer":  # containers have no AccessibleLabel (Studio PA2108)
        control.props.setdefault("AccessibleLabel", f'"{label}"')
    # Row height = the taller of the text block (description wraps on narrow windows) and the control.
    return box(name, [
        box(name + "T", [
            lbl(name + "L", f'"{label}"', "varT.text", 13, "FontWeight.Semibold", Height="20", Wrap="false"),
            lbl(name + "D", f'"{desc}"', "varT.muted", 11, Height="16", auto=True),
        ], gap=2, FillPortions="1", LayoutMinWidth="160"),
        control,
    ], "Horizontal", gap=16, Height="auto", FillPortions="0", align="LayoutAlignItems.Center")


def validation(name, valid_expr, ok_text, bad_text):
    return lbl(name, f'If({valid_expr}, "{ok_text}", "{bad_text}")', f"If({valid_expr}, varT.muted, varT.err)", 11,
               Height="16", auto=True)


def appearance():
    return section(f"{P}App", "Udseende", "palette", "Personlige præferencer – gælder for denne session", [
        setting_row(f"{P}AppTheme", "Tema", "DSV-temaet (lyst) er standard. Kan også skiftes fra sidehovedet.",
                    seg(f"{P}SegTheme", [
                        ("DSV lyst", "!varDark", "Set(varDark, false); Set(varT, ThemeLight)", "sun"),
                        ("Mørkt", "varDark", "Set(varDark, true); Set(varT, ThemeDark)", "moon"),
                    ]), 240),
        setting_row(f"{P}AppSide", "Sidemenu", "Udvidet viser ikoner og tekst. Kompakt viser kun ikoner med værktøjstip.",
                    seg(f"{P}SegSide", [
                        ("Udvidet", "varSideOpen", "Set(varSideOpen, true)", "layout"),
                        ("Kompakt", "!varSideOpen", "Set(varSideOpen, false)", "chevronsLeft"),
                    ]), 240),
        lbl(f"{P}AppNote", '"Personlige præferencer gemmes kun for den aktuelle session, fordi der endnu ikke er en '
                           'godkendt lagerplads til brugerindstillinger."', "varT.muted", 11, Height="16", auto=True),
    ], 40 + 14 + 52 + 14 + 52 + 14 + 30 + 32, admin=False)


def refresh_section():
    edit = "If(varCanEditSettings && !locSaving, DisplayMode.Edit, DisplayMode.Disabled)"
    return section(f"{P}Ref", "Automatisk opdatering", "refresh", "Gælder alle sider og alle brugere", [
        setting_row(f"{P}RefOn", "Automatisk opdatering", "Når den er slået fra, opdateres data kun manuelt.",
                    toggle(f"{P}TglRefresh", "varCfg.RefreshEnabled", DisplayMode=edit), 120),
        setting_row(f"{P}RefMin", "Interval (minutter)", "Mellem 1 og 30 minutter. Standard er 5.",
                    text_input(f"{P}TxtMinutes", "Text(varCfg.RefreshMinutes)", '"5"', Width="120", DisplayMode=edit,
                               BorderColor=f"If({VALID_REFRESH}, varT.border, varT.err)"), 120),
        validation(f"{P}RefVal", VALID_REFRESH, "Gyldigt interval.", "Indtast et helt tal mellem 1 og 30."),
    ], 40 + 14 + 52 + 14 + 52 + 14 + 16 + 14 + 36 + 32, actions=[
        btn(f"{P}BtnSaveRef", 'If(locSaving, "Gemmer…", "Gem opdatering")', SAVE_REFRESH, "primary", Width="140", Height="32",
            DisplayMode=f"If(varCanEditSettings && !locSaving && {DIRTY_REFRESH}, DisplayMode.Edit, DisplayMode.Disabled)"),
    ])


def quality_section():
    edit = "If(varCanEditSettings && !locSaving, DisplayMode.Edit, DisplayMode.Disabled)"
    return section(f"{P}Q", "Kvalitetsregler", "alert", "Styrer kvalitetssignaler på Dashboard, Kundetilfredshed og Vognmænd", [
        setting_row(f"{P}QMinR", "Minimum antal vurderinger", "Et kvalitetssignal kræver mindst dette antal gyldige vurderinger.",
                    text_input(f"{P}TxtQMin", "Text(varCfg.QualityMinReplies)", '"6"', Width="120", DisplayMode=edit,
                               BorderColor=f"If({VALID_QMIN}, varT.border, varT.err)"), 120),
        setting_row(f"{P}QThrR", "Lavt gennemsnit (under)", "Signal vises, når gennemsnittet er strengt under tærsklen.",
                    text_input(f"{P}TxtQThr", 'Text(varCfg.QualityThreshold, "[$-en-US]0.00", "da-DK")', '"4,00"',
                               Width="120", DisplayMode=edit, BorderColor=f"If({VALID_QTHR}, varT.border, varT.err)"), 120),
        validation(f"{P}QVal", f"{VALID_QMIN} && {VALID_QTHR}", "Gyldige værdier.",
                   "Minimum: helt tal 1–1.000. Tærskel: 1–5 (komma eller punktum)."),
        lbl(f"{P}QNote", '"Automatiske advarsler over 30 dage (med gentagelsesspærre og tilbagefaldsregistrering) kræver et '
                         'separat flow og er ikke implementeret."', "varT.muted", 11, Height="16", auto=True),
    ], 40 + 14 + 52 + 14 + 52 + 14 + 16 + 14 + 30 + 14 + 36 + 32, actions=[
        btn(f"{P}BtnSaveQ", 'If(locSaving, "Gemmer…", "Gem kvalitetsregler")', SAVE_QUALITY, "primary", Width="160", Height="32",
            DisplayMode=f"If(varCanEditSettings && !locSaving && {DIRTY_QUALITY}, DisplayMode.Edit, DisplayMode.Disabled)"),
    ])


def bonus_section():
    edit = "If(varCanEditSettings && !locSaving, DisplayMode.Edit, DisplayMode.Disabled)"
    month_change = (f"With({{mSel: LookUp(MonthOptions, Value = {P}DdBMonth.Selected.Value)}}, "
                    "UpdateContext({locBMonthLabel: mSel.Value, locBMonthKey: mSel.key})); "
                    f"Select({P}BtnBonusLoad)")
    return section(f"{P}B", "Bonusregler pr. måned", "award", "Ændringer gælder kun den valgte måned", [
        setting_row(f"{P}BMonthR", "Måned", "Vælg måneden, reglerne gælder for.",
                    dropdown(f"{P}DdBMonth", "ShowColumns(MonthOptions, Value)", "locBMonthLabel", Width="200",
                             OnChange=month_change,
                             DisplayMode=f"If({DIRTY_BONUS} || locSaving, DisplayMode.Disabled, DisplayMode.Edit)"), 200),
        box(f"{P}BSrc", [
            icon(f"{P}BSrcIco", "If(locBExists, Ico.check, Ico.info)", "If(locBExists, varT.hOk, varT.hInfo)", 16,
                 AlignInContainer="AlignInContainer.Center"),
            lbl(f"{P}BSrcTxt", 'If(locBExists, "Der findes en månedsregel (Bonus-" & locBMonthKey & "). Ændringer opdaterer kun den.", '
                               '"Ingen månedsregel – viser globale/standard regler. Gem for at oprette Bonus-" & locBMonthKey & ".")',
                "varT.text2", 12, FillPortions="1", Height="20", auto=True),
        ], "Horizontal", gap=8, pad=(8, 10, 8, 10), fill="If(locBExists, varT.okSoft, varT.infoSoft)", radius=10,
            Height="auto", FillPortions="0", align="LayoutAlignItems.Center"),
        setting_row(f"{P}BMinR", "Minimum gyldige vurderinger", "Standard: 21.",
                    text_input(f"{P}TxtBMin", "Text(locBMin)", '"21"', Width="120", DisplayMode=edit,
                               BorderColor=f"If({VALID_BMIN}, varT.border, varT.err)"), 120),
        setting_row(f"{P}BThrR", "Krævet gennemsnit (strengt over)", "Standard: 4,70. Et gennemsnit på præcis 4,70 kvalificerer ikke.",
                    text_input(f"{P}TxtBThr", 'Text(locBThr, "[$-en-US]0.00", "da-DK")', '"4,70"', Width="120",
                               DisplayMode=edit, BorderColor=f"If({VALID_BTHR}, varT.border, varT.err)"), 120),
        setting_row(f"{P}BAmtR", "Bonusbeløb pr. køretøj (kr.)", "Standard: 2.000 kr. Bruges kun til visning – ingen udbetaling.",
                    text_input(f"{P}TxtBAmt", 'Text(locBAmt, "[$-en-US]0", "da-DK")', '"2000"', Width="120",
                               DisplayMode=edit, BorderColor=f"If({VALID_BAMT}, varT.border, varT.err)"), 120),
        validation(f"{P}BVal", f"{VALID_BMIN} && {VALID_BTHR} && {VALID_BAMT}", "Gyldige værdier.",
                   "Vurderinger: helt tal 1–1.000. Gennemsnit: 1 til under 5. Beløb: 0–1.000.000."),
    ], 40 + 14 + 52 + 14 + 40 + 14 + 52 * 3 + 14 * 3 + 16 + 14 + 36 + 32, actions=[
        btn(f"{P}BtnBLoad", '"Hent regler"', f"Select({P}BtnBonusLoad)", "secondary", Width="110", Height="32",
            DisplayMode=f"If({DIRTY_BONUS} || locSaving, DisplayMode.Disabled, DisplayMode.Edit)"),
        btn(f"{P}BtnSaveB", 'If(locSaving, "Gemmer…", "Gem månedsregel")', SAVE_BONUS, "primary", Width="150", Height="32",
            DisplayMode=f"If(varCanEditSettings && !locSaving && ({DIRTY_BONUS} || !locBExists), DisplayMode.Edit, DisplayMode.Disabled)"),
    ])


def system_section():
    rows = [
        kv_row(f"{P}S1", "Applikationsversion", '"DSV Customer Intelligence " & AppVersion'),
        kv_row(f"{P}S2", "Bruger", 'varUserName & " (" & varUserEmail & ")"'),
        kv_row(f"{P}S3", "SharePoint-websted", "SiteUrl"),
        kv_row(f"{P}S4", "Datakilder", '"Master Deliveries, Survey Responses, Delivery Statistics, Courier Companies, DSV App Settings, DSV Report Requests"'),
        kv_row(f"{P}S5", "Indstillinger indlæst fra", 'varCfgSource & If(IsBlank(varCfgLoadedAt), "", " · " & ' + DT("varCfgLoadedAt") + ')'),
        kv_row(f"{P}S6", "Forbindelse", 'If(!IsBlank(locError), "Fejl ved seneste læsning: " & locError, !IsBlank(varCfgError), varCfgError, '
                                        '"Seneste læsning af DSV App Settings lykkedes")'),
        kv_row(f"{P}S7", "Vognmandskoder", 'If(IsBlank(varCourierMapError), CountRows(colCourierMap) & " koder indlæst fra Courier Companies", "Fejl: " & varCourierMapError)'),
        kv_row(f"{P}S8", "Rettigheder", '"Fælles indstillinger: " & If(varCanEditSettings, "må redigere", "kun læse") & '
                                        '" · SMS-kontrol: " & If(varCanReview, "må indsende karakterer", "kun læse")'),
        kv_row(f"{P}S9", "Rækkegrænse", '"Data row limit forventes at være " & RowLimit & " (File > Settings)"'),
        kv_row(f"{P}S10", "Automatisk opdatering", 'If(varCfg.RefreshEnabled, "Til · hvert " & varCfg.RefreshMinutes & ". minut", "Fra")'),
    ]
    note = lbl(f"{P}SNote", '"Rettighederne er et hint fra SharePoint (DataSourceInfo). Den egentlige adgangskontrol håndhæves '
                            'af SharePoint-tilladelserne på listerne."', "varT.muted", 11, Height="16", auto=True)
    return section(f"{P}Sys", "Systeminformation", "database", "Kun visning", rows + [note],
                   40 + 14 + 22 * 7 + 40 * 3 + 14 * 11 + 30 + 32, admin=False)


def build():
    col_a = [appearance(), refresh_section(), quality_section()]
    col_b = [bonus_section(), system_section()]
    for sec in col_a + col_b:
        assert "Height" in sec.props, f"{sec.name}: content height could not be computed"
    # Column content heights from the sections' real heights (sections grow when texts wrap).
    ha = " + ".join(f"{x.name}.Height" for x in col_a) + f" + {16 * (len(col_a) - 1) + 4}"
    hb = " + ".join(f"{x.name}.Height" for x in col_b) + f" + {16 * (len(col_b) - 1) + 4}"
    # Measured in Studio (filter bar, 02/12/2026): when a wrapping row breaks into several lines, the stretched
    # items do not keep their own heights - the row height is shared equally between the lines. Both columns
    # therefore get the taller column's height, so neither is cut off when they stack on narrow windows.
    cols = box(f"{P}Cols", [
        box(f"{P}ColA", col_a, gap=16, FillPortions="1", LayoutMinWidth="420", pad=(2, 2, 2, 2),
            Height=f"Max({ha}, {hb})"),
        box(f"{P}ColB", col_b, gap=16, FillPortions="1", LayoutMinWidth="420", pad=(2, 2, 2, 2),
            Height=f"Max({ha}, {hb})"),
    ], "Horizontal", gap=16, wrap=True, FillPortions="0",
        Height=f"With({{wH: Max({ha}, {hb})}}, If(Self.Width < 856, 2 * wH + 16, wH))")
    body = [
        loading_banner(f"{P}Loading", "locBusy", '"Henter indstillinger…"'),
        banner(f"{P}Err", "!IsBlank(locError)", '"Indstillingerne kunne ikke hentes. " & locError', "err", "alertCircle"),
        banner(f"{P}NoPerm", "!varCanEditSettings",
               '"Du har kun læseadgang til fælles indstillinger. Ændringer kræver administratorrettighed i SharePoint."',
               "info", "lock"),
        box(f"{P}Dirty", [
            icon(f"{P}DirtyIco", "alert", "varT.hWarn", 18, AlignInContainer="AlignInContainer.Center"),
            lbl(f"{P}DirtyTxt", '"Du har ugemte ændringer."', "varT.text", 12, FillPortions="1", Height="32"),
            btn(f"{P}BtnUndo", '"Fortryd ændringer"', UNDO, "secondary", Width="150", Height="32",
                AlignInContainer="AlignInContainer.Center"),
        ], "Horizontal", gap=10, pad=(6, 12, 6, 12), fill="varT.warnSoft", radius=12, border="varT.warn", Height="48",
            FillPortions="0", Visible=GUARD, align="LayoutAlignItems.Center"),
        cols,
    ]
    name, props, children = build_screen(
        "scrSettings", P, "set", "Indstillinger", '"Henter indstillinger…"', body,
        overlays=[hidden_button(f"{P}BtnBonusLoad", BONUS_LOAD)], onvisible=ONVISIBLE, load=LOAD,
        guard=GUARD, pause="true", has_leave_dialog=True,
        leave_cleanup=UNDO + ";\n")
    return name, props, children, ONVISIBLE, LOAD, {"BtnBonusLoad": BONUS_LOAD, "BtnSaveRef": SAVE_REFRESH,
                                                    "BtnSaveQ": SAVE_QUALITY, "BtnSaveB": SAVE_BONUS}
