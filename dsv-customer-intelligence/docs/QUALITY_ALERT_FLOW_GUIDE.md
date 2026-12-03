# Quality alert flow — "DSV Quality Alerts"

A scheduled Power Automate flow that runs once a day, evaluates the last 30 days per courier with the quality rule
from **Indstillinger → Kvalitetsregler**, remembers each courier's alert state in the SharePoint list
**DSV Quality Alerts**, and sends **one** summary e-mail, but only when something changed.

All rules live in the Office Script `backend/office-scripts/EvaluateQualityAlerts.ts`
(tested: `node backend/office-scripts/test_alerts.js`). The flow itself only moves data, in about 15 actions.

## Rules

| | |
|---|---|
| Window | The 30 whole days before today (Danish date): `WindowStart ≤ StatisticsDate < Today`. Today is not included, because today's ratings are still coming in. |
| Signal | At least **QualityMinReplies** (default 6) valid ratings **and** an average **strictly below** **QualityThreshold** (default 4,00). Average = Σ RatingSum / Σ RatedResponses. |
| Too few ratings | No signal: the courier's state is left as it is (no warning, no recovery, no reminder). |
| Trend | The 30 days before the window are read only to show "De 30 dage før: …" in the e-mail. |

### What the e-mail contains

A header with the period and rule, an overview table (one line per courier), then one block per courier:
key figures (30-day average, valid ratings, low ratings 1–2 with %), the trend against the 30 days before, the
rating distribution 1–5 ★, the **5 routes with the lowest average** (route without date suffix, depot, ratings,
average in red when below the threshold, low ratings), **"Hvad skal du gøre?"** with recommended actions and a
button **Åbn i appen** (deep link, if AppUrl is set). Sample: `backend/office-scripts/alert-email-sample.html`.

Actions are fixed texts per event in the `ACTIONS` block at the top of the script, so DSV can change the wording.
Two hints are added from the data: when one route has at least 2 low ratings and at least half of them, the e-mail
says to start with that route; when low ratings are spread over 3 or more routes, it points to a general issue
at the courier. Recipients' comments (SMS texts) are never put in the e-mail; the reader opens them in the app.

| Event | When | E-mail |
|---|---|---|
| **New** (Ny advarsel) | Below the threshold, never warned before | Yes |
| **Reminder** (Påmindelse) | Still below, and the last e-mailed warning is ≥ 30 days old | Yes |
| **Relapse** (Tilbagefald) | Below again after a recovery. `RelapseCount` + 1 | Only if the last e-mailed warning is ≥ 30 days old. Otherwise recorded silently (repeat suppression) |
| **Recovery** (Genoprettet) | Was in alert, now on or above the threshold | Only if the last e-mail about this courier was a warning, so a courier that hovers around the threshold does not cause daily e-mails |

* Nothing is written for couriers that are healthy and have no history, so the list stays small.
* If the statistics read returned 5,000 rows (the pagination limit) the data may be incomplete: the run **fails on
  purpose**, nothing is changed and no e-mail is sent. The flow owner receives Power Automate's failure e-mail.
* The e-mail is sent **before** the state is saved. If sending fails, the state is not saved and tomorrow's run
  tries again. A duplicate is possible; a missed warning is not.
* The e-mail contains only courier companies, codes, averages and counts. It contains no recipients, addresses,
  phone numbers or SMS texts.
* Running the flow twice on the same day changes nothing the second time.

---

## 0. One-time preparation (about 10 minutes)

### 0.1 SharePoint list **DSV Quality Alerts**

Site contents → New → List → **DSV Quality Alerts**. Rename nothing; add these columns (exact names, no spaces):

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
* Plain text columns are used on purpose instead of Choice columns, so the flow can write them without the
  `… Value` fields.

### 0.2 Office Script **EvaluateQualityAlerts**

Open the same workbook as the PDF flow, `/DSV-Report-Engine/ReportEngine.xlsx`, in Excel for the web →
**Automate → New script** → replace everything with the contents of
`backend/office-scripts/EvaluateQualityAlerts.ts` → save as **EvaluateQualityAlerts**.

### 0.3 App link (optional)

In Power Apps → the app → **…** → **Details**, copy the **Web link**. Each courier name in the e-mail then links to
the app with the courier opened (`?courier=<code>`). Leave it out and the names are shown without links.

---

## 1. Create the flow

Power Automate → **Create → Scheduled cloud flow** → name **DSV Quality Alerts** → repeat every **1 Day**.
In the trigger (**Recurrence**) → Show advanced options: Time zone **(UTC+01:00) Brussels, Copenhagen, Madrid, Paris**,
At these hours **6**, At these minutes **15**.

Use the same service account as the PDF flow (SharePoint, Excel Online (Business), Office 365 Outlook connections).

> Name every action **exactly** as written in bold below (rename with … → Rename). Spaces become `_` in
> expressions: **Get alert state** → `body('Get_alert_state')`. Enter values in the **Expression** tab
> unless they are plain text.

### 1.1 Composes

| Action (Compose) | Inputs |
|---|---|
| **Today** | `convertFromUtc(utcNow(), 'Romance Standard Time', 'yyyy-MM-dd')` |
| **ReadStart** | `addDays(outputs('Today'), -60, 'yyyy-MM-dd')` (30-day window + the 30 days before it, for the trend in the e-mail) |
| **Recipients** | Plain text, addresses separated by `;`, e.g. `driftleder1@dsv.com;driftleder2@dsv.com` |
| **AppUrl** | Plain text: the web link from 0.3, or leave empty |

### 1.2 Settings and couriers (same as the PDF flow)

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
   `code` = `item()?['CourierCode']`, `name` = `item()?['Title']`.

### 1.3 Statistics for the window

5. **Get items – Get statistics**: List **Delivery Statistics**, Filter Query:

   ```
   StatisticsDate ge '@{outputs('ReadStart')}' and StatisticsDate lt '@{outputs('Today')}' and RatedResponses gt 0
   ```
   Top Count `5000`. Settings → **Pagination On**, Threshold **5000**.
   (Only rows with ratings are read, which keeps the read small. If SharePoint ever answers with a list-view
   threshold error, remove ` and RatedResponses gt 0`; the script ignores rows without ratings anyway.)
6. **Select – Stat rows**: From `body('Get_statistics')?['value']`, Map:

   | Key | Value |
   |---|---|
   | d | `if(contains(string(item()?['StatisticsDate']), 'T'), convertFromUtc(item()?['StatisticsDate'], 'Romance Standard Time', 'yyyy-MM-dd'), substring(string(item()?['StatisticsDate']), 0, 10))` |
   | cc | `coalesce(item()?['CourierCompany'], '')` |
   | dep | `coalesce(item()?['Depot']?['Value'], '')` |
   | rt | `coalesce(item()?['RouteNumber'], '')` |
   | rated | `coalesce(item()?['RatedResponses'], 0)` |
   | rsum | `coalesce(item()?['RatingSum'], 0)` |
   | r1 | `coalesce(item()?['Rating1'], 0)` |
   | r2 | `coalesce(item()?['Rating2'], 0)` |
   | r3 | `coalesce(item()?['Rating3'], 0)` |
   | r4 | `coalesce(item()?['Rating4'], 0)` |
   | r5 | `coalesce(item()?['Rating5'], 0)` |

### 1.4 Current alert state

7. **Get items – Get alert state**: List **DSV Quality Alerts**, Top Count `500`.
8. **Select – Alert state**: From `body('Get_alert_state')?['value']`, Map:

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

   > If one of the three date rows gives an error such as *"…was not valid…"* on a run, the column returns a
   > date without a time. Use this form instead (shown for AlertSince):
   > `if(empty(item()?['AlertSince']), '', substring(string(item()?['AlertSince']), 0, 10))`

### 1.5 Evaluate

9. **Excel Online (Business) – Run script – Evaluate**: Location *OneDrive for Business*, Document Library
   *OneDrive*, File `/DSV-Report-Engine/ReportEngine.xlsx`, Script **EvaluateQualityAlerts**. Parameters:

   | Parameter | Value |
   |---|---|
   | statsJson | `string(body('Stat_rows'))` |
   | rowCount | `length(body('Get_statistics')?['value'])` |
   | pageLimit | `5000` (must equal the pagination threshold) |
   | stateJson | `string(body('Alert_state'))` |
   | couriersJson | `string(body('Couriers'))` |
   | settingsJson | `string(outputs('Settings'))` |
   | today | `outputs('Today')` |
   | appUrl | `outputs('AppUrl')` |

10. **Condition – Evaluate ok**: left `body('Evaluate')?['result']?['ok']`, *is equal to*, right `true` (expression).

    **No** branch: **Terminate – Stop**: Status **Failed**, Code `ALERT`, Message `body('Evaluate')?['result']?['error']`.

    **Yes** branch, in this order:

    1. **Condition – Has notices**: `body('Evaluate')?['result']?['noticeCount']` *is greater than* `0`.
       **Yes**: **Office 365 Outlook – Send an email (V2) – Send alert mail**:
       To `outputs('Recipients')`, Subject `body('Evaluate')?['result']?['subject']`,
       Body: switch the editor to **code view** (`</>`) and put the expression `body('Evaluate')?['result']?['html']`.
       **No**: leave empty.
    2. **Apply to each – Save state** (below *Has notices*, still in the Yes branch), from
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

       > The Update item and Create item actions in the designer may name a pasted expression the same way in both
       > branches. That is fine: both refer to the loop **Save state**.

Save. The whole flow is about 15 actions.

---

## 2. Tests (run in this order)

Run each with **Test → Manually**. For the first runs, put only your own address in **Recipients**.

| # | Test | Expected |
|---|---|---|
| 1 | First run | Every courier that is below the threshold right now becomes **New**: one e-mail listing them, and one item each in DSV Quality Alerts (`AlertState` Alert, `LastEvent` New). The run history for **Evaluate** shows `summary`. No e-mail if nobody is below. |
| 2 | Run again straight away | `changeCount` 0, no e-mail, no new list items or versions (repeat suppression and idempotency). |
| 3 | Reminder: in the list, set one Alert courier's **LastAlertDate** to 31 days ago → run | E-mail with that courier under *Påmindelse*, `LastAlertDate` = today. |
| 4 | Recovery: add an item for a courier that is **healthy** now (Title = its code, AlertState `Alert`, LastNotice `Alert`, LastAlertDate 10 days ago) → run | E-mail under *Genoprettet*, item becomes `OK` with RecoveredDate today. Delete this test item afterwards. |
| 5 | Read limit: temporarily set **pageLimit** to `1` → run | Run fails at **Stop** with *"…ramte læsegrænsen…"*, no e-mail, no list changes. Set it back to `5000`. |

Then put the real recipients in **Recipients** and turn the flow on.

## 3. Troubleshooting

| Message | Cause / fix |
|---|---|
| `InvalidTemplate … 'Get_alert_state' … not defined` | An action name differs from this guide. Rename it exactly, or re-pick the value from Dynamic content. |
| `InvalidPaginationPolicy … Maximum: '5000'` | Pagination threshold must be 5000. |
| Run script: *"The parameter … was not found"* | The script in Excel was saved before the parameters existed. Re-open ReportEngine.xlsx, paste the script again, save, and re-select the script in **Evaluate**. |
| Create/Update item: *"…cannot be converted to type DateTime"* | A date expression returns `''`. Use the `if(empty(…), null, …)` forms above exactly. |
| E-mail shows HTML code as text | The Body was not in code view. Switch to `</>` and enter the expression again. |
