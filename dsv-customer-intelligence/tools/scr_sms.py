"""scrSMS — SMS-kontrol: operational review workspace for incoming survey responses."""
from pa import (box, mbox, lbl, icon, btn, gallery, hidden_button, datepicker, dropdown, text_input, wrap_height, Ctl,
                ghost_overlay)
from shell import (FIELD_H, build_screen, kpi_card, card, banner, loading_banner, empty_state, field, icon_tile, kv_row,
                   badge)
from fx import ROUTE, INT, DATE, DT, RATING, TYPE_DA, CCNAME

P = "sms"

UI_STATUS = ('If(ProcessingStatus.Value = "- Needs review" && (!IsBlank(ReviewedRating) || !IsBlank(ReviewedMasterID)), '
             '"Indsendt til flow", '
             'Coalesce(LookUp(ProcStatus, v = ProcessingStatus.Value).da, Coalesce(ProcessingStatus.Value, "Ukendt status")))')

ONVISIBLE = """UpdateContext({locActive: true, locShowLeave: false});
Set(varCanReview, DataSourceInfo('Survey Responses', DataSourceInfo.EditPermission));
If(
    IsBlank(locInit),
    UpdateContext(
        {
            locInit: true,
            locFrom: DateAdd(Today(), -30, TimeUnit.Days),
            locTo: Today(),
            locFStatus: "Kræver kontrol",
            locBusy: false,
            locLoaded: false,
            locIncomplete: false,
            locError: "",
            locPanel: false,
            locSubmitting: false,
            locSubmitted: false,
            locConfirmClose: false,
            locMatchBusy: false,
            locMatchError: ""
        }
    )
);
If(
    !locPanel &&
    (!locLoaded || IsBlank(locLastRefresh) || DateDiff(locLastRefresh, Now(), TimeUnit.Minutes) >= CacheMinutes),
    Select(%P%BtnLoad)
)"""

LOAD = """If(
    !locBusy,
    UpdateContext({locBusy: true, locError: ""});
    With(
        {wFrom: locFrom, wTo: locTo},
        IfError(
            // Weekly partitions (SMS replies are few per day), built as one table so the queries may run in parallel
            ClearCollect(
                colSmsRaw,
                Ungroup(
                    ForAll(
                        Sequence(RoundUp((DateDiff(wFrom, wTo, TimeUnit.Days) + 1) / 7, 0), 0) As part,
                        With(
                            {pA: DateAdd(wFrom, part.Value * 7, TimeUnit.Days), pB: Min(DateAdd(wFrom, part.Value * 7 + 7, TimeUnit.Days), DateAdd(wTo, 1, TimeUnit.Days))},
                            AddColumns(
                                ShowColumns(
                                    Filter('Survey Responses', ReceivedDate >= pA && ReceivedDate < pB),
                                    ID, Title, ShipmentID, SenderPhone, SurveyRating, SurveyComment, ReceivedDate,
                                    ProcessingStatus, MasterDeliveryID, ProcessingNotes, ReviewedRating, ReviewedDate, ReviewedMasterID
                                ),
                                pIdx, part.Value
                            )
                        )
                    ),
                    Value
                )
            );
            ClearCollect(colSmsMeta, AddColumns(GroupBy(colSmsRaw, pIdx, pRows), pN, CountRows(pRows)));
            ClearCollect(
                colSms,
                ForAll(
                    colSmsRaw,
                    {
                        id: ID,
                        title: Coalesce(Title, ""),
                        ship: Coalesce(ShipmentID, ""),
                        phone: Coalesce(SenderPhone, ""),
                        rating: SurveyRating,
                        msg: Coalesce(SurveyComment, Title, ""),
                        recvAt: ReceivedDate,
                        st: Coalesce(ProcessingStatus.Value, ""),
                        uiSt: """ + UI_STATUS + """,
                        mdId: MasterDeliveryID,
                        notes: Coalesce(ProcessingNotes, ""),
                        reviewed: ReviewedRating,
                        reviewedAt: ReviewedDate,
                        reviewedMd: ReviewedMasterID
                    }
                )
            );
            UpdateContext(
                {
                    locIncomplete: CountRows(Filter(colSmsMeta, pN >= RowLimit)) > 0,
                    locLoaded: true,
                    locLastRefresh: Now()
                }
            ),
            UpdateContext({locError: FirstError.Message})
        )
    );
    UpdateContext({locBusy: false})
)"""

ANVEND = """With(
    {nFrom: %P%DpFrom.SelectedDate, nTo: %P%DpTo.SelectedDate},
    If(
        IsBlank(nFrom) || IsBlank(nTo) || nFrom > nTo,
        Notify("Vælg en gyldig periode: startdato skal ligge før eller på slutdato.", NotificationType.Warning),
        DateDiff(nFrom, nTo, TimeUnit.Days) > 186,
        Notify("Vælg højst 6 måneder ad gangen.", NotificationType.Warning),
        UpdateContext({locFStatus: %P%DdStatus.Selected.Value});
        If(
            nFrom <> locFrom || nTo <> locTo,
            UpdateContext({locFrom: nFrom, locTo: nTo});
            Select(%P%BtnLoad)
        )
    )
)"""

OPEN_PANEL = """UpdateContext(
    {
        locSel: ThisItem,
        locPanel: true,
        locSubmitted: false,
        locSubmitting: false,
        locConfirmClose: false,
        locSelSt: ThisItem.st,
        locSelReviewed: ThisItem.reviewed,
        locSelReviewedAt: ThisItem.reviewedAt,
        locSelChosen: ThisItem.reviewedMd,
        locSelNotes: ThisItem.notes,
        locMatchBusy: true,
        locMatchError: ""
    }
);
Reset(%P%TxtRating);
// Matching shipment(s): exact link when the flow stored MasterDeliveryID, otherwise candidates by ShipmentID.
IfError(
    If(
        !IsBlank(ThisItem.mdId),
        ClearCollect(
            colSmsMatch,
            ShowColumns(Filter('Master Deliveries', ID = ThisItem.mdId), ID, ShipmentID, DeliveryDate, Depot, CourierCompany, RouteNumber, DeliveryStatus, DeliveryConfirmedBy, SurveyStatus, SurveyRating)
        ),
        !IsBlank(ThisItem.ship),
        ClearCollect(
            colSmsMatch,
            FirstN(
                ShowColumns(Filter('Master Deliveries', ShipmentID = ThisItem.ship), ID, ShipmentID, DeliveryDate, Depot, CourierCompany, RouteNumber, DeliveryStatus, DeliveryConfirmedBy, SurveyStatus, SurveyRating),
                10
            )
        ),
        Clear(colSmsMatch)
    ),
    Clear(colSmsMatch);
    UpdateContext({locMatchError: "Forsendelsen kunne ikke slås op: " & FirstError.Message})
);
UpdateContext({locMatchBusy: false})"""

RECHECK = """// Re-read the selected response so the panel shows the real backend state
IfError(
    With(
        {r: LookUp('Survey Responses', ID = locSel.id)},
        If(
            !IsBlank(r),
            UpdateContext(
                {
                    locSelSt: r.ProcessingStatus.Value,
                    locSelReviewed: r.ReviewedRating,
                    locSelReviewedAt: r.ReviewedDate,
                    locSelChosen: r.ReviewedMasterID,
                    locSelNotes: Coalesce(r.ProcessingNotes, "")
                }
            )
        )
    ),
    Notify("Status kunne ikke hentes: " & FirstError.Message, NotificationType.Error)
)"""

VALUE_EXPR = 'IfError(Value(Substitute(Trim(%P%TxtRating.Text), ",", "."), "en-US"), Blank())'
VALID_EXPR = ('IsMatch(Trim(%P%TxtRating.Text), "[0-9]+([.,][0-9]+)?") && !IsBlank(' + VALUE_EXPR + ') && '
              + VALUE_EXPR + ' >= 1 && ' + VALUE_EXPR + ' <= 5')

SUBMIT = """With(
    {t: Trim(%P%TxtRating.Text)},
    With(
        {vNew: IfError(Value(Substitute(t, ",", "."), "en-US"), Blank())},
        If(
            locSubmitting || locSubmitted,
            false,
            IsBlank(t),
            Notify("Indtast en karakter mellem 1 og 5.", NotificationType.Warning),
            !IsMatch(t, "[0-9]+([.,][0-9]+)?"),
            Notify("Karakteren skal være et tal, fx 4 eller 4,5.", NotificationType.Warning),
            IsBlank(vNew) || vNew < 1 || vNew > 5,
            Notify("Karakteren skal være mellem 1 og 5. Nul, negative tal og tal over 5 afvises.", NotificationType.Warning),
            UpdateContext({locSubmitting: true});
            IfError(
                // Re-read the LATEST version of the response before writing
                With(
                    {latest: LookUp('Survey Responses', ID = locSel.id)},
                    If(
                        IsBlank(latest),
                        Notify("Svaret findes ikke længere.", NotificationType.Error),
                        latest.ProcessingStatus.Value <> "- Needs review",
                        Notify("Svaret kræver ikke længere kontrol (status: " & Coalesce(LookUp(ProcStatus, v = latest.ProcessingStatus.Value).da, latest.ProcessingStatus.Value) & "). Intet er ændret.", NotificationType.Warning),
                        !IsBlank(latest.ReviewedRating),
                        Notify("Der er allerede indsendt en karakter (" & Text(latest.ReviewedRating, "[$-en-US]0.0#", "da-DK") & ") af en anden medarbejder. Intet er ændret.", NotificationType.Warning),
                        // Only ReviewedRating is written. The original SMS, SurveyRating and status are never touched.
                        // The 'Process Reviewed Survey Ratings' flow validates and accepts the rating into Master Deliveries.
                        IfError(
                            Patch('Survey Responses', latest, {ReviewedRating: vNew}),
                            Notify("Karakteren blev ikke gemt: " & FirstError.Message, NotificationType.Error),
                            UpdateContext({locSubmitted: true, locSubmittedValue: vNew});
                            Notify("Karakteren er indsendt til flowet. Svaret markeres først som behandlet, når flowet har godkendt den.", NotificationType.Success)
                        )
                    )
                ),
                Notify("Indsendelse mislykkedes: " & FirstError.Message, NotificationType.Error)
            );
            UpdateContext({locSubmitting: false});
            Select(%P%BtnRecheck)
        )
    )
)"""

# "Vælg denne" on a candidate shipment (several occurrences, the flow does not guess). Only ReviewedMasterID is written;
# the 'Process Reviewed Survey Ratings' flow confirms the delivery and accepts the rating on that occurrence only.
CHOOSE = """With(
    {cand: ThisItem, latest: LookUp('Survey Responses', ID = locSel.id)},
    If(
        IsBlank(latest),
        Notify("Svaret findes ikke længere.", NotificationType.Error),
        latest.ProcessingStatus.Value <> "- Needs review",
        Notify("Svaret kræver ikke længere kontrol. Intet er ændret.", NotificationType.Warning),
        !IsBlank(latest.ReviewedMasterID),
        Notify("En anden medarbejder har allerede valgt en forsendelse. Intet er ændret.", NotificationType.Warning),
        IfError(
            Patch('Survey Responses', latest, {ReviewedMasterID: cand.ID}),
            Notify("Valget blev ikke gemt: " & FirstError.Message, NotificationType.Error),
            UpdateContext({locSelChosen: cand.ID});
            Notify("Forsendelsen fra " & Text(cand.DeliveryDate, "dd/mm/yyyy") & " er valgt og sendt til flowet.", NotificationType.Success)
        )
    )
);
Select(%P%BtnRecheck)"""

CAN_CHOOSE = ('varCanReview && locSelSt = "- Needs review" && IsBlank(locSel.mdId) && IsBlank(locSelChosen) && '
              'CountRows(colSmsMatch) > 1')

CLOSE = """If(
    !IsBlank(Trim(%P%TxtRating.Text)) && !locSubmitted,
    UpdateContext({locConfirmClose: true}),
    UpdateContext({locPanel: false, locConfirmClose: false});
    Reset(%P%TxtRating);
    If(locSubmitted, Select(%P%BtnLoad))
)"""

GUARD = "locPanel && !IsBlank(Trim(%P%TxtRating.Text)) && !locSubmitted"

ITEMS = """SortByColumns(
    Filter(
        colSms,
        (locFStatus = "Alle" || uiSt = locFStatus) &&
        (IsBlank(%P%TxtSearch.Text) ||
            %P%TxtSearch.Text in ship ||
            Substitute(%P%TxtSearch.Text, " ", "") in Substitute(phone, " ", "") ||
            %P%TxtSearch.Text in msg)
    ),
    recvAt,
    SortOrder.Descending
)"""

STATUS_OPTIONS = ('["Kræver kontrol", "Indsendt til flow", "Afventer D-scan", "Ikke matchet", "Afventer behandling", '
                  '"Behandlet", "Dublet", "Alle"]')


def tone_color(st):
    return (f'Switch({st}, "Kræver kontrol", varT.warn, "Indsendt til flow", varT.info, "Afventer D-scan", varT.accent, '
            f'"Behandlet", varT.ok, "Ikke matchet", varT.err, "Afventer behandling", varT.info, varT.muted)')


def tone_soft(st):
    return (f'Switch({st}, "Kræver kontrol", varT.warnSoft, "Indsendt til flow", varT.infoSoft, "Afventer D-scan", '
            f'varT.accentSoft, "Behandlet", varT.okSoft, "Ikke matchet", varT.errSoft, "Afventer behandling", '
            f'varT.infoSoft, varT.card2)')


def kpis():
    def k(n, icon_key, title, st, tone):
        return kpi_card(f"{P}K{n}", icon_key, title, INT(f'CountRows(Filter(colSms, uiSt = "{st}"))'),
                        f'"Klik for at vise"', tone)

    cards = [
        kpi_card(f"{P}K0", "inbox", "Indlæste svar", INT("CountRows(colSms)"),
                 '"Modtaget " & Text(locFrom, "[$-en-US]dd/mm") & " – " & Text(locTo, "[$-en-US]dd/mm")', "info"),
        k(1, "alert", "Kræver kontrol", "Kræver kontrol", "warn"),
        k(2, "scan", "Afventer D-scan", "Afventer D-scan", "accent"),
        k(3, "check", "Behandlet", "Behandlet", "ok"),
        k(4, "send", "Indsendt til flow", "Indsendt til flow", "info"),
        k(5, "unlink", "Ikke matchet", "Ikke matchet", "err"),
        k(6, "copy", "Dublet", "Dublet", "info"),
    ]
    # Status KPIs are clickable filter shortcuts: the card is wrapped in a manual container with a click overlay.
    wrapped = [cards[0]]
    for c, st in zip(cards[1:], ["Kræver kontrol", "Afventer D-scan", "Behandlet", "Indsendt til flow", "Ikke matchet",
                                 "Dublet"]):
        c.props.update({"X": "0", "Y": "0", "Width": "Parent.Width", "Height": "Parent.Height"})
        for k in ("FillPortions", "LayoutMinWidth"):
            c.props.pop(k, None)
        wrapped.append(mbox(c.name + "Wrap", [
            c,
            ghost_overlay(c.name + "Hit", f'UpdateContext({{locFStatus: "{st}"}}); Reset({P}DdStatus)',
                          f'"Vis kun: {st}"', 16),
        ], FillPortions="1", LayoutMinWidth="150", Height="110"))
    cards = wrapped
    return box(f"{P}Kpis", cards, "Horizontal", gap=12, wrap=True, FillPortions="0",
               pad=(2, 2, 2, 2), Height="auto")


def filter_bar():
    return box(f"{P}Filters", [
        field(f"{P}FFrom", "Modtaget fra", datepicker(f"{P}DpFrom", "locFrom"), 140),
        field(f"{P}FTo", "Modtaget til", datepicker(f"{P}DpTo", "locTo"), 140),
        field(f"{P}FStatus", "Behandlingsstatus", dropdown(f"{P}DdStatus", STATUS_OPTIONS, "locFStatus",
                                                          OnChange=f"UpdateContext({{locFStatus: {P}DdStatus.Selected.Value}})"),
              170),
        box(f"{P}FSearch", [
            lbl(f"{P}FSearchL", '"Søg"', "varT.text2", 11, "FontWeight.Semibold", Height="16", FillPortions="0"),
            box(f"{P}SearchBox", [
                icon(f"{P}SearchIco", "search", "varT.hMuted", 16, AlignInContainer="AlignInContainer.Center"),
                text_input(f"{P}TxtSearch", '""', '"Forsendelse, telefon eller beskedtekst"', FillPortions="1",
                           BorderThickness="0", Fill="RGBA(0,0,0,0)", HoverFill="RGBA(0,0,0,0)", DelayOutput="true",
                           FocusedBorderThickness="0"),
            ], "Horizontal", gap=4, pad=(0, 4, 0, 10), fill="varT.input", radius=10, border="varT.border",
                Height="36", FillPortions="0", align="LayoutAlignItems.Center"),
        ], gap=4, FillPortions="2", LayoutMinWidth="220", Height="60", pad=(0, 2, 2, 2)),
        box(f"{P}FBtns", [
            btn(f"{P}BtnAnvend", '"Anvend"', ANVEND, "primary", FillPortions="1",
                DisplayMode="If(locBusy, DisplayMode.Disabled, DisplayMode.Edit)"),
        ], "Horizontal", Height=str(FIELD_H), align="LayoutAlignItems.End", pad=(2, 2, 2, 2), Width="120", FillPortions="0", LayoutMinWidth="120"),
    ], "Horizontal", gap=12, wrap=True, pad=(14, 16, 14, 16), fill="varT.cardA", radius=16, border="varT.border",
        FillPortions="0", Height="auto")


COLS = [("Modtaget", 0.00, 0.13, "Left"), ("Status", 0.13, 0.16, "Center"), ("Forsendelse", 0.29, 0.14, "Left"),
        ("Telefon", 0.43, 0.11, "Left"), ("Besked", 0.54, 0.34, "Left"), ("Auto-karakter", 0.88, 0.12, "Center")]


def queue_card():
    wide = "Parent.TemplateWidth >= 820"
    tw = "(Parent.TemplateWidth - 24)"

    def X(s):
        return f"12 + {tw} * {s}"

    def W(w):
        return f"{tw} * {w} - 8"

    masked = 'If(IsBlank(ThisItem.phone), "–", "•••• " & Right(ThisItem.phone, 4))'
    hdr = [lbl(f"{P}QH{i}", f'"{h}"', "varT.muted", 11, "FontWeight.Semibold", X=f"16 + (Parent.Width - 32) * {s}",
               Y="0", Width=f"(Parent.Width - 32) * {w}", Height="32", Align=f"Align.{a}")
           for i, (h, s, w, a) in enumerate(COLS)]
    cells = [
        lbl(f"{P}QRecv", DT("ThisItem.recvAt"), "varT.text2", 12, X=X(0), Y="0", Width=W(0.13), Height="44",
            Visible=wide),
        badge(f"{P}QSt", "ThisItem.uiSt", tone_color("ThisItem.uiSt"), tone_soft("ThisItem.uiSt"),
              width_expr=f"Min({W(0.16)}, 150)", X=f"{X(0.13)} + ({W(0.16)} - Self.Width) / 2", Y="10", Visible=wide),
        lbl(f"{P}QShip", 'If(IsBlank(ThisItem.ship), "Ukendt", ThisItem.ship)', "varT.text", 12, "FontWeight.Semibold",
            X=X(0.29), Y="0", Width=W(0.14), Height="44", Visible=wide),
        lbl(f"{P}QPhone", masked, "varT.text2", 12, X=X(0.43), Y="0", Width=W(0.11), Height="44", Visible=wide),
        lbl(f"{P}QMsg", "ThisItem.msg", "varT.text", 12, X=X(0.54), Y="0", Width=W(0.34), Height="44", Visible=wide,
            Wrap="false", Tooltip="ThisItem.msg"),
        lbl(f"{P}QRate", RATING("ThisItem.rating"), "varT.text", 13, "FontWeight.Semibold", X=X(0.88), Y="0",
            Width=W(0.12), Height="44", Align="Align.Center", Visible=wide),
        # narrow
        badge(f"{P}QNSt", "ThisItem.uiSt", tone_color("ThisItem.uiSt"), tone_soft("ThisItem.uiSt"), X="12", Y="8",
              Visible=f"!({wide})"),
        lbl(f"{P}QN1", f'ThisItem.ship & " · " & {DT("ThisItem.recvAt")}', "varT.text2", 11, X="12", Y="36",
            Width="Parent.TemplateWidth - 24", Height="18", Visible=f"!({wide})"),
        lbl(f"{P}QN2", "ThisItem.msg", "varT.text", 12, X="12", Y="56", Width="Parent.TemplateWidth - 24", Height="20",
            Visible=f"!({wide})", Wrap="false"),
        Ctl(f"{P}QSep", "Rectangle@2.3.0", {"Fill": "varT.border", "X": "12", "Y": "Parent.TemplateHeight - 1",
                                            "Width": "Parent.TemplateWidth - 24", "Height": "1"}),
        ghost_overlay(f"{P}QHit", OPEN_PANEL, '"Åbn kontrol"', 10, X="4", Y="2", Width="Parent.TemplateWidth - 8",
                      Height="Parent.TemplateHeight - 4"),
    ]
    return card(f"{P}Queue", "Svarkø", "sms", [
        lbl(f"{P}QScope",
            f'"Viser " & {INT("" + P + "QGal.AllItemsCount")} & " af " & {INT("CountRows(colSms)")} & '
            '" svar modtaget " & Text(locFrom, "[$-en-US]dd/mm/yyyy") & " – " & Text(locTo, "[$-en-US]dd/mm/yyyy") & '
            '". Søgning og statusfilter virker på de indlæste svar."', "varT.muted", 11, Height="16", FillPortions="0"),
        mbox(f"{P}QHead", hdr, fill="varT.card2", radius=10, Height="32", FillPortions="0",
             Visible=f"{P}QGal.Width >= 820"),
        gallery(f"{P}QGal", ITEMS, "If(Self.Width >= 820, 44, 80)", cells, FillPortions="1"),
        empty_state(f"{P}QEmpty", f"locLoaded && {P}QGal.AllItemsCount = 0",
                    'If(locFStatus = "Kræver kontrol", "Ingen svar kræver kontrol", "Ingen svar fundet")',
                    '"Ingen svar matcher status, søgning og periode."', "check"),
    ], 640)


def panel():
    can_edit = ('varCanReview && locSelSt = "- Needs review" && IsBlank(locSelReviewed) && !locSubmitted && '
                '!locSubmitting')
    live_status = ('If(locSubmitted && locSelSt = "- Needs review", "Indsendt til flow", '
                   'locSelSt = "- Needs review" && !IsBlank(locSelReviewed), "Indsendt til flow", '
                   'Coalesce(LookUp(ProcStatus, v = locSelSt).da, locSelSt))')
    v = VALUE_EXPR
    validation_msg = (
        f'If(IsBlank(Trim({P}TxtRating.Text)), "Indtast 1–5. Decimaler med komma eller punktum er tilladt (fx 4,5).", '
        f'!IsMatch(Trim({P}TxtRating.Text), "[0-9]+([.,][0-9]+)?"), "Ugyldig værdi – kun tal er tilladt.", '
        f'{v} < 1 || {v} > 5, "Karakteren skal være mellem 1 og 5.", '
        f'"Gyldig karakter: " & Text({v}, "[$-en-US]0.0#", "da-DK") & " / 5")'
    ).replace("%P%", P)
    valid = VALID_EXPR.replace("%P%", P)
    tw = f'Parent.TemplateWidth - If(({CAN_CHOOSE}) || ThisItem.ID = locSelChosen, 100, 0)'
    match_gal = gallery(f"{P}MGal", "colSmsMatch", 64, [
        lbl(f"{P}MG1", f'ThisItem.ShipmentID & " · " & {DATE("ThisItem.DeliveryDate")}', "varT.text", 12,
            "FontWeight.Semibold", X="0", Y="4", Width=tw, Height="20"),
        lbl(f"{P}MG2", f'ThisItem.Depot.Value & " · " & {CCNAME("ThisItem.CourierCompany")} & " · " & ' + ROUTE("ThisItem.Title") + '',
            "varT.text2", 11, X="0", Y="24", Width=tw, Height="18"),
        lbl(f"{P}MG3", '"Levering: " & ThisItem.DeliveryStatus.Value & '
                       'If(ThisItem.DeliveryConfirmedBy.Value = "SMS-svar", " (bekræftet via SMS-svar)", '
                       'ThisItem.DeliveryConfirmedBy.Value = "Konflikt", " (konflikt med D-scan)", "") & '
                       '" · Survey: " & ThisItem.SurveyStatus.Value & '
                       'If(IsBlank(ThisItem.SurveyRating), "", " (" & Text(ThisItem.SurveyRating, "[$-en-US]0.0#", "da-DK") & ")")',
            "varT.muted", 11, X="0", Y="42", Width=tw, Height="18"),
        btn(f"{P}MGChoose", '"Vælg denne"', CHOOSE.replace("%P%", P), "secondary", X="Parent.TemplateWidth - 92", Y="16",
            Width="92", Height="30", Visible=CAN_CHOOSE),
        lbl(f"{P}MGChosen", '"✓ Valgt"', "varT.ok", 12, "FontWeight.Semibold", X="Parent.TemplateWidth - 92", Y="20",
            Width="92", Height="22", Align="Align.Right", Visible="ThisItem.ID = locSelChosen"),
        Ctl(f"{P}MGSep", "Rectangle@2.3.0", {"Fill": "varT.border", "X": "0", "Y": "Parent.TemplateHeight - 1",
                                             "Width": "Parent.TemplateWidth", "Height": "1"}),
    ], Height="Min(3, Max(1, CountRows(colSmsMatch))) * 64", FillPortions="0", Visible="CountRows(colSmsMatch) > 0")

    body = box(f"{P}PBody", [
        box(f"{P}PStatusRow", [
            badge(f"{P}PSt", live_status, tone_color(live_status), tone_soft(live_status),
                  AlignInContainer="AlignInContainer.Center"),
            lbl(f"{P}PRecv", '"Modtaget " & ' + DT("locSel.recvAt"), "varT.muted", 11, FillPortions="1", Height="24",
                Align="Align.Right"),
        ], "Horizontal", gap=8, Height="24", FillPortions="0", align="LayoutAlignItems.Center"),
        box(f"{P}PMsg", [
            box(f"{P}PMsgH", [
                icon(f"{P}PMsgI", "message", "varT.hAccent", 16, AlignInContainer="AlignInContainer.Center"),
                lbl(f"{P}PMsgT", '"Original SMS (uændret)"', "varT.text", 13, "FontWeight.Semibold", FillPortions="1",
                    Height="20"),
            ], "Horizontal", gap=8, Height="20", FillPortions="0", align="LayoutAlignItems.Center"),
            # Only the message scrolls: the label grows with the text inside a scroll area that fills the box.
            box(f"{P}PMsgScroll", [
                lbl(f"{P}PMsgBody", 'If(IsBlank(locSel.msg), "(tom besked)", locSel.msg)', "varT.text", 14, Wrap="true",
                    AutoHeight="true", Height="24", FillPortions="0", VerticalAlign="VerticalAlign.Top"),
            ], scroll=True, FillPortions="1"),
        ], gap=8, pad=(12, 12, 12, 12), fill="varT.card2", radius=12, border="varT.border", FillPortions="0",
            Height="200"),
        box(f"{P}PFacts", [
            kv_row(f"{P}PF1", "Forsendelse", 'If(IsBlank(locSel.ship), "Ikke fundet i SMS", locSel.ship)'),
            kv_row(f"{P}PF2", "Afsender", 'If(IsBlank(locSel.phone), "–", locSel.phone)'),
            kv_row(f"{P}PF3", "Auto-karakter", 'If(IsBlank(locSel.rating), "Ingen sikker karakter fundet", '
                                                + RATING("locSel.rating") + ' & " / 5")'),
            kv_row(f"{P}PF4", "Indsendt karakter", 'If(IsBlank(locSelReviewed), "–", '
                                                   'Text(locSelReviewed, "[$-en-US]0.0#", "da-DK") & " / 5" & '
                                                   'If(IsBlank(locSelReviewedAt), "", " (" & '
                                                   + DT("locSelReviewedAt") + ' & ")"))'),
            # The flow writes the notes with leading tabs/line breaks (seen 09/12/2026): show them as one clean line.
            kv_row(f"{P}PF5", "Behandlingsnoter",
                   'With({n: Trim(Substitute(Substitute(Substitute(Substitute(locSelNotes, Char(9), " "), Char(10), " "), '
                   'Char(13), " "), Char(160), " "))}, If(IsBlank(n), "–", n))'),
        ], gap=6, pad=(12, 12, 12, 12), fill="varT.card2", radius=12, border="varT.border", FillPortions="0",
            Height="24 + 4 * 22 + 44 + 4 * 6"),
        box(f"{P}PMatch", [
            box(f"{P}PMatchH", [
                icon(f"{P}PMatchI", "package", "varT.hAccent", 16, AlignInContainer="AlignInContainer.Center"),
                lbl(f"{P}PMatchT", 'If(IsBlank(locSel.mdId), "Mulige forsendelser (" & CountRows(colSmsMatch) & ")", '
                                   '"Matchet forsendelse")', "varT.text", 13, "FontWeight.Semibold", FillPortions="1",
                    Height="20"),
            ], "Horizontal", gap=8, Height="20", FillPortions="0", align="LayoutAlignItems.Center"),
            loading_banner(f"{P}PMatchLoad", "locMatchBusy", '"Slår forsendelse op…"'),
            lbl(f"{P}PMatchErr", "locMatchError", "varT.err", 11, Height="32", Wrap="true", FillPortions="0",
                Visible="!IsBlank(locMatchError)"),
            lbl(f"{P}PMatchNone", '"Ingen forsendelse fundet med dette forsendelsesnummer."', "varT.muted", 12,
                Height="20", FillPortions="0", Visible="!locMatchBusy && CountRows(colSmsMatch) = 0"),
            lbl(f"{P}PMatchMulti", '"Flere mulige forsendelser – flowet gætter ikke. Kontrollér dato og telefonnummer, og vælg den rigtige."',
                "varT.warn", 11, Height="32", Wrap="true", FillPortions="0",
                Visible="IsBlank(locSel.mdId) && CountRows(colSmsMatch) > 1"),
            match_gal,
        ], gap=8, pad=(12, 12, 12, 12), fill="varT.card2", radius=12, border="varT.border", FillPortions="0",
            Height="If(locMatchBusy, 100, 56 + If(CountRows(colSmsMatch) = 0, 28, Min(3, CountRows(colSmsMatch)) * 64) + "
                   "If(IsBlank(locSel.mdId) && CountRows(colSmsMatch) > 1, 40, 0) + If(IsBlank(locMatchError), 0, 40))"),
        # Review form
        box(f"{P}PForm", [
            box(f"{P}PFormH", [
                icon(f"{P}PFormI", "star", "varT.hWarn", 16, AlignInContainer="AlignInContainer.Center"),
                lbl(f"{P}PFormT", '"Kontrolleret karakter"', "varT.text", 13, "FontWeight.Semibold", FillPortions="1",
                    Height="20"),
            ], "Horizontal", gap=8, Height="20", FillPortions="0", align="LayoutAlignItems.Center"),
            lbl(f"{P}PFormLock",
                'If(!varCanReview, "Du har ikke rettighed til at indsende karakterer.", '
                'locSubmitted, "Indsendt: " & Text(locSubmittedValue, "[$-en-US]0.0#", "da-DK") & " / 5. Afventer flowets behandling – brug Tjek status.", '
                'locSelSt <> "- Needs review", "Svaret kræver ikke kontrol og kan ikke ændres her.", '
                '!IsBlank(locSelReviewed), "Der er allerede indsendt en karakter for dette svar.", "")',
                "varT.text2", 12, Height="36", Wrap="true", FillPortions="0", Visible=f"!({can_edit})"),
            text_input(f"{P}TxtRating", '""', '"Fx 5 eller 4,5"', FillPortions="0", Height="40", Size="15",
                       DisplayMode=f"If({can_edit}, DisplayMode.Edit, DisplayMode.Disabled)",
                       BorderColor=f'If(IsBlank(Trim({P}TxtRating.Text)) || {valid}, varT.border, varT.err)'),
            lbl(f"{P}PFormVal", validation_msg,
                f'If(IsBlank(Trim({P}TxtRating.Text)), varT.muted, {valid}, varT.ok, varT.err)', 11, Height="18",
                FillPortions="0", Visible=can_edit),
            box(f"{P}PFormBtns", [
                btn(f"{P}BtnSubmit", 'If(locSubmitting, "Indsender…", "Indsend karakter")', SUBMIT, "primary",
                    FillPortions="1",
                    DisplayMode=f"If({can_edit} && {valid}, DisplayMode.Edit, DisplayMode.Disabled)"),
                btn(f"{P}BtnRecheckUi", '"Tjek status"', f"Select({P}BtnRecheck)", "secondary", Width="110",
                    FillPortions="0"),
            ], "Horizontal", gap=8, Height="36", FillPortions="0"),
        ], gap=8, pad=(12, 12, 12, 12), fill="varT.card2", radius=12, border="varT.warn", FillPortions="0",
            Height=f"20 + 24 + 36 + 40 + 8 * 3 + If({can_edit}, 18 + 8, 36)"),
    # Fixed height (sheet minus header 72 and footer 64). The panel itself does not scroll; the message box takes the
    # space left over and only the SMS text scrolls (requested 09/12/2026).
    ], gap=12, pad=(4, 20, 20, 20), FillPortions="0", Height="Parent.Height - 136")

    head = box(f"{P}PHead", [
        icon_tile(f"{P}PTile", "sms", "varT.hWarn", "varT.warnSoft", AlignInContainer="AlignInContainer.Center"),
        box(f"{P}PTitles", [
            lbl(f"{P}PTitle", '"Kontrol af SMS-svar"', "varT.text", 16, "FontWeight.Semibold", Height="24"),
            lbl(f"{P}PSub", '"Svar-ID " & locSel.id', "varT.muted", 11, Height="16"),
        ], gap=0, FillPortions="1", justify="LayoutJustifyContent.Center"),
        mbox(f"{P}PClose", [
            icon(f"{P}PCloseIco", "x", "varT.hText2", 18, X="7", Y="7"),
            ghost_overlay(f"{P}PCloseHit", CLOSE, '"Luk kontrol"', 10),
        ], Width="32", Height="32", AlignInContainer="AlignInContainer.Center"),
    ], "Horizontal", gap=12, pad=(20, 20, 8, 20), Height="72", FillPortions="0", align="LayoutAlignItems.Center")

    footer = box(f"{P}PFoot", [
        btn(f"{P}BtnClose", '"Luk kontrol"', CLOSE, "secondary", FillPortions="1"),
    ], "Horizontal", gap=8, pad=(12, 20, 16, 20), Height="64", FillPortions="0")

    confirm = mbox(f"{P}PConfirm", [
        Ctl(f"{P}PConfirmScrim", "Rectangle@2.3.0", {"Fill": "varT.scrim", "X": "0", "Y": "0", "Width": "Parent.Width",
                                                     "Height": "Parent.Height"}),
        box(f"{P}PConfirmCard", [
            lbl(f"{P}PConfirmT", '"Kassér indtastet karakter?"', "varT.text", 15, "FontWeight.Semibold", Height="22",
                FillPortions="0"),
            lbl(f"{P}PConfirmM", '"Karakteren er ikke indsendt. Hvis du lukker, går indtastningen tabt."', "varT.text2",
                12, Height="36", Wrap="true", FillPortions="0"),
            box(f"{P}PConfirmBtns", [
                btn(f"{P}PConfirmStay", '"Fortsæt kontrol"', "UpdateContext({locConfirmClose: false})", "secondary",
                    FillPortions="1"),
                btn(f"{P}PConfirmGo", '"Kassér og luk"',
                    f"UpdateContext({{locConfirmClose: false, locPanel: false}}); Reset({P}TxtRating)", "danger",
                    FillPortions="1"),
            ], "Horizontal", gap=8, Height="36", FillPortions="0"),
        ], gap=12, pad=(16, 16, 16, 16), fill="varT.card", radius=14, border="varT.border",
            X="(Parent.Width - Self.Width) / 2", Y="(Parent.Height - Self.Height) / 2", Width="Min(360, Parent.Width - 32)",
            Height="150", shadow="DropShadow.Bold"),
    ], X="0", Y="0", Width="Parent.Width", Height="Parent.Height", Visible="locConfirmClose")

    sheet = mbox(f"{P}PSheet", [
        box(f"{P}PSheetCol", [head, body, footer], X="0", Y="0", Width="Parent.Width", Height="Parent.Height"),
        confirm,
    ], fill="varT.card", border="varT.border", X="Parent.Width - Self.Width", Y="0", Width="Min(500, Parent.Width)",
        Height="Parent.Height", shadow="DropShadow.Bold")

    return mbox(f"{P}Pnl", [
        # The scrim does NOT close the panel (prevents accidental loss of a typed rating).
        Ctl(f"{P}PnlScrim", "Rectangle@2.3.0", {"Fill": "varT.scrim", "X": "0", "Y": "0", "Width": "Parent.Width",
                                                "Height": "Parent.Height"}),
        sheet,
    ], X="0", Y="0", Width="Parent.Width", Height="Parent.Height", Visible="locPanel")


def build():
    body = [
        filter_bar(),
        loading_banner(f"{P}Loading", "locBusy", '"Henter SMS-besvarelser…"'),
        banner(f"{P}Err", "!IsBlank(locError)", '"Data kunne ikke hentes. " & locError', "err", "alertCircle",
               btn(f"{P}ErrRetry", '"Prøv igen"', f"Select({P}BtnLoad)", "secondary", Width="100",
                   AlignInContainer="AlignInContainer.Center")),
        banner(f"{P}Inc", "locIncomplete",
               '"Mindst én dag ramte grænsen på " & RowLimit & " rækker. Listen kan være ufuldstændig – vælg en kortere periode."',
               "warn", "alert"),
        banner(f"{P}NoPerm", "!varCanReview",
               '"Du kan se svarene, men har ikke skriverettighed til Survey Responses og kan derfor ikke indsende karakterer."',
               "info", "lock"),
        kpis(),
        queue_card(),
    ]
    guard = GUARD.replace("%P%", P)
    name, props, children = build_screen(
        "scrSMS", P, "sms", "SMS-kontrol", '"Henter SMS-besvarelser…"', body,
        overlays=[panel(), hidden_button(f"{P}BtnRecheck", RECHECK)], onvisible=ONVISIBLE, load=LOAD,
        guard=guard, pause="locPanel", has_leave_dialog=True,
        leave_cleanup=f"UpdateContext({{locPanel: false, locConfirmClose: false}});\nReset({P}TxtRating);\n", auto_refresh=True)
    return name, props, children, ONVISIBLE, LOAD, {"Row OnSelect (open review)": OPEN_PANEL,
                                                    "BtnSubmit": SUBMIT, "BtnRecheck": RECHECK, "Close": CLOSE}
