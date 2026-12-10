# Database schema — DSV Customer Intelligence

SharePoint site: `https://dsvcorp.sharepoint.com/teams/LastmileDrift2`

The application reads six SharePoint lists and one document library. All data access is concentrated in a
small number of **loader formulas** (see `PROJECT_ARCHITECTURE.md` → *Data access layer*), which normalise
SharePoint records into plain app collections. This keeps the UI independent of the storage technology and
makes a later move to Dataverse or SQL a change to the loaders only.

> **Verified 02/12/2026** against the real lists, using the metadata in a skeleton `.msapp` exported from
> Studio: all 75 columns the formulas use exist with the expected types (`python3 tools/check_schema.py
> <app.msapp>`). Re-run the check after any list change. Choice *values* are not stored in the `.msapp` and
> must still be checked by hand (see the choice columns below).

Legend: **Idx** = must be indexed · **Uniq** = enforce unique values · **App** = read (R) / written (W) by the app

---

## 1. Master Deliveries

One row per imported shipment/stop occurrence. Duplicate protection is the unique `StopKey`.
`ShipmentID` is **not** assumed to be globally unique across delivery occurrences.

| Column (display) | Internal name | Type | Idx | Uniq | App | Notes |
|---|---|---|---|---|---|---|
| ID | ID | Counter | ✓ | ✓ | R | |
| RouteNumber | **Title** | Single line text | | | R | Renamed Title column. Power Apps shows the display name `RouteNumber`. |
| StopKey | **StopKey1** | Single line text | ✓ | ✓ | – | Import flow duplicate protection. |
| ShipmentID | ShipmentID | Single line text | ✓ | | R | Used to match SMS replies. |
| ShipmentReference | ShipmentReference | Single line text | | | R | |
| DeliveryDate | DeliveryDate | Date only | ✓ | | R | **Primary partition key** for every query. |
| Depot | Depot | Choice (Skanderborg, Vejen, Roskilde) | ✓ | | R | `Depot.Value` |
| CourierCompany | CourierCompany | Single line text | ✓ | | R | Courier **code** (e.g. `ikast`). Translated through *Courier Companies*. |
| RouteIdentifier | RouteIdentifier | Single line text | | | – | |
| StopNumber | StopNumber | Number | | | R | Detail panel |
| LoopNumber | LoopNumber | Number (integer, optional) | | | R | Detail panel. If the column does not exist, remove it from `scr_feedback.py` (`{d}.LoopNumber`). |
| Sender | Sender | Single line text | ✓ | | R | Retail customer. Customer reports filter on it server-side. |
| ReceiverName / ReceiverAddress / ReceiverPostalCode / ReceiverPhone | … | Single line text | | | R | Only loaded for ONE record when a feedback detail panel is opened. Phone masked by default. |
| TimeWindow / ETA | … | Single line text | | | R | Detail panel |
| Collies / Weight | … | Number | | | – | |
| M3 | *encoded*, e.g. `M3` / `_x004d_3` | Number (decimal) | | | – | Not used by this app. |
| Service | Service | Single line text | | | – | |
| DeliveryType | DeliveryType | Choice (Delivery, Pickup, Exchange) | | | R | Blank on historical rows → shown as *Ukendt*. |
| DeliveryStatus | DeliveryStatus | Choice (Pending, Done, Delivered, Not delivered, Not collected) | | | R | Only **Done/Delivered** = confirmed completion. |
| Begrund | Begrund | Single line / multiline text | | | R | Registered remarks (detail panel). |
| SurveyStatus | SurveyStatus | Choice (Not received, Received) | ✓ | | R | `Received` = an accepted survey exists. |
| SurveyRating | SurveyRating | Number (decimal, 2 places) | | | R | Accepted decimal rating 1–5, or blank for comment-only replies. |
| SurveyComment | SurveyComment | Multiline text (plain) | | | R | **Parsed** customer comment (not the raw SMS). |
| SurveyResponseDate | SurveyResponseDate | Date and time | | | R | |
| DeliveryConfirmedBy | DeliveryConfirmedBy | Choice (D-scan, SMS-svar, Konflikt) | | | R | **New (09/12/2026), create before importing the app.** Who confirmed `Done`/`Delivered`. `SMS-svar` = the customer replied to the survey SMS (only sent on a D-scan) before the D-scan list arrived. The D-scan list later sets `D-scan`. `Konflikt` = confirmed by an SMS reply, but the D-scan list says Not delivered / Not collected. Blank on historical rows = D-scan. The bonus screen counts only `D-scan`/blank. |
| DeliveryConfirmedAt | DeliveryConfirmedAt | Date and time | | | – | **New (09/12/2026).** When it was confirmed: the scan time, or the time of the SMS reply (the delivery happened at or before that). |
| *AcceptedResponseID* (recommended) | AcceptedResponseID | Number | | | – | **Optional, recommended** for exact partial-failure reconciliation (see `docs/FLOW_INTEGRATION_GUIDE.md` §3.6). Not required by the app. |

Business definitions
* `Done` / `Delivered` → confirmed completion (counts as *gennemført*). Since 09/12/2026 a delivery can be confirmed the
  same day by the customer's reply to the survey SMS (`DeliveryConfirmedBy = SMS-svar`): that SMS is only sent when the
  shipment gets its D-scan, so a reply matched on the shipment number proves the D-scan before the D-scan list arrives.
  The bonus waits for the D-scan list (`DeliveryConfirmedBy = D-scan`).
* `Pending` → awaiting confirmation (*Afventer*).
* `Not delivered` / `Not collected` on historical rows are **not** treated as confirmed failures. Until an
  authoritative exception report exists, every unconfirmed shipment is *Afventer*. A missing D-scan is never
  proof of failure.

## 2. Survey Responses

Original SMS replies and their processing history. **The app never changes the original message.**
The app writes only `ReviewedRating` and `ReviewedMasterID`.

| Column | Type | Idx | Uniq | App | Notes |
|---|---|---|---|---|---|
| ID | Counter | ✓ | ✓ | R | |
| Title | Single line text | | | R | Short reference/subject (fallback text). |
| ShipmentID | Single line text | ✓ | | R | Extracted from the SMS/thread. |
| SenderPhone | Single line text | ✓ | | R | Store the **normalised** form (`+45XXXXXXXX`). |
| SurveyRating | Number (decimal) | | | R | Parser's automatically detected rating (may be blank). |
| SurveyComment | Multiline text (plain) | | | R | **Full original SMS text** (assumption – see below). Never edited. |
| ReceivedDate | Date and time | ✓ | | R | Original receipt time; partition key of SMS-kontrol. **The live list currently has this as Date only** – change it to Date and time (existing values become 00:00), otherwise the receipt time is lost. The app works with either. |
| ProcessingStatus | Choice | ✓ | | R | Exact values: `Pending`, `Processed`, `Unmatched`, `Duplicate`, `- Needs review` (leading hyphen!), `Awaiting D scan`. |
| MasterDeliveryID | Number | ✓ | | R | Link to the accepted/candidate Master Deliveries row. |
| EmailMessageID | Single line text | ✓ | ✓ | – | Idempotency key for incoming e-mails. |
| ProcessingNotes | Multiline text | | | R | Parser/flow reasons (e.g. `ambiguous_numbers`). |
| ReviewedRating | Number (decimal, 2 places) | | | **W** | Written by SMS-kontrol only. Validated 1–5 in app AND flow. |
| ReviewedDate | Date and time | | | R | Set by the review flow when it accepts the rating. |
| ReviewedMasterID | Number | | | **W** | **New (10/12/2026), create before importing the app.** The Master Deliveries `ID` a reviewer chose with *Vælg denne* when one shipment number has several occurrences (e.g. delivered 09/12 on one route and planned again 10/12 on another). The review flow uses it instead of its own matching. |

> **Assumption:** `SurveyComment` holds the complete incoming SMS text. If the original text is stored
> elsewhere (e.g. in `Title` or a dedicated column), change `msg:` in `tools/scr_sms.py` and rebuild.

Derived UI state **Indsendt til flow** = `ProcessingStatus = "- Needs review"` AND `ReviewedRating` not blank.
No new SharePoint status is introduced for it.

## 3. Delivery Statistics

Pre-calculated aggregates written only by *Calculate Delivery Statistics*.
Grain: **StatisticsDate × Depot × CourierCompany × RouteNumber × DeliveryType**.

| Column | Type | Idx | Uniq | Notes |
|---|---|---|---|---|
| Title | Single line text | | | Free / same as key |
| StatisticsKey | Single line text | ✓ | ✓ | `yyyy-MM-dd|Depot|courier|route|type` |
| StatisticsDate | Date only | ✓ | | Partition key (weekly partitions in the app) |
| Depot | Choice | | | Confirmed Choice (read as `Depot.Value`). |
| CourierCompany | Single line text | | | Courier code |
| RouteNumber | Single line text | | | |
| DeliveryType | Choice | | | Confirmed Choice (`DeliveryType.Value`). Blank → `Unknown`. |
| TotalStops, CompletedStops, PendingStops, FailedDeliveries, FailedPickups, UnknownStatusStops | Number | | | |
| SurveyResponses | Number | | | Accepted responses (with or without numeric rating) |
| RatedResponses | Number | | | Accepted **numeric** ratings |
| RatingSum | Number (decimal, ≥ 4 places) | | | Sum of raw decimal ratings |
| AverageRating | Number (decimal) | | | Informational only – the app never averages this column |
| Rating1 … Rating5 | Number | | | Bin counts (1: <1.5, 2: 1.5–<2.5, 3: 2.5–<3.5, 4: 3.5–<4.5, 5: ≥4.5) |
| CommentCount | Number | | | |
| LastCalculated | Date and time | | | Last time the row was **written/changed** (not last checked) |

Combined averages are always `Σ RatingSum / Σ RatedResponses`.

## 4. Courier Companies

| Column | Type | Notes |
|---|---|---|
| Title | Single line text | Display name |
| CourierCode | Single line text, **unique**, indexed | Lower-case code, e.g. `ikast`, `ns`, `nsf`, `kron`, `akl`, `dk`, `nor`, `elite`, `nin`, `web`, `wtrp`, `zoo`, `tai` |
| Depot | **Choice, multiple selections** | Supported depots. If single-select, change `Concat(Depot, Value, ", ")` to `Depot.Value` in `App_OnStart`. |
| Active | Yes/No | Inactive couriers are hidden from pickers but still translated. |

Loaded once at start-up into `colCourierMap`. Unknown codes are shown as *Ukendt vognmand (code)*; blank as
*Ukendt vognmand*. The mapping is never hard-coded in screens.

## 5. DSV App Settings

| Column | Type | Default |
|---|---|---|
| Title | Single line text, **unique**, indexed | `Global` or `Bonus-YYYY-MM` |
| RefreshEnabled | Yes/No | Yes |
| RefreshMinutes | Number (integer, 1–30) | 5 |
| QualityMinReplies | Number (integer) | 6 |
| QualityThreshold | Number (decimal, 2 places) | 4.00 |
| BonusMinReplies | Number (integer) | 21 |
| BonusThreshold | Number (decimal, 2 places) | 4.70 |
| BonusAmount | Number (decimal) | 2000 |

* `Global` holds shared rules. `Bonus-2026-12` etc. hold monthly overrides (only the three Bonus* columns are
  meaningful there). Saving December never touches November.
* **Versioning on.** Permissions: read for all app users, **edit only for the administrators group**
  (see `docs/SHAREPOINT_SETUP.md`). The app's UI gating (`DataSourceInfo`) is a hint only.

## 6. DSV Report Requests

| Column | Type | Notes |
|---|---|---|
| ID | Counter | |
| Title | Single line text, unique | Request key `RPT-yyyymmdd-hhmmss-xxxxxxxx` |
| ReportKind | Choice: Customer, Courier, Internal | |
| SenderName | Single line text | Customer reports only |
| CourierCode | Single line text | Courier reports: one or more codes, comma separated |
| DepotName | Single line text | `Alle depoter` or a depot name |
| MonthStart | Date only | First day of the month |
| RequestStatus | Choice: Queued, Processing, Ready, Failed, Cancelled | Default Queued. Cancelled = withdrawn in the app while still Queued |
| ReportUrl | Single line text (or Hyperlink – see note) | Canonical library URL, set only by the flow |
| RequestMessage | Multiline text | Requester note; the flow writes failure reasons here |
| Created / Created By | System | |

`ReportUrl` is expected to be a single line of text. If an existing list uses a Hyperlink column instead, verify in
Studio how the value is exposed and adjust `url:` in `tools/scr_reports.py` accordingly, then rebuild.

## 7. DSV Reports (document library)

Restricted library holding generated PDFs: `/DSV Reports/<yyyy>/<RequestKey>.pdf`. Only the flow's service
connection can write. No sharing links. The app opens a PDF only if the URL starts with
`https://dsvcorp.sharepoint.com/teams/LastmileDrift2/DSV%20Reports/` and ends with `.pdf`.

---

## Index summary (create before loading production volumes)

| List | Indexed columns |
|---|---|
| Master Deliveries | DeliveryDate, SurveyStatus, ShipmentID, Sender, CourierCompany, StopKey, Depot |
| Survey Responses | ReceivedDate, ProcessingStatus, ShipmentID, SenderPhone, MasterDeliveryID, EmailMessageID |
| Delivery Statistics | StatisticsDate, StatisticsKey |
| DSV App Settings | Title |
| DSV Report Requests | Title, RequestStatus, Created |
| Courier Companies | CourierCode |

SharePoint allows 20 indexes per list. Indexes must exist **before** a list passes 5,000 items, otherwise
creating them may fail and must be done via a maintenance window.

## Future relational model (not implemented)

The loaders already produce entity-shaped records, which map onto a future model:
`Customer(Sender)`, `Shipment`, `DeliveryOccurrence(StopKey)`, `Route`, `RouteStop`, `Vehicle`, `Driver`,
`CourierCompany`, `Depot`, `Service`, `PostalZone`, `Tariff`, `DeliveryEvent(D-scan)`, `SurveyResponse`,
`SurveyAcceptance`, `AppSetting`, `ReportRequest`. Bonus eligibility is prepared for a `VehicleID` on
`DeliveryOccurrence`: replace the `rt` (route) grouping key with the vehicle key in `tools/scr_bonus.py` once
reliable vehicle mapping exists.
