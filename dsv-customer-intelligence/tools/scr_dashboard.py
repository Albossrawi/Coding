"""scrDashboard — executive survey dashboard (aggregates from 'Delivery Statistics')."""
from pa import box, mbox, lbl, icon, btn, gallery, hidden_button, datepicker, dropdown, wrap_height, Ctl, IMAGE, ghost_overlay
from shell import (chart_hover, FIELD_H, build_screen, kpi_card, card, banner, loading_banner, empty_state, field, progress, badge,
                   icon_tile)
from fx import INT, AVG, PCT, DT, DATE, ROUTE, DELTA, load_stats, area_chart, column_chart, RATING_TONE

P = "dsh"

ONVISIBLE = """UpdateContext({locActive: true, locShowLeave: false});
If(
    IsBlank(locInit),
    UpdateContext(
        {
            locInit: true,
            locFrom: Date(Year(Today()), Month(Today()), 1),
            locTo: Today(),
            locFDep: "Alle depoter",
            locFCc: "Alle vognmænd",
            locFRt: "Alle ruter",
            locFTyp: "Alle typer",
            locBusy: false,
            locLoaded: false,
            locIncomplete: false,
            locError: ""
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
        {wFrom: locFrom, wTo: locTo},
        IfError(
            """ + load_stats("colDshRaw", "colDshMeta", "colDshStats", "wFrom", "wTo", 7).replace("\n", "\n            ") + """;
            // The previous period of the same length, for the comparison under the KPIs
            With(
                {
                    wPFrom: DateAdd(wFrom, -(DateDiff(wFrom, wTo, TimeUnit.Days) + 1), TimeUnit.Days),
                    wPTo: DateAdd(wFrom, -1, TimeUnit.Days)
                },
                """ + load_stats("colDshPRaw", "colDshPMeta", "colDshPrev", "wPFrom", "wPTo", 7).replace("\n", "\n                ") + """;
                UpdateContext(
                    {
                        locPrevOk: CountRows(Filter(colDshPMeta, pN >= RowLimit)) = 0,
                        locPrevLabel: Text(wPFrom, "[$-en-US]dd/mm") & "–" & Text(wPTo, "[$-en-US]dd/mm/yyyy")
                    }
                )
            );
            // Survey responses that still need a human (not date bound: the queue is small)
            ClearCollect(
                colDshReview,
                ShowColumns(Filter('Survey Responses', ProcessingStatus.Value = "- Needs review"), ID, ReviewedRating)
            );
            ClearCollect(
                colDshAwait,
                ShowColumns(Filter('Survey Responses', ProcessingStatus.Value = "Awaiting D scan"), ID)
            );
            // Courier filter options from the loaded period
            ClearCollect(colDshCcOpt, {Value: "Alle vognmænd"});
            Collect(colDshCcOpt, Sort(Distinct(colDshStats, ccName), Value));
            UpdateContext(
                {
                    locIncomplete: CountRows(Filter(colDshMeta, pN >= RowLimit)) > 0,
                    locReviewCapped: CountRows(colDshReview) >= RowLimit,
                    locLoaded: true,
                    locLastRefresh: Now(),
                    locStatsChanged: First(Sort(colDshStats, calc, SortOrder.Descending)).calc
                }
            );
            Select(%P%BtnApply),
            UpdateContext({locError: FirstError.Message})
        )
    );
    UpdateContext({locBusy: false})
)"""

APPLY = """// Local filtering + aggregation of the already-loaded statistics (no server calls)
With(
    {wTyp: Coalesce(LookUp(DeliveryTypes, da = locFTyp).v, "")},
    ClearCollect(
        colDshF,
        Filter(
            colDshStats,
            (locFDep = "Alle depoter" || dep = locFDep) &&
            (locFCc = "Alle vognmænd" || ccName = locFCc) &&
            (locFRt = "Alle ruter" || rt = locFRt) &&
            (locFTyp = "Alle typer" || typ = wTyp)
        )
    )
);
ClearCollect(
    colDshDaily,
    SortByColumns(
        DropColumns(
            AddColumns(GroupBy(colDshF, d, g), rn, Sum(g, rated), rs, Sum(g, rsum), rp, Sum(g, resp), cp, Sum(g, comp)),
            g
        ),
        d
    )
);
ClearCollect(
    colDshDepot,
    SortByColumns(
        DropColumns(
            AddColumns(GroupBy(colDshF, dep, g), rn, Sum(g, rated), rs, Sum(g, rsum), cp, Sum(g, comp), tt, Sum(g, tot)),
            g
        ),
        dep
    )
);
ClearCollect(
    colDshCc,
    DropColumns(
        AddColumns(GroupBy(colDshF, ccName, g), rn, Sum(g, rated), rs, Sum(g, rsum), cp, Sum(g, comp), tt, Sum(g, tot)),
        g
    )
);
ClearCollect(
    colDshDist,
    {k: 5, n: Sum(colDshF, r5)},
    {k: 4, n: Sum(colDshF, r4)},
    {k: 3, n: Sum(colDshF, r3)},
    {k: 2, n: Sum(colDshF, r2)},
    {k: 1, n: Sum(colDshF, r1)}
);
// Same filters on the previous period (comparison under the KPIs)
With(
    {wTyp: Coalesce(LookUp(DeliveryTypes, da = locFTyp).v, "")},
    ClearCollect(
        colDshPF,
        Filter(
            colDshPrev,
            (locFDep = "Alle depoter" || dep = locFDep) &&
            (locFCc = "Alle vognmænd" || ccName = locFCc) &&
            (locFRt = "Alle ruter" || rt = locFRt) &&
            (locFTyp = "Alle typer" || typ = wTyp)
        )
    )
);
// Stops still without a final status more than 2 days after the delivery date, per courier and route
ClearCollect(
    colDshPend,
    SortByColumns(
        DropColumns(
            AddColumns(
                GroupBy(Filter(colDshF, pend > 0 && d <= DateAdd(Today(), -2, TimeUnit.Days)), ccName, cc, rt, dep, g),
                pn, Sum(g, pend),
                od, Min(g, d)
            ),
            g
        ),
        pn,
        SortOrder.Descending
    )
);
UpdateContext(
    {
        locPRated: Sum(colDshPF, rated),
        locPSum: Sum(colDshPF, rsum),
        locPComp: Sum(colDshPF, comp),
        locKRated: Sum(colDshF, rated),
        locKSum: Sum(colDshF, rsum),
        locKComp: Sum(colDshF, comp),
        locKTot: Sum(colDshF, tot),
        locKPend: Sum(colDshF, pend),
        locKResp: Sum(colDshF, resp)
    }
)"""

ANVEND = """With(
    {nFrom: %P%DpFrom.SelectedDate, nTo: %P%DpTo.SelectedDate},
    If(
        IsBlank(nFrom) || IsBlank(nTo) || nFrom > nTo,
        Notify("Vælg en gyldig periode: startdato skal ligge før eller på slutdato.", NotificationType.Warning),
        DateDiff(nFrom, nTo, TimeUnit.Days) > 400,
        Notify("Perioden må højst være 400 dage.", NotificationType.Warning),
        UpdateContext(
            {
                locFDep: %P%DdDep.Selected.Value,
                locFCc: %P%DdCc.Selected.Value,
                locFRt: %P%DdRt.Selected.Value,
                locFTyp: %P%DdTyp.Selected.Value
            }
        );
        If(
            nFrom <> locFrom || nTo <> locTo,
            UpdateContext({locFrom: nFrom, locTo: nTo});
            Select(%P%BtnLoad),
            Select(%P%BtnApply)
        )
    )
)"""

NULSTIL = """UpdateContext(
    {
        locFrom: Date(Year(Today()), Month(Today()), 1),
        locTo: Today(),
        locFDep: "Alle depoter",
        locFCc: "Alle vognmænd",
        locFRt: "Alle ruter",
        locFTyp: "Alle typer"
    }
);
Reset(%P%DpFrom); Reset(%P%DpTo); Reset(%P%DdDep); Reset(%P%DdCc); Reset(%P%DdRt); Reset(%P%DdTyp);
Select(%P%BtnLoad)"""


def filter_bar():
    return box(f"{P}Filters", [
        box(f"{P}FiltersTop", [
            icon(f"{P}FiltersIco", "filter", "varT.hAccent", 16, AlignInContainer="AlignInContainer.Center"),
            lbl(f"{P}FiltersT", '"Filtre"', "varT.text", 14, "FontWeight.Semibold", FillPortions="1", Height="22"),
            lbl(f"{P}FiltersScope",
                '"Periode: " & Text(locFrom, "[$-en-US]dd/mm/yyyy") & " – " & Text(locTo, "[$-en-US]dd/mm/yyyy")',
                "varT.muted", 11, Align="Align.Right", Width="260", FillPortions="0", Height="22",
                Visible="App.Width >= 700"),
        ], "Horizontal", gap=8, Height="22", FillPortions="0", align="LayoutAlignItems.Center"),
        box(f"{P}FiltersRow", [
            field(f"{P}FFrom", "Fra dato", datepicker(f"{P}DpFrom", "locFrom"), 140),
            field(f"{P}FTo", "Til dato", datepicker(f"{P}DpTo", "locTo"), 140),
            field(f"{P}FDep", "Depot", dropdown(f"{P}DdDep", "DepotOptions", "locFDep"), 140),
            field(f"{P}FCc", "Vognmand", dropdown(f"{P}DdCc", "colDshCcOpt", "locFCc"), 170),
            field(f"{P}FRt", "Rute", dropdown(
                f"{P}DdRt",
                'Ungroup(Table({t: ["Alle ruter"]}, {t: Sort(Distinct(Filter(colDshStats, (' + P + 'DdCc.Selected.Value = "Alle vognmænd" || ccName = ' + P + 'DdCc.Selected.Value) && !IsBlank(rt)), rt), Value)}), t)',
                "locFRt"), 130),
            field(f"{P}FTyp", "Leveringstype", dropdown(f"{P}DdTyp", "TypeOptions", "locFTyp"), 130),
            box(f"{P}FBtns", [
                btn(f"{P}BtnAnvend", '"Anvend"', ANVEND, "primary", FillPortions="1",
                    DisplayMode="If(locBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
                btn(f"{P}BtnNulstil", '"Nulstil"', NULSTIL, "secondary", FillPortions="1",
                    DisplayMode="If(locBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
            ], "Horizontal", gap=8, Height=str(FIELD_H), align="LayoutAlignItems.End", pad=(2, 2, 2, 2), Width="200", FillPortions="0",
                LayoutMinWidth="200"),
        ], "Horizontal", gap=12, wrap=True, FillPortions="0", Height="auto"),
    ], gap=12, pad=(14, 16, 16, 16), fill="varT.cardA", radius=16, border="varT.border", FillPortions="0")


def kpis():
    avg = f'If(Coalesce(locKRated, 0) = 0, "–", {AVG("locKSum / locKRated")} & " / 5")'
    tip = '"Ændring i forhold til forrige periode af samme længde (" & locPrevLabel & ")"'

    def dl(kind, cur, prev, ok):
        return DELTA(kind, cur, prev, ok) + (tip,)
    return box(f"{P}Kpis", [
        kpi_card(f"{P}K1", "star", "Gennemsnitlig tilfredshed", avg,
                 f'"Baseret på " & {INT("locKRated")} & " tilfredshedsmålinger"', "accent",
                 '"Sum af accepterede numeriske tilfredshedsmålinger / antal accepterede numeriske tilfredshedsmålinger"',
                 delta=dl("avg", "locKSum / locKRated", "locPSum / locPRated", "locPrevOk && locKRated > 0 && locPRated > 0")),
        kpi_card(f"{P}K2", "message", "Antal målinger", INT("locKRated"),
                 f'{INT("locKResp")} & " accepterede SMS-svar i alt"', "info",
                 delta=dl("pct", "locKRated", "locPRated", "locPrevOk && locPRated > 0")),
        kpi_card(f"{P}K3", "target", "Andel målte stop",
                 f'If(Coalesce(locKComp, 0) = 0, "–", {PCT("locKRated / locKComp")})',
                 f'If(Coalesce(locKComp, 0) = 0, "Ingen bekræftede stop i perioden", "Tilfredshedsmålinger pr. bekræftet stop")', "ok",
                 '"Antal gyldige numeriske tilfredshedsmålinger / antal bekræftede gennemførte stop (Done/Delivered)"',
                 delta=dl("pp", "locKRated / locKComp", "locPRated / locPComp", "locPrevOk && locKComp > 0 && locPComp > 0")),
        kpi_card(f"{P}K4", "check", "Gennemførte stop", INT("locKComp"),
                 f'"af " & {INT("locKTot")} & " stop · " & {INT("locKPend")} & " afventer"', "info",
                 delta=dl("pct", "locKComp", "locPComp", "locPrevOk && locPComp > 0")),
        kpi_card(f"{P}K5", "sms", "Kræver kontrol",
                 INT('CountRows(Filter(colDshReview, IsBlank(ReviewedRating)))') + ' & If(locReviewCapped, "+", "")',
                 f'{INT("CountRows(colDshAwait)")} & " afventer D-scan · " & '
                 f'{INT("CountRows(Filter(colDshReview, !IsBlank(ReviewedRating)))")} & " indsendt"', "warn",
                 '"SMS-svar med status Kræver kontrol (alle datoer)"'),
    ], "Horizontal", gap=12, wrap=True, FillPortions="0", pad=(2, 2, 2, 2), Height="auto")


def dist_card():
    total = "Sum(colDshDist, n)"
    row = [
        lbl(f"{P}DistK", '"Karakter " & ThisItem.k', "varT.text2", 12, X="0", Y="0", Width="76", Height="28"),
        progress(f"{P}DistBar", f"If({total} = 0, 0, ThisItem.n / {total})", RATING_TONE("ThisItem.k"), 10,
                 X="84", Y="9", Width="Parent.TemplateWidth - 84 - 104"),
        lbl(f"{P}DistN", f'{INT("ThisItem.n")} & "  ·  " & If({total} = 0, "0,0 %", {PCT(f"ThisItem.n / {total}")})',
            "varT.text", 12, X="Parent.TemplateWidth - 100", Y="0", Width="100", Height="28", Align="Align.Right"),
    ]
    return card(f"{P}Dist", "Fordeling af tilfredshedsmålinger", "bars", [
        gallery(f"{P}DistGal", "colDshDist", 36, row, FillPortions="1", ShowScrollbar="false",
                Visible=f"{total} > 0"),
        empty_state(f"{P}DistEmpty", f"locLoaded && {total} = 0", '"Ingen tilfredshedsmålinger"',
                    '"Der er ingen accepterede tilfredshedsmålinger med de valgte filtre."', "bars"),
        lbl(f"{P}DistNote", '"Kategori 5 = 4,5–5,0 · 4 = 3,5–4,49 · 3 = 2,5–3,49 · 2 = 1,5–2,49 · 1 = under 1,5"',
            "varT.muted", 10, Height="16", auto=True),
    ], 300, minw=320)


def trend_card():
    return card(f"{P}Trend", "Kundetilfredshed over tid", "trend", [
        chart_hover(f"{P}Trend", area_chart("colDshDaily"), "colDshDaily",
                    f'If(IsBlank(r), "ingen tilfredshedsmålinger", "snit " & {AVG("r.rs / r.rn")} & " · " & r.rn & " tilfredshedsmålinger")',
                    "CountRows(Filter(colDshDaily, rn > 0)) > 0", filt="rn > 0"),
        empty_state(f"{P}TrendEmpty", "locLoaded && CountRows(Filter(colDshDaily, rn > 0)) = 0",
                    '"Ingen tilfredshedsmålinger i perioden"', '"Dage uden tilfredshedsmålinger vises ikke som 0."', "trend"),
    ], 300, minw=420, FillPortions="2",
        subtitle='"Daglig gennemsnitlig tilfredshed (1–5) · dage uden tilfredshedsmålinger udelades"')


def perf_gallery(name, items, key_col, show_cov=True):
    avg = "If(ThisItem.rn = 0, 0, ThisItem.rs / ThisItem.rn)"
    return gallery(name, items, 54, [
        lbl(name + "Name", f"ThisItem.{key_col}", "varT.text", 13, "FontWeight.Semibold", X="0", Y="4",
            Width="Parent.TemplateWidth - 110", Height="22"),
        lbl(name + "Avg", f'If(ThisItem.rn = 0, "–", {AVG(avg)})', "varT.text", 14, "FontWeight.Semibold",
            X="Parent.TemplateWidth - 104", Y="4", Width="104", Height="22", Align="Align.Right"),
        progress(name + "Bar", f"{avg} / 5", RATING_TONE(avg), 6, X="0", Y="32",
                 Width="Parent.TemplateWidth * 0.45"),
        lbl(name + "Meta",
            f'{INT("ThisItem.rn")} & If(ThisItem.rn = 1, " måling", " målinger")'
            + (f' & If(ThisItem.cp = 0, "", " · " & {PCT("ThisItem.rn / ThisItem.cp")})' if show_cov else ""),
            "varT.muted", 11, X="Parent.TemplateWidth * 0.45 + 8", Y="26", Width="Parent.TemplateWidth * 0.55 - 8",
            Height="20", Align="Align.Right",
            Tooltip=f'{INT("ThisItem.rn")} & " tilfredshedsmålinger"'
            + (f' & If(ThisItem.cp = 0, "", " · " & {PCT("ThisItem.rn / ThisItem.cp")} & " af de bekræftede stop har en tilfredshedsmåling")' if show_cov else "")),
    ], FillPortions="1")


def depot_card():
    return card(f"{P}Dep", "Kundetilfredshed pr. depot", "warehouse", [
        perf_gallery(f"{P}DepGal", "colDshDepot", "dep"),
        empty_state(f"{P}DepEmpty", "locLoaded && CountRows(colDshDepot) = 0", '"Ingen data"',
                    '"Ingen statistik for de valgte filtre."', "warehouse"),
    ], 300, minw=320)


def courier_card():
    return card(f"{P}Cc", "Vognmandsperformance", "truck", [
        perf_gallery(f"{P}CcGal",
                     "FirstN(SortByColumns(AddColumns(Filter(colDshCc, rn > 0), av, rs / rn), av, SortOrder.Descending, rn, SortOrder.Descending), 8)",
                     "ccName"),
        empty_state(f"{P}CcEmpty", "locLoaded && CountRows(Filter(colDshCc, rn > 0)) = 0",
                    '"Ingen målte vognmænd"', '"Ingen vognmænd har tilfredshedsmålinger med de valgte filtre."', "truck"),
    ], 300, minw=320, subtitle='"Top 8 efter gennemsnit · kun vognmænd med tilfredshedsmålinger"')


def volume_card():
    return card(f"{P}Vol", "Svarvolumen over tid", "activity", [
        chart_hover(f"{P}Vol", column_chart("colDshDaily", "rp"), "colDshDaily",
                    'If(IsBlank(r) || r.rp = 0, "ingen accepterede SMS-svar", r.rp & If(r.rp = 1, " accepteret SMS-svar", " accepterede SMS-svar"))',
                    "Sum(colDshDaily, rp) > 0"),
        empty_state(f"{P}VolEmpty", "locLoaded && Sum(colDshDaily, rp) = 0", '"Ingen svar i perioden"',
                    '"Der er ikke registreret accepterede SMS-svar."', "activity"),
    ], 280, minw=420, FillPortions="2", subtitle='"Accepterede SMS-svar pr. leveringsdag"')


def quality_card():
    q = ("SortByColumns(AddColumns(Filter(colDshCc, rn >= varCfg.QualityMinReplies && rs / rn < varCfg.QualityThreshold),"
         " av, rs / rn), av, SortOrder.Ascending)")
    return card(f"{P}Q", "Kvalitetssignaler", "alert", [
        lbl(f"{P}QRule", f'"Mindst " & varCfg.QualityMinReplies & " tilfredshedsmålinger og gennemsnit under " & '
                         f'{AVG("varCfg.QualityThreshold")}', "varT.muted", 11, Height="16", FillPortions="0"),
        gallery(f"{P}QGal", q, 44, [
            icon(f"{P}QGalIco", "alert", "varT.hWarn", 16, X="0", Y="14"),
            lbl(f"{P}QGalName", "ThisItem.ccName", "varT.text", 13, X="26", Y="0", Width="Parent.TemplateWidth - 166",
                Height="44"),
            lbl(f"{P}QGalVal", f'{AVG("ThisItem.av")} & " · " & ThisItem.rn & " målinger"', "varT.warn", 12,
                "FontWeight.Semibold", X="Parent.TemplateWidth - 136", Y="0", Width="136", Height="44",
                Align="Align.Right"),
        ], FillPortions="1"),
        empty_state(f"{P}QEmpty", f"locLoaded && CountRows({q}) = 0", '"Ingen kvalitetssignaler"',
                    '"Ingen vognmænd ligger under tærsklen i perioden."', "check"),
    ], 280, minw=300)


def pending_card():
    """Follow-up list: stops without a final status more than 2 days after the delivery date (from the already
    loaded statistics – no extra server calls). A row opens the courier in Vognmænd."""
    total = "Sum(colDshPend, pn)"
    return card(f"{P}Pend", "Afventer bekræftelse", "clock", [
        gallery(f"{P}PendGal", "colDshPend", 52, [
            lbl(f"{P}PendName", 'ThisItem.ccName & " · " & ' + ROUTE("ThisItem.rt"), "varT.text", 13,
                "FontWeight.Semibold", X="12", Y="6", Width="Parent.TemplateWidth - 140", Height="22", Wrap="false"),
            lbl(f"{P}PendMeta", f'ThisItem.dep & " · ældste " & {DATE("ThisItem.od")} & " (" & '
                                'DateDiff(ThisItem.od, Today(), TimeUnit.Days) & " dage)"',
                "varT.muted", 11, X="12", Y="28", Width="Parent.TemplateWidth - 140", Height="18", Wrap="false"),
            lbl(f"{P}PendN", f'{INT("ThisItem.pn")} & " stop"', "varT.warn", 13, "FontWeight.Semibold",
                X="Parent.TemplateWidth - 124", Y="0", Width="112", Height="52", Align="Align.Right"),
            Ctl(f"{P}PendSep", "Rectangle@2.3.0", {"Fill": "varT.border", "X": "12", "Y": "Parent.TemplateHeight - 1",
                                                   "Width": "Parent.TemplateWidth - 24", "Height": "1"}),
            ghost_overlay(f"{P}PendHit", 'Set(varOpenCourier, Lower(ThisItem.cc)); Navigate(scrCouriers, ScreenTransition.None)',
                          '"Åbn " & ThisItem.ccName & " i Vognmænd"', 10),
        ], FillPortions="1", Visible="CountRows(colDshPend) > 0"),
        empty_state(f"{P}PendEmpty", "locLoaded && CountRows(colDshPend) = 0", '"Ingen ventende stop"',
                    '"Alle stop ældre end 2 dage har en endelig status."', "check"),
    ], 320, subtitle=f'If(CountRows(colDshPend) = 0, "Stop uden endelig status mere end 2 dage efter leveringsdatoen", '
                     f'{INT(total)} & " stop uden endelig status mere end 2 dage efter leveringsdatoen · klik for at åbne vognmanden")')


def two_col(name, a, b, ha, hb, mina, minb):
    # 2 px inner margin so the cards' borders are not clipped at the row edge
    return box(name, [a, b], "Horizontal", gap=16, wrap=True, FillPortions="0", pad=(2, 2, 2, 2),
               # stacked (narrow): the lines share the row height equally (measured in Studio), so each line gets
               # the taller card's height and neither card is cut off
               Height=f"If(Self.Width - 4 < {mina} + {minb} + 16, 2 * Max({ha}, {hb}) + 16 + 4, Max({ha}, {hb}) + 4)")


def freshness():
    return box(f"{P}Fresh", [
        icon(f"{P}FreshIco", "database", "varT.hMuted", 14, AlignInContainer="AlignInContainer.Center"),
        lbl(f"{P}FreshTxt",
            f'If(IsBlank(locStatsChanged), "Ingen statistik indlæst.", "Statistikgrundlag senest ændret: " & '
            f'{DT("locStatsChanged")} & ". Tallene stammer fra den forudberegnede liste Delivery Statistics og kan '
            f'halte efter nyeste behandlede svar (se Kundetilfredshed for live-data).")',
            "varT.muted", 11, FillPortions="1", Height="32", Wrap="true"),
    ], "Horizontal", gap=8, Height="36", FillPortions="0", align="LayoutAlignItems.Center")


def build():
    body = [
        filter_bar(),
        loading_banner(f"{P}Loading", "locBusy", '"Henter data…"'),
        banner(f"{P}Err", "!IsBlank(locError)", '"Data kunne ikke hentes. " & locError', "err", "alertCircle",
               btn(f"{P}ErrRetry", '"Prøv igen"', f"Select({P}BtnLoad)", "secondary", Width="100",
                   AlignInContainer="AlignInContainer.Center")),
        banner(f"{P}Inc", "locIncomplete",
               '"Mindst én uge i perioden ramte grænsen på " & RowLimit & " rækker. Tallene kan være ufuldstændige '
               '– indsnævr perioden eller filtrene."', "warn", "alert"),
        kpis(),
        pending_card(),
        two_col(f"{P}Row1", trend_card(), dist_card(), 300, 300, 420, 320),
        two_col(f"{P}Row2", depot_card(), courier_card(), 300, 300, 320, 320),
        two_col(f"{P}Row3", volume_card(), quality_card(), 280, 280, 420, 300),
        freshness(),
    ]
    extra = [hidden_button(f"{P}BtnApply", APPLY)]
    name, props, children = build_screen(
        "scrDashboard", P, "dash", "Dashboard", '"Henter data…"', body,
        overlays=extra, onvisible=ONVISIBLE, load=LOAD, auto_refresh=True)
    return name, props, children, ONVISIBLE, LOAD, {"BtnApply": APPLY}
