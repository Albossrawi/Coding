# Build: flow "DSV Quality Alerts"

Daily flow that e-mails couriers below the quality threshold (DSV in CC). Rules, e-mail contents and GDPR notes:
`QUALITY_ALERTS_RULES.md`. All logic is in the Office Script; the flow only reads, sends and saves.

## 0. Preparation

1. **New list `DSV Quality Alerts`**: add column **StateJson** (Multiple lines of text, *plain text*). Turn on
   versioning. Add one item: Title `State`, StateJson `[]`. Permissions: service account *Contribute*.
2. **Courier Companies**: add column **AlertEmail** (Single line of text). Fill in the courier leaders' addresses
   (several with `;`).
3. **Script**: open `/DSV-Report-Engine/ReportEngine.xlsx` → Automate → New script → paste
   `backend/office-scripts/EvaluateQualityAlerts.ts` → save as **EvaluateQualityAlerts**. After an update of the file,
   paste it again (select all, replace, save).
4. **App**: in Power Apps Studio → Data → Add data → SharePoint → the site → **DSV Quality Alerts**. The app reads
   the log from `StateJson` for the card *Kvalitetsadvarsler* on Vognmænd (read only; users need *Read* on the list).

## 1. Flow

**Scheduled cloud flow** `DSV Quality Alerts`, every 1 day, time zone Copenhagen, hour 6, minute 15.
Service account as owner. Name each action exactly as in bold; values go in the **Expression** tab unless plain text.

| # | Action | Name | Settings |
|---|---|---|---|
| 1 | Compose | **Today** | `convertFromUtc(utcNow(), 'Romance Standard Time', 'yyyy-MM-dd')` |
| 2 | Compose | **DsvCc** | Plain text: DSV drift addresses, `;`-separated |
| 3 | Compose | **TestRecipient** | Plain text: your own address while testing; empty = live |
| 4 | Get items | **Get settings** | DSV App Settings · Filter `Title eq 'Global'` · Top 1 |
| 5 | Get items | **Get couriers** | Courier Companies · Top 500 |
| 6 | Get items | **Get statistics** | Delivery Statistics · Filter (below) · Top 5000 · Pagination on, 5000 |
| 7 | Get items | **Get ratings** | Master Deliveries · Filter (below) · Top 5000 · Pagination on, 5000 |
| 8 | Select | **Rating rows** | From `body('Get_ratings')?['value']` · Map (below) |
| 9 | Get items | **Get alert state** | DSV Quality Alerts · Filter `Title eq 'State'` · Top 1 |
| 10 | Excel – Run script | **Evaluate** | ReportEngine.xlsx · EvaluateQualityAlerts · Parameters (below) |
| 11 | Condition | **Evaluate ok** | `body('Evaluate')?['result']?['ok']` is equal to `true` |
| 11a | ↳ No: Terminate | **Stop** | Failed · Message `body('Evaluate')?['result']?['error']` |
| 11b | ↳ Yes: Apply to each | **Send mails** | From `body('Evaluate')?['result']?['mails']`, containing **Send an email (V2)** (below) |
| 11c | ↳ Yes, after 11b: Condition | **Has changes** | `body('Evaluate')?['result']?['changeCount']` is greater than `0` |
| 11d | ↳ ↳ Yes: Update item | **Save state** | DSV Quality Alerts · Id `first(body('Get_alert_state')?['value'])?['ID']` · Title `State` · StateJson `body('Evaluate')?['result']?['newStateJson']` |

**6 – Filter:**
```
StatisticsDate ge '@{addDays(outputs('Today'), -60, 'yyyy-MM-dd')}' and StatisticsDate lt '@{outputs('Today')}' and RatedResponses gt 0
```

**7 – Filter:**
```
DeliveryDate ge '@{addDays(outputs('Today'), -30, 'yyyy-MM-dd')}' and DeliveryDate lt '@{outputs('Today')}' and SurveyStatus eq 'Received'
```

**8 – Map** (only these columns; recipient data never reaches the script):

| Key | Value |
|---|---|
| d | `item()?['DeliveryDate']` |
| cc | `item()?['CourierCompany']` |
| dep | `item()?['Depot']?['Value']` |
| rt | `item()?['Title']` |
| stop | `item()?['StopNumber']` |
| ship | `item()?['ShipmentID']` |
| st | `item()?['DeliveryStatus']?['Value']` |
| ss | `item()?['SurveyStatus']?['Value']` |
| r | `item()?['SurveyRating']` |

**10 – Parameters:**

| Parameter | Value |
|---|---|
| statsJson | `string(body('Get_statistics')?['value'])` |
| statCount | `length(body('Get_statistics')?['value'])` |
| ratingsJson | `string(body('Rating_rows'))` |
| ratingCount | `length(body('Get_ratings')?['value'])` |
| pageLimit | `5000` |
| stateJson | `coalesce(first(body('Get_alert_state')?['value'])?['StateJson'], '[]')` |
| couriersJson | `string(body('Get_couriers')?['value'])` |
| settingsJson | `string(body('Get_settings')?['value'])` |
| today | `outputs('Today')` |
| ccRecipients | `outputs('DsvCc')` |
| testRecipient | `outputs('TestRecipient')` |

**11b – Send an email (V2):** To `items('Send_mails')?['to']` · Subject `items('Send_mails')?['subject']` ·
Body in **code view** (`</>`): `items('Send_mails')?['html']` · Advanced → CC `items('Send_mails')?['cc']`.

## 2. Test (TestRecipient = your address)

1. **Run** → a `[TEST]` e-mail per courier below the threshold (banner shows the real recipients); StateJson filled.
2. **Run again** → no e-mail, StateJson unchanged.
3. **Read limit:** set pageLimit to `1` → run fails at **Stop**, nothing sent. Set it back to `5000`.

**Go live:** set StateJson back to `[]` (so the couriers from the test get the real warning), clear TestRecipient,
save. Reminder, relapse and recovery are covered by the script's tests.

## 3. Errors

| Message | Fix |
|---|---|
| `InvalidTemplate … not defined` | An action name differs from the table. Rename it exactly. |
| `InvalidPaginationPolicy` | Pagination threshold must be 5000. |
| List view threshold (Get statistics / Get ratings) | Remove the last ` and …` part of the filter; the script filters it too. |
| Run script: parameter not found | Paste the script again in Excel, save, re-select it in **Evaluate**. |
| Run script: request too large | Tell the developer (the raw statistics read is too big; switch it to a Select). |
| Stop: *StateJson … kunne ikke læses* | Set StateJson to `[]`. |
| E-mail shows HTML as text | Body was not in code view. |
| Send email: CC invalid when empty | CC `if(empty(items('Send_mails')?['cc']), null, items('Send_mails')?['cc'])` |
