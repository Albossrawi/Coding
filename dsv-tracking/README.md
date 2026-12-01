# DSV tracking in Power Apps

Shows the tracking milestones of a myDSV public shipment link inside our Power App.

## Where the data comes from

The public page `https://mydsv.com/new/tracking/shipment-details-public?id=<ID>`
is an Angular app. It loads its data from this JSON endpoint (no login needed):

```
GET https://mydsv.com/app/search/shipment/<ID>?detailedMilestones=true
```

The tracking part of the response is the `milestones` array:

```json
{
  "milestoneType": "In transit via",
  "date": { "dateFrom": "2022-02-16T22:46:00", "dateEstimation": "ACTUAL" },
  "location": { "place": "-", "countryCode": "DK", "code": "DKEBJ" },
  "checked": true
}
```

The endpoint sends no CORS headers (browser preflight returns 403), so the
call must be made server-side: a Power Automate flow, not the app directly.

> This is myDSV's internal endpoint, not a documented API. It can change without
> notice. For production, ask DSV for access to the official Tracking API on
> https://developer.dsv.com and swap the HTTP step below to that.

## 1. Power Automate flow: `DSV-GetTracking`

1. **Trigger:** *When Power Apps calls a flow (V2)*, text input `publicId`.
2. **HTTP** (premium connector)
   - Method: `GET`
   - URI: `https://mydsv.com/app/search/shipment/@{triggerBody()['text']}?detailedMilestones=true`
   - Headers: `Accept: application/json`
3. **Select** (Data Operation), rename it `Milestones`
   - From: `@{coalesce(body('HTTP')?['milestones'], json('[]'))}`
   - Map (switch to text mode):
     ```
     {
       "step":       "@{item()?['milestoneType']}",
       "date":       "@{item()?['date']?['dateFrom']}",
       "estimation": "@{item()?['date']?['dateEstimation']}",
       "place":      "@{if(equals(item()?['location']?['place'], '-'), '', coalesce(item()?['location']?['place'], ''))}",
       "country":    "@{coalesce(item()?['location']?['countryCode'], '')}",
       "done":       @{item()?['checked']}
     }
     ```
4. **Response** (Request connector, premium)
   - Status code: `200`
   - Body:
     ```
     {
       "shipmentId": "@{first(body('HTTP')?['calculatedShipmentId'])}",
       "status": "@{body('HTTP')?['status']}",
       "mode": "@{body('HTTP')?['modeOfTransport']}",
       "from": "@{body('HTTP')?['shipper']?['formattedLocation']}, @{body('HTTP')?['shipper']?['countryCode']}",
       "to": "@{body('HTTP')?['consignee']?['formattedLocation']}, @{body('HTTP')?['consignee']?['countryCode']}",
       "milestones": @{body('Milestones')}
     }
     ```
   - Advanced → Response Body JSON Schema: paste `response-schema.json`
     (or "Generate from sample" with `sample-response.json`).

5. **Not-found branch.** myDSV answers an unknown ID with `404` and an empty
   body, which would make the HTTP step fail the whole flow. Add a second
   **Response** action in parallel with *Select*, set its *Configure run after*
   to "HTTP **has failed**" only, status code `200`, body:
   ```
   { "error": "NOT_FOUND", "milestones": [] }
   ```
   (Status 200 on purpose: a non-200 makes `.Run()` raise an error in the app
   instead of returning the body.)

The `Response` action (instead of *Respond to a PowerApp*) is what lets the app
receive the milestones as a table.

## 2. Power Apps (canvas)

Add the flow to the app (Power Automate pane → Add flow → `DSV-GetTracking`).

**Getting the ID.** Users can paste the full myDSV link; take what's after `id=`:

```powerfx
// Button "Track" OnSelect
Set(
    varDsvId,
    If(
        "id=" in txtDsvLink.Text,
        First(Split(Last(Split(txtDsvLink.Text, "id=")).Value, "&")).Value,
        Trim(txtDsvLink.Text)
    )
);
Set(varTracking, 'DSV-GetTracking'.Run(varDsvId));
ClearCollect(colTracking, varTracking.milestones);
If(
    varTracking.error = "NOT_FOUND",
    Notify("No shipment found for this link.", NotificationType.Warning)
)
```

**Header labels**

```powerfx
varTracking.shipmentId & "  ·  " & varTracking.status
varTracking.from & "  →  " & varTracking.to
```

**Vertical gallery** `galTracking`, Items = `colTracking`

| Control | Property | Formula |
|---|---|---|
| Circle | Fill | `If(ThisItem.done, ColorValue("#002664"), ColorValue("#C8C8C8"))` |
| Label (step) | Text | `ThisItem.step` |
| Label (date) | Text | `If(ThisItem.estimation = "REQUESTED", Text(DateTimeValue(ThisItem.date), "dd mmm yyyy") & " (planned)", Text(DateTimeValue(ThisItem.date), "dd mmm yyyy hh:mm"))` |
| Label (place) | Text | `Concatenate(ThisItem.place, If(!IsBlank(ThisItem.country), ", " & ThisItem.country, ""))` |

## Demo and tests (outside Power Platform)

`demo/` mirrors the flow (`flow.js`) and the app screen (`index.html`) so the
logic can be checked without a Power Platform licence.

```bash
cd dsv-tracking/demo
NODE_USE_ENV_PROXY=1 node --test        # 11 tests; LIVE=0 skips the 2 that call mydsv.com
NODE_USE_ENV_PROXY=1 node server.js     # then open http://localhost:3000
```

(`NODE_USE_ENV_PROXY=1` is only needed behind an HTTP proxy; Node 22+.)

## Power Pages instead of a canvas app?

Same flow, but use the *When Power Pages calls a flow* trigger and call it from
page JavaScript via `/_api/cloudflow/v1.0/trigger/<flow-guid>`. Calling mydsv.com
straight from page JavaScript will not work (CORS).
