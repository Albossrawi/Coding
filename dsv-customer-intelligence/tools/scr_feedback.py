"""scrFeedback — Kundetilfredshed: live accepted ratings from 'Master Deliveries'."""
from pa import (box, mbox, lbl, icon, btn, gallery, hidden_button, datepicker, dropdown, text_input, wrap_height,
                Ctl, IMAGE, ghost_overlay)
from shell import (FIELD_H, build_screen, kpi_card, card, banner, loading_banner, empty_state, field, progress, icon_tile,
                   kv_row, badge)
from fx import (ROUTE, SENDER, INT, AVG, PCT, DATE, DT, RATING, CCNAME, TYPE_DA, load_accepted, load_stats, area_chart,
                column_chart, RATING_TONE)
from scr_dashboard import perf_gallery, two_col

P = "fb"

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
            locFRating: "Alle karakterer",
            locBusy: false,
            locLoaded: false,
            locIncomplete: false,
            locError: "",
            locPanel: false,
            locShowContact: false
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
            // 1) Accepted responses straight from Master Deliveries (no wait for the statistics flow)
            """ + load_accepted("colFbRaw", "colFbMeta", "colFb", "wFrom", "wTo").replace("\n", "\n            ") + """;
            // 2) Confirmed-stop denominators from the aggregate list
            """ + load_stats("colFbStRaw", "colFbStMeta", "colFbStats", "wFrom", "wTo", 7).replace("\n", "\n            ") + """;
            ClearCollect(colFbCcOpt, {Value: "Alle vognmænd"});
            Collect(colFbCcOpt, Sort(Distinct(colFbStats, ccName), Value));
            UpdateContext(
                {
                    locIncomplete: CountRows(Filter(colFbMeta, pN >= RowLimit)) > 0 ||
                                   CountRows(Filter(colFbStMeta, pN >= RowLimit)) > 0,
                    locLoaded: true,
                    locLastRefresh: Now()
                }
            );
            Select(%P%BtnApply),
            UpdateContext({locError: FirstError.Message})
        )
    );
    UpdateContext({locBusy: false})
)"""

APPLY = """ClearCollect(
    colFbF,
    AddColumns(
        Filter(
            colFb,
            (locFDep = "Alle depoter" || dep = locFDep) &&
            (locFCc = "Alle vognmænd" || ccName = locFCc)
        ),
        bin, If(!hasRating, 0, rating < 1.5, 1, rating < 2.5, 2, rating < 3.5, 3, rating < 4.5, 4, 5)
    )
);
ClearCollect(
    colFbRated,
    Filter(colFbF, hasRating)
);
ClearCollect(
    colFbStF,
    Filter(
        colFbStats,
        (locFDep = "Alle depoter" || dep = locFDep) &&
        (locFCc = "Alle vognmænd" || ccName = locFCc)
    )
);
ClearCollect(
    colFbCc,
    DropColumns(
        AddColumns(
            GroupBy(colFbF, ccName, g),
            rn, CountRows(Filter(g, hasRating)),
            rs, Sum(Filter(g, hasRating), rating),
            ra, CountRows(g)
        ),
        g
    )
);
UpdateContext(
    {
        locKRated: CountRows(colFbRated),
        locKSum: Sum(colFbRated, rating),
        locKAcc: CountRows(colFbF),
        locKText: CountRows(Filter(colFbF, !IsBlank(comment))),
        locKComp: Sum(colFbStF, comp),
        locKFlags: CountRows(Filter(colFbCc, rn >= varCfg.QualityMinReplies && rs / rn < varCfg.QualityThreshold))
    }
)"""

ANVEND = """With(
    {nFrom: %P%DpFrom.SelectedDate, nTo: %P%DpTo.SelectedDate},
    If(
        IsBlank(nFrom) || IsBlank(nTo) || nFrom > nTo,
        Notify("Vælg en gyldig periode: startdato skal ligge før eller på slutdato.", NotificationType.Warning),
        DateDiff(nFrom, nTo, TimeUnit.Days) > 186,
        Notify("Perioden må højst være 6 måneder på denne side (data hentes pr. dag).", NotificationType.Warning),
        UpdateContext({locFDep: %P%DdDep.Selected.Value, locFCc: %P%DdCc.Selected.Value});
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
        locFRating: "Alle karakterer"
    }
);
Reset(%P%DpFrom); Reset(%P%DpTo); Reset(%P%DdDep); Reset(%P%DdCc); Reset(%P%DdRating); Reset(%P%TxtSearch);
Select(%P%BtnLoad)"""

OPEN_PANEL = """UpdateContext({locSel: ThisItem, locPanel: true, locDetailBusy: true, locShowContact: false, locDetailError: ""});
IfError(
    UpdateContext({locDetail: LookUp('Master Deliveries', ID = ThisItem.id)}),
    UpdateContext({locDetailError: "Forsendelsesdetaljer kunne ikke hentes. " & FirstError.Message})
);
UpdateContext({locDetailBusy: false})"""

TABLE_ITEMS = """SortByColumns(
    Filter(
        colFbF,
        (locFRating = "Alle karakterer" ||
            (locFRating = "Uden karakter" && !hasRating) ||
            (hasRating && Text(bin) = locFRating)) &&
        (IsBlank(%P%TxtSearch.Text) ||
            %P%TxtSearch.Text in ship || %P%TxtSearch.Text in sender || %P%TxtSearch.Text in comment)
    ),
    respAt,
    SortOrder.Descending
)"""

# Wide table column layout: (header, value expression, start fraction, width fraction, align)
COLS = [
    ("Forsendelse", "ThisItem.ship", 0.00, 0.13, "Left"),
    ("Leveret", DATE("ThisItem.d"), 0.13, 0.09, "Left"),
    ("Afsender", SENDER("ThisItem.sender"), 0.22, 0.12, "Left"),
    ("Vognmand", "ThisItem.ccName", 0.34, 0.13, "Left"),
    ("Depot", "ThisItem.dep", 0.47, 0.09, "Left"),
    ("Rute", ROUTE("ThisItem.rt"), 0.56, 0.06, "Left"),
    ("Karakter", RATING("ThisItem.rating"), 0.62, 0.07, "Center"),
    ("Kommentar", 'If(IsBlank(ThisItem.comment), "–", ThisItem.comment)', 0.69, 0.21, "Left"),
    ("Svar modtaget", DT("ThisItem.respAt"), 0.90, 0.10, "Right"),
]


def filter_bar():
    return box(f"{P}Filters", [
        field(f"{P}FFrom", "Fra dato", datepicker(f"{P}DpFrom", "locFrom"), 140),
        field(f"{P}FTo", "Til dato", datepicker(f"{P}DpTo", "locTo"), 140),
        field(f"{P}FDep", "Depot", dropdown(f"{P}DdDep", "DepotOptions", "locFDep"), 140),
        field(f"{P}FCc", "Vognmand", dropdown(f"{P}DdCc", "colFbCcOpt", "locFCc"), 170),
        box(f"{P}FBtns", [
            btn(f"{P}BtnAnvend", '"Anvend"', ANVEND, "primary", FillPortions="1",
                DisplayMode="If(locBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
            btn(f"{P}BtnNulstil", '"Nulstil"', NULSTIL, "secondary", FillPortions="1",
                DisplayMode="If(locBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
        ], "Horizontal", gap=8, Height=str(FIELD_H), align="LayoutAlignItems.End", pad=(2, 2, 2, 2), Width="200", FillPortions="0", LayoutMinWidth="200"),
    ], "Horizontal", gap=12, wrap=True, pad=(14, 16, 14, 16), fill="varT.cardA", radius=16, border="varT.border",
        FillPortions="0", Height="auto")


def kpis():
    return box(f"{P}Kpis", [
        kpi_card(f"{P}K1", "smile", "Kundetilfredshed",
                 f'If(Coalesce(locKRated, 0) = 0, "–", {AVG("locKSum / locKRated")} & " / 5")',
                 '"Live fra Master Deliveries"', "accent"),
        kpi_card(f"{P}K2", "star", "Målinger", INT("locKRated"), '"Gyldige numeriske tilfredshedsmålinger (1–5)"', "info"),
        kpi_card(f"{P}K3", "check", "Accepterede svar", INT("locKAcc"),
                 f'{INT("locKAcc - locKRated")} & " uden numerisk karakter"', "ok"),
        kpi_card(f"{P}K4", "target", "Svar pr. bekræftet stop",
                 f'If(Coalesce(locKComp, 0) = 0, "–", {PCT("locKAcc / locKComp")})',
                 f'If(Coalesce(locKComp, 0) = 0, "Ingen bekræftede stop i statistikken", "af " & {INT("locKComp")} & " bekræftede stop")',
                 "info", '"Accepterede svar / bekræftede gennemførte stop fra Delivery Statistics"'),
        kpi_card(f"{P}K5", "alert", "Kvalitetssignaler", INT("locKFlags"),
                 f'"Vognmænd med ≥ " & varCfg.QualityMinReplies & " tilfredshedsmålinger og snit < " & {AVG("varCfg.QualityThreshold")}',
                 "warn"),
        kpi_card(f"{P}K6", "message", "Svar med tekst", INT("locKText"),
                 '"Svar hvor parseren har udskilt en kommentar"', "info"),
    ], "Horizontal", gap=12, wrap=True, FillPortions="0", pad=(2, 2, 2, 2), Height="auto")












def table_card():
    wide = "Parent.TemplateWidth >= 760"
    hdr_cells = [
        lbl(f"{P}TblH{i}", f'"{h}"', "varT.muted", 11, "FontWeight.Semibold",
            X=f"16 + (Parent.Width - 32) * {s}", Y="0", Width=f"(Parent.Width - 32) * {w}", Height="32",
            Align=f"Align.{a}")
        for i, (h, _, s, w, a) in enumerate(COLS)
    ]
    row_cells = []
    for i, (h, v, s, w, a) in enumerate(COLS):
        props = dict(X=f"12 + (Parent.TemplateWidth - 24) * {s}", Y="0",
                     Width=f"(Parent.TemplateWidth - 24) * {w} - 6", Height="40", Align=f"Align.{a}", Visible=wide,
                     Wrap="false", Tooltip=v)
        if h == "Karakter":
            row_cells.append(badge(f"{P}TblC{i}", v,
                                   f'If(ThisItem.hasRating, {RATING_TONE("ThisItem.rating")}, varT.muted)',
                                   'If(ThisItem.hasRating, varT.accentSoft, varT.card2)', width_expr="44",
                                   X=f"12 + (Parent.TemplateWidth - 24) * {s} + ((Parent.TemplateWidth - 24) * {w} - 44) / 2",
                                   Y="8", Visible=wide))
        else:
            color = "varT.text" if h in ("Forsendelse",) else "varT.text2"
            weight = "FontWeight.Semibold" if h == "Forsendelse" else "FontWeight.Normal"
            row_cells.append(lbl(f"{P}TblC{i}", v, color, 12, weight, **props))
    narrow_cells = [
        lbl(f"{P}TblN1", 'ThisItem.ship & "  ·  " & ' + RATING("ThisItem.rating") + ' & If(ThisItem.hasRating, " / 5", "")',
            "varT.text", 13, "FontWeight.Semibold", X="12", Y="6", Width="Parent.TemplateWidth - 24", Height="22",
            Visible=f"!({wide})"),
        lbl(f"{P}TblN2", f'ThisItem.ccName & " · " & ThisItem.dep & " · " & {DATE("ThisItem.d")}', "varT.text2", 11,
            X="12", Y="28", Width="Parent.TemplateWidth - 24", Height="18", Visible=f"!({wide})"),
        lbl(f"{P}TblN3", 'If(IsBlank(ThisItem.comment), "Ingen kommentar", ThisItem.comment)', "varT.muted", 11,
            X="12", Y="48", Width="Parent.TemplateWidth - 24", Height="20", Visible=f"!({wide})", Wrap="false"),
    ]
    gal = gallery(f"{P}Tbl", TABLE_ITEMS, "If(Self.Width >= 760, 40, 70)", [
        mbox(f"{P}TblRowBg", [], fill='If(ThisItem.IsSelected && locPanel, varT.accentSoft, RGBA(0,0,0,0))', radius=10,
             X="4", Y="2", Width="Parent.TemplateWidth - 8", Height="Parent.TemplateHeight - 4"),
        Ctl(f"{P}TblSep", "Rectangle@2.3.0", {"Fill": "varT.border", "X": "12", "Y": "Parent.TemplateHeight - 1",
                                              "Width": "Parent.TemplateWidth - 24", "Height": "1"}),
    ] + row_cells + narrow_cells + [
        ghost_overlay(f"{P}TblHit", OPEN_PANEL, '"Åbn detaljer"', 10, X="4", Y="2",
                      Width="Parent.TemplateWidth - 8", Height="Parent.TemplateHeight - 4"),
    ], FillPortions="1")
    tools = box(f"{P}TblTools", [
        box(f"{P}SearchBox", [
            icon(f"{P}SearchIco", "search", "varT.hMuted", 16, AlignInContainer="AlignInContainer.Center"),
            text_input(f"{P}TxtSearch", '""', '"Søg i forsendelse, afsender eller kommentar"', FillPortions="1",
                       BorderThickness="0", Fill="RGBA(0,0,0,0)", HoverFill="RGBA(0,0,0,0)", DelayOutput="true",
                       FocusedBorderThickness="0"),
        ], "Horizontal", gap=4, pad=(0, 4, 0, 10), fill="varT.input", radius=10, border="varT.border",
            FillPortions="1", LayoutMinWidth="220", Height="38", align="LayoutAlignItems.Center"),
        box(f"{P}RatingBox", [
            dropdown(f"{P}DdRating", '["Alle karakterer", "5", "4", "3", "2", "1", "Uden karakter"]', "locFRating",
                     OnChange=f"UpdateContext({{locFRating: {P}DdRating.Selected.Value}})", FillPortions="1"),
        ], "Horizontal", Width="180", FillPortions="0", Height="38", LayoutMinWidth="160"),
    ], "Horizontal", gap=10, wrap=True, FillPortions="0", Height="auto")
    return card(f"{P}TblCard", "Kundesvar", "message", [
        tools,
        lbl(f"{P}TblScope",
            f'"Viser " & {INT("" + P + "Tbl.AllItemsCount")} & " af " & {INT("CountRows(colFbF)")} & '
            '" accepterede svar indlæst for " & Text(locFrom, "[$-en-US]dd/mm/yyyy") & " – " & '
            'Text(locTo, "[$-en-US]dd/mm/yyyy") & ". Søgning sker i de indlæste svar."',
            "varT.muted", 11, Height="16", FillPortions="0"),
        mbox(f"{P}TblHead", hdr_cells, fill="varT.card2", radius=10, Height="32", FillPortions="0",
             Visible=f"{P}Tbl.Width >= 760"),
        gal,
        empty_state(f"{P}TblEmpty", f"locLoaded && {P}Tbl.AllItemsCount = 0", '"Ingen svar fundet"',
                    '"Prøv en anden søgning, karakter eller periode."', "search"),
    ], 620, subtitle='"Seneste svar først · klik på en række for detaljer"')


def section(name, title, icon_key, rows, row_h=22):
    return box(name, [
        box(name + "H", [
            icon(name + "HI", icon_key, "varT.hAccent", 16, AlignInContainer="AlignInContainer.Center"),
            lbl(name + "HT", f'"{title}"', "varT.text", 13, "FontWeight.Semibold", FillPortions="1", Height="20"),
        ], "Horizontal", gap=8, Height="20", FillPortions="0", align="LayoutAlignItems.Center"),
    ] + rows, gap=6, pad=(12, 12, 12, 12), fill="varT.card2", radius=12, border="varT.border", FillPortions="0",
        Height=str(20 + 24 + 6 * len(rows) + row_h * len(rows)))


def side_panel():
    d = "locDetail"
    contact_phone = (f'If(IsBlank({d}.ReceiverPhone), "–", locShowContact, {d}.ReceiverPhone, '
                     f'"•••• " & Right({d}.ReceiverPhone, 2))')
    content = box(f"{P}PnlBody", [
        loading_banner(f"{P}PnlLoading", "locDetailBusy", '"Henter forsendelsesdetaljer…"'),
        banner(f"{P}PnlErr", "!IsBlank(locDetailError)", "locDetailError", "err", "alertCircle"),
        box(f"{P}PnlRating", [
            mbox(f"{P}PnlRatingTile", [
                lbl(f"{P}PnlRatingVal", RATING("locSel.rating"), 'If(locSel.hasRating, varT.text, varT.muted)', 26,
                    "FontWeight.Semibold", Align="Align.Center", X="0", Y="0", Width="Parent.Width",
                    Height="Parent.Height"),
            ], fill="varT.accentSoft", radius=14, Width="72", Height="64", FillPortions="0"),
            box(f"{P}PnlRatingTxt", [
                lbl(f"{P}PnlRatingT1", 'If(locSel.hasRating, "Accepteret tilfredshedsmåling (af 5)", "Svar uden numerisk karakter")',
                    "varT.text", 13, "FontWeight.Semibold", Height="20"),
                lbl(f"{P}PnlRatingT2", '"Modtaget " & ' + DT("locSel.respAt"), "varT.muted", 11, Height="18"),
            ], gap=2, FillPortions="1", justify="LayoutJustifyContent.Center"),
        ], "Horizontal", gap=12, Height="64", FillPortions="0", align="LayoutAlignItems.Center"),
        box(f"{P}PnlComment", [
            lbl(f"{P}PnlCommentH", '"Kundens kommentar"', "varT.muted", 11, "FontWeight.Semibold", Height="16"),
            lbl(f"{P}PnlCommentT", 'If(IsBlank(locSel.comment), "Ingen kommentar.", locSel.comment)', "varT.text", 13,
                Wrap="true", FillPortions="1", VerticalAlign="VerticalAlign.Top"),
        ], gap=6, pad=(12, 12, 12, 12), fill="varT.card2", radius=12, border="varT.border", FillPortions="0",
            Height="Max(96, 40 + 18 * RoundUp(Len(locSel.comment) / 48, 0))"),
        section(f"{P}PnlShip", "Forsendelse", "package", [
            kv_row(f"{P}PnlR1", "Forsendelsesnr.", "locSel.ship"),
            kv_row(f"{P}PnlR2", "Reference", f'Coalesce({d}.ShipmentReference, "–")'),
            kv_row(f"{P}PnlR3", "Afsender", 'Coalesce(' + SENDER("locSel.sender") + ', "–")'),
            kv_row(f"{P}PnlR4", "Leveringstype", TYPE_DA("locSel.typ")),
            kv_row(f"{P}PnlR5", "Status", f'Coalesce({d}.DeliveryStatus.Value, "–")'),
        ]),
        section(f"{P}PnlDel", "Levering", "truck", [
            kv_row(f"{P}PnlR6", "Leveringsdato", DATE("locSel.d")),
            kv_row(f"{P}PnlR7", "Depot", "locSel.dep"),
            kv_row(f"{P}PnlR8", "Vognmand", "locSel.ccName"),
            kv_row(f"{P}PnlR9", "Rute / stop", ROUTE("locSel.rt") + f' & " / stop " & Coalesce(Text({d}.StopNumber), "–")'),
            kv_row(f"{P}PnlR10", "Loop", f'Coalesce(Text({d}.LoopNumber), "–")'),
            kv_row(f"{P}PnlR11", "Tidsvindue / ETA", f'Coalesce({d}.TimeWindow, "–") & " / " & Coalesce({d}.ETA, "–")'),
        ]),
        section(f"{P}PnlRcv", "Modtager", "user", [
            kv_row(f"{P}PnlR12", "Navn", f'Coalesce({d}.ReceiverName, "–")'),
            kv_row(f"{P}PnlR13", "Postnummer", f'Coalesce({d}.ReceiverPostalCode, "–")'),
            kv_row(f"{P}PnlR14", "Telefon", contact_phone),
        ]),
        btn(f"{P}PnlShowContact", 'If(locShowContact, "Skjul telefonnummer", "Vis telefonnummer")',
            "UpdateContext({locShowContact: !locShowContact})", "secondary", FillPortions="0"),
        section(f"{P}PnlRem", "Registrerede bemærkninger", "info", [
            kv_row(f"{P}PnlR15", "Begrundelse", f'Coalesce({d}.Begrund, "Ingen bemærkninger")'),
        ], 40),
    # Fixed height (sheet minus header 72) so the area scrolls instead of growing with its content.
    ], gap=12, pad=(4, 20, 20, 20), scroll=True, FillPortions="0", Height="Parent.Height - 72")
    head = box(f"{P}PnlHead", [
        icon_tile(f"{P}PnlTile", "message", AlignInContainer="AlignInContainer.Center"),
        box(f"{P}PnlTitles", [
            lbl(f"{P}PnlTitle", '"Kundesvar"', "varT.text", 16, "FontWeight.Semibold", Height="24"),
            lbl(f"{P}PnlSub", '"Forsendelse " & locSel.ship', "varT.muted", 11, Height="16"),
        ], gap=0, FillPortions="1", justify="LayoutJustifyContent.Center"),
        mbox(f"{P}PnlClose", [
            icon(f"{P}PnlCloseIco", "x", "varT.hText2", 18, X="7", Y="7"),
            ghost_overlay(f"{P}PnlCloseHit", "UpdateContext({locPanel: false, locShowContact: false})", '"Luk"', 10),
        ], Width="32", Height="32", AlignInContainer="AlignInContainer.Center"),
    ], "Horizontal", gap=12, pad=(20, 20, 8, 20), Height="72", FillPortions="0", align="LayoutAlignItems.Center")
    return mbox(f"{P}Pnl", [
        Ctl(f"{P}PnlScrim", "Rectangle@2.3.0", {"Fill": "varT.scrim", "X": "0", "Y": "0", "Width": "Parent.Width",
                                                "Height": "Parent.Height",
                                                "OnSelect": "UpdateContext({locPanel: false, locShowContact: false})"}),
        box(f"{P}PnlSheet", [head, content], fill="varT.card", border="varT.border", radius=0,
            X="Parent.Width - Self.Width", Y="0", Width="Min(460, Parent.Width)", Height="Parent.Height",
            shadow="DropShadow.Bold"),
    ], X="0", Y="0", Width="Parent.Width", Height="Parent.Height", Visible="locPanel")


def build():
    body = [
        filter_bar(),
        loading_banner(f"{P}Loading", "locBusy", '"Opdaterer tilfredshedsmålinger…"'),
        banner(f"{P}Err", "!IsBlank(locError)", '"Data kunne ikke hentes. " & locError', "err", "alertCircle",
               btn(f"{P}ErrRetry", '"Prøv igen"', f"Select({P}BtnLoad)", "secondary", Width="100",
                   AlignInContainer="AlignInContainer.Center")),
        banner(f"{P}Inc", "locIncomplete",
               '"Mindst én dag eller uge ramte grænsen på " & RowLimit & " rækker. Tallene kan være ufuldstændige."',
               "warn", "alert"),
        kpis(),
        table_card(),
    ]
    name, props, children = build_screen(
        "scrFeedback", P, "fb", "Kundetilfredshed", '"Opdaterer tilfredshedsmålinger…"', body,
        overlays=[side_panel(), hidden_button(f"{P}BtnApply", APPLY)], onvisible=ONVISIBLE, load=LOAD,
        pause="locPanel")
    return name, props, children, ONVISIBLE, LOAD, {"BtnApply": APPLY, "Tbl row OnSelect": OPEN_PANEL}
