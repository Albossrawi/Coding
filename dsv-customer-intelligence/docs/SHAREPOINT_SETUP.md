# SharePoint setup — LastmileDrift2

Do this in a **test copy** first (e.g. a test site or lists prefixed `TEST`), then repeat in production during an
agreed window. This project has not accessed or changed the live DSV environment.

## 1. Existing lists — verify, do not recreate

For **Master Deliveries**, **Survey Responses**, **Delivery Statistics** and **Courier Companies**:

1. List settings → compare every column with `DATABASE_SCHEMA.md` (display name, type, choice values).
   Note the internal names: `RouteNumber` = `Title`, `StopKey` = `StopKey1`, encoded `M3`.
2. Confirm the exact `ProcessingStatus` choices including the leading hyphen in `- Needs review`.
3. Confirm the assumptions marked in the schema:
   * Delivery Statistics `Depot` / `DeliveryType` are **text** columns;
   * Survey Responses `SurveyComment` holds the **full original SMS**;
   * Courier Companies `Depot` is **multi-select choice**;
   * Master Deliveries has `LoopNumber`.
   If any differs, adjust the named place in `tools/` and rebuild (`python3 tools/build.py && python3 tools/validate.py`).
4. **Indexed columns** (List settings → Indexed columns) — see the index table in `DATABASE_SCHEMA.md`.
   Create them before the lists pass 5,000 items. Without the `DeliveryDate` / `ReceivedDate` /
   `StatisticsDate` indexes the app's queries will fail once a list is above the list-view threshold.
5. Unique values: `StopKey`, `EmailMessageID`, `StatisticsKey`, `CourierCode`.
6. Optional (recommended): add Number column `AcceptedResponseID` to Master Deliveries (flow reconciliation).

## 2. New list: DSV App Settings

| Column | Type | Settings |
|---|---|---|
| Title | (exists) | *Enforce unique values* = Yes, indexed |
| RefreshEnabled | Yes/No | Default Yes |
| RefreshMinutes | Number | 0 decimals, min 1, max 30, default 5 |
| QualityMinReplies | Number | 0 decimals, min 1, default 6 |
| QualityThreshold | Number | 2 decimals, min 1, max 5, default 4 |
| BonusMinReplies | Number | 0 decimals, min 1, default 21 |
| BonusThreshold | Number | 2 decimals, min 1, max 5, default 4.7 |
| BonusAmount | Number | 2 decimals, min 0, default 2000 |

* Versioning: **on** (Create a version each time you edit an item).
* Create item `Title = Global` with the defaults.
* Monthly overrides are created by the app (`Bonus-YYYY-MM`).

## 3. New list: DSV Report Requests

| Column | Type | Settings |
|---|---|---|
| Title | (exists) | unique, indexed |
| ReportKind | Choice | Customer, Courier, Internal |
| SenderName | Single line text | |
| CourierCode | Single line text | |
| DepotName | Single line text | |
| MonthStart | Date only | |
| RequestStatus | Choice | Queued, Processing, Ready, Failed, **Cancelled** · default Queued · indexed |
| ReportUrl | Single line text (255) | |
| RequestMessage | Multiple lines of text (plain) | |

Index `Created` as well (history query).

## 4. New library: DSV Reports

* Document library `DSV Reports`, versioning on, **stop inheriting permissions**.
* Folder `_templates` containing `report-template.html` (from `backend/pdf/`).
* Sharing: site setting / library → *disable sharing links* for members where possible; the flow never creates
  sharing links and the app opens only canonical library URLs.

## 4b. New list: DSV Quality Alerts

One item `State` with the column **StateJson** (multiple lines, plain text) holding every courier's alert state,
written only by the flow *DSV Quality Alerts* (`QUALITY_ALERT_FLOW_GUIDE.md` §0). Versioning on.

Courier Companies gets one extra column for this flow: **AlertEmail** (single line of text, `;`-separated).

## 5. Permissions (enforced by SharePoint, not by the app)

Create SharePoint groups:

| Group | Purpose |
|---|---|
| `DSV CI Readers` | Every app user |
| `DSV CI Reviewers` | Employees allowed to submit reviewed SMS ratings |
| `DSV CI Report Requesters` | Employees allowed to request PDFs |
| `DSV CI Admins` | Administrators allowed to change shared settings |
| Flow service account | Owns all flow connections |

| List / library | Readers | Reviewers | Report requesters | Admins | Flow account |
|---|---|---|---|---|---|
| Master Deliveries | Read | Read | Read | Read | Contribute |
| Survey Responses | Read | **Contribute** ¹ | Read | Read | Contribute |
| Delivery Statistics | Read | Read | Read | Read | Contribute |
| Courier Companies | Read | Read | Read | Contribute | Read |
| DSV App Settings | Read | Read | Read | **Contribute** | Read |
| DSV Report Requests | Read | Read | **Add + Read** ² | Contribute | Contribute |
| DSV Reports | Read ³ | Read ³ | Read | Read | Contribute |
| DSV Quality Alerts | Read | Read | Read | Read | Contribute |

¹ SharePoint cannot restrict editing to one column. The app writes only `ReviewedRating`; the review flow
validates the value, rejects conflicting reviews (version check) and never trusts other columns edited by users.
Versioning on `Survey Responses` provides the audit trail.
² Custom permission level "Add and Read" (Add Items + View Items + Open) so requesters cannot edit status or URL.
³ Narrow further if reports contain commercially sensitive data (e.g. only the requester groups).

The app's `DataSourceInfo(..., EditPermission)` checks only decide what is enabled in the UI; every write is still
checked by SharePoint, and the app reports a failure instead of a success when SharePoint refuses.

External courier/customer access must **not** be given to these lists; a future external app needs its own
security model (server-side filtering), never client-side filtering.

## 6. GDPR notes

* Master Deliveries contains recipient personal data. The app loads recipient fields only for a single record in
  the detail panel and masks the phone number by default.
* PDFs contain no SMS text, recipient names, addresses or phone numbers.
* Agree a retention period for Survey Responses (original SMS) and duplicates with the DPO, and implement it as a
  scheduled clean-up flow (not part of this release).
