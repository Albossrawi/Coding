"""scrReports — Kunderapporter: on-demand PDF report requests, preview and history."""
from pa import (box, mbox, lbl, icon, btn, gallery, hidden_button, dropdown, wrap_height, Ctl, ghost_overlay, TIMER)
from shell import (build_screen, kpi_card, card, banner, loading_banner, empty_state, field, progress, icon_tile,
                   badge)
from fx import INT, AVG, PCT, DATE, DT, load_stats, report_request, RATING_TONE

P = "rpt"

ONVISIBLE = """UpdateContext({locActive: true, locShowLeave: false});
If(
    IsBlank(locInit),
    UpdateContext(
        {
            locInit: true,
            locKind: "Customer",
            locMonthLabel: Index(MonthOptions, 2).Value,
            locMonthKey: Index(MonthOptions, 2).key,
            locMonthStart: Index(MonthOptions, 2).start,
            locSender: "",
            locRptCc: "",
            locRptDep: "Alle depoter",
            locBusy: false,
            locLoaded: false,
            locIncomplete: false,
            locError: "",
            locRptBusy: false,
            locSendersBusy: false,
            locSendersKey: "",
            locSendersIncomplete: false,
            locPrevBusy: false,
            locPrevReady: false,
            locPrevIncomplete: false,
            locPending: false
        }
    )
);
If(
    !locLoaded || IsBlank(locLastRefresh) ||
    DateDiff(locLastRefresh, Now(), TimeUnit.Minutes) >= varCfg.RefreshMinutes,
    Select(%P%BtnLoad)
)"""

# Main loader: report request history (last 90 days). Cheap; also used by the status poller.
LOAD = """If(
    !locBusy,
    UpdateContext({locBusy: true, locError: ""});
    IfError(
        ClearCollect(
            colRptHist,
            ForAll(
                SortByColumns(
                    Filter('DSV Report Requests', Created >= DateAdd(Today(), -90, TimeUnit.Days)),
                    Created,
                    SortOrder.Descending
                ),
                {
                    id: ID,
                    key: Title,
                    kind: ReportKind.Value,
                    sender: Coalesce(SenderName, ""),
                    codes: Coalesce(CourierCode, ""),
                    dep: Coalesce(DepotName, ""),
                    month: MonthStart,
                    st: RequestStatus.Value,
                    url: Coalesce(ReportUrl, ""),
                    msg: Coalesce(RequestMessage, ""),
                    created: Created,
                    by: 'Created By'.DisplayName,
                    byEmail: Lower('Created By'.Email)
                }
            )
        );
        UpdateContext(
            {
                locPending: CountRows(Filter(colRptHist, st = "Queued" || st = "Processing")) > 0,
                locIncomplete: CountRows(colRptHist) >= RowLimit,
                locLoaded: true,
                locLastRefresh: Now()
            }
        ),
        UpdateContext({locError: FirstError.Message})
    );
    UpdateContext({locBusy: false})
)"""

LOAD_SENDERS = """// Distinct customers (Sender) for the selected month. On demand and cached per month, because it reads
// one column for every delivery in the month (daily partitions).
If(
    !locSendersBusy,
    UpdateContext({locSendersBusy: true});
    With(
        {
            wFrom: locMonthStart,
            wTo: DateAdd(DateAdd(locMonthStart, 1, TimeUnit.Months), -1, TimeUnit.Days)
        },
        IfError(
            Clear(colRptSendRaw);
            ForAll(
                Sequence(DateDiff(wFrom, wTo, TimeUnit.Days) + 1, 0) As part,
                With(
                    {pA: DateAdd(wFrom, part.Value, TimeUnit.Days), pB: DateAdd(wFrom, part.Value + 1, TimeUnit.Days)},
                    Collect(
                        colRptSendRaw,
                        AddColumns(ShowColumns(Filter('Master Deliveries', DeliveryDate >= pA && DeliveryDate < pB), Sender), pIdx, part.Value)
                    )
                )
            );
            ClearCollect(colRptSenders, Sort(Distinct(Filter(colRptSendRaw, !IsBlank(Sender)), Sender), Value));
            UpdateContext(
                {
                    locSendersKey: locMonthKey,
                    locSendersIncomplete: CountRows(Filter(AddColumns(GroupBy(colRptSendRaw, pIdx, pRows), pN, CountRows(pRows)), pN >= RowLimit)) > 0
                }
            );
            Clear(colRptSendRaw);
            true,
            Notify("Kundelisten kunne ikke hentes: " & FirstError.Message, NotificationType.Error)
        )
    );
    UpdateContext({locSendersBusy: false})
)"""

PREVIEW = """// Indicative preview. The PDF itself is calculated by the backend flow directly from SharePoint.
If(
    !locPrevBusy,
    UpdateContext({locPrevBusy: true, locPrevReady: false});
    With(
        {
            wFrom: locMonthStart,
            wTo: With(
                {mEnd: DateAdd(DateAdd(locMonthStart, 1, TimeUnit.Months), -1, TimeUnit.Days)},
                If(mEnd < Today(), mEnd, Today())
            )
        },
        IfError(
            If(
                locKind = "Customer",
                // Customer: only this sender's deliveries are read (server-side filter on Sender)
                Clear(colRptPRaw);
                ForAll(
                    Sequence(Max(1, DateDiff(wFrom, wTo, TimeUnit.Days) + 1), 0) As part,
                    With(
                        {pA: DateAdd(wFrom, part.Value, TimeUnit.Days), pB: DateAdd(wFrom, part.Value + 1, TimeUnit.Days)},
                        Collect(
                            colRptPRaw,
                            AddColumns(
                                ShowColumns(
                                    Filter('Master Deliveries', DeliveryDate >= pA && DeliveryDate < pB && Sender = locSender),
                                    Depot, DeliveryStatus, SurveyStatus, SurveyRating
                                ),
                                pIdx, part.Value
                            )
                        )
                    )
                );
                ClearCollect(
                    colRptP,
                    ForAll(
                        Filter(colRptPRaw, locRptDep = "Alle depoter" || Depot.Value = locRptDep),
                        With(
                            {
                                isDone: DeliveryStatus.Value = "Done" || DeliveryStatus.Value = "Delivered",
                                okRating: SurveyStatus.Value = "Received" && !IsBlank(SurveyRating) && SurveyRating >= 1 && SurveyRating <= 5
                            },
                            {
                                dep: Coalesce(Depot.Value, "Ukendt"),
                                tot: 1,
                                comp: If(isDone, 1, 0),
                                pend: If(isDone, 0, 1),
                                rated: If(isDone && okRating, 1, 0),
                                rsum: If(isDone && okRating, SurveyRating, 0),
                                r1: If(isDone && okRating && SurveyRating < 1.5, 1, 0),
                                r2: If(isDone && okRating && SurveyRating >= 1.5 && SurveyRating < 2.5, 1, 0),
                                r3: If(isDone && okRating && SurveyRating >= 2.5 && SurveyRating < 3.5, 1, 0),
                                r4: If(isDone && okRating && SurveyRating >= 3.5 && SurveyRating < 4.5, 1, 0),
                                r5: If(isDone && okRating && SurveyRating >= 4.5, 1, 0)
                            }
                        )
                    )
                );
                UpdateContext({locPrevIncomplete: CountRows(Filter(AddColumns(GroupBy(colRptPRaw, pIdx, pRows), pN, CountRows(pRows)), pN >= RowLimit)) > 0}),
                // Courier / Internal: from the aggregate list
                """ + load_stats("colRptStRaw", "colRptStMeta", "colRptSt", "wFrom", "wTo", 7).replace("\n", "\n                ") + """;
                ClearCollect(
                    colRptP,
                    ShowColumns(
                        Filter(
                            colRptSt,
                            (locRptDep = "Alle depoter" || dep = locRptDep) &&
                            (locKind <> "Courier" || ccName = locRptCc)
                        ),
                        dep, tot, comp, pend, rated, rsum, r1, r2, r3, r4, r5
                    )
                );
                UpdateContext({locPrevIncomplete: CountRows(Filter(colRptStMeta, pN >= RowLimit)) > 0})
            );
            ClearCollect(
                colRptPDep,
                SortByColumns(
                    DropColumns(AddColumns(GroupBy(colRptP, dep, g), tt, Sum(g, tot), cp, Sum(g, comp), rn, Sum(g, rated), rs, Sum(g, rsum)), g),
                    tt,
                    SortOrder.Descending
                )
            );
            ClearCollect(
                colRptPDist,
                {k: 5, n: Sum(colRptP, r5)},
                {k: 4, n: Sum(colRptP, r4)},
                {k: 3, n: Sum(colRptP, r3)},
                {k: 2, n: Sum(colRptP, r2)},
                {k: 1, n: Sum(colRptP, r1)}
            );
            UpdateContext(
                {
                    locPTot: Sum(colRptP, tot),
                    locPComp: Sum(colRptP, comp),
                    locPPend: Sum(colRptP, pend),
                    locPRated: Sum(colRptP, rated),
                    locPSum: Sum(colRptP, rsum),
                    locPrevReady: true,
                    locPrevScope: Switch(locKind, "Customer", locSender, "Courier", locRptCc, "Alle kunder og vognmænd") &
                        " · " & locRptDep & " · " & locMonthLabel
                }
            ),
            Notify("Forhåndsvisningen kunne ikke beregnes: " & FirstError.Message, NotificationType.Error)
        )
    );
    UpdateContext({locPrevBusy: false})
)"""

CODES = 'If(locKind = "Courier", Concat(Filter(colCourierMap, name = locRptCc), code, ","), "")'
SENDER = 'If(locKind = "Customer", locSender, "")'

CREATE = """If(
    locKind = "Customer" && IsBlank(locSender),
    Notify("Vælg en kunde (afsender) før rapporten oprettes.", NotificationType.Warning),
    locKind = "Courier" && IsBlank(""" + CODES + """),
    Notify("Vælg en vognmand før rapporten oprettes.", NotificationType.Warning),
    """ + report_request("locKind", SENDER, CODES, "locRptDep", "locMonthStart",
                         '"Anmodet fra Kunderapporter af " & varUserName', after=";\n                            Select(%P%BtnLoad)").replace("\n", "\n    ") + """
)"""

OPEN_PDF = """If(
    ThisItem.st = "Ready" && StartsWith(ThisItem.url, ReportsLibraryPrefix) && EndsWith(Lower(ThisItem.url), ".pdf"),
    Launch(ThisItem.url),
    Notify("Linket er afvist: PDF'en skal ligge i det godkendte bibliotek DSV Reports.", NotificationType.Error)
)"""

CANCEL = """// Only a request that is still Queued can be cancelled; re-read first so a request the PDF flow has
// already claimed (Processing) is never touched. Requires the choice "Cancelled" on RequestStatus.
With(
    {r: LookUp('DSV Report Requests', ID = ThisItem.id)},
    If(
        IsBlank(r),
        Notify("Anmodningen findes ikke længere.", NotificationType.Error),
        r.RequestStatus.Value <> "Queued",
        Notify("Anmodningen er allerede " & Coalesce(LookUp(ReportStatus, v = r.RequestStatus.Value).da, r.RequestStatus.Value) & " og kan ikke annulleres.", NotificationType.Warning);
        Select(%P%BtnLoad),
        IfError(
            Patch('DSV Report Requests', r, {RequestStatus: {Value: "Cancelled"}, RequestMessage: "Annulleret af " & varUserName}),
            Notify("Anmodningen kunne ikke annulleres: " & FirstError.Message & " – kontrollér at valget 'Cancelled' findes i kolonnen RequestStatus.", NotificationType.Error),
            Notify("Anmodningen er annulleret.", NotificationType.Success);
            Select(%P%BtnLoad)
        )
    )
)"""

RETRY = report_request("ThisItem.kind", "ThisItem.sender", "ThisItem.codes", "ThisItem.dep", "ThisItem.month",
                       '"Nyt forsøg af " & ThisItem.key & " (" & varUserName & ")"',
                       after=";\n                            Select(%P%BtnLoad)")

PDF_OK = 'StartsWith(ThisItem.url, ReportsLibraryPrefix) && EndsWith(Lower(ThisItem.url), ".pdf")'
UI_ST = (f'If(ThisItem.st = "Ready" && !({PDF_OK}), "Klar – link afvist", '
         'ThisItem.st = "Queued" && DateDiff(ThisItem.created, Now(), TimeUnit.Minutes) >= 10, "I kø – ikke startet", '
         'Coalesce(LookUp(ReportStatus, v = ThisItem.st).da, ThisItem.st))')


def tone(st, soft=False):
    if soft:
        return (f'Switch({st}, "Klar", varT.okSoft, "Mislykkedes", varT.errSoft, "Klar – link afvist", varT.errSoft, '
                f'"I kø – ikke startet", varT.warnSoft, "Behandles", varT.accentSoft, "Annulleret", varT.card2, varT.infoSoft)')
    return (f'Switch({st}, "Klar", varT.ok, "Mislykkedes", varT.err, "Klar – link afvist", varT.err, '
            f'"I kø – ikke startet", varT.warn, "Behandles", varT.accent, "Annulleret", varT.muted, varT.info)')


def kind_tab(name, kind, label, icon_key):
    sel = f'locKind = "{kind}"'
    return mbox(name, [
        icon(name + "Ico", icon_key, f"If({sel}, varT.hOnSel, varT.hText2)", 16, X="14",
             Y="(Parent.Height - 16) / 2"),
        lbl(name + "Lbl", f'"{label}"', f"If({sel}, varT.onSel, varT.text2)", 13,
            f"If({sel}, FontWeight.Semibold, FontWeight.Normal)", X="38", Y="0", Width="Parent.Width - 44",
            Height="Parent.Height"),
        ghost_overlay(name + "Hit", f'UpdateContext({{locKind: "{kind}", locPrevReady: false}})', f'"{label}"', 10),
    ], fill=f"If({sel}, varT.sel, varT.card2)", radius=10, border="varT.border", FillPortions="1",
        LayoutMinWidth="150", Height="40")


def request_card():
    month_onchange = (f"With({{mSel: LookUp(MonthOptions, Value = {P}DdMonth.Selected.Value)}}, "
                      "UpdateContext({locMonthLabel: mSel.Value, locMonthKey: mSel.key, locMonthStart: mSel.start, "
                      "locPrevReady: false, locSender: \"\"}))")
    cc_items = 'Sort(Distinct(Filter(colCourierMap, active), name), Value)'
    return card(f"{P}Req", "Opret rapport", "filePlus", [
        box(f"{P}Kinds", [
            kind_tab(f"{P}KindCust", "Customer", "Kunderapport", "users"),
            kind_tab(f"{P}KindCc", "Courier", "Vognmandsrapport", "truck"),
            kind_tab(f"{P}KindInt", "Internal", "Intern rapport", "shield"),
        ], "Horizontal", gap=8, wrap=True, FillPortions="0", Height=wrap_height(3, 150, 40, 8)),
        box(f"{P}ReqFields", [
            field(f"{P}FMonth", "Måned", dropdown(f"{P}DdMonth", "ShowColumns(MonthOptions, Value)", "locMonthLabel",
                                                  OnChange=month_onchange), 160),
            box(f"{P}FSender", [
                lbl(f"{P}FSenderL", '"Kunde (afsender)"', "varT.text2", 11, "FontWeight.Semibold", Height="16",
                    FillPortions="0"),
                dropdown(f"{P}DdSender", "colRptSenders", "locSender",
                         OnChange=f"UpdateContext({{locSender: {P}DdSender.Selected.Value, locPrevReady: false}})",
                         Visible="locSendersKey = locMonthKey && CountRows(colRptSenders) > 0"),
                btn(f"{P}BtnSenders", 'If(locSendersBusy, "Henter kunder…", "Hent kunder for " & locMonthLabel)',
                    f"Select({P}BtnSendersLoad)", "secondary",
                    Visible="locSendersKey <> locMonthKey || CountRows(colRptSenders) = 0",
                    DisplayMode="If(locSendersBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
            ], gap=4, FillPortions="1", LayoutMinWidth="200", Height="60", pad=(0, 2, 2, 2), Visible='locKind = "Customer"'),
            box(f"{P}FCc", [
                lbl(f"{P}FCcL", '"Vognmand"', "varT.text2", 11, "FontWeight.Semibold", Height="16", FillPortions="0"),
                dropdown(f"{P}DdCc", cc_items, "locRptCc",
                         OnChange=f"UpdateContext({{locRptCc: {P}DdCc.Selected.Value, locPrevReady: false}})"),
            ], gap=4, FillPortions="1", LayoutMinWidth="200", Height="60", pad=(0, 2, 2, 2), Visible='locKind = "Courier"'),
            field(f"{P}FDep", "Depot", dropdown(f"{P}DdDep", "DepotOptions", "locRptDep",
                                               OnChange=f"UpdateContext({{locRptDep: {P}DdDep.Selected.Value, locPrevReady: false}})"),
                  150),
        ], "Horizontal", gap=12, wrap=True, FillPortions="0", Height=wrap_height(3, 200, 60)),
        lbl(f"{P}ReqHint", 'Switch(locKind, '
                           '"Customer", "Kun leveringer fra den valgte afsender medtages. Ingen SMS-kommentarer, adresser eller telefonnumre i rapporten.", '
                           '"Courier", "Månedlig performance for vognmanden. Foreløbige rutebonusser vises ikke som godkendte udbetalinger.", '
                           '"Samlet leveringsperformance, kundetilfredshed, depotfordeling og kvalitetssignaler (intern brug).")',
            "varT.muted", 11, Height="32", Wrap="true", FillPortions="0"),
        banner(f"{P}SendInc", 'locKind = "Customer" && locSendersIncomplete',
               '"Kundelisten kan være ufuldstændig (mindst én dag ramte rækkegrænsen)."', "warn", "alert"),
        box(f"{P}ReqBtns", [
            btn(f"{P}BtnPreview", 'If(locPrevBusy, "Beregner…", "Forhåndsvis")', PREVIEW, "secondary", Width="140",
                DisplayMode='If(locPrevBusy || (locKind = "Customer" && IsBlank(locSender)) || (locKind = "Courier" && IsBlank(locRptCc)), DisplayMode.Disabled, DisplayMode.Edit)'),
            btn(f"{P}BtnCreate", 'If(locRptBusy, "Opretter…", "Opret PDF")', CREATE, "primary", Width="140",
                DisplayMode='If(locRptBusy || (locKind = "Customer" && IsBlank(locSender)) || (locKind = "Courier" && IsBlank(locRptCc)), DisplayMode.Disabled, DisplayMode.Edit)'),
            spinner_placeholder(),
        ], "Horizontal", gap=10, Height="36", FillPortions="0"),
    ], f"16 + 28 + 12 + {wrap_height(3, 150, 40, 8).replace('Self.Width', '(Self.Width - 32)')} + 12 + "
       f"{wrap_height(3, 200, 60).replace('Self.Width', '(Self.Width - 32)')} + 12 + 32 + 12 + "
       f"If(locKind = \"Customer\" && locSendersIncomplete, 60, 0) + 36 + 16")


def spinner_placeholder():
    from pa import spinner
    return spinner(f"{P}ReqSpin", 18, Visible="locRptBusy || locPrevBusy", AlignInContainer="AlignInContainer.Center")


def preview_card():
    total = "Sum(colRptPDist, n)"
    return card(f"{P}Prev", "Forhåndsvisning", "eye", [
        lbl(f"{P}PrevScope", 'If(locPrevReady, locPrevScope & " · vejledende tal – PDF beregnes af backend", '
                             '"Vælg rapporttype, måned og omfang, og klik Forhåndsvis.")', "varT.muted", 11,
            Height="16", FillPortions="0"),
        banner(f"{P}PrevInc", "locPrevReady && locPrevIncomplete",
               '"Forhåndsvisningen kan være ufuldstændig (rækkegrænse nået). Backend afviser ufuldstændige rapporter."',
               "warn", "alert"),
        box(f"{P}PrevKpis", [
            kpi_card(f"{P}PK1", "package", "Stop i alt", INT("locPTot"), '"I perioden"', "info", loaded="locPrevReady"),
            kpi_card(f"{P}PK2", "check", "Gennemførte stop", INT("locPComp"),
                     f'If(Coalesce(locPTot, 0) = 0, "–", {PCT("locPComp / locPTot")} & " gennemført")', "ok", loaded="locPrevReady"),
            kpi_card(f"{P}PK3", "clock", "Afventer bekræftelse", INT("locPPend"),
                     '"Bekræftede afvigelser: ikke tilgængelige endnu"', "warn", loaded="locPrevReady"),
            kpi_card(f"{P}PK4", "star", "Kundetilfredshed",
                     f'If(Coalesce(locPRated, 0) = 0, "–", {AVG("locPSum / locPRated")} & " / 5")',
                     f'{INT("locPRated")} & " gyldige vurderinger"', "accent", loaded="locPrevReady"),
        ], "Horizontal", gap=12, wrap=True, FillPortions="0", pad=(2, 2, 2, 2), Height=wrap_height(4, 150, 110, edge=2)),
        box(f"{P}PrevRow", [
            box(f"{P}PrevDist", [
                lbl(f"{P}PrevDistT", '"Fordeling af vurderinger"', "varT.text", 13, "FontWeight.Semibold", Height="20",
                    FillPortions="0"),
                gallery(f"{P}PrevDistGal", "colRptPDist", 30, [
                    lbl(f"{P}PrevDistK", '"Karakter " & ThisItem.k', "varT.text2", 12, X="0", Y="0", Width="76",
                        Height="26"),
                    progress(f"{P}PrevDistBar", f"If({total} = 0, 0, ThisItem.n / {total})",
                             RATING_TONE("ThisItem.k"), 8, X="84", Y="9", Width="Parent.TemplateWidth - 84 - 60"),
                    lbl(f"{P}PrevDistN", INT("ThisItem.n"), "varT.text", 12, X="Parent.TemplateWidth - 56", Y="0",
                        Width="56", Height="26", Align="Align.Right"),
                ], FillPortions="1", ShowScrollbar="false"),
            ], gap=8, FillPortions="1", LayoutMinWidth="280"),
            box(f"{P}PrevDep", [
                lbl(f"{P}PrevDepT", '"Depoter"', "varT.text", 13, "FontWeight.Semibold", Height="20", FillPortions="0"),
                gallery(f"{P}PrevDepGal", "colRptPDep", 30, [
                    lbl(f"{P}PrevDepN", "ThisItem.dep", "varT.text2", 12, X="0", Y="0", Width="Parent.TemplateWidth * 0.4",
                        Height="26"),
                    lbl(f"{P}PrevDepV", f'{INT("ThisItem.tt")} & " stop · " & If(ThisItem.rn = 0, "–", '
                                        f'{AVG("ThisItem.rs / ThisItem.rn")})',
                        "varT.text", 12, X="Parent.TemplateWidth * 0.4", Y="0", Width="Parent.TemplateWidth * 0.6",
                        Height="26", Align="Align.Right"),
                ], FillPortions="1", ShowScrollbar="false"),
            ], gap=8, FillPortions="1", LayoutMinWidth="280"),
        ], "Horizontal", gap=24, wrap=True, FillPortions="0", Height="If(Self.Width < 584, 380, 180)",
            Visible="locPrevReady"),
    ], f"16 + 28 + 12 + 16 + 12 + If(locPrevReady && locPrevIncomplete, 60, 0) + "
       f"{wrap_height(4, 150, 110, edge=2).replace('Self.Width', '(Self.Width - 32)')} + "
       f"If(locPrevReady, 12 + If(Self.Width - 32 < 584, 380, 180), 0) + 16")


def history_card():
    ui = UI_ST
    return card(f"{P}Hist", "Rapporthistorik", "history", [
        lbl(f"{P}HistScope", '"Seneste 90 dage · " & CountRows(colRptHist) & " anmodninger · status opdateres automatisk, '
                             'mens rapporter er i kø eller behandles"', "varT.muted", 11, Height="16", FillPortions="0"),
        gallery(f"{P}HistGal", "colRptHist", 84, [
            icon_tile(f"{P}HistTile", "report", X="12", Y="14"),
            lbl(f"{P}HistT1", 'Coalesce(LookUp(ReportKinds, v = ThisItem.kind).da, ThisItem.kind) & " · " & '
                              'Text(ThisItem.month, "mmmm yyyy", "da-DK")', "varT.text", 13, "FontWeight.Semibold",
                X="60", Y="8", Width="Parent.TemplateWidth - 60 - 300", Height="20"),
            lbl(f"{P}HistT2", 'Switch(ThisItem.kind, "Customer", ThisItem.sender, "Courier", "Vognmand: " & ThisItem.codes, '
                              '"Alle") & " · " & Coalesce(ThisItem.dep, "Alle depoter")', "varT.text2", 11, X="60", Y="28",
                Width="Parent.TemplateWidth - 60 - 300", Height="18"),
            lbl(f"{P}HistT3", f'{DT("ThisItem.created")} & " · " & ThisItem.by & " · " & ThisItem.key & '
                              'If(ThisItem.st = "Failed" && !IsBlank(ThisItem.msg), " · Fejl: " & ThisItem.msg, "")',
                'If(ThisItem.st = "Failed", varT.err, varT.muted)', 11, X="60", Y="48",
                Width="Parent.TemplateWidth - 60 - 300", Height="28", Wrap="true", VerticalAlign="VerticalAlign.Top"),
            badge(f"{P}HistSt", ui, tone(ui), tone(ui, True), X="Parent.TemplateWidth - 290", Y="30"),
            btn(f"{P}HistOpen", '"Åbn PDF"', OPEN_PDF, "primary", X="Parent.TemplateWidth - 132", Y="24", Width="120",
                Visible=f'ThisItem.st = "Ready" && {PDF_OK}'),
            btn(f"{P}HistRetry", '"Prøv igen"', RETRY, "secondary", X="Parent.TemplateWidth - 132", Y="24", Width="120",
                Visible='ThisItem.st = "Failed"', DisplayMode="If(locRptBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
            btn(f"{P}HistCancel", '"Annullér"', CANCEL, "secondary", X="Parent.TemplateWidth - 132", Y="24", Width="120",
                Visible='ThisItem.st = "Queued" && (ThisItem.byEmail = Lower(varUserEmail) || varCanEditSettings)',
                Tooltip='"Annullér anmodningen, så PDF-flowet ikke laver rapporten"'),
            Ctl(f"{P}HistSpin", "Image@2.2.3", {  # spinner only while a backend could plausibly be working
                "Image": ("\"data:image/svg+xml;utf8,\" & EncodeUrl(\"<svg xmlns='http://www.w3.org/2000/svg' width='24' "
                          "height='24' viewBox='0 0 24 24' fill='none'><circle cx='12' cy='12' r='9' stroke='\" & "
                          "varT.hBorder & \"' stroke-width='2.5'/><path d='M21 12a9 9 0 0 0-9-9' stroke='\" & varT.hAccent & "
                          "\"' stroke-width='2.5' stroke-linecap='round'><animateTransform attributeName='transform' "
                          "type='rotate' from='0 12 12' to='360 12 12' dur='0.9s' repeatCount='indefinite'/></path></svg>\")"),
                "ImagePosition": "ImagePosition.Fit", "X": "Parent.TemplateWidth - 318", "Y": "33", "Width": "18",
                "Height": "18", "Visible": '(ThisItem.st = "Queued" && DateDiff(ThisItem.created, Now(), TimeUnit.Minutes) < 10) || ThisItem.st = "Processing"'}),
            Ctl(f"{P}HistSep", "Rectangle@2.3.0", {"Fill": "varT.border", "X": "12", "Y": "Parent.TemplateHeight - 1",
                                                   "Width": "Parent.TemplateWidth - 24", "Height": "1"}),
        ], FillPortions="1"),
        empty_state(f"{P}HistEmpty", "locLoaded && CountRows(colRptHist) = 0", '"Ingen rapporter endnu"',
                    '"Opret den første rapport ovenfor. Rapporter sendes aldrig automatisk."', "report"),
    ], 560)


def build():
    body = [
        loading_banner(f"{P}Loading", "locBusy && !locLoaded", '"Henter rapporthistorik…"'),
        banner(f"{P}Err", "!IsBlank(locError)", '"Rapporthistorikken kunne ikke hentes. " & locError', "err",
               "alertCircle", btn(f"{P}ErrRetry", '"Prøv igen"', f"Select({P}BtnLoad)", "secondary", Width="100",
                                  AlignInContainer="AlignInContainer.Center")),
        banner(f"{P}Info", "true",
               '"Rapporter oprettes kun på anmodning og sendes aldrig automatisk. PDF-filer gemmes i det begrænsede '
               'bibliotek DSV Reports og markeres som internt udkast."', "info", "info"),
        banner(f"{P}Stuck",
               'CountRows(Filter(colRptHist, st = "Queued" && DateDiff(created, Now(), TimeUnit.Minutes) >= 10)) > 0',
               '"Mindst én anmodning har ventet over 10 minutter uden at blive behandlet. PDF-filerne laves af flowet '
               '“Generate DSV Report PDF”, som skal være oprettet og slået til (se docs/PDF_FLOW_GUIDE.md). Appen kan kun '
               'sætte anmodninger i kø."', "warn", "alert"),
        request_card(),
        preview_card(),
        history_card(),
    ]
    poll = Ctl(f"{P}Poll", TIMER, {
        "Duration": "15000", "Repeat": "true", "AutoStart": "false",
        "Start": "locActive && locPending && !locBusy",
        "OnTimerEnd": f"If(!locBusy, Select({P}BtnLoad))",
        "Visible": "false", "X": "0", "Y": "0", "Width": "10", "Height": "10"})
    name, props, children = build_screen(
        "scrReports", P, "rpt", "Kunderapporter", '"Henter rapporter…"', body,
        overlays=[hidden_button(f"{P}BtnSendersLoad", LOAD_SENDERS), poll], onvisible=ONVISIBLE, load=LOAD)
    return name, props, children, ONVISIBLE, LOAD, {"BtnSendersLoad": LOAD_SENDERS, "BtnPreview": PREVIEW,
                                                    "BtnCreate": CREATE, "HistOpen": OPEN_PDF, "HistRetry": RETRY,
                                                    "HistCancel": CANCEL}
