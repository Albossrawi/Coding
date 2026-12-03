# PDF flow — "Generate DSV Report PDF"

The app only puts a row in **DSV Report Requests** (status `Queued`). This Power Automate flow picks the row up,
reads the data directly from SharePoint, lets the Office Script **BuildDsvReport** calculate the report and produce
an A4 HTML page, converts it to PDF and saves it in the restricted library **DSV Reports**. Reports are never
e-mailed.

```
Queued ──▶ Processing ──▶ Ready  (PDF in DSV Reports, ReportUrl set)
                    └───▶ Failed (readable reason in RequestMessage)
Queued ──▶ Cancelled (by the requester in the app; the flow skips it)
```

All calculations live in `backend/office-scripts/BuildDsvReport.ts` (tested: `node backend/office-scripts/test_report.js`),
so the flow itself is only data plumbing: about 20 actions.

---

## 0. One-time preparation (about 15 minutes)

| # | What | Where |
|---|---|---|
| 1 | Use a **service account** to own the flow and all its connections (SharePoint, OneDrive for Business, Excel Online (Business)) | Not a personal account: reports must keep working when people change jobs |
| 2 | Create the document library **DSV Reports** on LastmileDrift2, stop inheriting permissions: readers *Read*, service account *Contribute* | Site contents → New → Document library |
| 3 | Add the choice **Cancelled** to `RequestStatus` in **DSV Report Requests** | List settings → RequestStatus |
| 4 | In the service account's OneDrive create the folder **/DSV-Report-Engine** containing an empty workbook **ReportEngine.xlsx**, and the folder **/DSV-Report-Temp** | OneDrive |
| 5 | Open ReportEngine.xlsx in Excel for the web → **Automate → New script** → replace everything with the contents of `backend/office-scripts/BuildDsvReport.ts` → save as **BuildDsvReport** | Excel for the web |

The workbook is never read or written; Office Scripts simply need a workbook to run in.

---

## 1. Create the flow

Power Automate → **Create → Automated cloud flow** → name **Generate DSV Report PDF** → trigger
**SharePoint – When an item is created** → Site `https://dsvcorp.sharepoint.com/teams/LastmileDrift2`,
List **DSV Report Requests**.

**Trigger settings** (… → Settings):
* Trigger condition: `@equals(triggerOutputs()?['body/RequestStatus/Value'], 'Queued')`
* Concurrency control: **On**, degree **5**

> Rename every action exactly as written in **bold** below (… → Rename). The expressions refer to these names.
> Spaces in names become `_` in expressions (e.g. **Get settings** → `body('Get_settings')`).

> **Pagination limit.** Standard Power Automate licences allow a pagination threshold of at most **5,000**
> (`InvalidPaginationPolicy … Maximum: '5000'`, seen 02/12/2026); premium licences allow 100,000. Threshold and
> `pageLimit` must be equal. A month that reaches the limit is refused as possibly incomplete – never reported with
> partial numbers. If that happens, the reads must be changed to batches (SharePoint REST with `$skiptoken`).

### 1.1 Variables (top level, directly under the trigger)

| Action | Name | Type | Value |
|---|---|---|---|
| Initialize variable | **RowsJson** | String | *(empty)* |
| Initialize variable | **RowCount** | Integer | `0` |

### 1.2 Request data

**Compose – MonthStart** (expression; converts SharePoint's UTC date to Danish date):

```
if(contains(string(triggerOutputs()?['body/MonthStart']), 'T'),
   convertFromUtc(triggerOutputs()?['body/MonthStart'], 'Romance Standard Time', 'yyyy-MM-dd'),
   substring(string(triggerOutputs()?['body/MonthStart']), 0, 10))
```

**Compose – MonthEnd** (first day of the next month, used as an exclusive upper bound):

```
formatDateTime(addToTime(outputs('MonthStart'), 1, 'Month'), 'yyyy-MM-dd')
```

**Compose – Request** (switch the input box to code view and paste; every value is an expression, so names with
quotes or apostrophes are passed safely):

```json
{
  "key": "@{triggerOutputs()?['body/Title']}",
  "kind": "@{triggerOutputs()?['body/ReportKind/Value']}",
  "sender": "@{coalesce(triggerOutputs()?['body/SenderName'], '')}",
  "codes": "@{coalesce(triggerOutputs()?['body/CourierCode'], '')}",
  "depot": "@{coalesce(triggerOutputs()?['body/DepotName'], 'Alle depoter')}",
  "monthStart": "@{outputs('MonthStart')}",
  "requestedBy": "@{triggerOutputs()?['body/Author/DisplayName']}"
}
```

> If a sender name can contain a double quote (`"`), use `replace(…, '"', '\"')` around `SenderName`.
> Apostrophes are fine.

### 1.3 Skip cancelled requests and claim the request

**Get item – Get current request**: Site, List **DSV Report Requests**, Id `triggerOutputs()?['body/ID']`.

**Condition – Still queued**: `body('Get_current_request')?['RequestStatus']?['Value']` *is equal to* `Queued`.
* **No** branch: **Terminate** – Status *Succeeded* (the request was cancelled in the app or is already taken).
* **Yes** branch: leave empty. Continue *after* the condition.

**Update item – Mark processing**: Id `triggerOutputs()?['body/ID']`, **Title** `triggerOutputs()?['body/Title']`
(Title is required by the action), **RequestStatus Value** `Processing`.

### 1.4 Scope **Try**

Add a **Scope** named **Try** and put the following actions inside it.

1. **Get items – Get settings**: List **DSV App Settings**, Filter Query `Title eq 'Global'`, Top Count `1`.
2. **Compose – Settings**:

   ```json
   {
     "qualityMinReplies": "@{coalesce(first(body('Get_settings')?['value'])?['QualityMinReplies'], 6)}",
     "qualityThreshold": "@{coalesce(first(body('Get_settings')?['value'])?['QualityThreshold'], 4)}"
   }
   ```
3. **Get items – Get couriers**: List **Courier Companies**, Top Count `500`.
4. **Select – Couriers**: From `body('Get_couriers')?['value']`, Map (text mode):
   `{"code": item()?['CourierCode'], "name": item()?['Title']}` → in the key/value editor:
   `code` = `item()?['CourierCode']`, `name` = `item()?['Title']`.
5. **Condition – Is customer report**: `outputs('Request')?['kind']` *is equal to* `Customer`.

   **Yes** branch (Master Deliveries, only this customer; numbered variants such as `Ellos Denmark A/S (1)`, `(2)`, `(3)`
   are one customer, so the read uses `startswith` and the script keeps only the exact group):
   * **Get items – Get deliveries**: List **Master Deliveries**,
     Filter Query:
     `DeliveryDate ge '@{outputs('MonthStart')}' and DeliveryDate lt '@{outputs('MonthEnd')}' and startswith(Sender, '@{replace(outputs('Request')?['sender'], '''', '''''')}')`
     Top Count `5000`. Settings → **Pagination On**, Threshold **5000**.
   * **Select – Delivery rows**: From `body('Get_deliveries')?['value']`, Map:

     | Key | Value |
     |---|---|
     | d | `if(contains(string(item()?['DeliveryDate']), 'T'), convertFromUtc(item()?['DeliveryDate'], 'Romance Standard Time', 'yyyy-MM-dd'), substring(string(item()?['DeliveryDate']), 0, 10))` |
     | dep | `coalesce(item()?['Depot']?['Value'], 'Ukendt')` |
     | st | `coalesce(item()?['DeliveryStatus']?['Value'], '')` |
     | ss | `coalesce(item()?['SurveyStatus']?['Value'], '')` |
     | r | `item()?['SurveyRating']` |
     | snd | `item()?['Sender']` |

   * **Set variable** RowsJson = `string(body('Delivery_rows'))`
   * **Set variable** RowCount = `length(body('Get_deliveries')?['value'])`

   **No** branch (Delivery Statistics, courier and internal reports):
   * **Get items – Get statistics**: List **Delivery Statistics**,
     Filter Query `StatisticsDate ge '@{outputs('MonthStart')}' and StatisticsDate lt '@{outputs('MonthEnd')}'`,
     Top Count `5000`, **Pagination On**, Threshold **5000**.
   * **Select – Stat rows**: From `body('Get_statistics')?['value']`, Map:

     | Key | Value |
     |---|---|
     | d | `if(contains(string(item()?['StatisticsDate']), 'T'), convertFromUtc(item()?['StatisticsDate'], 'Romance Standard Time', 'yyyy-MM-dd'), substring(string(item()?['StatisticsDate']), 0, 10))` |
     | dep | `coalesce(item()?['Depot']?['Value'], 'Ukendt')` |
     | cc | `coalesce(item()?['CourierCompany'], '')` |
     | rt | `coalesce(item()?['RouteNumber'], '')` |
     | tot | `coalesce(item()?['TotalStops'], 0)` |
     | comp | `coalesce(item()?['CompletedStops'], 0)` |
     | pend | `coalesce(item()?['PendingStops'], 0)` |
     | rated | `coalesce(item()?['RatedResponses'], 0)` |
     | rsum | `coalesce(item()?['RatingSum'], 0)` |
     | r1 … r5 | `coalesce(item()?['Rating1'], 0)` … `coalesce(item()?['Rating5'], 0)` |

   * **Set variable** RowsJson = `string(body('Stat_rows'))`
   * **Set variable** RowCount = `length(body('Get_statistics')?['value'])`

6. **Excel Online (Business) – Run script – Build report**: Location *OneDrive for Business*, Document Library
   *OneDrive*, File `/DSV-Report-Engine/ReportEngine.xlsx`, Script **BuildDsvReport**. Parameters:

   | Parameter | Value |
   |---|---|
   | requestJson | `string(outputs('Request'))` |
   | rowsJson | `variables('RowsJson')` |
   | rowCount | `variables('RowCount')` |
   | pageLimit | `5000` (must equal the pagination threshold) |
   | couriersJson | `string(body('Couriers'))` |
   | settingsJson | `string(outputs('Settings'))` |
   | generatedAt | `convertFromUtc(utcNow(), 'Romance Standard Time', 'dd/MM/yyyy HH:mm')` |

7. **Condition – Report ok**: `body('Build_report')?['result']?['ok']` *is equal to* `true` (expression `true`).

   **No** branch – the script refused the request (invalid, or data possibly incomplete):
   * **Update item – Mark refused**: Id `triggerOutputs()?['body/ID']`, Title `triggerOutputs()?['body/Title']`,
     RequestStatus `Failed`, RequestMessage `body('Build_report')?['result']?['error']`.
   * **Terminate** – Status *Succeeded*.

   **Yes** branch:
   * **OneDrive for Business – Create file – Temp HTML**: Folder `/DSV-Report-Temp`,
     File name `concat(outputs('Request')?['key'], '.html')`, Content `body('Build_report')?['result']?['html']`.
   * **OneDrive for Business – Convert file – To PDF**: File `body('Temp_HTML')?['Id']`, Target type **PDF**.
   * **SharePoint – Create file – Save PDF**: Site LastmileDrift2, Folder Path `/DSV Reports`,
     File Name `body('Build_report')?['result']?['fileName']`, File Content `body('To_PDF')`.
   * **Compose – ReportUrl**:
     `concat('https://dsvcorp.sharepoint.com/teams/LastmileDrift2/DSV%20Reports/', body('Build_report')?['result']?['fileName'])`
   * **Update item – Mark ready**: Id `triggerOutputs()?['body/ID']`, Title `triggerOutputs()?['body/Title']`,
     RequestStatus `Ready`, ReportUrl `outputs('ReportUrl')`, RequestMessage `body('Build_report')?['result']?['summary']`.

### 1.5 Scope **Catch**

Add a **Scope** named **Catch** after **Try**; … → *Configure run after* → only **has failed** and **has timed out**.

* **Update item – Mark failed**: Id `triggerOutputs()?['body/ID']`, Title `triggerOutputs()?['body/Title']`,
  RequestStatus `Failed`, RequestMessage
  `concat('Teknisk fejl i PDF-flowet (kørsel ', workflow()?['run']?['name'], '). Prøv igen eller kontakt administrator.')`

### 1.6 Scope **Finally**

Add a **Scope** named **Finally** after **Catch**; *Configure run after* → tick all four (succeeded, failed, skipped,
timed out).

* **OneDrive for Business – Delete file**: File `body('Temp_HTML')?['Id']`. Configure run after on this action:
  all four, so a missing temp file (e.g. the script refused) never fails the run.

Save the flow.

---

## 2. Test (in this order)

| # | Do this in the app (Kunderapporter) | Expected |
|---|---|---|
| 1 | Internal report for last month | Within ~1 minute: *Klar*, *Åbn PDF* opens the PDF from DSV Reports |
| 2 | Customer report for a sender with deliveries | Only that sender's stops; no names, addresses, phones or SMS texts |
| 3 | Courier report from Vognmænd → *Opret PDF* | Only that courier's codes; routes table; no bonus payouts |
| 4 | Create a request and press *Annullér* immediately | *Annulleret*; the flow run ends *Succeeded* without a PDF |
| 5 | Temporarily set pageLimit to `10` in **Build report** | *Mislykkedes* with "Datagrundlaget ramte læsegrænsen…"; set it back to `5000` |
| 6 | Turn off the OneDrive connection (or rename the temp folder) | *Mislykkedes* with "Teknisk fejl i PDF-flowet …" |

Sample output from the same script with synthetic data: `backend/pdf/samples/`.

---

## 3. Rules the flow and script guarantee

* Data comes **directly from SharePoint**, never from the app.
* A read that reaches the pagination threshold is treated as **possibly incomplete** and refused (no report).
* Customer reports contain only the selected sender; no personal data or SMS texts in any report.
* Averages are weighted (sum of ratings / number of ratings), confirmed stops only (Done/Delivered).
* PDFs are stored only in **DSV Reports**, with canonical URLs (no sharing links); the app opens only URLs inside
  that library ending in `.pdf`.
* Nothing is e-mailed. External distribution later needs a separate approval workflow.
* Every file name is the unique request key, so a retry (*Prøv igen* creates a new request) never overwrites a report.

## 4. Changing the report

* Layout: `backend/pdf/report-template.html`. Calculations: `backend/office-scripts/BuildDsvReport.src.ts`.
* Rebuild and test:

  ```bash
  python3 tools/build_report_script.py
  ```

  ```bash
  node backend/office-scripts/test_report.js
  ```

* Paste the new `BuildDsvReport.ts` over the script in Excel (Automate → BuildDsvReport → Edit). The flow needs no change.
