# Quality alert flow — "DSV Quality Alerts"

A scheduled Power Automate flow that runs once a day, evaluates the last 30 days per courier with the quality rule
from **Indstillinger → Kvalitetsregler**, remembers each courier's alert state in the SharePoint list
**DSV Quality Alerts**, and e-mails **the courier** (DSV drift in CC) when something changed: a new warning, a
reminder after 30 days, a relapse, or a recovery.

All rules and the e-mail text live in the Office Script `backend/office-scripts/EvaluateQualityAlerts.ts`
(tested: `node backend/office-scripts/test_alerts.js`; sample e-mails in `backend/office-scripts/alert-samples/`).
The flow itself only moves data.

## Rules

| | |
|---|---|
| Window | The 30 whole days before today (Danish date): `Today − 30 ≤ date < Today`. Today is not included, because today's ratings are still coming in. |
| Signal | At least **QualityMinReplies** (default 6) valid ratings **and** an average **strictly below** **QualityThreshold** (default 4,00). Average = Σ RatingSum / Σ RatedResponses (Delivery Statistics). |
| Too few ratings | No signal: the courier's state is left as it is (no warning, no recovery, no reminder). |
| Trend | The 30 days before the window are read only to show "De 30 dage før: …" in the e-mail. |

| Event | When | E-mail to the courier |
|---|---|---|
| **New** (Kvalitetsadvarsel) | Below the threshold, never warned before | Yes |
| **Reminder** (Påmindelse) | Still below, and the last e-mailed warning is ≥ 30 days old | Yes |
| **Relapse** (igen under kravet) | Below again after a recovery. `RelapseCount` + 1 | Only if the last e-mailed warning is ≥ 30 days old. Otherwise recorded silently (repeat suppression) |
| **Recovery** (Tilbage over kravet) | Was in alert, now on or above the threshold | Only if the last e-mail to this courier was a warning, so a courier that hovers around the threshold does not get daily e-mails |

* Nothing is written for couriers that are healthy and have no history, so the list stays small.
* If a read returns 5,000 rows (the pagination limit) the data may be incomplete: the run **fails on purpose**,
  nothing is sent or changed. The flow owner receives Power Automate's failure e-mail.
* The e-mails are sent **before** the state is saved. If sending fails, the state is not saved and tomorrow's run
  tries again. A duplicate is possible; a missed warning is not.
* Running the flow twice on the same day changes nothing the second time.

### Who receives what

| Situation | To | CC |
|---|---|---|
| Courier has an address in **Courier Companies → AlertEmail** | the courier (several addresses with `;`) | **DsvCc** (DSV drift) |
| Courier has no address | **DsvCc**, with a red note "Videresend denne e-mail til vognmanden, og tilføj adressen" | – |
| **TestRecipient** is filled in | only the test address, subject starts with `[TEST]`, a yellow banner names the real recipients | – |

One e-mail per courier. Replies go to the flow's service account mailbox; the text asks the courier to *reply all*,
so DSV drift in CC receives the answer.

### What the e-mail contains

Header with courier and period, the event, "Kære <vognmand>" with a short explanation, key figures (30-day average,
valid ratings, low ratings 1–2 with %), trend against the 30 days before, DSV's requirement, rating distribution
1–5 ★, **the 10 lowest individual ratings** below the threshold (date, route, stop, shipment number, depot,
rating), **the 5 routes with the lowest average**, **"Hvad beder vi jer om?"** with numbered actions, and a
signature. A recovery e-mail has no list of low ratings.

* Texts per event (subject, title, intro, actions) and the signature are in the `TEXTS` and `SIGNATURE` blocks at the
  top of the script, so DSV can change the wording. Two hints are added from the data: one route with ≥ 2 low
  ratings and at least half of them ("start med chaufføren … på denne rute"), or low ratings spread over ≥ 3 routes.
* **Personal data:** the flow reads only date, route, stop number, shipment number, depot, status and rating from
  Master Deliveries: data the courier already has for its own deliveries. Recipient names, addresses, phone numbers
  and the recipients' **comments/SMS texts are not read and never sent**. Sending comments to couriers would need
  DSV's GDPR approval first.

---

## 0. One-time preparation (about 15 minutes)

### 0.1 SharePoint list **DSV Quality Alerts**

Site contents → New → List → **DSV Quality Alerts**. Add these columns (exact names, no spaces):

| Column | Type | Settings |
|---|---|---|
| Title | (exists) | Holds the courier code. *Enforce unique values* = Yes (this also indexes it) |
| CourierName | Single line of text | |
| AlertState | Single line of text | `Alert` or `OK` |
| AlertSince | Date and time | **Date only** |
| LastAlertDate | Date and time | **Date only**. Date of the last e-mailed warning |
| LastNotice | Single line of text | `Alert` or `Recovery`: what the last e-mail said |
| RecoveredDate | Date and time | **Date only** |
| RelapseCount | Number | 0 decimals |
| LastEvent | Single line of text | `New`, `Reminder`, `Relapse` or `Recovery` |
| LastEventDate | Date and time | **Date only** |
| LastAverage | Number | 2 decimals |
| LastRated | Number | 0 decimals |

* List settings → Versioning settings → **Create a version each time you edit an item** = Yes. The version history
  is the log of every event per courier.
* Permissions: drift readers *Read*, the flow's service account *Contribute*.
* Plain text columns are used on purpose instead of Choice columns, so the flow can write them without `… Value`.

### 0.2 Courier e-mail addresses

**Courier Companies** → add column **AlertEmail** (Single line of text). Fill in the courier leader's address per
courier; several addresses separated by `;`. Couriers without an address are handled as described above.

### 0.3 Office Script **EvaluateQualityAlerts**

Open the same workbook as the PDF flow, `/DSV-Report-Engine/ReportEngine.xlsx`, in Excel for the web →
**Automate → New script** → replace everything with the contents of
`backend/office-scripts/EvaluateQualityAlerts.ts` → save as **EvaluateQualityAlerts**.

---

## 1. Create the flow

Power Automate → **Create → Scheduled cloud flow** → name **DSV Quality Alerts** → repeat every **1 Day**.
In the trigger (**Recurrence**) → Show advanced options: Time zone **(UTC+01:00) Brussels, Copenhagen, Madrid, Paris**,
At these hours **6**, At these minutes **15**.

Use the same service account as the PDF flow (SharePoint, Excel Online (Business), Office 365 Outlook connections).
The e-mails are sent from this account.

> Name every action **exactly** as written in bold below (rename with … → Rename). Spaces become `_` in
> expressions: **Get alert state** → `body('Get_alert_state')`. Enter values in the **Expression** tab
> unless they are plain text.

### 1.1 Composes

| Action (Compose) | Inputs |
|---|---|
| **Today** | `convertFromUtc(utcNow(), 'Romance Standard Time', 'yyyy-MM-dd')` |
| **WindowStart** | `addDays(outputs('Today'), -30, 'yyyy-MM-dd')` |
| **ReadStart** | `addDays(outputs('Today'), -60, 'yyyy-MM-dd')` |
| **DsvCc** | Plain text: DSV drift addresses separated by `;` (required) |
| **TestRecipient** | Plain text: **your own address while testing**. Clear it (leave empty) to send to the couriers. |

### 1.2 Settings and couriers

1. **Get items – Get settings**: List **DSV App Settings**, Filter Query `Title eq 'Global'`, Top Count `1`.
2. **Compose – Settings**:

   ```json
   {
     "qualityMinReplies": "@{coalesce(first(body('Get_settings')?['value'])?['QualityMinReplies'], 6)}",
     "qualityThreshold": "@{coalesce(first(body('Get_settings')?['value'])?['QualityThreshold'], 4)}"
   }
   ```
3. **Get items – Get couriers**: List **Courier Companies**, Top Count `500`.
4. **Select – Couriers**: From `body('Get_couriers')?['value']`, Map
   `code` = `item()?['CourierCode']`, `name` = `item()?['Title']`, `email` = `coalesce(item()?['AlertEmail'], '')`.

### 1.3 Statistics (60 days)

5. **Get items – Get statistics**: List **Delivery Statistics**, Filter Query:

   ```
   StatisticsDate ge '@{outputs('ReadStart')}' and StatisticsDate lt '@{outputs('Today')}' and RatedResponses gt 0
   ```
   Top Count `5000`. Settings → **Pagination On**, Threshold **5000**.
   (If SharePoint ever answers with a list-view threshold error, remove ` and RatedResponses gt 0`.)
6. **Select – Stat rows**: From `body('Get_statistics')?['value']`, Map:

   | Key | Value |
   |---|---|
   | d | `if(contains(string(item()?['StatisticsDate']), 'T'), convertFromUtc(item()?['StatisticsDate'], 'Romance Standard Time', 'yyyy-MM-dd'), substring(string(item()?['StatisticsDate']), 0, 10))` |
   | cc | `coalesce(item()?['CourierCompany'], '')` |
   | dep | `coalesce(item()?['Depot']?['Value'], '')` |
   | rt | `coalesce(item()?['RouteNumber'], '')` |
   | rated | `coalesce(item()?['RatedResponses'], 0)` |
   | rsum | `coalesce(item()?['RatingSum'], 0)` |
   | r1 … r5 | `coalesce(item()?['Rating1'], 0)` … `coalesce(item()?['Rating5'], 0)` |

### 1.4 Individual ratings (30 days)

7. **Get items – Get ratings**: List **Master Deliveries**, Filter Query:

   ```
   DeliveryDate ge '@{outputs('WindowStart')}' and DeliveryDate lt '@{outputs('Today')}' and SurveyStatus eq 'Received'
   ```
   Top Count `5000`, **Pagination On**, Threshold **5000**.
   **Limit columns by view** is not needed; the Select below keeps only the columns listed (no recipient data).
8. **Select – Rating rows**: From `body('Get_ratings')?['value']`, Map:

   | Key | Value |
   |---|---|
   | d | `if(contains(string(item()?['DeliveryDate']), 'T'), convertFromUtc(item()?['DeliveryDate'], 'Romance Standard Time', 'yyyy-MM-dd'), substring(string(item()?['DeliveryDate']), 0, 10))` |
   | cc | `coalesce(item()?['CourierCompany'], '')` |
   | dep | `coalesce(item()?['Depot']?['Value'], '')` |
   | rt | `coalesce(item()?['Title'], '')` |
   | stop | `item()?['StopNumber']` |
   | ship | `coalesce(item()?['ShipmentID'], '')` |
   | st | `coalesce(item()?['DeliveryStatus']?['Value'], '')` |
   | ss | `coalesce(item()?['SurveyStatus']?['Value'], '')` |
   | r | `item()?['SurveyRating']` |

   (RouteNumber is the renamed Title column of Master Deliveries, hence `Title`.)

### 1.5 Current alert state

9. **Get items – Get alert state**: List **DSV Quality Alerts**, Top Count `500`.
10. **Select – Alert state**: From `body('Get_alert_state')?['value']`, Map:

    | Key | Value |
    |---|---|
    | id | `item()?['ID']` |
    | code | `coalesce(item()?['Title'], '')` |
    | state | `coalesce(item()?['AlertState'], 'OK')` |
    | since | `if(empty(item()?['AlertSince']), '', convertFromUtc(item()?['AlertSince'], 'Romance Standard Time', 'yyyy-MM-dd'))` |
    | lastAlert | `if(empty(item()?['LastAlertDate']), '', convertFromUtc(item()?['LastAlertDate'], 'Romance Standard Time', 'yyyy-MM-dd'))` |
    | lastNotice | `coalesce(item()?['LastNotice'], '')` |
    | recovered | `if(empty(item()?['RecoveredDate']), '', convertFromUtc(item()?['RecoveredDate'], 'Romance Standard Time', 'yyyy-MM-dd'))` |
    | relapses | `coalesce(item()?['RelapseCount'], 0)` |

    > If a date row gives an error such as *"…was not valid…"*, the column returns a date without a time. Use
    > `if(empty(item()?['AlertSince']), '', substring(string(item()?['AlertSince']), 0, 10))` instead (likewise
    > for the other two).

### 1.6 Evaluate

11. **Excel Online (Business) – Run script – Evaluate**: Location *OneDrive for Business*, Document Library
    *OneDrive*, File `/DSV-Report-Engine/ReportEngine.xlsx`, Script **EvaluateQualityAlerts**. Parameters:

    | Parameter | Value |
    |---|---|
    | statsJson | `string(body('Stat_rows'))` |
    | statCount | `length(body('Get_statistics')?['value'])` |
    | ratingsJson | `string(body('Rating_rows'))` |
    | ratingCount | `length(body('Get_ratings')?['value'])` |
    | pageLimit | `5000` (must equal the pagination threshold) |
    | stateJson | `string(body('Alert_state'))` |
    | couriersJson | `string(body('Couriers'))` |
    | settingsJson | `string(outputs('Settings'))` |
    | today | `outputs('Today')` |
    | ccRecipients | `outputs('DsvCc')` |
    | testRecipient | `outputs('TestRecipient')` |

12. **Condition – Evaluate ok**: left `body('Evaluate')?['result']?['ok']`, *is equal to*, right `true` (expression).

    **No** branch: **Terminate – Stop**: Status **Failed**, Code `ALERT`, Message `body('Evaluate')?['result']?['error']`.

    **Yes** branch, in this order:

    1. **Apply to each – Send mails**, from `body('Evaluate')?['result']?['mails']`. Inside it:
       **Office 365 Outlook – Send an email (V2) – Send alert mail**:
       To `items('Send_mails')?['to']`, Subject `items('Send_mails')?['subject']`,
       Body: switch the editor to **code view** (`</>`) and put the expression `items('Send_mails')?['html']`.
       Show advanced options → CC `items('Send_mails')?['cc']`.
    2. **Apply to each – Save state** (below *Send mails*, still in the Yes branch), from
       `body('Evaluate')?['result']?['changes']`. Inside it:

       **Condition – Exists**: `items('Save_state')?['id']` *is greater than* `0`.

       **Yes**: **Update item – Update state** (List **DSV Quality Alerts**, Id `items('Save_state')?['id']`).
       **No**: **Create item – Create state** (List **DSV Quality Alerts**).
       Both get the same fields:

       | Field | Value |
       |---|---|
       | Title | `items('Save_state')?['code']` |
       | CourierName | `items('Save_state')?['name']` |
       | AlertState | `items('Save_state')?['state']` |
       | AlertSince | `if(empty(items('Save_state')?['since']), null, items('Save_state')?['since'])` |
       | LastAlertDate | `if(empty(items('Save_state')?['lastAlert']), null, items('Save_state')?['lastAlert'])` |
       | LastNotice | `items('Save_state')?['lastNotice']` |
       | RecoveredDate | `if(empty(items('Save_state')?['recovered']), null, items('Save_state')?['recovered'])` |
       | RelapseCount | `items('Save_state')?['relapses']` |
       | LastEvent | `items('Save_state')?['event']` |
       | LastEventDate | `items('Save_state')?['eventDate']` |
       | LastAverage | `items('Save_state')?['average']` |
       | LastRated | `items('Save_state')?['rated']` |

Save.

---

## 2. Tests (run in this order, with **TestRecipient** = your own address)

Run each with **Test → Manually**.

| # | Test | Expected |
|---|---|---|
| 1 | First run | One `[TEST]` e-mail per courier that is below the threshold right now; the yellow banner shows the courier's address (or the red note if AlertEmail is empty). One item each in DSV Quality Alerts (`AlertState` Alert, `LastEvent` New). **Evaluate** shows `summary`. No e-mail if nobody is below. Check the 10 lowest ratings against the app (Vognmænd → courier). |
| 2 | Run again straight away | `changeCount` 0, no e-mail, no new list items or versions. |
| 3 | Reminder: in the list, set one Alert courier's **LastAlertDate** to 31 days ago → run | `[TEST]` reminder e-mail for that courier, `LastAlertDate` = today. |
| 4 | Recovery: add an item for a courier that is **healthy** now (Title = its code, AlertState `Alert`, LastNotice `Alert`, LastAlertDate 10 days ago) → run | `[TEST]` "Tilbage over kravet" e-mail; item becomes `OK` with RecoveredDate today. Delete this test item afterwards. |
| 5 | Read limit: temporarily set **pageLimit** to `1` → run | Run fails at **Stop** with *"…ramte grænsen…"*, no e-mail, no list changes. Set it back to `5000`. |

**Going live:** the items created in test 1 are real state, so the couriers already warned in the test will
**not** get the real warning until the 30-day reminder. To send them the real warning, delete all items in
DSV Quality Alerts, clear **TestRecipient**, then run once (or wait for 06:15).

## 3. Troubleshooting

| Message | Cause / fix |
|---|---|
| `InvalidTemplate … 'Get_alert_state' … not defined` | An action name differs from this guide. Rename it exactly, or re-pick the value from Dynamic content. |
| `InvalidPaginationPolicy … Maximum: '5000'` | Pagination threshold must be 5000. |
| Get ratings: *"The attempted operation is prohibited because it exceeds the list view threshold"* | `DeliveryDate` must be indexed (SHAREPOINT_SETUP §1.4). `SurveyStatus` is indexed too; if needed remove ` and SurveyStatus eq 'Received'` (the script filters it anyway). |
| Run script: *"The parameter … was not found"* | The script in Excel is an older version. Paste the script again, save, and re-select the script in **Evaluate**. |
| Create/Update item: *"…cannot be converted to type DateTime"* | A date expression returns `''`. Use the `if(empty(…), null, …)` forms above exactly. |
| E-mail shows HTML code as text | The Body was not in code view. Switch to `</>` and enter the expression again. |
| Send an email: *"…CC… is not valid"* when CC is empty | Remove the CC field, and instead set Body/To as above; or use `if(empty(items('Send_mails')?['cc']), null, items('Send_mails')?['cc'])`. |
