"""
Reusable Power Fx snippets: Danish formatting, courier-name lookup, partitioned
SharePoint loaders and SVG chart generators.

All numbers rendered into SVG use the invariant "[$-en-US]" format and the
"en-US" output language so that Danish decimal commas never corrupt SVG
coordinates. All user-facing numbers use "da-DK" output (comma decimals,
dot thousands separators).
"""


# ---------------------------------------------------------------------------
# Danish formatting
# ---------------------------------------------------------------------------
def INT(x):
    return f'Text({x}, "[$-en-US]#,##0", "da-DK")'


def AVG(x):
    return f'Text({x}, "[$-en-US]0.00", "da-DK")'


def DELTA(kind, cur, prev, ok):
    """Change versus the previous period as (text, colour) for a KPI card. kind: 'avg' = difference in rating
    points (0,00), 'pct' = relative change in %, 'pp' = difference in percentage points. `ok` is the condition
    under which a comparison is meaningful (both periods have data); otherwise the text is blank."""
    d = {"avg": f"({cur}) - ({prev})", "pct": f"(({cur}) / ({prev}) - 1) * 100", "pp": f"(({cur}) - ({prev})) * 100"}[kind]
    fmt = {"avg": "0.00", "pct": "0", "pp": "0.0"}[kind]
    unit = {"avg": "", "pct": " %", "pp": " pp"}[kind]
    text = (f'If(!({ok}), "", With({{wD: {d}}}, If(wD >= 0, "+", "−") & '
            f'Text(Abs(wD), "[$-en-US]{fmt}", "da-DK") & "{unit}"))')
    color = f'If(!({ok}), varT.muted, With({{wD: {d}}}, If(Abs(wD) < 0.005, varT.muted, wD > 0, varT.ok, varT.err)))'
    return text, color


def PCT(x):
    return f'Text(({x}) * 100, "[$-en-US]0.0", "da-DK") & " %"'


def RATING(x):
    """Individual rating: 5 -> "5", 4.5 -> "4,5", 4.75 -> "4,75"."""
    return (f'If(IsBlank({x}), "–", Mod({x}, 1) = 0, Text({x}, "[$-en-US]0", "da-DK"), '
            f'Text({x}, "[$-en-US]0.0#", "da-DK"))')


def DATE(x):
    return f'Text({x}, "[$-en-US]dd/mm/yyyy")'


def DT(x):
    return f'Text({x}, "[$-en-US]dd/mm/yyyy hh:mm")'


def DKK(x):
    return f'Text({x}, "[$-en-US]#,##0", "da-DK") & " kr."'


def N(x):
    """Invariant number for SVG attributes."""
    return f'Text({x}, "[$-en-US]0.0", "en-US")'


def CCNAME(code_expr):
    """Translate a courier code to the display name from 'Courier Companies' (colCourierMap)."""
    return (
        f'With({{wCc: Lower(Trim({code_expr}))}}, If(IsBlank(wCc), "Ukendt vognmand", '
        'Coalesce(LookUp(colCourierMap, code = wCc).name, "Ukendt vognmand (" & wCc & ")")))'
    )


def RT_KEY(expr):
    """Route key without the date suffix: "Skanikast7 - 02-12" -> "Skanikast7" (DSV route naming, 02/12/2026).
    Applied when rows are loaded so the same route on different days groups together (bonus, route tables)."""
    return (f'With({{wRk: Coalesce(Trim({expr}), "")}}, '
            f'Trim(If(Coalesce(Find(" - ", wRk), 0) > 0, Left(wRk, Find(" - ", wRk) - 1), wRk)))')


def SENDER(expr):
    """Customer group of a Sender: "Ellos Denmark A/S (2)" -> "Ellos Denmark A/S" (numbered variants form one
    customer; same rule as BuildDsvReport.senderGroup). App.Formulas SenderNames can override single names."""
    return (f'With({{wSn: Trim({expr})}}, Coalesce(LookUp(SenderNames, raw = wSn).name, '
            f'Trim(Match(wSn, "^(?<g>.+?)\\s*\\(\\d+\\)$").g), wSn))')


def ROUTE(expr):
    """Route label: the route name without date suffix ("Skanikast7"). Only a bare number gets "Rute " in front
    ("7" -> "Rute 7"); names are shown as they are, so "Rute 7" never becomes "Rute Rute 7"."""
    return (f'With({{wRt: {RT_KEY(expr)}}}, If(IsBlank(wRt), "Ukendt rute", IsNumeric(wRt), "Rute " & wRt, wRt))')


def TYPE_DA(v):
    return f'Coalesce(LookUp(DeliveryTypes, v = {v}).da, "Ukendt")'


def RATING_TONE_HEX(x):
    return (f'If({x} >= 4.5, varT.hOk, {x} >= 3.5, varT.hAccent, {x} >= 2.5, varT.hWarn, varT.hErr)')


def RATING_TONE(x):
    return (f'If({x} >= 4.5, varT.ok, {x} >= 3.5, varT.accent, {x} >= 2.5, varT.warn, varT.err)')


# ---------------------------------------------------------------------------
# Partitioned loaders
# ---------------------------------------------------------------------------
STATS_COLUMNS = ("StatisticsDate, Depot, CourierCompany, RouteNumber, DeliveryType, TotalStops, CompletedStops, "
                 "PendingStops, FailedDeliveries, FailedPickups, UnknownStatusStops, SurveyResponses, RatedResponses, "
                 "RatingSum, Rating1, Rating2, Rating3, Rating4, Rating5, CommentCount, LastCalculated")


def load_stats(raw, meta, out, frm, to, days=7):
    """Load 'Delivery Statistics' rows between frm and to (inclusive) in partitions of `days` days.
    Each partition is one delegated query. `meta` receives the row count per partition so that a
    partition that reached the row limit can be detected (= potentially incomplete data)."""
    # The partitions are built as one table (ForAll returns a table per partition, Ungroup flattens them):
    # no collection is changed inside ForAll, so Power Apps may run the queries in parallel.
    return f"""ClearCollect(
    {raw},
    Ungroup(
        ForAll(
            Sequence(RoundUp((DateDiff({frm}, {to}, TimeUnit.Days) + 1) / {days}, 0), 0) As part,
            With(
                {{
                    pA: DateAdd({frm}, part.Value * {days}, TimeUnit.Days),
                    pB: DateAdd({frm}, part.Value * {days} + {days}, TimeUnit.Days)
                }},
                AddColumns(
                    ShowColumns(
                        Filter('Delivery Statistics', StatisticsDate >= pA && StatisticsDate < pB && StatisticsDate <= {to}),
                        {STATS_COLUMNS}
                    ),
                    pIdx, part.Value
                )
            )
        ),
        Value
    )
);
ClearCollect({meta}, AddColumns(GroupBy({raw}, pIdx, pRows), pN, CountRows(pRows)));
ClearCollect(
    {out},
    ForAll(
        {raw},
        {{
            d: StatisticsDate,
            dep: Coalesce(Depot.Value, "Ukendt"),
            cc: Lower(Trim(CourierCompany)),
            ccName: {CCNAME('CourierCompany')},
            rt: {RT_KEY('RouteNumber')},
            typ: Coalesce(DeliveryType.Value, "Unknown"),
            tot: Coalesce(TotalStops, 0),
            comp: Coalesce(CompletedStops, 0),
            pend: Coalesce(PendingStops, 0),
            fDel: Coalesce(FailedDeliveries, 0),
            fPick: Coalesce(FailedPickups, 0),
            unk: Coalesce(UnknownStatusStops, 0),
            resp: Coalesce(SurveyResponses, 0),
            rated: Coalesce(RatedResponses, 0),
            rsum: Coalesce(RatingSum, 0),
            r1: Coalesce(Rating1, 0),
            r2: Coalesce(Rating2, 0),
            r3: Coalesce(Rating3, 0),
            r4: Coalesce(Rating4, 0),
            r5: Coalesce(Rating5, 0),
            comm: Coalesce(CommentCount, 0),
            calc: LastCalculated
        }}
    )
)"""


RATED_COLUMNS = ("ID, ShipmentID, DeliveryDate, Depot, CourierCompany, RouteNumber, DeliveryType, DeliveryStatus, "
                 "Sender, SurveyStatus, SurveyRating, SurveyComment, SurveyResponseDate")


def load_accepted(raw, meta, out, frm, to, extra_filter="", days=7, dscan_only=False):
    """Load accepted survey responses (SurveyStatus = Received) directly from 'Master Deliveries'
    in weekly partitions (only rows with a reply are read, a few per week; a partition that reaches the row
    limit still marks the result as incomplete). Only rows linked to a confirmed delivery (Done / Delivered) are kept as valid.

    dscan_only (bonus): a delivery confirmed only by the customer's SMS reply (DeliveryConfirmedBy = "SMS-svar") counts
    once the D-scan list has confirmed it. Blank (historical rows) counts as D-scan."""
    cols = RATED_COLUMNS + (", DeliveryConfirmedBy" if dscan_only else "")
    keep = 'DeliveryStatus.Value = "Done" || DeliveryStatus.Value = "Delivered"'
    if dscan_only:
        keep = f'({keep}) && Coalesce(DeliveryConfirmedBy.Value, "D-scan") = "D-scan"'
    return f"""ClearCollect(
    {raw},
    Ungroup(
        ForAll(
            Sequence(RoundUp((DateDiff({frm}, {to}, TimeUnit.Days) + 1) / {days}, 0), 0) As part,
            With(
                {{
                    pA: DateAdd({frm}, part.Value * {days}, TimeUnit.Days),
                    pB: DateAdd({frm}, part.Value * {days} + {days}, TimeUnit.Days)
                }},
                AddColumns(
                    ShowColumns(
                        Filter(
                            'Master Deliveries',
                            DeliveryDate >= pA && DeliveryDate < pB && DeliveryDate <= {to} &&
                            SurveyStatus.Value = "Received"{extra_filter}
                        ),
                        {cols}
                    ),
                    pIdx, part.Value
                )
            )
        ),
        Value
    )
);
ClearCollect({meta}, AddColumns(GroupBy({raw}, pIdx, pRows), pN, CountRows(pRows)));
ClearCollect(
    {out},
    ForAll(
        Filter({raw}, {keep}),
        {{
            id: ID,
            ship: ShipmentID,
            d: DeliveryDate,
            dep: Coalesce(Depot.Value, "Ukendt"),
            cc: Lower(Trim(CourierCompany)),
            ccName: {CCNAME('CourierCompany')},
            // Master Deliveries.RouteNumber is the renamed Title column: in a collection the field is Title
            rt: {RT_KEY('Title')},
            typ: Coalesce(DeliveryType.Value, "Unknown"),
            sender: Coalesce(Sender, ""),
            rating: If(!IsBlank(SurveyRating) && SurveyRating >= 1 && SurveyRating <= 5, SurveyRating, Blank()),
            hasRating: !IsBlank(SurveyRating) && SurveyRating >= 1 && SurveyRating <= 5,
            comment: Coalesce(Trim(SurveyComment), ""),
            respAt: SurveyResponseDate
        }}
    )
)"""


# ---------------------------------------------------------------------------
# SVG charts (Power Fx expressions for an Image control's Image property)
# ---------------------------------------------------------------------------
def svg_open():
    return ("\"<svg xmlns='http://www.w3.org/2000/svg' width='\" & " + N("w") + " & \"' height='\" & " + N("h")
            + " & \"' viewBox='0 0 \" & " + N("w") + " & \" \" & " + N("h") + " & \"' font-family='Segoe UI, sans-serif'>\"")


def area_chart(src, date_col="d", num="rs", den="rn"):
    """Satisfaction trend: y fixed 1..5. Only days with ratings are plotted; days without ratings
    are not shown as zero. X axis is proportional to calendar time so gaps remain visible."""
    return f"""With(
    {{w: Self.Width, h: Self.Height, pts: SortByColumns(Filter({src}, {den} > 0), {date_col})}},
    With(
        {{n: CountRows(pts), d0: First(pts).{date_col}, d1: Last(pts).{date_col}, pl: 34, pr: 16, pt: 14, pb: 28}},
        With(
            {{sw: (w - pl - pr) / (DateDiff(d0, d1, TimeUnit.Days) + 1), iw: w - pl - pr, ih: h - pt - pb}},
            With(
                {{
                    xy: ForAll(
                        pts,
                        {{
                            px: pl + sw * (DateDiff(d0, {date_col}, TimeUnit.Days) + 0.5),
                            py: pt + ih * (5 - {num} / {den}) / 4
                        }}
                    )
                }},
                "data:image/svg+xml;utf8," & EncodeUrl(
                    {svg_open()} &
                    "<defs><linearGradient id='ga' x1='0' y1='0' x2='0' y2='1'><stop offset='0%' stop-color='" & varT.hAccent & "' stop-opacity='0.38'/><stop offset='100%' stop-color='" & varT.hAccent & "' stop-opacity='0'/></linearGradient></defs>" &
                    Concat(
                        Sequence(5, 0),
                        With(
                            {{gy: pt + ih * Value / 4}},
                            "<line x1='" & {N('pl')} & "' x2='" & {N('w - pr')} & "' y1='" & {N('gy')} & "' y2='" & {N('gy')} & "' stroke='" & varT.hGrid & "' stroke-width='1'/>" &
                            "<text x='" & {N('pl - 8')} & "' y='" & {N('gy + 4')} & "' text-anchor='end' font-size='11' fill='" & varT.hMuted & "'>" & (5 - Value) & "</text>"
                        )
                    ) &
                    If(
                        n > 1,
                        "<path d='M" & {N('First(xy).px')} & "," & {N('pt + ih')} & " L" & Concat(xy, {N('px')} & "," & {N('py')}, " L") & " L" & {N('Last(xy).px')} & "," & {N('pt + ih')} & " Z' fill='url(#ga)'/>" &
                        "<polyline points='" & Concat(xy, {N('px')} & "," & {N('py')}, " ") & "' fill='none' stroke='" & varT.hAccent & "' stroke-width='2' stroke-linejoin='round' stroke-linecap='round'/>",
                        ""
                    ) &
                    If(n <= 40, Concat(xy, "<circle cx='" & {N('px')} & "' cy='" & {N('py')} & "' r='3' fill='" & varT.hCard & "' stroke='" & varT.hAccent & "' stroke-width='2'/>"), "") &
                    If(
                        n > 0,
                        "<text x='" & {N('First(xy).px')} & "' y='" & {N('h - 8')} & "' text-anchor='" & If(n = 1, "middle", "start") & "' font-size='11' fill='" & varT.hMuted & "'>" & Text(d0, "[$-en-US]dd/mm") & "</text>" &
                        If(n > 1, "<text x='" & {N('Last(xy).px')} & "' y='" & {N('h - 8')} & "' text-anchor='end' font-size='11' fill='" & varT.hMuted & "'>" & Text(d1, "[$-en-US]dd/mm") & "</text>", ""),
                        ""
                    ) &
                    "</svg>"
                )
            )
        )
    )
)"""


def column_chart(src, value_col, date_col="d", color="varT.hInfo"):
    """Daily volume columns on a proportional time axis (days without rows are omitted). One slot per calendar day
    from the first to the last day: chart_hover() lays its hover cells on the same slots."""
    return f"""With(
    {{w: Self.Width, h: Self.Height, pts: SortByColumns({src}, {date_col})}},
    With(
        {{n: CountRows(pts), d0: First(pts).{date_col}, d1: Last(pts).{date_col}, vmax: Max(1, Max(pts, {value_col})), pl: 34, pr: 16, pt: 14, pb: 28}},
        With(
            {{sw: (w - pl - pr) / (DateDiff(d0, d1, TimeUnit.Days) + 1), iw: w - pl - pr, ih: h - pt - pb}},
            With(
                {{bw: Max(3, Min(22, sw * 0.62))}},
                "data:image/svg+xml;utf8," & EncodeUrl(
                    {svg_open()} &
                    Concat(
                        Sequence(3, 0),
                        With(
                            {{gy: pt + ih * Value / 2}},
                            "<line x1='" & {N('pl')} & "' x2='" & {N('w - pr')} & "' y1='" & {N('gy')} & "' y2='" & {N('gy')} & "' stroke='" & varT.hGrid & "' stroke-width='1'/>" &
                            "<text x='" & {N('pl - 8')} & "' y='" & {N('gy + 4')} & "' text-anchor='end' font-size='11' fill='" & varT.hMuted & "'>" & Text(vmax * (2 - Value) / 2, "[$-en-US]#,##0", "da-DK") & "</text>"
                        )
                    ) &
                    Concat(
                        pts,
                        With(
                            {{cx: pl + sw * (DateDiff(d0, {date_col}, TimeUnit.Days) + 0.5), bh: ih * {value_col} / vmax}},
                            "<rect x='" & {N('cx - bw / 2')} & "' y='" & {N('pt + ih - bh')} & "' width='" & {N('bw')} & "' height='" & {N('Max(0, bh)')} & "' rx='" & {N('Min(4, bw / 2)')} & "' fill='" & {color} & "'/>"
                        )
                    ) &
                    If(
                        n > 0,
                        "<text x='" & {N('pl')} & "' y='" & {N('h - 8')} & "' text-anchor='start' font-size='11' fill='" & varT.hMuted & "'>" & Text(d0, "[$-en-US]dd/mm") & "</text>" &
                        If(n > 1, "<text x='" & {N('w - pr')} & "' y='" & {N('h - 8')} & "' text-anchor='end' font-size='11' fill='" & varT.hMuted & "'>" & Text(d1, "[$-en-US]dd/mm") & "</text>", ""),
                        ""
                    ) &
                    "</svg>"
                )
            )
        )
    )
)"""


def donut(slices_expr):
    """Donut chart. slices_expr: table of {v: Number, c: hex colour}. Circumference = 100 units."""
    return f"""With(
    {{sl: {slices_expr}}},
    With(
        {{tot: Sum(sl, v), cnt: CountRows(sl)}},
        "data:image/svg+xml;utf8," & EncodeUrl(
            "<svg xmlns='http://www.w3.org/2000/svg' width='42' height='42' viewBox='0 0 42 42'>" &
            "<circle cx='21' cy='21' r='15.9155' fill='none' stroke='" & varT.hTrack & "' stroke-width='5'/>" &
            If(
                tot > 0,
                Concat(
                    Sequence(cnt),
                    With(
                        {{it: Index(sl, Value), before: Sum(FirstN(sl, Value - 1), v)}},
                        If(
                            it.v > 0,
                            "<circle cx='21' cy='21' r='15.9155' fill='none' stroke='" & it.c & "' stroke-width='5' stroke-dasharray='" & {N('it.v / tot * 100')} & " " & {N('100 - it.v / tot * 100')} & "' stroke-dashoffset='" & {N('25 - before / tot * 100')} & "'/>",
                            ""
                        )
                    )
                ),
                ""
            ) &
            "</svg>"
        )
    )
)"""


# ---------------------------------------------------------------------------
# Report request (queue record for the PDF flow)
# ---------------------------------------------------------------------------
def report_request(kind, sender, codes, depot, month_start, message, busy_var="locRptBusy", after=""):
    """Create a 'DSV Report Requests' record. The PDF flow (backend) is triggered by item creation.
    Duplicate protection: an identical request that is still Queued/Processing is not created twice.
    The record is only reported as created after SharePoint confirms the Patch."""
    return f"""If(
    !{busy_var},
    UpdateContext({{{busy_var}: true}});
    With(
        {{
            rKind: {kind},
            rSender: {sender},
            rCodes: {codes},
            rDepot: {depot},
            rMonth: {month_start}
        }},
        IfError(
            With(
                {{
                    rOpen: LookUp(
                        'DSV Report Requests',
                        ReportKind.Value = rKind && SenderName = rSender && CourierCode = rCodes &&
                        DepotName = rDepot && MonthStart = rMonth &&
                        (RequestStatus.Value = "Queued" || RequestStatus.Value = "Processing")
                    )
                }},
                If(
                    !IsBlank(rOpen),
                    Notify("Der findes allerede en igangværende anmodning for denne rapport (" & rOpen.Title & ").", NotificationType.Information),
                    With(
                        {{
                            rNew: Patch(
                                'DSV Report Requests',
                                Defaults('DSV Report Requests'),
                                {{
                                    Title: "RPT-" & Text(Now(), "yyyymmdd-hhmmss") & "-" & Left(Substitute(Text(GUID()), "-", ""), 8),
                                    ReportKind: {{Value: rKind}},
                                    SenderName: rSender,
                                    CourierCode: rCodes,
                                    DepotName: rDepot,
                                    MonthStart: rMonth,
                                    RequestStatus: {{Value: "Queued"}},
                                    RequestMessage: {message}
                                }}
                            )
                        }},
                        If(
                            IsBlank(rNew.ID),
                            Notify("Anmodningen kunne ikke gemmes.", NotificationType.Error),
                            Notify("Rapportanmodning " & rNew.Title & " er sat i kø. Følg status under Kunderapporter.", NotificationType.Success){after}
                        )
                    )
                )
            ),
            Notify("Rapportanmodningen mislykkedes: " & FirstError.Message, NotificationType.Error)
        )
    );
    UpdateContext({{{busy_var}: false}})
)"""
