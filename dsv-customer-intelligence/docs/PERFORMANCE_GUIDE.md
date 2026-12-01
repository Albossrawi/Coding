# Performance optimisation guide

Performance targets (fast cold start, instant navigation to cached screens, responsive filtering, immediate
feedback on every press) are **targets, not measured results**. Measure them with Power Apps **Monitor** against
realistic volumes before go-live (§6).

## 1. What the architecture does

| Problem in the old app | Design in this release |
|---|---|
| Everything loaded at start | `App.OnStart` makes 3 small reads (Global settings, courier map, permission hint). Static data (themes, icons, nav, lookups) are **named formulas** – evaluated lazily, no network. |
| One huge screen with hidden pages | 7 independent screens; each loads only its own data the first time it is shown. Enable *Delayed load* so a screen's controls are created only when needed. |
| Repeated loads on every navigation | Each screen caches its collections; `OnVisible` reloads only when the cache is older than `RefreshMinutes` or never loaded. |
| Slow statistics | Dashboard / Vognmænd read the pre-aggregated *Delivery Statistics* list (≈ tens of rows per day) instead of thousands of shipments. |
| Non-delegable queries silently truncated | Every server query is a delegable `Filter` on an indexed date column, split into partitions; each partition's row count is checked against `RowLimit`. |
| Overlapping refreshes | `locBusy` guard + timers stop while busy; timers on hidden screens stop (`locActive`). |
| Recalculation on every filter change | Filters other than dates are applied locally (`BtnApply`) to cached collections – no server calls. |
| Comments for all couriers at start | Vognmænd loads customer comments **on demand** for one courier. |

Partition sizes:

| Data | Partition | Expected rows per partition |
|---|---|---|
| Delivery Statistics | 7 days | ~100–700 |
| Master Deliveries (accepted ratings only) | 1 day | ~50–300 |
| Survey Responses | 1 day | ~50–300 |
| Master Deliveries (customer preview, one sender) | 1 day | small |
| Master Deliveries (sender list for reports) | 1 day | up to ~1,500 (on demand only) |

If a partition reaches 2,000 rows the screen shows *ufuldstændige data* (Bonusoversigt refuses to evaluate).
Remedy: halve the partition in `tools/` (`days=` argument of `load_stats`/`load_accepted`) and rebuild.

## 2. Required app settings

* File → Settings → General → **Data row limit = 2000** (must equal the named formula `RowLimit`).
* *Delayed load* (Settings → Upcoming/General): on.
* *Named formulas*, *formula-level error management*: on (both GA in current Studio; required for
  `App.Formulas`, `IfError`, `FirstError`).
* *Scale to fit*: off (responsive layout).
* Keep *Explicit column selection* on (default) – the loaders also use `ShowColumns`.

Delegation vs. list view threshold: the **data row limit** (Power Apps, max 2,000) caps how many rows a
non-delegated or partition query returns; the **list view threshold** (SharePoint, 5,000) requires that the
first filter uses an indexed column. Raising the row limit solves neither; indexes + partitions do.

## 3. Delegation notes per query

| Query | Delegable to SharePoint |
|---|---|
| `Filter(..., Date >= a && Date < b)` on Date/DateTime | Yes |
| `Choice.Value = "x"` | Yes |
| `Text = "x"` (ShipmentID, Sender, CourierCompany) | Yes |
| `ID = n` | Yes |
| `ShowColumns` | Yes (column selection) |
| `SortByColumns(..., Created)` | Yes |
| `CountRows`, `Sum`, `GroupBy`, `Distinct`, `in` | **No** – only ever used on local collections |

Studio may show delegation warnings on `ForAll`/`With` wrappers; the inner `Filter` is still sent to SharePoint per
partition. Verify with Monitor (each partition = one `getRows` call with an OData `$filter`).

## 4. Rendering cost

* Charts are single Image controls with generated SVG (one control per chart).
* Galleries hold a fixed small number of controls per row; table rows switch to a compact layout on narrow widths
  (hidden controls in a gallery template are cheap).
* Control counts per screen (generated): Dashboard 201, Kundetilfredshed 343, Vognmænd 240, Bonus 171,
  SMS-kontrol 253, Kunderapporter 167, Indstillinger 226. Kundetilfredshed is the heaviest; if Monitor shows slow
  first render, move the detail side panel into a component or reduce the table columns.

## 5. Backend performance

See `FLOW_INTEGRATION_GUIDE.md` §6: one statistics read per date, in-memory matching, update only changed rows,
no overlapping runs, sequential loops when variables are mutated, incremental watermark (future).

## 6. Benchmark procedure (to be executed — not yet done)

1. Load a **test** copy of the lists with synthetic data at production scale: 250,000 Master Deliveries (one
   year, ~1,000/day), 60,000 Survey Responses, 40,000 statistics rows.
2. Open Monitor (Advanced tools → Monitor) and record:
   * cold start to first Dashboard KPI (target: a few seconds);
   * navigation to each screen first time / second time (second time should be instant – cached);
   * Anvend with only depot/courier change (should not create network calls);
   * a 31-day Kundetilfredshed load (31 calls) and a Bonusoversigt month load;
   * SMS-kontrol submit → backend status change round trip.
3. Repeat at 1366 × 768 on a mid-range laptop and on a tablet.
4. Record results in `VALIDATION_RESULTS.md` (date, device, numbers). Do not mark targets as met without data.
