# Acceptance test checklist

**Status column:** `Not run` = must be executed in Power Apps / Power Automate against test lists.
`Static ✓` = covered by structural validation of the generated source (not a runtime test).
`Ref ✓` = the business rule passes the executable reference tests (`reference/tests`, `backend/office-scripts/test_parse.js`);
the flow/app implementation must still be tested at runtime. **No row is marked as passed at runtime.**

Test with: test copies of all lists, synthetic data only, two test users (reader, reviewer) and one admin.

| # | Area | Steps | Expected | Status |
|---|---|---|---|---|
| 1 | Startup & navigation | Cold start; click every nav item; collapse/expand sidebar; navigate again | Dashboard first; each screen opens; active item highlighted; sidebar state kept; second visit instant (no reload inside RefreshMinutes) | Not run · Static ✓ (no cross-screen refs) |
| 2 | Seven independent screens | Tree view: 7 screens; open each | Each has own loader/timer; no hidden page containers | Static ✓ |
| 3 | Dark/light themes | Toggle in header and Indstillinger on every screen | All surfaces, text, icons, charts recolour; contrast readable; no hard-coded colours | Not run |
| 4 | Responsive layouts | Test 1920×1080, 1440×900, 1366×768, 1024×768, 768×1024, 390×844 | Rows wrap, no horizontal scroll, tables switch to compact rows, sidebar compact < 768, panels full width on phone | Not run |
| 5 | SVG icons | Inspect all icons at all sizes | Crisp, not stretched, theme coloured, spinner animates | Not run |
| 6 | Progress bars | Resize window with bars at 0 %, 5 %, 50 %, 100 %, >100 % | Fill uses real width, capped at 100 %, round ends never stretched, 0 % shows no fill | Not run |
| 7 | Historical date filtering | Dashboard/Feedback: select a past month, Anvend | Reload with new period; scope text updated; other filters preserved | Not run |
| 8 | Data-source permissions | Reader opens app; tries settings save and SMS submit | UI disabled + info banners; forced Patch fails with Danish error, never a success message | Not run |
| 9 | Empty datasets | Period without data on each screen | Empty states with icon/text, "–" instead of misleading 0 %, no chart drawn as 0 | Not run |
| 10 | Large datasets & delegation | Benchmark data (PERFORMANCE_GUIDE §6); Monitor | One delegated call per partition, `$filter` on date; incomplete banner if a partition returns 2,000 | Not run |
| 11 | Automatic refresh | Set interval 1 min; stay on each screen | Reload every minute; header time updates; hidden screens do not refresh; Indstillinger never auto-refreshes | Not run |
| 12 | Manual refresh | Click refresh twice quickly | One load (busy guard), spinner, then timestamp | Not run |
| 13 | Refresh timestamps | Force an error (offline) then refresh | Timestamp unchanged on failure; error banner + red dot; success updates time | Not run |
| 14 | Unsaved input protection | Type a rating in SMS-kontrol, try close/navigate; change settings, navigate | Confirmation dialog; typed value kept on "Bliv"; discard only after confirmation; refresh blocked/paused | Not run |
| 15 | SMS before D-scan | Reply for a Pending delivery | Response stored immediately as *Afventer D-scan*, received time kept | Not run · Ref ✓ |
| 16 | SMS after D-scan | D-scan sets Done; wait for flow 5 | Accepted once; appears in Kundetilfredshed without waiting for statistics | Not run · Ref ✓ |
| 17 | Duplicate SMS | Same e-mail delivered twice; second reply for same delivery | One response row per e-mail; second reply → *Dublet*; accepted rating unchanged | Not run · Ref ✓ |
| 18 | Ambiguous ratings | Send "Jeg fik 3 pakker", "2 og 5", "6" | *Kræver kontrol* with reason; nothing accepted | Not run · Ref ✓ |
| 19 | Manual ratings comma/dot | Submit 4,5 and 4.5; try 0, -1, 6, abc, empty | Valid accepted as 4.5; invalid blocked with Danish message; submit disabled | Not run · Ref ✓ (validation rule) |
| 20 | Concurrent reviewers | Two reviewers open the same reply and submit different values | App re-read blocks the later one if the first was saved; same-second case → flow version check marks conflict, nothing accepted | Not run |
| 21 | Partial failures | Disable response update after master update (test flow) then run recovery | Response reconciled to *Behandlet*, no second acceptance | Not run |
| 22 | Bonus at exactly 4.70 | 21 ratings of 4.70 | *Under gennemsnitskrav* | Not run · Ref ✓ |
| 23 | Bonus above 4.70 | 21 ratings averaging 4.71 / 20×4.70+1×4.71 | *Opfylder foreløbigt*, green bar | Not run · Ref ✓ |
| 24 | Fewer than 21 | 20 ratings of 5.0 | *Mangler vurderinger*, "1" needed, accent bar | Not run · Ref ✓ |
| 25 | Monthly override | Save Bonus-2026-12 (min 10, 4.5); view Dec and Nov | Dec uses override; Nov unchanged (Global/default) | Not run · Ref ✓ |
| 26 | Unknown route / vehicle | Ratings on rows with blank route or unknown courier | *Ukendt rute*, never qualifies; preliminary banner always visible | Not run · Ref ✓ |
| 27 | Settings persistence | Change interval, quality, bonus; restart app | Values reloaded from SharePoint; timers use new interval | Not run |
| 28 | Permission failure on save | Reader account forces save | Error notification, no success message, value not applied to `varCfg` | Not run |
| 29 | Customer PDF | Request for a sender/month | Queued → Processing → Ready; PDF only that sender; no PII/SMS text | Not run |
| 30 | Courier PDF | Request from Vognmænd detail | Courier scope; no bonus shown as payout | Not run |
| 31 | Internal PDF | Request internal | Consolidated figures + quality signals | Not run |
| 32 | PDF conversion failure | Break OneDrive connection in test | Failed with message; temp file removed; *Prøv igen* creates new request | Not run |
| 33 | Restricted URL validation | Edit ReportUrl to other site / sharing link | App shows *Klar – link afvist* and refuses to open | Not run |
| 34 | Data completeness | Partition at 2,000 rows (lower RowLimit/partition in test) | Warning banners; Bonus refuses to evaluate; backend refuses truncated report | Not run |
| 35 | Performance benchmarking | PERFORMANCE_GUIDE §6 | Numbers recorded in VALIDATION_RESULTS.md | Not run |

## Additional checks
* Danish formatting: 4,82 / 5 · 5 / 5 · 2.000 kr. · 1.250 stop · 01/12/2026 – never "5, / 5" or "4..82".
* DST: a reply at 02:30 on the last Sunday of March/October shows the correct local time.
* Courier names come from *Courier Companies*; unknown codes show *Ukendt vognmand (code)*.
* Missing D-scan never shown as a failed delivery (all unconfirmed = *Afventer*).
