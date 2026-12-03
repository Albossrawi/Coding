# Known limitations and assumptions

## Not verified in Power Apps Studio
* The YAML and Power Fx were generated and **statically** validated only (see `VALIDATION_RESULTS.md`). They have
  not been pasted into Power Apps Studio or run. Expect a first round of fixes in Studio (typing of record
  variables, a control version Studio wants to upgrade, delegation warnings to review).
* Control version tags (`Label@2.5.1`, `Classic/Button@2.2.0`, `GroupContainer@1.3.0`, …) are the versions emitted
  by Studio in recent releases. If Studio rejects a version on paste, remove the `@x.y.z` suffix in
  `tools/pa.py` and rebuild – Studio then uses its current version.
* An importable `.msapp` can be built with `tools/pack_msapp.py` (Power Platform CLI `pac canvas pack`, a
  **preview** feature) from a skeleton exported from the target environment. `pac` does not validate the YAML;
  the script validates against Microsoft's pa.yaml v3.0 schema, but formula types and runtime behaviour are only
  checked when the app is opened in Studio, which Microsoft requires once after import.

## Data model (checked against the live list schemas on 02/12/2026 with `tools/check_schema.py`)
* Confirmed: all columns and types, including Delivery Statistics `Depot`/`DeliveryType` as Choice,
  Courier Companies `Depot` as multi-choice, `LoopNumber`, `RouteNumber` = Title, `StopKey` = StopKey1, text `ReportUrl`.
* Open: Survey Responses `ReceivedDate` is Date only in the live list (receipt time not stored) – change to Date and time.
* Not checkable from the schema: choice *values* (e.g. `- Needs review` with the leading hyphen), whether
  `SurveyComment` on Survey Responses holds the full original SMS, and whether `CourierCompany` holds courier codes.

## Functional limitations
* **Vehicle identity:** bonus is evaluated per route group (depot × courier × route), labelled preliminary.
  Routes are not vehicles; no payouts are approved or issued. Ready for a VehicleID key when mapping exists.
* **Confirmed exceptions** (failed deliveries/pickups) are not available yet; all unconfirmed stops are shown as
  *Afventer*. The PDF shows "ikke tilgængelige endnu".
* **Dashboard statistics freshness:** Dashboard and Vognmænd read Delivery Statistics, which lags behind newly
  accepted ratings until the statistics flow has run. Kundetilfredshed and Bonusoversigt read accepted ratings
  live from Master Deliveries. `LastCalculated` means "last written", not "last checked"; the app labels it so.
* **Coverage denominators** on Kundetilfredshed come from the statistics list (completed stops), so the
  percentage can be briefly inconsistent while the statistics flow is behind.
* **Sender list for customer reports** is built on demand by reading the Sender column of every delivery in the
  month (daily partitions). It is cached per month but can take tens of seconds on large months. Recommended: let
  the import flow maintain a small *Customers* list and bind the dropdown to it.
* **Duplicate report detection** compares `SenderName = ""`; SharePoint stores empty text as null, so for
  courier/internal requests the app-side duplicate check may not match and a duplicate request can be created
  (harmless: a second PDF). The flow can add its own check.
* **Theme and sidebar preferences** persist for the session only (no approved per-user storage).
* **Quality alerts** (30-day trailing window, 30-day repeat suppression, relapse and recovery, e-mail to the courier with DSV in CC)
  are built as the flow *DSV Quality Alerts* (`docs/QUALITY_ALERT_FLOW_GUIDE.md`); the rule engine is tested, the
  flow is **not yet deployed or tested** in the DSV tenant. Until it is, only the rules and on-screen indicators work.
  The window uses Delivery Statistics, so it reflects ratings once *Calculate Delivery Statistics* has run.
* **Incremental statistics** with watermark is designed but not deployed.
* **Concurrent reviewers** are fully protected only once the review flow's version check (FLOW guide §4.3) is
  implemented; the app's re-read narrows but cannot close the same-second race.
* SharePoint cannot restrict editing to the `ReviewedRating` column; reviewers technically have edit rights on
  the Survey Responses row. Mitigated by flow-side validation and versioning.
* PDF page numbers are not supported by the OneDrive HTML→PDF conversion (Word-template variant needed).
* Charts are static SVG images: no hover tooltips. Exact values are shown in labels/tables next to them.
* Classic DatePicker shows `dd/mm/yyyy`; its calendar month names follow the browser/Studio language.

## Performance
* All performance figures in the specification are targets. No benchmark has been run (`PERFORMANCE_GUIDE.md` §6).
* Kundetilfredshed has the most controls (343) and loads one query per day of the selected period (max 6 months).
