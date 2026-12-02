# PDF flow implementation guide — "Generate DSV Report PDF"

New Power Automate cloud flow. The app only creates a row in **DSV Report Requests**; this flow does all the work
server-side, directly from SharePoint, so a report is never produced from a possibly incomplete client-side
collection. Reports are **never e-mailed automatically**.

Status workflow: `Queued → Processing → Ready` or `Queued → Processing → Failed` (UI: I kø → Behandles → Klar /
Mislykkedes). `Ready` is set only after a valid PDF exists in the restricted library.

## 0. Prerequisites

| Item | Value |
|---|---|
| Connections | SharePoint, OneDrive for Business (conversion), Office 365 Users (optional: requester name) – owned by a **service account**, not a personal account |
| Library | `DSV Reports` (restricted; see `SHAREPOINT_SETUP.md`) with year folders created on demand |
| Temp folder | OneDrive of the service account: `/DSV-Report-Temp` |
| Template | `backend/pdf/report-template.html` stored in a restricted library folder (e.g. `DSV Reports/_templates/report-template.html`) |
| Requester groups | SharePoint groups `DSV CI Report Requesters` (customer/courier/internal) and `DSV CI Admins` |

## 1. Trigger

*SharePoint → When an item is created* · List `DSV Report Requests`.
Trigger condition (ignore rows not in Queued):

```
@equals(triggerOutputs()?['body/RequestStatus/Value'], 'Queued')
```
Concurrency: degree 5 (each run works on its own request). Retry policy: default.

## 2. Initialise

| Variable | Expression |
|---|---|
| `RequestId` | `triggerOutputs()?['body/ID']` |
| `RequestKey` | `triggerOutputs()?['body/Title']` |
| `Kind` | `triggerOutputs()?['body/ReportKind/Value']` |
| `MonthStart` | `formatDateTime(triggerOutputs()?['body/MonthStart'], 'yyyy-MM-dd')` |
| `MonthEnd` (exclusive) | `formatDateTime(addToTime(variables('MonthStart'), 1, 'Month'), 'yyyy-MM-dd')` |
| `Depot` | `coalesce(triggerOutputs()?['body/DepotName'], 'Alle depoter')` |
| `RequesterEmail` | `triggerOutputs()?['body/Author/Email']` |
| `TempPath` | `concat('/DSV-Report-Temp/', variables('RequestKey'), '.html')` |
| `Failure` | `''` |

Everything after this point is inside **Scope "Try"**, followed by **Scope "Catch"** (run after: failed, timed
out) and **Scope "Finally"** (run after: succeeded, failed, skipped, timed out).

## 3. Validate the request (Try)

Fail (set `Failure`, then *Terminate* inside Try → Catch runs) when:

* `Kind` not in `Customer, Courier, Internal`;
* `dayOfMonth(variables('MonthStart')) != 1` or the month is in the future;
* `Kind = Customer` and `SenderName` empty; `Kind = Courier` and `CourierCode` empty;
* `Depot` not in `Alle depoter, Skanderborg, Vejen, Roskilde`;
* the requester is not authorised: *Send an HTTP request to SharePoint* (GET)
  `_api/web/sitegroups/getbyname('DSV CI Report Requesters')/users?$filter=Email eq '@{variables('RequesterEmail')}'`
  → `length(body(...)?['d']?['results']) = 0` → fail "Ingen rettighed til rapporter".
  (Courier codes requested must exist and be active in `Courier Companies`.)

## 4. Claim the request (Try)

Mark `Processing` with optimistic concurrency so that two runs can never process the same request:

```
POST _api/web/lists/getbytitle('DSV Report Requests')/items(@{variables('RequestId')})
IF-MATCH: @{triggerOutputs()?['body/{ETag}']}
X-HTTP-Method: MERGE
Content-Type: application/json;odata=nometadata
{ "RequestStatus": "Processing" }
```
HTTP 412 → another run owns it, or the request was cancelled in the app → *Terminate (Succeeded)*.
Always re-check that the current status is still `Queued` before claiming; never process `Cancelled` requests.

## 5. Read data directly from SharePoint (Try)

Always use indexed filters first, `$select` only needed columns, and **pagination on with threshold 100000**.

| Kind | Action / filter |
|---|---|
| Customer | *Get items* Master Deliveries · `DeliveryDate ge '@{variables('MonthStart')}' and DeliveryDate lt '@{variables('MonthEnd')}' and Sender eq '@{replace(triggerOutputs()?['body/SenderName'], '''', '''''')}'` · select `Depot,DeliveryStatus,DeliveryType,DeliveryDate,SurveyStatus,SurveyRating` |
| Courier | *Get items* Delivery Statistics · `StatisticsDate ge '…' and StatisticsDate lt '…'` then *Filter array* `CourierCompany` in `split(CourierCode, ',')` |
| Internal | *Get items* Delivery Statistics for the month (all couriers) |

Depot filter (≠ Alle depoter): *Filter array* on `Depot`.

**Completeness check (mandatory).** If `length(body('Get_items')?['value'])` equals the pagination threshold,
the result may be truncated → fail with "Datagrundlaget er for stort til én rapport – kontakt administrator".
Never produce a report from a truncated read. For very large months, use the statistics list (Courier/Internal)
or split by week and append to an array variable, checking each page.

## 6. Calculate (Try)

Customer (from master rows):

| Figure | Expression (on Filter array outputs) |
|---|---|
| Total stops | `length(body('Rows'))` |
| Completed | `length(body('Filter_done'))` with `or(equals(item()?['DeliveryStatus/Value'],'Done'), equals(item()?['DeliveryStatus/Value'],'Delivered'))` |
| Pending | Total − Completed (shown as *afventer bekræftelse*; never as failures) |
| Valid ratings | *Filter array* on Filter_done: `and(equals(item()?['SurveyStatus/Value'],'Received'), not(equals(item()?['SurveyRating'], null)), greaterOrEquals(float(item()?['SurveyRating']),1), lessOrEquals(float(item()?['SurveyRating']),5))` |
| Rating sum | `xpath(xml(json(concat('{"r":{"v":', string(body('Select_ratings')), '}}'))), 'sum(/r/v)')` |
| Average | `if(equals(length(body('Valid')),0), '–', formatNumber(div(variables('Sum'), length(body('Valid'))), '0.00', 'da-DK'))` |
| Bins | Filter array per bin (<1.5, <2.5, <3.5, <4.5, ≥4.5) on the **raw** decimal |
| Per depot / per week | Filter array per depot (3) and per ISO week of the month |

Courier/Internal (from statistics rows): sums of `TotalStops`, `CompletedStops`, `PendingStops`, `RatedResponses`,
`RatingSum`, `Rating1..5` (use the xpath sum on a *Select* of each column). Average = Σ RatingSum / Σ RatedResponses.
Courier reports may show route performance, but must **not** show provisional route bonuses as approved payouts.
Internal reports add quality signals (couriers with ≥ QualityMinReplies and average < QualityThreshold, read
from `DSV App Settings / Global`).

Numbers: `formatNumber(x, '#,##0', 'da-DK')` → `1.250`; dates
`formatDateTime(convertFromUtc(utcNow(), 'Romance Standard Time'), 'dd/MM/yyyy HH:mm')` (Europe/Copenhagen incl. DST).

Privacy: **no** SMS texts, recipient names, addresses or phone numbers are placed in any report. Customer reports
contain only the selected sender's deliveries.

## 7. Build the HTML (Try)

1. *Get file content* of the template.
2. Build row fragments with *Select* + `join(..., '')`, e.g. distribution rows:
   `concat('<tr><td>Karakter ', item()?['k'], '</td><td><div class="track"><div class="fill c', item()?['k'], '" style="width:', item()?['pct'], '%"></div></div></td><td class="num">', item()?['n'], '</td></tr>')`
3. Replace placeholders with nested `replace()` (one Compose per group for readability):
   `REPORT_TITLE, PERIOD, SCOPE, DEPOT_SCOPE, GENERATED_AT, TOTAL_STOPS, COMPLETED_STOPS, COMPLETED_PCT,
   PENDING_STOPS, EXCEPTIONS ("ikke tilgængelige endnu" until exception reports exist), AVG_RATING, RATED_COUNT,
   DISTRIBUTION_ROWS, DEPOT_ROWS, WEEK_ROWS, EXTRA_SECTION, SCOPE_NOTE, REQUEST_KEY, REQUESTED_BY`.
   HTML-encode every text value coming from data (`replace(replace(replace(x,'&','&amp;'),'<','&lt;'),'>','&gt;')`).
4. Check that no `{{` remains: `contains(outputs('Html'), '{{')` → fail.

A sample rendered with synthetic data can be produced locally: `node backend/pdf/render_sample.js <outdir>`.

## 8. Convert and store (Try)

1. OneDrive for Business → *Create file* `TempPath` with the HTML.
2. OneDrive for Business → *Convert file* (id from step 1, target type **PDF**).
3. SharePoint → *Create file*: site LastmileDrift2, folder `/DSV Reports/@{formatDateTime(variables('MonthStart'),'yyyy')}`,
   file name `@{variables('RequestKey')}.pdf` (unique, request-ID based), content = converted file.
4. Canonical URL (no sharing link), built from the known library path:
   `concat('https://dsvcorp.sharepoint.com/teams/LastmileDrift2/DSV%20Reports/', formatDateTime(variables('MonthStart'),'yyyy'), '/', variables('RequestKey'), '.pdf')`
5. **Verify**: *Get file properties* on the created file succeeds, size > 0, and the URL starts with
   `https://dsvcorp.sharepoint.com/teams/LastmileDrift2/DSV%20Reports/` and ends with `.pdf`. Otherwise fail.
6. Update the request: `RequestStatus = Ready`, `ReportUrl = <url>`.

## 9. Catch

* Update the request: `RequestStatus = Failed`,
  `RequestMessage = concat(coalesce(variables('Failure'), 'Teknisk fejl'), ' (', utcNow(), ')')`.
  Never expose stack traces or data in the message.
* If a PDF was already created in DSV Reports for this request but the run failed afterwards, delete it.

## 10. Finally

* Delete the temp HTML file from OneDrive (ignore "not found").
* Do **not** send e-mails. Future external distribution requires a separate approval workflow with authorised
  DSV employees.

## 11. Retry semantics

The app's *Prøv igen* creates a **new** request (new key and file name) for the same parameters; a failed request
is never re-used, so there is no risk of overwriting a ready report. Duplicate protection in the app prevents a
second request while an identical one is Queued/Processing.

## 12. Test checklist (see also ACCEPTANCE_TESTS.md §29–33)
Customer, Courier, Internal happy path · empty month (report says "Ingen data", still valid) · conversion failure
(disconnect OneDrive connection in test) → Failed with message · requester not in group → Failed · URL validation
(manually edit ReportUrl to another site → app refuses to open) · large month → completeness check.
