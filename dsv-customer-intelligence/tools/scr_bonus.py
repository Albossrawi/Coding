"""scrBonus — Bonusoversigt: provisional monthly route-group eligibility (NOT approved payouts)."""
from pa import box, mbox, lbl, icon, btn, gallery, hidden_button, dropdown, wrap_height, Ctl, ghost_overlay
from shell import (FIELD_H, build_screen, kpi_card, card, banner, loading_banner, empty_state, field, progress, icon_tile,
                   badge)
from fx import ROUTE, INT, AVG, DKK, load_accepted

P = "bn"

ONVISIBLE = """UpdateContext({locActive: true, locShowLeave: false});
If(
    IsBlank(locInit),
    UpdateContext(
        {
            locInit: true,
            locMonthLabel: First(MonthOptions).Value,
            locMonthKey: First(MonthOptions).key,
            locMonthStart: First(MonthOptions).start,
            locFDep: "Alle depoter",
            locFCc: "Alle vognmænd",
            locFState: "Alle",
            locBusy: false,
            locLoaded: false,
            locIncomplete: false,
            locError: "",
            locRules: {minR: DefaultCfg.BonusMinReplies, thr: DefaultCfg.BonusThreshold, amt: DefaultCfg.BonusAmount, src: "Standardværdier", tip: "Standardværdier – indstillingerne kunne ikke læses"}
        }
    )
);
If(
    !locLoaded || IsBlank(locLastRefresh) ||
    DateDiff(locLastRefresh, Now(), TimeUnit.Minutes) >= CacheMinutes,
    Select(%P%BtnLoad)
)"""

LOAD = """If(
    !locBusy,
    UpdateContext({locBusy: true, locError: ""});
    With(
        {
            wFrom: locMonthStart,
            wTo: With(
                {mEnd: DateAdd(DateAdd(locMonthStart, 1, TimeUnit.Months), -1, TimeUnit.Days)},
                If(mEnd < Today(), mEnd, Today())
            )
        },
        IfError(
            // 1) Rules for the selected month: monthly override first, otherwise the Global record / defaults
            With(
                {m: LookUp('DSV App Settings', Title = "Bonus-" & locMonthKey)},
                UpdateContext(
                    {
                        locRules: If(
                            IsBlank(m),
                            {minR: varCfg.BonusMinReplies, thr: varCfg.BonusThreshold, amt: varCfg.BonusAmount, src: "Globale regler", tip: "Globale regler – der er ingen månedsregel for " & locMonthLabel},
                            {
                                minR: Coalesce(m.BonusMinReplies, varCfg.BonusMinReplies),
                                thr: Coalesce(m.BonusThreshold, varCfg.BonusThreshold),
                                amt: Coalesce(m.BonusAmount, varCfg.BonusAmount),
                                src: "Månedsregel",
                                tip: "Månedsregel Bonus-" & locMonthKey & " fra DSV App Settings"
                            }
                        )
                    }
                )
            );
            // 2) Accepted ratings for the month, straight from Master Deliveries (daily partitions)
            If(
                wTo >= wFrom,
                """ + load_accepted("colBnRaw", "colBnMeta", "colBn", "wFrom", "wTo", dscan_only=True).replace("\n", "\n                ") + """,
                Clear(colBn); Clear(colBnMeta)
            );
            ClearCollect(colBnCcOpt, {Value: "Alle vognmænd"});
            Collect(colBnCcOpt, Sort(Distinct(colBn, ccName), Value));
            UpdateContext(
                {
                    locIncomplete: CountRows(Filter(colBnMeta, pN >= RowLimit)) > 0,
                    locLoaded: true,
                    locLastRefresh: Now(),
                    locDataTo: wTo
                }
            );
            Select(%P%BtnApply),
            UpdateContext({locError: FirstError.Message})
        )
    );
    UpdateContext({locBusy: false})
)"""

APPLY = """// Route-group aggregation. Eligibility uses the RAW (unrounded) average.
ClearCollect(
    colBnGroups,
    ForAll(
        GroupBy(
            Filter(colBn, hasRating && (locFDep = "Alle depoter" || dep = locFDep) && (locFCc = "Alle vognmænd" || ccName = locFCc)),
            dep, ccName, rt, g
        ) As grp,
        With(
            {
                gn: CountRows(grp.g),
                gs: Sum(grp.g, rating),
                gUnknown: IsBlank(grp.rt) || StartsWith(grp.ccName, "Ukendt vognmand") || grp.dep = "Ukendt"
            },
            {
                dep: grp.dep,
                ccName: grp.ccName,
                rt: grp.rt,
                rn: gn,
                rs: gs,
                av: gs / gn,
                need: Max(0, locRules.minR - gn),
                state: If(
                    locIncomplete, "Kan ikke vurderes",
                    gUnknown, "Ukendt rute",
                    gn < locRules.minR, "Mangler målinger",
                    gs / gn <= locRules.thr, "Under gennemsnitskrav",
                    "Opfylder foreløbigt"
                )
            }
        )
    )
);
UpdateContext(
    {
        locKGroups: CountRows(colBnGroups),
        locKOk: CountRows(Filter(colBnGroups, state = "Opfylder foreløbigt")),
        locKNeed: CountRows(Filter(colBnGroups, state = "Mangler målinger")),
        locKBelow: CountRows(Filter(colBnGroups, state = "Under gennemsnitskrav")),
        locKUnknown: CountRows(Filter(colBnGroups, state = "Ukendt rute"))
    }
)"""

ANVEND = """With(
    {mSel: LookUp(MonthOptions, Value = %P%DdMonth.Selected.Value)},
    UpdateContext({locFDep: %P%DdDep.Selected.Value, locFCc: %P%DdCc.Selected.Value});
    If(
        mSel.key <> locMonthKey,
        UpdateContext({locMonthLabel: mSel.Value, locMonthKey: mSel.key, locMonthStart: mSel.start, locFCc: "Alle vognmænd"});
        Reset(%P%DdCc);
        Select(%P%BtnLoad),
        Select(%P%BtnApply)
    )
)"""

STATE_COLOR = ('Switch(ThisItem.state, "Opfylder foreløbigt", varT.ok, "Mangler målinger", varT.accent, '
               '"Under gennemsnitskrav", varT.warn, varT.muted)')
STATE_SOFT = ('Switch(ThisItem.state, "Opfylder foreløbigt", varT.okSoft, "Mangler målinger", varT.accentSoft, '
              '"Under gennemsnitskrav", varT.warnSoft, varT.card2)')
# Progress bar: green only when the group meets ALL preliminary criteria. A sufficient count with a too low
# average is shown in warning colour, never as "approved".
BAR_COLOR = ('If(ThisItem.state = "Opfylder foreløbigt", varT.ok, ThisItem.rn >= locRules.minR, varT.warn, varT.accent)')

ITEMS = """SortByColumns(
    Filter(
        colBnGroups,
        locFState = "Alle" ||
        (locFState = "Opfylder foreløbigt" && state = "Opfylder foreløbigt") ||
        (locFState = "Mangler målinger" && state = "Mangler målinger") ||
        (locFState = "Under gennemsnitskrav" && state = "Under gennemsnitskrav") ||
        (locFState = "Ukendt rute" && state = "Ukendt rute")
    ),
    rn,
    SortOrder.Descending
)"""

COLS = [("Vognmand", 0.00, 0.20, "Left"), ("Depot", 0.20, 0.10, "Left"), ("Rute", 0.30, 0.07, "Left"),
        ("Målinger", 0.37, 0.10, "Right"), ("Krav", 0.47, 0.06, "Right"), ("Snit", 0.53, 0.08, "Right"),
        ("Mangler", 0.61, 0.08, "Right"), ("Fremdrift", 0.70, 0.13, "Left"), ("Status", 0.84, 0.16, "Center")]


def filter_bar():
    return box(f"{P}Filters", [
        field(f"{P}FMonth", "Måned", dropdown(f"{P}DdMonth", "ShowColumns(MonthOptions, Value)", "locMonthLabel"), 160),
        field(f"{P}FDep", "Depot", dropdown(f"{P}DdDep", "DepotOptions", "locFDep"), 140),
        field(f"{P}FCc", "Vognmand", dropdown(f"{P}DdCc", "colBnCcOpt", "locFCc"), 170),
        field(f"{P}FState", "Status", dropdown(
            f"{P}DdState", '["Alle", "Opfylder foreløbigt", "Mangler målinger", "Under gennemsnitskrav", "Ukendt rute"]',
            "locFState", OnChange=f"UpdateContext({{locFState: {P}DdState.Selected.Value}})"), 170),
        box(f"{P}FBtns", [
            btn(f"{P}BtnAnvend", '"Anvend"', ANVEND, "primary", FillPortions="1",
                DisplayMode="If(locBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
        ], "Horizontal", gap=8, Height=str(FIELD_H), align="LayoutAlignItems.End", pad=(2, 2, 2, 2), Width="120", FillPortions="0", LayoutMinWidth="120"),
    ], "Horizontal", gap=12, wrap=True, pad=(14, 16, 14, 16), fill="varT.cardA", radius=16, border="varT.border",
        FillPortions="0", Height="auto")


def rules_strip():
    def chip(name, icon_key, label, value, tip=None):
        return box(name, [
            icon_tile(name + "T", icon_key, AlignInContainer="AlignInContainer.Center", Width="32", Height="32"),
            box(name + "Txt", [
                lbl(name + "L", f'"{label}"', "varT.muted", 11, Height="16"),
                lbl(name + "V", value, "varT.text", 15, "FontWeight.Semibold", Height="22", Tooltip=tip or "Self.Text"),
            ], gap=0, FillPortions="1", justify="LayoutJustifyContent.Center"),
        ], "Horizontal", gap=10, FillPortions="1", LayoutMinWidth="180", Height="44", align="LayoutAlignItems.Center")

    return box(f"{P}Rules", [
        chip(f"{P}RAmt", "coins", "Bonusbeløb pr. køretøj", DKK("locRules.amt")),
        chip(f"{P}RMin", "hash", "Minimum gyldige tilfredshedsmålinger", 'locRules.minR & " tilfredshedsmålinger"'),
        chip(f"{P}RThr", "target", "Krævet gennemsnit", '"Over " & ' + AVG("locRules.thr")),
        chip(f"{P}RSrc", "settings", "Regelkilde", "locRules.src", "locRules.tip"),
    ], "Horizontal", gap=16, wrap=True, pad=(14, 16, 14, 16), fill="varT.cardA", radius=16, border="varT.border",
        FillPortions="0", Height="auto")


def kpis():
    return box(f"{P}Kpis", [
        kpi_card(f"{P}K1", "route", "Rutegrupper", INT("locKGroups"),
                 '"Depot × vognmand × rute med tilfredshedsmålinger"', "info"),
        kpi_card(f"{P}K2", "award", "Opfylder foreløbigt", INT("locKOk"),
                 '"Foreløbig – ikke godkendt udbetaling"', "ok"),
        kpi_card(f"{P}K3", "clock", "Mangler målinger", INT("locKNeed"),
                 '"Under " & locRules.minR & " gyldige tilfredshedsmålinger"', "accent"),
        kpi_card(f"{P}K4", "alert", "Under gennemsnitskrav", INT("locKBelow"),
                 '"Snit på eller under " & ' + AVG("locRules.thr"), "warn"),
        kpi_card(f"{P}K5", "unlink", "Ukendt rute", INT("locKUnknown"),
                 '"Kan ikke kvalificere"', "err"),
    ], "Horizontal", gap=12, wrap=True, FillPortions="0", pad=(2, 2, 2, 2), Height="auto")


def table_card():
    wide = "Parent.TemplateWidth >= 860"
    tw = "(Parent.TemplateWidth - 24)"

    def X(s):
        return f"12 + {tw} * {s}"

    def W(w):
        return f"{tw} * {w} - 8"

    hdr = [lbl(f"{P}TblH{i}", f'"{h}"', "varT.muted", 11, "FontWeight.Semibold",
               X=f"16 + (Parent.Width - 32) * {s}", Y="0", Width=f"(Parent.Width - 32) * {w}", Height="32",
               Align=f"Align.{a}") for i, (h, s, w, a) in enumerate(COLS)]
    raw_tip = '"Råt gennemsnit: " & Text(ThisItem.av, "[$-en-US]0.0000", "da-DK")'
    cells = [
        lbl(f"{P}TblCc", "ThisItem.ccName", "varT.text", 13, "FontWeight.Semibold", X=X(0), Y="0", Width=W(0.20),
            Height="46", Visible=wide),
        lbl(f"{P}TblDep", "ThisItem.dep", "varT.text2", 12, X=X(0.20), Y="0", Width=W(0.10), Height="46", Visible=wide),
        lbl(f"{P}TblRt", ROUTE("ThisItem.rt"), "varT.text2", 12, X=X(0.30), Y="0",
            Width=W(0.07), Height="46", Visible=wide),
        lbl(f"{P}TblRn", INT("ThisItem.rn"), "varT.text", 13, X=X(0.37), Y="0", Width=W(0.10), Height="46",
            Align="Align.Right", Visible=wide),
        lbl(f"{P}TblMin", "locRules.minR", "varT.muted", 12, X=X(0.47), Y="0", Width=W(0.06), Height="46",
            Align="Align.Right", Visible=wide),
        lbl(f"{P}TblAv", 'Text(ThisItem.av, "[$-en-US]0.000", "da-DK")', "varT.text", 13, "FontWeight.Semibold",
            X=X(0.53), Y="0", Width=W(0.08), Height="46", Align="Align.Right", Visible=wide, Tooltip=raw_tip),
        lbl(f"{P}TblNeed", 'If(ThisItem.need = 0, "–", ThisItem.need)', "If(ThisItem.need = 0, varT.muted, varT.text)",
            12, X=X(0.61), Y="0", Width=W(0.08), Height="46", Align="Align.Right", Visible=wide),
        progress(f"{P}TblBar", "ThisItem.rn / locRules.minR", BAR_COLOR, 8, X=X(0.70), Y="19", Width=W(0.13),
                 Visible=wide),
        badge(f"{P}TblSt", "ThisItem.state", STATE_COLOR, STATE_SOFT, width_expr=f"Min({W(0.16)}, 160)",
              X=f"{X(0.84)} + ({W(0.16)} - Self.Width) / 2", Y="11", Visible=wide),
        # narrow
        lbl(f"{P}TblN1", 'ThisItem.ccName & " · " & ' + ROUTE("ThisItem.rt"), "varT.text",
            13, "FontWeight.Semibold", X="12", Y="6", Width="Parent.TemplateWidth - 24", Height="20",
            Visible=f"!({wide})"),
        lbl(f"{P}TblN2", 'ThisItem.dep & " · " & ThisItem.rn & " / " & locRules.minR & " målinger · snit " & '
                         'Text(ThisItem.av, "[$-en-US]0.000", "da-DK") & " · " & ThisItem.state', "varT.text2", 11,
            X="12", Y="28", Width="Parent.TemplateWidth - 24", Height="18", Visible=f"!({wide})"),
        progress(f"{P}TblN3", "ThisItem.rn / locRules.minR", BAR_COLOR, 6, X="12", Y="52",
                 Width="Parent.TemplateWidth - 24", Visible=f"!({wide})"),
        Ctl(f"{P}TblSep", "Rectangle@2.3.0", {"Fill": "varT.border", "X": "12", "Y": "Parent.TemplateHeight - 1",
                                              "Width": "Parent.TemplateWidth - 24", "Height": "1"}),
    ]
    return card(f"{P}Tbl", "Rutegrupper", "route", [
        lbl(f"{P}TblScope", '"Data: " & Text(locMonthStart, "[$-en-US]dd/mm/yyyy") & " – " & '
                            'Text(Coalesce(locDataTo, locMonthStart), "[$-en-US]dd/mm/yyyy") & " · gyldige tilfredshedsmålinger på '
                            'bekræftede leveringer · sorteret efter antal tilfredshedsmålinger"', "varT.muted", 11, Height="16",
            FillPortions="0"),
        mbox(f"{P}TblHead", hdr, fill="varT.card2", radius=10, Height="32", FillPortions="0",
             Visible=f"{P}TblGal.Width >= 860"),
        gallery(f"{P}TblGal", ITEMS, "If(Self.Width >= 860, 46, 66)", cells, FillPortions="1"),
        empty_state(f"{P}TblEmpty", f"locLoaded && {P}TblGal.AllItemsCount = 0", '"Ingen rutegrupper"',
                    '"Ingen gyldige tilfredshedsmålinger for de valgte filtre i måneden."', "route"),
    ], 640)


def build():
    body = [
        filter_bar(),
        banner(f"{P}Prelim", "true",
               '"Foreløbig analyse pr. rutegruppe. Ruter er ikke køretøjer – chauffører kan skifte rute. Resultatet er '
               'ikke en godkendt udbetaling, og der udbetales intet fra denne side. Leveringer, der kun er bekræftet via kundens '
               'SMS-svar, tæller med, når D-scan-listen har bekræftet dem."', "info", "info"),
        loading_banner(f"{P}Loading", "locBusy", '"Beregner bonus…"'),
        banner(f"{P}Err", "!IsBlank(locError)", '"Data kunne ikke hentes. " & locError', "err", "alertCircle",
               btn(f"{P}ErrRetry", '"Prøv igen"', f"Select({P}BtnLoad)", "secondary", Width="100",
                   AlignInContainer="AlignInContainer.Center")),
        banner(f"{P}Inc", "locIncomplete",
               '"Mindst én dag ramte grænsen på " & RowLimit & " rækker. Bonusberegningen er stoppet, fordi data kan være '
               'ufuldstændige. Kontakt administrator (se Performance-guiden)."', "err", "alert"),
        rules_strip(),
        kpis(),
        table_card(),
    ]
    name, props, children = build_screen(
        "scrBonus", P, "bonus", "Bonusoversigt", '"Beregner bonus…"', body,
        overlays=[hidden_button(f"{P}BtnApply", APPLY)], onvisible=ONVISIBLE, load=LOAD)
    return name, props, children, ONVISIBLE, LOAD, {"BtnApply": APPLY}
