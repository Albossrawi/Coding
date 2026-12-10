# Existing workflow integration guide

The app depends on six existing Power Automate flows plus one new flow (PDF, see `PDF_FLOW_GUIDE.md`).
All flows run **independently of the app**. This guide states what each flow must guarantee so that the app's
numbers are correct, and gives concrete designs/expressions for the hardening the specification requires.

> Status legend: **Required** = the app's correctness depends on it · **Recommended** = hardening ·
> **Future** = designed here, not deployed. Nothing in this guide has been deployed or run against the live
> tenant from this project; each change must be implemented and tested in a test copy of the flows first.

The business rules are specified executable in `reference/survey_logic.py`; the tests in
`reference/tests/test_survey_logic.py` are the acceptance criteria for the flow logic.

---

## 1. Import Daily Routes – Master Deliveries (existing)

| | |
|---|---|
| Required | Keep `StopKey` (internal `StopKey1`) unique. Re-imports must **update** route fields only and must never overwrite `DeliveryStatus` (once Done/Delivered), `SurveyStatus`, `SurveyRating`, `SurveyComment`, `SurveyResponseDate`. |
| Required | New rows: `DeliveryStatus = Pending`, `SurveyStatus = Not received`. |
| Recommended | Write `DeliveryType` for all new rows (Delivery/Pickup/Exchange) so the type breakdown is complete. |
| Future | Import of daily delivery lists before route assignment (scheduled deliveries enriched later). Not implemented: the actual delivery-file schema must be reviewed first. Matching must use `StopKey`/shipment occurrence, never ShipmentID alone. |

## 2. Update Delivery Status – D Scans (existing)

| | |
|---|---|
| Required | Only set `Done`/`Delivered` from the D-scan report **or** from a matched reply to the survey SMS (§3.4a). A missing D-scan must **not** set `Not delivered`. |
| Required | Every row the D-scan report confirms: `DeliveryConfirmedBy = D-scan`, `DeliveryConfirmedAt = <scan time>` (also when the row was already `Delivered` by an SMS reply – the D-scan replaces it and the bonus then counts it). |
| Required | Row has `DeliveryConfirmedBy = SMS-svar` and the report (or the ND/NC list) says Not delivered / Not collected → do **not** change `DeliveryStatus`; set `DeliveryConfirmedBy = Konflikt` so a person checks it. |
| Recommended | After the status batch, call flow 5 as a child flow ("Run a Child Flow") so replies waiting for this D-scan are reconciled within minutes instead of waiting for the next schedule. |

## 3. Process Customer SMS Ratings (existing) — hardening

### 3.1 Idempotent intake (Required)
Trigger: *When a new email arrives (V3)* (shared mailbox / folder of the SMS gateway).

1. **Get items** `Survey Responses`, Filter Query
   `EmailMessageID eq '@{replace(triggerOutputs()?['body/internetMessageId'], '''', '''''')}'`, Top Count 1.
2. Condition `length(body('Get_items')?['value']) > 0` → **Terminate (Succeeded)** "Already received".
3. **Create item** in `Survey Responses` immediately (before any parsing):
   `EmailMessageID`, `ReceivedDate = triggerOutputs()?['body/receivedDateTime']`, raw text in `SurveyComment`,
   `SenderPhone` (normalised, 3.3), `ShipmentID` (if present), `ProcessingStatus = Pending`.
   `EmailMessageID` has *Enforce unique values* → a parallel duplicate run fails here. Configure *Run after*
   of the next step to treat that failure as "duplicate – terminate succeeded".
   The original message is now stored and can never be lost, whatever happens later.

### 3.2 Parsing (Required)
Power Automate has no regular expressions, therefore the parser runs as an **Office Script**:
`backend/office-scripts/ParseSurveyReply.ts` (tested against the reference cases: `node backend/office-scripts/test_parse.js`).

* Action: *Excel Online (Business) → Run script*, any workbook in a restricted SharePoint folder (the script does
  not read or write the workbook). Parameters: `message`, `senderPhone`.
* Result: `status` (`rating` | `comment_only` | `needs_review`), `rating` (decimal or null), `comment`, `reason`, `phone`.

Rules (summary – see the script/reference for exact behaviour):

| Input | Result |
|---|---|
| `5`, `4`, `4,5`, `4.5`, `4,75`, `5!` | rating |
| `Jeg giver jer 5`, `Det er en 4,8`, `4 stjerner`, `5/5` | rating (rating phrase) |
| `5, rigtig god service` | rating 5, comment "rigtig god service" |
| `Jeg fik 3 pakker, men giver jer 5` | rating 5 (3 is a quantity), comment = full text |
| `Fantastisk service` | comment_only (no invented rating) |
| `6`, `0`, `-3`, `5,5` | needs_review (out of range / negative) |
| `Jeg fik 3 pakker`, `2 og 5`, two rating phrases | needs_review (ambiguous) |

### 3.3 Phone normalisation (Required)
Canonical form `+45XXXXXXXX`. `+45`, `0045`, spaces, hyphens, parentheses and dots are handled; plain 8 digits are
Danish; `45`+8 digits is Danish; **foreign numbers are kept whole** (`+46701234567`) – never truncated to 8 digits.
The Office Script returns `phone`. Without the script, an approximate expression (no digit validation):

```
Compose p:
replace(replace(replace(replace(replace(trim(coalesce(variables('PhoneRaw'),'')),' ',''),'-',''),'(',''),')',''),'.','')

Compose PhoneCanonical:
if(startsWith(outputs('p'),'+45'), if(equals(length(outputs('p')),11), outputs('p'), ''),
 if(startsWith(outputs('p'),'0045'), if(equals(length(outputs('p')),12), concat('+', substring(outputs('p'),2)), ''),
  if(startsWith(outputs('p'),'+'), outputs('p'),
   if(startsWith(outputs('p'),'00'), concat('+', substring(outputs('p'),2)),
    if(equals(length(outputs('p')),8), concat('+45', outputs('p')),
     if(and(equals(length(outputs('p')),10), startsWith(outputs('p'),'45')), concat('+', outputs('p')), ''))))))
```

Store the same canonical form for `ReceiverPhone` comparisons (normalise on the fly when comparing).

### 3.4 Matching (Required) — never guess
Implements `decide_match()`:

1. Candidates: `Get items Master Deliveries` with `ShipmentID eq '<id>'` (indexed) – or, if no shipment id,
   `ReceiverPhone` candidates in the last 14 days (indexed `DeliveryDate ge '<received-14d>'` first).
2. If a phone is present and some candidates have the same normalised phone → keep only those; if all
   candidates have a *different* phone → `- Needs review` (`phone_mismatch`).
3. Keep occurrences with `0 ≤ received − DeliveryDate ≤ 14 days`. None → `- Needs review`.
   More than one → `- Needs review` (`multiple_occurrences`).
4. More than one occurrence in the window: drop occurrences with `Not delivered` / `Not collected` (the survey SMS is
   only sent on a D-scan, so a failed attempt cannot have produced the reply), and occurrences whose
   `DeliveryConfirmedAt` is **after** the reply (scanned later – their SMS did not exist yet). The second rule needs the
   reply time: `ReceivedDate` must be *Date and time* (a date-only 00:00 value never drops an occurrence).
   Still more than one → `- Needs review`; the reviewer picks the occurrence in the app (*Vælg denne*, §4).
5. Exactly one occurrence:
   * `SurveyStatus = Received` → `Duplicate` (do **not** overwrite the accepted rating).
   * `DeliveryStatus` = Not delivered / Not collected → `- Needs review` (`reply_but_marked_not_delivered`).
   * `DeliveryStatus` = Pending **and matched on the shipment number** → confirm the delivery and accept (§3.4a).
   * `DeliveryStatus` = Pending, matched on the phone number only → `Awaiting D scan` (store `MasterDeliveryID`, keep
     `ReceivedDate`) – not proof enough.
   * otherwise → accept (3.5).
6. Parser `needs_review` → `- Needs review` with `ProcessingNotes = reason` (MasterDeliveryID filled if matched).
   The delivery is still confirmed (§3.4a) – any reply proves the D-scan, whatever the text says.
7. Parser `comment_only` → accept without a numeric rating (`SurveyRating` stays blank, comment stored).

### 3.4a Same-day delivery confirmation from the reply (Required, decided 09/12/2026)
The survey SMS is sent automatically **only** when a shipment gets its D-scan, and it always contains the shipment
number. A customer reply matched on that number therefore proves the D-scan the same day, before the D-scan list
arrives the next day. Any reply counts (a rating, a comment, or text the parser cannot read).

In the same ETag MERGE as 3.5 (one write, so the status and the rating can never disagree), add:
```
  "DeliveryStatus": "Delivered",
  "DeliveryConfirmedBy": "SMS-svar",
  "DeliveryConfirmedAt": "@{variables('ReceivedUtc')}"
```
and `ProcessingNotes = sms_reply_proves_delivery` on the response. For a parser `needs_review`, write only these
three columns (no survey fields) and set the response to `- Needs review` as before.
Never change the original SMS (`SurveyComment` on Survey Responses). The D-scan list later sets
`DeliveryConfirmedBy = D-scan` (§2); the bonus screen counts the rating only from then.
Reference: `decide_match()` → `confirm_and_accept` in `reference/survey_logic.py` (tests: `test_matching`).

Implementation hint: do the candidate filtering with *Filter array* actions and compare dates with
`div(sub(ticks(variables('Received')), ticks(item()?['DeliveryDate'])), 864000000000)` (days).

### 3.5 Accept with optimistic concurrency (Required)
Update the master row with **Send an HTTP request to SharePoint** so the update only succeeds if nobody changed
the row since it was read:

```
Method: POST
Uri:    _api/web/lists/getbytitle('Master Deliveries')/items(@{variables('MasterId')})
Headers:
  Accept: application/json;odata=nometadata
  Content-Type: application/json;odata=nometadata
  IF-MATCH: @{variables('MasterETag')}        ← "@odata.etag" from the Get item / Get items result
  X-HTTP-Method: MERGE
Body:
{
  "SurveyStatus": "Received",
  "SurveyRating": @{if(equals(outputs('Parse')?['rating'], null), 'null', outputs('Parse')?['rating'])},
  "SurveyComment": "@{replace(outputs('Parse')?['comment'], '"', '\"')}",
  "SurveyResponseDate": "@{variables('ReceivedUtc')}",
  "AcceptedResponseID": @{variables('ResponseId')}      ← only if the recommended column exists
}
```

* HTTP **412** (precondition failed) → re-read the row and re-run 3.4 (it was usually just accepted by a
  parallel run → `Duplicate`).
* Choice columns written through REST take the plain text value as above (`"Received"`).
* Then update the response: `ProcessingStatus = Processed`, `MasterDeliveryID`, `ProcessingNotes`.

### 3.6 Partial failure and retries (Required)
If the master update succeeded but the response update failed, the response stays `Pending`. The recovery job
(flow 5) handles every `Pending` response older than 15 minutes:

| Master row state | Action |
|---|---|
| `SurveyStatus = Received` and `AcceptedResponseID = response.ID` | mark response `Processed` (no second acceptance) |
| no `AcceptedResponseID` column: `SurveyStatus = Received` and `SurveyResponseDate = response.ReceivedDate` and rating equal | mark `Processed` |
| `SurveyStatus = Received` by another response | mark `Duplicate` |
| not received yet | re-run 3.4/3.5 |

All steps are therefore safe to retry; the master row is only ever accepted once (ETag + status check).

### 3.7 Flow settings
* Trigger concurrency: default (parallel) is fine because of 3.1/3.5. *Retry policy*: exponential, 4 retries.
* Wrap 3.2–3.5 in a **Scope** with a *Catch* scope (run after failed/timed out) that sets
  `ProcessingStatus = - Needs review` + `ProcessingNotes = 'flow_error: ' & result()` – never deletes the response.

## 4. Process Reviewed Survey Ratings (existing) — hardening

Trigger: *When an item is created or modified* on `Survey Responses`, **trigger condition**:

```
@and(
  equals(triggerOutputs()?['body/ProcessingStatus/Value'], '- Needs review'),
  or(
    not(equals(triggerOutputs()?['body/ReviewedRating'], null)),
    not(equals(triggerOutputs()?['body/ReviewedMasterID'], null))
  )
)
```
`ReviewedMasterID` (10/12/2026) = the occurrence a reviewer chose with *Vælg denne* when the shipment number has several
occurrences. It may come without a `ReviewedRating` (the parser's rating is then used).

Settings → *Concurrency control* **on, degree 1** (serialises reviews).

1. **Get item** (fresh read) – re-check the condition (the trigger payload can be stale).
2. Validate `1 <= ReviewedRating <= 5`. Invalid → `ProcessingNotes` += "reviewed_rating_invalid", clear
   `ReviewedRating` (REST MERGE), stop.
3. **Conflicting reviewers**: read the item's versions
   `_api/web/lists/getbytitle('Survey Responses')/items(<ID>)/versions?$select=ReviewedRating,Editor,Modified&$top=20`.
   If more than one distinct non-null `ReviewedRating` was written since the status became `- Needs review`,
   do **not** accept: clear `ReviewedRating`, note "Modstridende kontrol – vurder igen" and stop.
   (The app re-reads before writing, but two reviewers can still press *Indsend* at the same second; this is the
   server-side guard.)
4. `ReviewedMasterID` set → use that occurrence (`decide_reviewed_choice()`): it must have the same ShipmentID as the
   response, else note `reviewed_choice_not_a_candidate`, clear `ReviewedMasterID` and stop. Pending → confirm the delivery
   (§3.4a) and accept. Otherwise match exactly as 3.4 using `MasterDeliveryID` if present, else ShipmentID/phone.
   Store the chosen ID in `MasterDeliveryID`.
5. Accept with 3.5 using **ReviewedRating**, or the parser's `SurveyRating` when only an occurrence was chosen
   (the parsed comment from the original SMS is reused);
   set `ProcessingStatus = Processed`, `ReviewedDate = utcNow()`.
   Delivery not confirmed → `Awaiting D scan` (flow 5 will accept `ReviewedRating` later).
   Master already `Received` → `Duplicate`.
6. Never change `SurveyComment` (original text) or `SurveyRating` (parser result) on the response.

The app shows the derived state **Indsendt til flow** while `ProcessingStatus = - Needs review` and
`ReviewedRating` is set, and *Behandlet* only after this flow has set `Processed`.

## 5. Process Pending Surveys After Delivery (existing) — hardening

Trigger: *Recurrence* every 15 minutes (+ optional child-flow call from flow 2). Concurrency **degree 1**.

1. `Get items Survey Responses` – `ProcessingStatus eq 'Awaiting D scan'` (indexed). For each (sequential):
   * get the master row by `MasterDeliveryID`;
   * confirmed → accept with 3.5, using `ReviewedRating` if set, else `SurveyRating`/comment-only;
   * still Pending and the response has a shipment number → confirm and accept (§3.4a) – this clears replies that were
     parked before 09/12/2026;
   * master already `Received` → `Duplicate`;
   * waited more than 14 days → `- Needs review` (`d_scan_timeout`);
   * otherwise leave unchanged.
2. Recovery: `ProcessingStatus eq 'Pending' and ReceivedDate lt '<utcNow-15min>'` → section 3.6.
3. Never discard a response. Never move `ReceivedDate`.

**Race conditions.** A reply that arrives while the D-scan update is running is either accepted directly (flow 3
already sees Done) or parked as `Awaiting D scan` and accepted by this flow on its next run. The ETag update and
the `SurveyStatus` check guarantee a single accepted rating per delivery occurrence.

## 6. Calculate Delivery Statistics (existing) — optimisation

### 6.1 Immediate fixes (Recommended, low risk)
The previous design took hours because it re-calculated many days, looked up statistics rows one by one and
rewrote unchanged rows. For each date it processes:

1. **One** `Get items Delivery Statistics` with `StatisticsDate eq '<date>'` (pagination on) → keep in a variable.
2. Compute the groups from the master rows of that date (one paged `Get items`, `$select` of the needed columns).
3. For each group: *Filter array* on the in-memory statistics (by `StatisticsKey`) – **no SharePoint lookup per group**.
4. Update only if any value differs (compare a `string(...)` of the calculated record with the stored record);
   create if missing.
5. Trigger concurrency **degree 1** (no overlapping executions); *Apply to each* over groups **sequential** when it
   appends to shared variables (parallel loops that mutate variables give wrong totals).

Rating sum without a loop (sum of a numeric array):

```
xpath(xml(json(concat('{"r":{"v":', string(body('Select_ratings')), '}}'))), 'sum(/r/v)')
```
where `Select_ratings` maps the group's rated rows to `float(item()?['SurveyRating'])`.
Bins: `length(body('Filter_bin5'))` with `greaterOrEquals(float(item()?['SurveyRating']), 4.5)`, etc.
Average for display only: `if(equals(rated,0), null, div(ratingSum, rated))` – never averaged again.

### 6.2 Incremental processing (Future – not deployed)
* Persist a **successful watermark** (UTC) in a small list `DSV Flow State` (`Title = StatsWatermark`,
  `Watermark` Date/Time). (The existing settings list has no date column.)
* Run start `T = utcNow()`. Affected dates = distinct `DeliveryDate` of master rows with `Modified ge W`
  (index `Modified`). This automatically includes late survey responses, corrections and re-assigned routes on
  older dates.
* For every affected date recalculate **all** source rows of that date (idempotent), upsert changed groups, and
  set obsolete groups for that date (keys no longer produced) to zero or delete them.
* Only if every date succeeded: `Watermark = T` (the run start, so changes made during the run are picked up
  next time). Never advance after a partial failure.

## 7. Quality alerts — flow "DSV Quality Alerts"
Built as a separate scheduled flow; build: `QUALITY_ALERT_FLOW_GUIDE.md`, rules: `QUALITY_ALERTS_RULES.md`. Once a day it evaluates the
30 whole days before today per courier (≥ QualityMinReplies and average strictly < QualityThreshold), keeps each
courier's state in the list **DSV Quality Alerts** (last e-mailed warning, recovery date, relapse count), suppresses
repeat warnings for 30 days, records recovery and relapse, and e-mails the courier (Courier Companies.AlertEmail, DSV
drift in CC) with its 10 lowest ratings and worst routes only when something changed.
The rules are in `backend/office-scripts/EvaluateQualityAlerts.ts` (tested). Status: not yet deployed — the app does
not claim that alerts are sent until the flow has passed the guide's tests.
