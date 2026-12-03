# Quality alerts — rules and background

Background for the flow **DSV Quality Alerts**. To build the flow, use `QUALITY_ALERT_FLOW_GUIDE.md`.
Logic: `backend/office-scripts/EvaluateQualityAlerts.ts` (tested: `node backend/office-scripts/test_alerts.js`).
Sample e-mails: `backend/office-scripts/alert-samples/`.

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


## State

All courier state is one JSON text in the list **DSV Quality Alerts**, item `State`, column `StateJson`:
`{"couriers": [...], "log": [...]}`.
* `couriers`: one entry per courier with an alert history (state, since, last e-mailed warning, last notice, recovery
  date, relapse count, last event with date, average and number of ratings).
* `log`: every event (new, reminder, relapse, recovery), newest first, at most 300 entries: date, courier code and name,
  event, average, number of ratings, and who got the e-mail (`Vognmand`, `DSV` = no courier address, `Test`, or empty =
  no e-mail because of the 30-day repeat block). No recipient data. The app shows this log on **Vognmænd →
  Kvalitetsadvarsler** (all couriers, or only the selected courier in the detail view).

The script returns the merged state; the flow saves it only when something changed, so each version of the item is one
day with events. To start over, set `StateJson` to `[]` (the old array format is also still read and converted).
