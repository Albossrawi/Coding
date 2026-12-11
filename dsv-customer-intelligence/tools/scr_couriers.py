"""scrCouriers — Vognmænd: courier performance list + dedicated detail view."""
from pa import (box, mbox, lbl, icon, btn, gallery, hidden_button, datepicker, dropdown, wrap_height, Ctl, IMAGE,
                ghost_overlay)
from shell import (chart_hover, FIELD_H, build_screen, kpi_card, card, banner, loading_banner, empty_state, field, progress, icon_tile,
                   badge)
from fx import (ROUTE, INT, AVG, PCT, DATE, DT, RATING, load_stats, area_chart, donut, RATING_TONE, report_request)
from scr_dashboard import two_col

P = "vgn"

ONVISIBLE = """UpdateContext({locActive: true, locShowLeave: false});
If(
    IsBlank(locInit),
    UpdateContext(
        {
            locInit: true,
            locFrom: Date(Year(Today()), Month(Today()), 1),
            locTo: Today(),
            locFDep: "Alle depoter",
            locSort: "Flest stop",
            locBusy: false,
            locLoaded: false,
            locIncomplete: false,
            locError: "",
            locDetailOpen: false,
            locCommentsBusy: false,
            locCommentsLoaded: false,
            locCommentsIncomplete: false,
            locRptBusy: false,
            locDTot: 0,
            locDComp: 0,
            locDPend: 0,
            locDRated: 0,
            locDSum: 0
        }
    )
);
If(
    !locLoaded || IsBlank(locLastRefresh) ||
    DateDiff(locLastRefresh, Now(), TimeUnit.Minutes) >= CacheMinutes,
    Select(%P%BtnLoad),
    // opened from a link (&courier=…) or from the Dashboard's pending list with fresh data: open the detail now
    !IsBlank(varOpenCourier),
    Select(%P%BtnApply)
)"""

LOAD = """If(
    !locBusy,
    UpdateContext({locBusy: true, locError: ""});
    With(
        {wFrom: locFrom, wTo: locTo},
        IfError(
            """ + load_stats("colVgnRaw", "colVgnMeta", "colVgnStats", "wFrom", "wTo", 7).replace("\n", "\n            ") + """;
            UpdateContext(
                {
                    locIncomplete: CountRows(Filter(colVgnMeta, pN >= RowLimit)) > 0,
                    locLoaded: true,
                    locLastRefresh: Now()
                }
            );
            Select(%P%BtnApply),
            UpdateContext({locError: FirstError.Message})
        )
    );
    Select(%P%BtnAlerts);
    UpdateContext({locBusy: false})
)"""

# Quality alert log written by the flow "DSV Quality Alerts": one item (Title "State"), StateJson = {couriers, log}.
# One small read; the log is newest first and capped at 300 events by the flow's script.
LOAD_ALERTS = """With(
    {wJ: Trim(Coalesce(LookUp('DSV Quality Alerts', Title = "State", StateJson), ""))},
    Clear(colVgnAlerts);
    UpdateContext({locAlertsError: false});
    If(
        StartsWith(wJ, "{"),
        IfError(
            Collect(
                colVgnAlerts,
                ForAll(
                    Table(ParseJSON(wJ).log) As e,
                    With(
                        {wD: Text(e.Value.date)},
                        {
                            d: Date(Value(Left(wD, 4)), Value(Mid(wD, 6, 2)), Value(Mid(wD, 9, 2))),
                            cc: Lower(Text(e.Value.code)),
                            name: Text(e.Value.name),
                            ev: Text(e.Value.event),
                            avg: Value(e.Value.average),
                            n: Value(e.Value.rated),
                            mail: Text(e.Value.mail)
                        }
                    )
                )
            ),
            UpdateContext({locAlertsError: true})
        )
    )
)"""

APPLY = """ClearCollect(
    colVgnF,
    Filter(colVgnStats, locFDep = "Alle depoter" || dep = locFDep)
);
ClearCollect(
    colVgnList,
    ForAll(
        GroupBy(colVgnF, ccName, g) As grp,
        {
            ccName: grp.ccName,
            codes: Concat(Distinct(grp.g, cc), Value, ","),
            deps: Concat(Distinct(grp.g, dep), Value, ", "),
            tt: Sum(grp.g, tot),
            cp: Sum(grp.g, comp),
            pd: Sum(grp.g, pend),
            rn: Sum(grp.g, rated),
            rs: Sum(grp.g, rsum)
        }
    )
);
// Active couriers from the mapping list without activity in the period are still listed
ClearCollect(colVgnNames, ShowColumns(colVgnList, ccName));
Collect(
    colVgnList,
    ForAll(
        Filter(colCourierMap, active && !(name in colVgnNames.ccName) &&
            (locFDep = "Alle depoter" || locFDep in depots)),
        {ccName: name, codes: code, deps: depots, tt: 0, cp: 0, pd: 0, rn: 0, rs: 0}
    )
);
// Direct link / Dashboard: open the requested courier (by code or name) once
If(
    !IsBlank(varOpenCourier),
    With(
        {wRow: LookUp(colVgnList, varOpenCourier in Split(Lower(codes), ",") || Lower(ccName) = varOpenCourier)},
        If(
            IsBlank(wRow),
            Notify("Vognmanden '" & varOpenCourier & "' har ingen data i den valgte periode.", NotificationType.Warning),
            UpdateContext(
                {
                    locSelCc: wRow.ccName,
                    locSelCodes: wRow.codes,
                    locSelDeps: wRow.deps,
                    locDetailOpen: true,
                    locCommentsLoaded: false,
                    locCommentsIncomplete: false
                }
            );
            Clear(colVgnComments)
        )
    );
    Set(varOpenCourier, "")
);
If(locDetailOpen, Select(%P%BtnDetail))"""

DETAIL = """// Detail aggregates for the selected courier (local, no server calls)
ClearCollect(colVgnD, Filter(colVgnF, ccName = locSelCc));
ClearCollect(
    colVgnDDaily,
    SortByColumns(
        DropColumns(AddColumns(GroupBy(colVgnD, d, g), rn, Sum(g, rated), rs, Sum(g, rsum), cp, Sum(g, comp)), g),
        d
    )
);
ClearCollect(
    colVgnDRoutes,
    SortByColumns(
        DropColumns(
            AddColumns(GroupBy(colVgnD, dep, rt, g), rn, Sum(g, rated), rs, Sum(g, rsum), cp, Sum(g, comp), tt, Sum(g, tot)),
            g
        ),
        tt,
        SortOrder.Descending
    )
);
ClearCollect(
    colVgnDDist,
    {k: 5, n: Sum(colVgnD, r5)},
    {k: 4, n: Sum(colVgnD, r4)},
    {k: 3, n: Sum(colVgnD, r3)},
    {k: 2, n: Sum(colVgnD, r2)},
    {k: 1, n: Sum(colVgnD, r1)}
);
ClearCollect(
    colVgnDTypes,
    {k: "Levering", n: Sum(Filter(colVgnD, typ = "Delivery"), tot)},
    {k: "Afhentning", n: Sum(Filter(colVgnD, typ = "Pickup"), tot)},
    {k: "Ombytning", n: Sum(Filter(colVgnD, typ = "Exchange"), tot)},
    {k: "Ukendt", n: Sum(Filter(colVgnD, typ <> "Delivery" && typ <> "Pickup" && typ <> "Exchange"), tot)}
);
UpdateContext(
    {
        locDTot: Sum(colVgnD, tot),
        locDComp: Sum(colVgnD, comp),
        locDPend: Sum(colVgnD, pend),
        locDRated: Sum(colVgnD, rated),
        locDSum: Sum(colVgnD, rsum)
    }
)"""

OPEN_DETAIL = """UpdateContext(
    {
        locSelCc: ThisItem.ccName,
        locSelCodes: ThisItem.codes,
        locSelDeps: ThisItem.deps,
        locDetailOpen: true,
        locCommentsLoaded: false,
        locCommentsIncomplete: false
    }
);
Clear(colVgnComments);
Select(%P%BtnDetail)"""

LOAD_COMMENTS = """// On-demand: accepted responses for the selected courier, read from Master Deliveries per day and per courier code
If(
    !locCommentsBusy,
    UpdateContext({locCommentsBusy: true});
    IfError(
        // Weekly partitions per courier code (only rows with a reply are read); built as one table so the
        // queries may run in parallel
        ClearCollect(
            colVgnCmRaw,
            Ungroup(
                ForAll(
                    Split(locSelCodes, ",") As cc1,
                    Ungroup(
                        ForAll(
                            Sequence(RoundUp((DateDiff(locFrom, locTo, TimeUnit.Days) + 1) / 7, 0), 0) As part,
                            With(
                                {pA: DateAdd(locFrom, part.Value * 7, TimeUnit.Days), pB: DateAdd(locFrom, part.Value * 7 + 7, TimeUnit.Days)},
                                AddColumns(
                                    ShowColumns(
                                        Filter(
                                            'Master Deliveries',
                                            DeliveryDate >= pA && DeliveryDate < pB && DeliveryDate <= locTo &&
                                            SurveyStatus.Value = "Received" && CourierCompany = cc1.Value
                                        ),
                                        ID, ShipmentID, DeliveryDate, Depot, RouteNumber, DeliveryStatus, SurveyRating, SurveyComment, SurveyResponseDate
                                    ),
                                    pIdx, cc1.Value & "|" & part.Value
                                )
                            )
                        ),
                        Value
                    )
                ),
                Value
            )
        );
        ClearCollect(
            colVgnComments,
            SortByColumns(
                ForAll(
                    Filter(
                        colVgnCmRaw,
                        (DeliveryStatus.Value = "Done" || DeliveryStatus.Value = "Delivered") &&
                        (locFDep = "Alle depoter" || Depot.Value = locFDep)
                    ),
                    {
                        id: ID,
                        ship: ShipmentID,
                        d: DeliveryDate,
                        dep: Depot.Value,
                        rt: With({wRk: Coalesce(Trim(Title), "")}, Trim(If(Coalesce(Find(" - ", wRk), 0) > 0, Left(wRk, Find(" - ", wRk) - 1), wRk))),
                        rating: If(!IsBlank(SurveyRating) && SurveyRating >= 1 && SurveyRating <= 5, SurveyRating, Blank()),
                        comment: Coalesce(Trim(SurveyComment), ""),
                        respAt: SurveyResponseDate
                    }
                ),
                respAt,
                SortOrder.Descending
            )
        );
        UpdateContext(
            {
                locCommentsIncomplete: CountRows(Filter(AddColumns(GroupBy(colVgnCmRaw, pIdx, pRows), pN, CountRows(pRows)), pN >= RowLimit)) > 0,
                locCommentsLoaded: true
            }
        ),
        Notify("Kundekommentarer kunne ikke hentes: " & FirstError.Message, NotificationType.Error)
    );
    UpdateContext({locCommentsBusy: false})
)"""

ANVEND = """With(
    {nFrom: %P%DpFrom.SelectedDate, nTo: %P%DpTo.SelectedDate},
    If(
        IsBlank(nFrom) || IsBlank(nTo) || nFrom > nTo,
        Notify("Vælg en gyldig periode: startdato skal ligge før eller på slutdato.", NotificationType.Warning),
        DateDiff(nFrom, nTo, TimeUnit.Days) > 400,
        Notify("Perioden må højst være 400 dage.", NotificationType.Warning),
        UpdateContext({locFDep: %P%DdDep.Selected.Value, locCommentsLoaded: false});
        Clear(colVgnComments);
        If(
            nFrom <> locFrom || nTo <> locTo,
            UpdateContext({locFrom: nFrom, locTo: nTo});
            Select(%P%BtnLoad),
            Select(%P%BtnApply)
        )
    )
)"""

LIST_ITEMS = """With(
    {wl: AddColumns(colVgnList, av, If(rn = 0, -1, rs / rn))},
    Switch(
        locSort,
        "Flest stop", SortByColumns(wl, tt, SortOrder.Descending),
        "Højeste gennemsnit", SortByColumns(wl, av, SortOrder.Descending),
        "Laveste gennemsnit", SortByColumns(Filter(wl, rn > 0), av, SortOrder.Ascending),
        "Flest målinger", SortByColumns(wl, rn, SortOrder.Descending),
        SortByColumns(wl, ccName)
    )
)"""

STATUS_TEXT = ("If(ThisItem.rn = 0, \"Ingen målinger\", ThisItem.rn < varCfg.QualityMinReplies, \"For få svar\", "
               "ThisItem.rs / ThisItem.rn < varCfg.QualityThreshold, \"Kvalitetssignal\", "
               "ThisItem.rs / ThisItem.rn > varCfg.BonusThreshold, \"Stærk\", \"Stabil\")")
STATUS_COLOR = ("If(ThisItem.rn = 0 || ThisItem.rn < varCfg.QualityMinReplies, varT.muted, "
                "ThisItem.rs / ThisItem.rn < varCfg.QualityThreshold, varT.warn, "
                "ThisItem.rs / ThisItem.rn > varCfg.BonusThreshold, varT.ok, varT.accent)")
STATUS_SOFT = ("If(ThisItem.rn = 0 || ThisItem.rn < varCfg.QualityMinReplies, varT.card2, "
               "ThisItem.rs / ThisItem.rn < varCfg.QualityThreshold, varT.warnSoft, "
               "ThisItem.rs / ThisItem.rn > varCfg.BonusThreshold, varT.okSoft, varT.accentSoft)")

def TYPE_HEX(k):
    return (f'Switch({k}, "Levering", varT.hAccent, "Afhentning", varT.hOk, "Ombytning", varT.hViolet, varT.hMuted)')


# (header, start, width, align)
LCOLS = [("Vognmand", 0.00, 0.25, "Left"), ("Stop", 0.25, 0.09, "Right"), ("Gennemført", 0.34, 0.11, "Right"),
         ("Afventer", 0.45, 0.09, "Right"), ("Målinger", 0.54, 0.10, "Right"), ("Snit", 0.64, 0.08, "Right"),
         ("Dækning", 0.74, 0.13, "Left"), ("Status", 0.88, 0.12, "Center")]


def filter_bar():
    return box(f"{P}Filters", [
        field(f"{P}FFrom", "Fra dato", datepicker(f"{P}DpFrom", "locFrom"), 140),
        field(f"{P}FTo", "Til dato", datepicker(f"{P}DpTo", "locTo"), 140),
        field(f"{P}FDep", "Depot", dropdown(f"{P}DdDep", "DepotOptions", "locFDep"), 140),
        field(f"{P}FSort", "Sortering", dropdown(
            f"{P}DdSort", '["Flest stop", "Højeste gennemsnit", "Laveste gennemsnit", "Flest målinger", "Navn"]',
            "locSort", OnChange=f"UpdateContext({{locSort: {P}DdSort.Selected.Value}})"), 160),
        box(f"{P}FBtns", [
            btn(f"{P}BtnAnvend", '"Anvend"', ANVEND, "primary", FillPortions="1",
                DisplayMode="If(locBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
        ], "Horizontal", gap=8, Height=str(FIELD_H), align="LayoutAlignItems.End", pad=(2, 2, 2, 2), Width="120", FillPortions="0", LayoutMinWidth="120"),
    ], "Horizontal", gap=12, wrap=True, pad=(14, 16, 14, 16), fill="varT.cardA", radius=16, border="varT.border",
        FillPortions="0", Height="auto",
        Visible="!locDetailOpen")


def list_card():
    wide = "Parent.TemplateWidth >= 820"
    hdr = [lbl(f"{P}LstH{i}", f'"{h}"', "varT.muted", 11, "FontWeight.Semibold",
               X=f"16 + (Parent.Width - 32) * {s}", Y="0", Width=f"(Parent.Width - 32) * {w}", Height="32",
               Align=f"Align.{a}") for i, (h, s, w, a) in enumerate(LCOLS)]
    tw = "(Parent.TemplateWidth - 24)"

    def X(s):
        return f"12 + {tw} * {s}"

    def W(w):
        return f"{tw} * {w} - 8"

    avg = "If(ThisItem.rn = 0, 0, ThisItem.rs / ThisItem.rn)"
    cov = "If(ThisItem.cp = 0, 0, ThisItem.rn / ThisItem.cp)"
    cells = [
        icon_tile(f"{P}LstTile", "truck", X="12", Y="10", size=32, isize=16, Visible=wide),
        lbl(f"{P}LstName", "ThisItem.ccName", "varT.text", 13, "FontWeight.Semibold", X="54", Y="7",
            Width=f"{W(0.25)} - 44", Height="20"),
        lbl(f"{P}LstDeps", 'If(IsBlank(ThisItem.deps), "–", ThisItem.deps)', "varT.muted", 11, X="54", Y="27",
            Width=f"{W(0.25)} - 44", Height="18"),
        lbl(f"{P}LstTt", INT("ThisItem.tt"), "varT.text", 13, X=X(0.25), Y="0", Width=W(0.09), Height="52",
            Align="Align.Right", Visible=wide),
        lbl(f"{P}LstCp", INT("ThisItem.cp"), "varT.text", 13, X=X(0.34), Y="0", Width=W(0.11), Height="52",
            Align="Align.Right", Visible=wide),
        lbl(f"{P}LstPd", INT("ThisItem.pd"), "If(ThisItem.pd > 0, varT.warn, varT.text2)", 13, X=X(0.45), Y="0",
            Width=W(0.09), Height="52", Align="Align.Right", Visible=wide),
        lbl(f"{P}LstRn", INT("ThisItem.rn"), "varT.text", 13, X=X(0.54), Y="0", Width=W(0.10), Height="52",
            Align="Align.Right", Visible=wide),
        lbl(f"{P}LstAv", f'If(ThisItem.rn = 0, "–", {AVG(avg)})', "varT.text", 14, "FontWeight.Semibold",
            X=X(0.64), Y="0", Width=W(0.08), Height="52", Align="Align.Right", Visible=wide),
        progress(f"{P}LstCov", cov, "varT.info", 6, X=X(0.74), Y="23", Width=f"{W(0.13)} - 44", Visible=wide),
        lbl(f"{P}LstCovT", f'If(ThisItem.cp = 0, "–", {PCT(cov)})', "varT.text2", 11,
            X=f"{X(0.74)} + {W(0.13)} - 40", Y="0", Width="48", Height="52", Align="Align.Right", Visible=wide),
        badge(f"{P}LstSt", STATUS_TEXT, STATUS_COLOR, STATUS_SOFT, width_expr=f"Min({W(0.12)}, 120)",
              X=f"{X(0.88)} + ({W(0.12)} - Self.Width) / 2", Y="14", Visible=wide),
        # Narrow layout (phone / small tablet)
        lbl(f"{P}LstNar", f'{INT("ThisItem.tt")} & " stop · " & {INT("ThisItem.rn")} & " målinger · snit " & '
                          f'If(ThisItem.rn = 0, "–", {AVG(avg)})', "varT.text2", 11, X="54", Y="44",
            Width="Parent.TemplateWidth - 68", Height="18", Visible=f"!({wide})"),
        Ctl(f"{P}LstSep", "Rectangle@2.3.0", {"Fill": "varT.border", "X": "12", "Y": "Parent.TemplateHeight - 1",
                                              "Width": "Parent.TemplateWidth - 24", "Height": "1"}),
        ghost_overlay(f"{P}LstHit", OPEN_DETAIL, '"Åbn " & ThisItem.ccName', 10, X="4", Y="2",
                      Width="Parent.TemplateWidth - 8", Height="Parent.TemplateHeight - 4"),
    ]
    return card(f"{P}Lst", "Vognmænd", "truck", [
        lbl(f"{P}LstScope", f'{INT("CountRows(colVgnList)")} & " vognmænd · " & Text(locFrom, "[$-en-US]dd/mm/yyyy") & '
                            '" – " & Text(locTo, "[$-en-US]dd/mm/yyyy") & " · klik for detaljer"', "varT.muted", 11,
            Height="16", FillPortions="0"),
        mbox(f"{P}LstHead", hdr, fill="varT.card2", radius=10, Height="32", FillPortions="0",
             Visible=f"{P}LstGal.Width >= 820"),
        gallery(f"{P}LstGal", LIST_ITEMS, "If(Self.Width >= 820, 52, 66)", cells, FillPortions="1"),
        empty_state(f"{P}LstEmpty", "locLoaded && CountRows(colVgnList) = 0", '"Ingen vognmænd"',
                    '"Der er ingen statistik eller aktive vognmænd for de valgte filtre."', "truck"),
    ], "Max(320, Min(760, 150 + CountRows(colVgnList) * 54))", Visible="!locDetailOpen")


# ----------------------------------------------------------------------------- detail view
def detail_header():
    month_start = "Date(Year(locTo), Month(locTo), 1)"
    req = report_request('"Courier"', '""', "locSelCodes", "locFDep", month_start,
                         '"Vognmandsrapport anmodet fra Vognmænd af " & varUserName')
    return box(f"{P}DHead", [
        mbox(f"{P}DBack", [
            icon(f"{P}DBackIco", "chevronLeft", "varT.hText2", 18, X="9", Y="9"),
            ghost_overlay(f"{P}DBackHit", "UpdateContext({locDetailOpen: false})", '"Tilbage til oversigten"', 10),
        ], fill="varT.card2", radius=10, border="varT.border", Width="36", Height="36",
            AlignInContainer="AlignInContainer.Center"),
        icon_tile(f"{P}DTile", "truck", AlignInContainer="AlignInContainer.Center", Width="44", Height="44"),
        box(f"{P}DTitles", [
            lbl(f"{P}DTitle", "locSelCc", "varT.text", 20, "FontWeight.Semibold", Height="30"),
            lbl(f"{P}DSub", '"Depoter: " & Coalesce(locSelDeps, "–") & "  ·  Koder: " & locSelCodes & "  ·  " & '
                            'Text(locFrom, "[$-en-US]dd/mm/yyyy") & " – " & Text(locTo, "[$-en-US]dd/mm/yyyy")',
                "varT.muted", 11, Height="18"),
        ], gap=0, FillPortions="1", justify="LayoutJustifyContent.Center", LayoutMinWidth="200"),
        btn(f"{P}DPdf", 'If(locRptBusy, "Opretter…", "Opret PDF")', req, "primary", Width="140",
            AlignInContainer="AlignInContainer.Center",
            DisplayMode="If(locRptBusy || IsBlank(locSelCodes), DisplayMode.Disabled, DisplayMode.Edit)",
            Tooltip='"Anmod om en månedlig vognmandsrapport for " & Text(locTo, "mmmm yyyy", "da-DK") & ". Rapporten sendes ikke automatisk."'),
    ], "Horizontal", gap=12, pad=(14, 16, 14, 16), fill="varT.cardA", radius=16, border="varT.border",
        Height="76", FillPortions="0", align="LayoutAlignItems.Center", Visible="locDetailOpen")


def detail_kpis():
    return box(f"{P}DKpis", [
        kpi_card(f"{P}DK1", "package", "Stop i alt", INT("locDTot"), '"Leveringer, afhentninger og ombytninger"', "info"),
        kpi_card(f"{P}DK2", "check", "Gennemførte stop", INT("locDComp"),
                 f'If(Coalesce(locDTot, 0) = 0, "–", {PCT("locDComp / locDTot")} & " af alle stop")', "ok"),
        kpi_card(f"{P}DK3", "clock", "Afventer bekræftelse", INT("locDPend"),
                 '"Ikke bekræftet af D-scan endnu"', "warn"),
        kpi_card(f"{P}DK4", "star", "Gennemsnit",
                 f'If(Coalesce(locDRated, 0) = 0, "–", {AVG("locDSum / locDRated")} & " / 5")',
                 f'{INT("locDRated")} & " gyldige tilfredshedsmålinger"', "accent"),
        kpi_card(f"{P}DK5", "target", "Måledækning", f'If(Coalesce(locDComp, 0) = 0, "–", {PCT("locDRated / locDComp")})',
                 '"Tilfredshedsmålinger pr. bekræftet stop"', "info"),
    ], "Horizontal", gap=12, wrap=True, FillPortions="0", pad=(2, 2, 2, 2), Height="auto", Visible="locDetailOpen")


def types_card():
    legend = gallery(f"{P}DTypGal", "colVgnDTypes", 30, [
        Ctl(f"{P}DTypDot", IMAGE, {
            "Image": ("\"data:image/svg+xml;utf8,\" & EncodeUrl(\"<svg xmlns='http://www.w3.org/2000/svg' width='10' "
                      "height='10' viewBox='0 0 10 10'><rect width='10' height='10' rx='3' fill='\" & " + TYPE_HEX("ThisItem.k") + " & \"'/></svg>\")"),
            "ImagePosition": "ImagePosition.Fit", "X": "0", "Y": "10", "Width": "10", "Height": "10"}),
        lbl(f"{P}DTypK", "ThisItem.k", "varT.text2", 12, X="18", Y="0", Width="Parent.TemplateWidth - 90", Height="30"),
        lbl(f"{P}DTypN", INT("ThisItem.n"), "varT.text", 12, "FontWeight.Semibold", X="Parent.TemplateWidth - 70", Y="0",
            Width="70", Height="30", Align="Align.Right"),
    ], FillPortions="1", ShowScrollbar="false")
    return card(f"{P}DTyp", "Stop pr. leveringstype", "pie", [
        box(f"{P}DTypRow", [
            Ctl(f"{P}DTypDonut", IMAGE, {"Image": donut("ForAll(colVgnDTypes, {v: n, c: " + TYPE_HEX("k") + "})"),
                                         "ImagePosition": "ImagePosition.Fit", "Width": "150", "FillPortions": "0"}),
            legend,
        ], "Horizontal", gap=16, FillPortions="1", align="LayoutAlignItems.Center"),
    ], 240, minw=320)


def dist_card():
    total = "Sum(colVgnDDist, n)"
    return card(f"{P}DDist", "Fordeling af tilfredshedsmålinger", "bars", [
        gallery(f"{P}DDistGal", "colVgnDDist", 32, [
            lbl(f"{P}DDistK", '"Karakter " & ThisItem.k', "varT.text2", 12, X="0", Y="0", Width="76", Height="28"),
            progress(f"{P}DDistBar", f"If({total} = 0, 0, ThisItem.n / {total})", RATING_TONE("ThisItem.k"), 10,
                     X="84", Y="9", Width="Parent.TemplateWidth - 84 - 70"),
            lbl(f"{P}DDistN", INT("ThisItem.n"), "varT.text", 12, X="Parent.TemplateWidth - 66", Y="0", Width="66",
                Height="28", Align="Align.Right"),
        ], FillPortions="1", ShowScrollbar="false", Visible=f"{total} > 0"),
        empty_state(f"{P}DDistEmpty", f"{total} = 0", '"Ingen tilfredshedsmålinger"', '"Vognmanden har ingen tilfredshedsmålinger i perioden."',
                    "bars"),
    ], 240, minw=320)


def daily_card():
    return card(f"{P}DDay", "Daglig tilfredshed", "trend", [
        chart_hover(f"{P}DDay", area_chart("colVgnDDaily"), "colVgnDDaily",
                    f'If(IsBlank(r), "ingen tilfredshedsmålinger", "snit " & {AVG("r.rs / r.rn")} & " · " & r.rn & " tilfredshedsmålinger")',
                    "CountRows(Filter(colVgnDDaily, rn > 0)) > 0", filt="rn > 0"),
        empty_state(f"{P}DDayEmpty", "CountRows(Filter(colVgnDDaily, rn > 0)) = 0", '"Ingen tilfredshedsmålinger"',
                    '"Dage uden tilfredshedsmålinger vises ikke som 0."', "trend"),
    ], 280, minw=420, FillPortions="2", subtitle='"Kilde: Delivery Statistics"')


def routes_card():
    avg = "If(ThisItem.rn = 0, 0, ThisItem.rs / ThisItem.rn)"
    return card(f"{P}DRt", "Ruteperformance", "route", [
        gallery(f"{P}DRtGal", "colVgnDRoutes", 52, [
            lbl(f"{P}DRtName", ROUTE("ThisItem.rt") + ' & " · " & ThisItem.dep',
                "varT.text", 13, "FontWeight.Semibold", X="0", Y="4", Width="Parent.TemplateWidth - 100", Height="22"),
            lbl(f"{P}DRtAvg", f'If(ThisItem.rn = 0, "–", {AVG(avg)})', "varT.text", 13, "FontWeight.Semibold",
                X="Parent.TemplateWidth - 96", Y="4", Width="96", Height="22", Align="Align.Right"),
            progress(f"{P}DRtBar", f"{avg} / 5", RATING_TONE(avg), 6, X="0", Y="32", Width="Parent.TemplateWidth * 0.5"),
            lbl(f"{P}DRtMeta", f'{INT("ThisItem.tt")} & " stop · " & {INT("ThisItem.rn")} & " målinger"', "varT.muted", 11,
                X="Parent.TemplateWidth * 0.5 + 8", Y="26", Width="Parent.TemplateWidth * 0.5 - 8", Height="20",
                Align="Align.Right",
                Tooltip=f'{INT("ThisItem.tt")} & " stop · " & {INT("ThisItem.cp")} & " gennemførte · " & '
                        f'{INT("ThisItem.rn")} & " tilfredshedsmålinger"'),
        ], FillPortions="1"),
        empty_state(f"{P}DRtEmpty", "CountRows(colVgnDRoutes) = 0", '"Ingen ruter"', '"Ingen ruter i perioden."', "route"),
    ], 280, minw=320)


def bonus_card():
    items = ("SortByColumns(Filter(colVgnDRoutes, !IsBlank(rt)), rn, SortOrder.Descending)")
    return card(f"{P}DBon", "Bonusforløb (foreløbigt)", "award", [
        lbl(f"{P}DBonNote",
            '"Rutegrupper i den valgte periode mod de globale regler: mindst " & varCfg.BonusMinReplies & '
            '" tilfredshedsmålinger og snit over " & Text(varCfg.BonusThreshold, "[$-en-US]0.00", "da-DK") & '
            '". Ruter er ikke køretøjer – se Bonusoversigt for månedsregler. Ikke en godkendt udbetaling."',
            "varT.muted", 11, Height="32", FillPortions="0", Wrap="true"),
        gallery(f"{P}DBonGal", items, 44, [
            lbl(f"{P}DBonRt", ROUTE("ThisItem.rt") + ' & " · " & ThisItem.dep', "varT.text", 12, X="0", Y="0", Wrap="false",
                Width="220", Height="44"),
            progress(f"{P}DBonBar", "ThisItem.rn / varCfg.BonusMinReplies",
                     "If(ThisItem.rn >= varCfg.BonusMinReplies && ThisItem.rs / ThisItem.rn > varCfg.BonusThreshold, varT.ok, varT.accent)",
                     8, X="226", Y="18", Width="Parent.TemplateWidth - 226 - 130"),
            lbl(f"{P}DBonVal", 'ThisItem.rn & " / " & varCfg.BonusMinReplies & " målinger"', "varT.text2", 11,
                X="Parent.TemplateWidth - 124", Y="0", Width="124", Height="44", Align="Align.Right"),
        ], FillPortions="1"),
    ], 280, minw=320)


# ----------------------------------------------------------------------------- quality alert log
ALERT_ITEMS = 'FirstN(If(locDetailOpen, Filter(colVgnAlerts, cc in Split(Lower(locSelCodes), ",")), colVgnAlerts), 100)'
ACOLS = [("Dato", 0.00, 0.13, "Left"), ("Vognmand", 0.13, 0.25, "Left"), ("Hændelse", 0.38, 0.17, "Left"),
         ("Gennemsnit", 0.55, 0.12, "Right"), ("Målinger", 0.67, 0.11, "Right"), ("E-mail", 0.80, 0.20, "Left")]
EV_TEXT = 'Switch(ThisItem.ev, "New", "Ny advarsel", "Reminder", "Påmindelse", "Relapse", "Tilbagefald", "Recovery", "Genoprettet", ThisItem.ev)'
EV_COLOR = 'Switch(ThisItem.ev, "Recovery", varT.ok, "Reminder", varT.warn, varT.err)'
EV_SOFT = 'Switch(ThisItem.ev, "Recovery", varT.okSoft, "Reminder", varT.warnSoft, varT.errSoft)'
MAIL_TEXT = ('Switch(ThisItem.mail, "Vognmand", "Sendt til vognmanden", "DSV", "Sendt til DSV (ingen adresse)", '
             '"Test", "Test – kun til testmodtager", "Ingen e-mail (gentagelsesspærre)")')


def alerts_card():
    wide = "Parent.TemplateWidth >= 640"
    hdr = [lbl(f"{P}AlH{i}", f'"{h}"', "varT.muted", 11, "FontWeight.Semibold",
               X=f"16 + (Parent.Width - 32) * {s}", Y="0", Width=f"(Parent.Width - 32) * {w}", Height="32",
               Align=f"Align.{a}") for i, (h, s, w, a) in enumerate(ACOLS)]
    tw = "(Parent.TemplateWidth - 24)"

    def X(s):
        return f"12 + {tw} * {s}"

    def W(w):
        return f"{tw} * {w} - 8"

    cells = [
        lbl(f"{P}AlD", DATE("ThisItem.d"), "varT.text", 12, X=X(0), Y="0", Width=W(0.13), Height="44", Visible=wide),
        lbl(f"{P}AlN", "ThisItem.name", "varT.text", 12, "FontWeight.Semibold", X=X(0.13), Y="0", Width=W(0.25),
            Height="44", Visible=wide),
        badge(f"{P}AlEv", EV_TEXT, EV_COLOR, EV_SOFT, X=X(0.38), Y="10", Visible=wide),
        lbl(f"{P}AlAvg", AVG("ThisItem.avg"), "varT.text", 12, X=X(0.55), Y="0", Width=W(0.12), Height="44",
            Align="Align.Right", Visible=wide),
        lbl(f"{P}AlCnt", INT("ThisItem.n"), "varT.text", 12, X=X(0.67), Y="0", Width=W(0.11), Height="44",
            Align="Align.Right", Visible=wide),
        lbl(f"{P}AlMail", MAIL_TEXT, 'If(IsBlank(ThisItem.mail), varT.muted, varT.text2)', 11, X=X(0.80), Y="0",
            Width=W(0.20), Height="44", Visible=wide),
        lbl(f"{P}AlNarT", f'ThisItem.name & " · " & {EV_TEXT}', "varT.text", 12, "FontWeight.Semibold", X="12", Y="6",
            Width="Parent.TemplateWidth - 24", Height="20", Visible=f"!({wide})"),
        lbl(f"{P}AlNarM", f'{DATE("ThisItem.d")} & " · snit " & {AVG("ThisItem.avg")} & " · " & {INT("ThisItem.n")} & '
                          f'" målinger · " & {MAIL_TEXT}', "varT.muted", 11, X="12", Y="28",
            Width="Parent.TemplateWidth - 24", Height="18", Visible=f"!({wide})"),
        Ctl(f"{P}AlSep", "Rectangle@2.3.0", {"Fill": "varT.border", "X": "12", "Y": "Parent.TemplateHeight - 1",
                                             "Width": "Parent.TemplateWidth - 24", "Height": "1"}),
    ]
    n = f"CountRows({ALERT_ITEMS})"
    return card(f"{P}Al", "Kvalitetsadvarsler", "alert", [
        lbl(f"{P}AlScope", 'If(locDetailOpen, "Advarsler for " & locSelCc, "Alle vognmænd") & '
                           '" · sendt af flowet DSV Quality Alerts · nyeste først"', "varT.muted", 11,
            Height="16", FillPortions="0"),
        banner(f"{P}AlErr", "locAlertsError", '"Advarselsloggen kunne ikke læses (DSV Quality Alerts → StateJson)."',
               "warn", "alert"),
        mbox(f"{P}AlHead", hdr, fill="varT.card2", radius=10, Height="32", FillPortions="0",
             Visible=f"{P}AlGal.Width >= 640 && {n} > 0"),
        gallery(f"{P}AlGal", ALERT_ITEMS, "If(Self.Width >= 640, 44, 54)", cells, FillPortions="1",
                Visible=f"{n} > 0"),
        empty_state(f"{P}AlEmpty", f"{n} = 0", '"Ingen advarsler"',
                    'If(locDetailOpen, "Der er ikke sendt kvalitetsadvarsler til denne vognmand.", '
                    '"Der er endnu ikke sendt kvalitetsadvarsler.")', "alert"),
    ], f"If({n} = 0, 230, Min(560, 150 + {n} * 54))")


def comments_card():
    return card(f"{P}DCm", "Kundefeedback", "message", [
        box(f"{P}DCmTools", [
            lbl(f"{P}DCmInfo",
                'If(locCommentsLoaded, CountRows(colVgnComments) & " accepterede svar hentet direkte fra Master Deliveries.", '
                '"Kommentarer hentes først, når du beder om det, for at holde siden hurtig.")',
                "varT.text2", 12, FillPortions="1", Height="36", Wrap="true"),
            btn(f"{P}DCmBtn", 'If(locCommentsBusy, "Henter…", locCommentsLoaded, "Hent igen", "Hent kundekommentarer")',
                LOAD_COMMENTS, "secondary", Width="190",
                DisplayMode="If(locCommentsBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
        ], "Horizontal", gap=12, Height="36", FillPortions="0", align="LayoutAlignItems.Center"),
        loading_banner(f"{P}DCmLoading", "locCommentsBusy", '"Henter kundekommentarer…"'),
        banner(f"{P}DCmInc", "locCommentsIncomplete", '"Mindst én dag ramte rækkegrænsen – listen kan være ufuldstændig."',
               "warn", "alert"),
        gallery(f"{P}DCmGal", "colVgnComments", 64, [
            mbox(f"{P}DCmRate", [
                lbl(f"{P}DCmRateT", RATING("ThisItem.rating"), 'If(IsBlank(ThisItem.rating), varT.muted, varT.text)', 14,
                    "FontWeight.Semibold", Align="Align.Center", X="0", Y="0", Width="Parent.Width", Height="Parent.Height"),
            ], fill="varT.accentSoft", radius=10, X="0", Y="10", Width="44", Height="44"),
            lbl(f"{P}DCmTxt", 'If(IsBlank(ThisItem.comment), "Ingen kommentar", ThisItem.comment)',
                'If(IsBlank(ThisItem.comment), varT.muted, varT.text)', 12, X="56", Y="6",
                Width="Parent.TemplateWidth - 56", Height="34", Wrap="true", VerticalAlign="VerticalAlign.Top"),
            lbl(f"{P}DCmMeta", f'ThisItem.ship & " · " & {DATE("ThisItem.d")} & " · " & ThisItem.dep & " · " & ' + ROUTE("ThisItem.rt") + '',
                "varT.muted", 11, X="56", Y="40", Width="Parent.TemplateWidth - 56", Height="18"),
        ], FillPortions="1", Visible="locCommentsLoaded"),
        empty_state(f"{P}DCmEmpty", "locCommentsLoaded && CountRows(colVgnComments) = 0", '"Ingen svar"',
                    '"Ingen accepterede svar for vognmanden i perioden."', "inbox"),
    ], "If(locCommentsLoaded, 460, 150)")


def build():
    body = [
        filter_bar(),
        loading_banner(f"{P}Loading", "locBusy", '"Henter vognmandsstatistik…"'),
        banner(f"{P}Err", "!IsBlank(locError)", '"Data kunne ikke hentes. " & locError', "err", "alertCircle",
               btn(f"{P}ErrRetry", '"Prøv igen"', f"Select({P}BtnLoad)", "secondary", Width="100",
                   AlignInContainer="AlignInContainer.Center")),
        banner(f"{P}Inc", "locIncomplete",
               '"Mindst én uge ramte grænsen på " & RowLimit & " rækker. Tallene kan være ufuldstændige."', "warn", "alert"),
        list_card(),
        detail_header(),
        banner(f"{P}DQ", "locDetailOpen && locDRated >= varCfg.QualityMinReplies && locDSum / locDRated < varCfg.QualityThreshold",
               '"Kvalitetssignal: gennemsnittet ligger under " & Text(varCfg.QualityThreshold, "[$-en-US]0.00", "da-DK") & '
               '" med mindst " & varCfg.QualityMinReplies & " tilfredshedsmålinger i perioden."', "warn", "alert"),
        detail_kpis(),
        # 2 px inner margins keep the cards' borders visible
        box(f"{P}DRow1", [types_card(), dist_card()], "Horizontal", gap=16, wrap=True, FillPortions="0",
            pad=(2, 2, 2, 2), Height="If(Self.Width - 4 < 656, 500, 244)", Visible="locDetailOpen"),
        box(f"{P}DRow2", [daily_card(), routes_card()], "Horizontal", gap=16, wrap=True, FillPortions="0",
            pad=(2, 2, 2, 2), Height="If(Self.Width - 4 < 756, 580, 284)", Visible="locDetailOpen"),
        box(f"{P}DRow3", [bonus_card()], FillPortions="0", pad=(2, 2, 2, 2), Height="284", Visible="locDetailOpen"),
        box(f"{P}DRow4", [comments_card()], FillPortions="0", pad=(2, 2, 2, 2),
            Height="If(locCommentsLoaded, 464, 154)", Visible="locDetailOpen"),
        box(f"{P}AlRow", [alerts_card()], FillPortions="0", pad=(2, 2, 2, 2), Height=f"{P}Al.Height + 4"),
    ]
    name, props, children = build_screen(
        "scrCouriers", P, "cc", "Vognmænd", '"Henter vognmandsstatistik…"', body,
        overlays=[hidden_button(f"{P}BtnApply", APPLY), hidden_button(f"{P}BtnDetail", DETAIL),
                  hidden_button(f"{P}BtnAlerts", LOAD_ALERTS)],
        onvisible=ONVISIBLE, load=LOAD)
    return name, props, children, ONVISIBLE, LOAD, {"BtnApply": APPLY, "BtnDetail": DETAIL, "BtnAlerts": LOAD_ALERTS,
                                                    "DCmBtn (load comments)": LOAD_COMMENTS}
