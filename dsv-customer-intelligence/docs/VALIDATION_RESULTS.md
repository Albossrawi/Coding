# Validation results

Date: 01/12/2026 · Environment: Linux build container (no Power Apps Studio, no access to the DSV tenant).

This page separates **structural / code validation that was actually executed** from **runtime validation that
still has to be done** in Power Apps Studio and Power Automate. Nothing below claims runtime behaviour.

## 1. Executed

| Check | Command | Result |
|---|---|---|
| Generate all screens | `python3 tools/build.py` | 7 screens generated (Dashboard 4,119 · Feedback 6,928 · Couriers 4,977 · Bonus 3,454 · SMS 5,179 · Reports 3,623 · Settings 4,606 YAML lines) |
| YAML syntax | PyYAML `safe_load` with duplicate-key detection | 7/7 parse, no duplicate keys |
| Source Code YAML shape | `tools/validate.py` | `Screens:` → 1 screen → `Properties` / `Children`; every control has `Control`, containers/galleries have `Variant` |
| Control types & properties | `tools/validate.py` | Only supported classic controls; every property name in the known set for its type |
| Unique control names | `tools/validate.py` | 1,601 controls, all names unique app-wide |
| Formula form | `tools/validate.py` | 22,770 property formulas, all start with `=` |
| Lexical Power Fx check | `tools/validate.py` | Balanced `()`, `{}`, `[]`, strings and quoted identifiers in every formula and in App_Formulas / App_OnStart / App_StartScreen |
| References | `tools/validate.py` | No cross-screen control references; every referenced control exists on its screen; every `loc*` variable is assigned on its screen; every `var*` is `Set`; every `col*` is created; every `varT.*` token exists in both themes; every `Ico.*` icon exists |
| Theme parity | `tools/validate.py` | `ThemeDark` and `ThemeLight` have identical token sets (46) |
| Symbol review | manual scan of capitalised identifiers | All named formulas used by screens are defined; SharePoint column names match `DATABASE_SCHEMA.md` |
| Business rules | `python3 reference/tests/test_survey_logic.py` | 8 test groups pass: all 10 spec SMS examples + 15 safety cases, phone normalisation, matching (early reply, duplicate, multiple occurrences, phone-only), rating bins, weighted average, the bonus table (20×5.00, 21×4.70, 21×4.71, 35×4.85, 40×4.69), raw-vs-displayed 4,70 edge cases, unknown route, incomplete data, monthly override, manual-rating validation |
| Office Script parser | `node backend/office-scripts/test_parse.js` | 36/36 identical cases pass against the TypeScript port |
| Office Script types | `tsc --noEmit --strict` (TypeScript 5.6.3, ExcelScript stub) | No errors |
| KPI card / header fit | Found via the HTML preview: KPI card content (140 px) exceeded the 116 px card and the header overflowed below 480 px | Fixed in `tools/shell.py` (KPI card later compacted to 96 px; status pill/auto icon hidden on narrow screens) and rebuilt |
| Live list schemas | `python3 tools/check_schema.py skeleton.msapp` (metadata exported from the DSV environment) | All 75 columns used by the formulas exist with the expected types; fixed Delivery Statistics `Depot`/`DeliveryType` (Choice); warning: Survey Responses `ReceivedDate` is date-only |
| Official pa.yaml schema | `tools/pack_msapp.py` → jsonschema against Microsoft's pa.yaml v3.0 schema | App, EditorState and all 7 screens: 0 errors (negative tests confirmed the check rejects missing `=` and unknown keys) |
| Packed app | `pac canvas unpack/pack` 2.16.1 (.NET 10.0.15), `--layout SourceCode` | `DSV_Customer_Intelligence.msapp` built: 7 screens + App formulas, LoadFromYaml on, row limit 2000, Scale to fit off. `pac` does not validate YAML (an invalid test file packed "successfully"). Not yet imported into Studio |
| Studio import #1 | Imported `.msapp` into Power Apps (02/12/2026) | Studio's YAML loader found 24 errors, all the same cause: `Classic/DatePicker` has no `HoverBorderColor`, `CalendarHeaderFill` or `SelectedDateFill`. Warning: `GroupContainer@1.3.0` → current is 1.5.0. No other control types or property names were rejected. Fixed in `tools/pa.py`, validator updated, repacked |
| Studio import #2 | App checker report read from the saved `.msapp` (AppCheckerResult.sarif) | 71 formula errors from 3 root causes: (1) `SortByColumns` needs column names as text – now quoted automatically by `pa.fix_fx` (30 calls); (2) Master Deliveries `RouteNumber` is the `Title` field inside collections; (3) two `IfError` calls with mismatched result types. All fixed and repacked. Remaining checker items are accessibility/performance suggestions and harmless unused shell variables |
| Studio run #3 | Screenshot of the Dashboard in Studio + runtime message "division by zero" | Layout: Studio treats a missing `FillPortions` as 1, so fixed-size controls stretched (header icons spread, logo/KPI tiles stretched, title squashed). `pa.box()` now sets `FillPortions` on every auto-layout child (0 for fixed size) and the validator enforces it. Division guards made blank-safe (`Coalesce(x, 0) = 0`) and courier-detail totals initialised to 0 |
| Studio run #4 | Screenshots of Kundetilfredshed, Bonus, SMS-kontrol, Indstillinger, detail panel | Text clipped everywhere: Power Apps `Size` is in **points**, the design in px (+33 %). All font sizes are now converted centrally (`pa.px_to_pt`, ×0.75). Also: filter buttons bottom-aligned, header 64 px, user name on one line, transparent disabled click overlays, KPI min width 150 px |
| Studio run #5 | Zoomed screenshots + control JSON of the Studio-saved app (`Controls/*.json`, DynamicProperties) | **Root cause measured, not guessed:** Studio gives every auto-layout child `LayoutMinHeight = 40` and `LayoutMinWidth = 150`, and a container without Height is 200 px. Rows of 22 px therefore held 40 px labels (text cut), header title stack 16+30 became 80 px, filter fields 56 became 80 px. `pa.box()` now sets explicit minimums of 0 on every auto-layout child and computes the height of fixed vertical stacks; the validator rejects any child without FillPortions/LayoutMinWidth/LayoutMinHeight and any fixed nested container without Height. Report queue: shows "I kø – ikke startet" and a warning after 10 min, because the PDF flow is not built yet |
| Studio run #6 | Screenshot of Indstillinger | Header, section titles and system info correct. The only broken rows were the only 10 containers combining `LayoutWrap` with `LayoutAlignItems.Center` (all 25 wrapping rows with Stretch render correctly). Setting rows are now non-wrapping fixed-height rows; card and column heights are computed from content; the validator rejects wrap + non-Stretch alignment |
| App checker #3 | AppCheckerResult.sarif from the saved build 8 (1,831 items) | Formulas: 0. Accessibility 1,761 from three rules – decorative labels/images/lines now `TabIndex -1`; images, charts, lists and inputs get Danish `AccessibleLabel`s (field caption, card title, tooltip or icon meaning); search inputs get a visible focus border. Mapped item by item: all 1,761 covered. Performance: `AllItemsCount` (5) and unused variables (13) fixed; 40 "collection never updated" (cached results) and 8 "mutation inside ForAll" (delegable day-by-day loading) kept by design; 4 "many controls" noted. Runtime items are not stored in the saved file |
| Studio import #10 | Build 9 import report | 2 errors (PA2108): `AccessibleLabel` is not a GroupContainer property (the two segmented switches in Indstillinger). Removed; the validator now allows `AccessibleLabel` only on control types that have it. All other new accessibility properties were accepted |
| Studio run #11 | Screenshots + Runtime/Performance lists from build 10 | Runtime: 16 "division by zero" from gallery templates evaluated with blank values – every division by a non-number is now emitted as `If(Coalesce(d, 0) = 0, 0, a / d)` (`pa.safe_divisions`); strict scan: 160 divisions, 0 unguarded. Layout: 2 px inner margins on rows of bordered cards/inputs (borders were clipped), 12 px scrollbar lane in scrolling galleries (right-aligned text was covered), fonts ×0.85 with a validator rule that every label is tall enough for its font, KPI cards 110 px, header 68 px, subtle focus frame. Also: lighter dark theme, cancel for queued reports (requires choice `Cancelled`). Performance warnings deferred to the next build |
| PDF report engine | `node backend/office-scripts/test_report.js` + `tsc --strict` on `BuildDsvReport.ts` | 22 checks pass: customer/courier/internal figures (totals, confirmed stops, valid ratings only, weighted averages, depot filter, courier-code filter, quality signals), HTML escaping, no placeholders left, refusals (truncated read, unknown kind/depot, missing sender/codes, bad month), empty month still valid. Sample PDFs rendered (`backend/pdf/samples/`). The flow itself must be built and tested in Power Automate (docs/PDF_FLOW_GUIDE.md §2) |
| Slimming + speed (02/12/2026) | Build 15 | **Removed:** in-app report preview (duplicated the PDF; read a whole month of data), Kundetilfredshed charts that duplicate the Dashboard (95 controls, its reads 31 → 5 per month), Udseende section in Indstillinger (theme/sidebar duplicated header and sidebar). **Faster:** automatic refresh only on Dashboard and SMS-kontrol (default 15 min); other screens load on open, when older than `CacheMinutes` (10) and on the refresh button; all partitioned loads build one table (`Ungroup(ForAll(…))`) instead of collecting inside ForAll – scan: 0 ForAll with side effects; survey-reply loads read weekly instead of daily; 39 collections that are only ever replaced are emitted as variables (`Set`, by `tools/build.py`; scan: no IfError branch ends with one). Controls 1,605 → 1,433. **New:** KPI change versus the previous period of equal length (one extra statistics read), *Afventer bekræftelse* list on the Dashboard (no extra reads), direct courier link `&courier=<code>`. Not yet run in Studio |
| PDF flow – internal report (02/12/2026) | Flow built per PDF_FLOW_GUIDE.md in the DSV tenant; Intern rapport november 2026 requested from the app | **Passed:** Queued → Processing → Ready; Build report `ok: true` ("2.578 stop, 5 vurderinger, snit 4,82"); PDF saved in DSV Reports and opened from the app with *Åbn PDF*; layout confirmed by the user. Found on the way: pagination threshold max 5,000 on this licence (guide updated, pageLimit 5000); action names must match exactly; app status poll re-reads the list with `Refresh` (build 14). Still to test: customer report, courier report, cancel, read-limit refusal, technical failure (guide §2, tests 2–6) |
| Studio run #12 – narrow windows | Screenshots of Dashboard and Indstillinger in a smaller browser window | **Measured cause:** when a wrapping row breaks into several lines, Studio shares the row height *equally* between the lines; an item that is not stretched (the filter buttons had `AlignInContainer.End`) keeps its own height and the other line gets only the rest. Screenshot: line 1 = 42 px (fields cut through the input), line 2 = 78 px – exactly as predicted. Fixes: (1) every wrapping item is stretched (validator rule), (2) the line count is now computed exactly from each item's real minimum width (`pa.wrap_exact`, checked against greedy wrapping for 304 width sets × 0–1,600 px) instead of assuming 150 px, (3) side-by-side cards/columns get the taller one's height when stacked. Texts that wrap on narrow windows (descriptions, subtitles, banners, key/value values, notes) are auto-height labels and their rows, cards and sections compute their height from the labels' real heights; the validator rejects references to ancestors, to stretched controls and circular height references. Indstillinger: compact 34 px segmented switch (it was drawn stretched to 56 px – container children of centred rows now get an explicit `AlignInContainer`), rows sized to content, 32 px buttons, 2 px margin so the right button border is no longer cut. KPI value "Ingen vurderinger" → "–" |
| Route names (02/12/2026) | Screenshots "Rute Rute 7" + DSV naming "Skanikast7 - 02-12" | RouteNumber holds the route name plus the date. The date suffix is now removed when rows are loaded (`fx.RT_KEY`), so the same route on different days is one group in Bonus, route tables, the Dashboard route filter and the PDF; labels show the name as is ("Skanikast7"), and only a bare number gets "Rute " in front. Same rule in `BuildDsvReport.ts` (`routeKey`/`routeLabel`); 25 report checks pass |
| Quality alert engine (03/12/2026) | `node backend/office-scripts/test_alerts.js` + `tsc --strict` on `EvaluateQualityAlerts.ts` | 56 checks pass with synthetic data: 30-day window boundaries, code normalisation, minimum ratings, strictly-below threshold (4,00 exactly is not below; 3,996 is below and shown as 3,99), new / reminder at exactly 30 days / suppression at 29 days / recovery / silent and mailed relapse / no e-mail when flapping, too few ratings keeps the state, read-limit (both reads), missing DSV CC and bad-input refusal without changes, one e-mail per courier to AlertEmail with DSV in CC, no address → to DSV with note, address cleaning, test mode redirect + banner, worst 10 individual ratings (valid only: Received + Done/Delivered + 1–5, window only, below threshold, lowest then newest, "+ n more"), none on recovery, per-route figures, distribution, trend, route hints, HTML escaping, no recipient data in output, same-day rerun changes nothing. Sample e-mails rendered and reviewed (`backend/office-scripts/alert-samples/`). **The flow itself is not yet built or run** (docs/QUALITY_ALERT_FLOW_GUIDE.md §2) |
| PDF template | `node backend/pdf/render_sample.js <dir>` (Chromium) | Renders A4 with synthetic data; all placeholders replaced; layout reviewed visually |

Final validator output:

```
Screens: 7  Controls: 1601  Formulas: 22770
Named formulas: 16  Theme tokens: 46  Icons: 58
RESULT: PASS
```

## 2. What static validation cannot prove

* Power Fx **type checking** and function signatures (e.g. record-typed context variables, `GroupBy`/`AddColumns`
  identifier syntax, `Text` format strings with `[$-en-US]`).
* That Studio accepts the pinned control versions and every property on paste.
* **Delegation**: that each `Filter` inside `ForAll`/`With` is delegated as intended (check Monitor).
* Rendering: layout, wrapping, SVG charts, icons, contrast, both themes, all breakpoints.
* Timer behaviour, refresh pausing, unsaved-change dialogs.
* SharePoint schema compatibility with the live lists (internal names, column types).
* Any Power Automate flow behaviour (no flow was built or run).

## 3. Required runtime validation (owner: DSV Power Platform team)

1. Paste the app into a new canvas app in a **test** environment connected to **test** lists (DEPLOYMENT.md).
2. Fix any Studio-reported formula errors (expected: few, local) – keep fixes in `tools/` and rebuild.
3. Execute `ACCEPTANCE_TESTS.md` (35 tests) and the benchmark in `PERFORMANCE_GUIDE.md` §6.
4. Record results here:

| Date | Tester | Scope | Result | Notes |
|---|---|---|---|---|
| | | Studio paste of 7 screens | | |
| | | Acceptance tests 1–35 | | |
| | | Monitor benchmark | | |
