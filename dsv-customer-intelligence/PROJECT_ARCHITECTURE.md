# Project architecture — DSV Customer Intelligence

## 1. Overview

```
                    ┌──────────────────────────── Power Apps canvas app ─────────────────────────────┐
                    │ App.Formulas  (themes, icons, nav, lookup tables – static, no data calls)        │
                    │ App.OnStart   (theme, user, Global settings, courier map – 3 small reads)        │
                    │                                                                                   │
                    │  scrDashboard  scrFeedback  scrCouriers  scrBonus  scrSMS  scrReports  scrSettings │
                    │  each screen = shell (sidebar + header) + own loader + own timer + own cache     │
                    └───────────────┬───────────────────────────────────┬────────────────────────────┘
                                    │ delegated, partitioned reads       │ writes (only 3 kinds)
                                    ▼                                    ▼
   ┌───────────────────────── SharePoint: LastmileDrift2 ──────────────────────────────────────────┐
   │ Master Deliveries │ Survey Responses │ Delivery Statistics │ Courier Companies │ DSV App Settings │
   │ DSV Report Requests │ DSV Reports (library)                                                       │
   └───────────▲───────────────▲───────────────▲───────────────────────────▲──────────────────────────┘
               │               │               │                           │
   ┌───────────┴───────┐ ┌─────┴──────────────┐ ┌──────────────┴─────────┐ ┌──────┴────────────────────┐
   │ 1 Import Daily    │ │ 3 Process Customer │ │ 6 Calculate Delivery   │ │ 7 Generate DSV Report PDF │
   │   Routes          │ │   SMS Ratings      │ │   Statistics           │ │   (new, on item created)  │
   │ 2 Update Delivery │ │ 4 Process Reviewed │ └────────────────────────┘ └───────────────────────────┘
   │   Status D Scans  │ │   Survey Ratings   │
   └───────────────────┘ │ 5 Process Pending  │      All flows run independently of the app.
                         │   Surveys After Del│
                         └────────────────────┘
```

The app is a **read-mostly analytics client**. It writes exactly three things:

| Write | Screen | Target | Who completes the business action |
|---|---|---|---|
| `ReviewedRating` | SMS-kontrol | Survey Responses | Flow 4 validates and accepts into Master Deliveries |
| New request row | Vognmænd, Kunderapporter | DSV Report Requests | Flow 7 generates the PDF |
| Settings rows | Indstillinger | DSV App Settings | – (app reads them) |

The app **never** writes Master Deliveries, never changes an original SMS and never marks a response
`Processed`.

## 2. Screens

| Screen | Prefix | Data source(s) | Partition | Refresh |
|---|---|---|---|---|
| scrDashboard | `dsh` | Delivery Statistics (+ Survey Responses queue counts) | 7 days | auto + manual |
| scrFeedback | `fb` | Master Deliveries (accepted ratings, live) + Delivery Statistics (denominator) | 1 day / 7 days | auto + manual, paused while detail panel is open |
| scrCouriers | `vgn` | Delivery Statistics; comments from Master Deliveries **on demand** | 7 days / 1 day × code | auto aggregates; comments manual |
| scrBonus | `bn` | Master Deliveries (accepted ratings) + DSV App Settings (month rule) | 1 day | auto + manual |
| scrSMS | `sms` | Survey Responses; Master Deliveries lookup for the selected reply | 1 day | auto, paused while a review is open |
| scrReports | `rpt` | DSV Report Requests; preview from Master Deliveries / Delivery Statistics | – | history auto + 15 s polling while jobs are pending |
| scrSettings | `set` | DSV App Settings | – | manual only; blocked while unsaved changes exist |

Each screen is an independent Power Apps screen (no hidden page containers). No formula references a control on
another screen (enforced by `tools/validate.py`). Shared state is limited to small globals:

| Global | Purpose |
|---|---|
| `varT`, `varDark` | Active theme record / flag (DSV light theme is the default) |
| `varSideOpen` | Sidebar expanded/collapsed (kept across navigation) |
| `varCfg`, `varCfgSource`, `varCfgLoadedAt`, `varCfgError` | Shared settings record from *DSV App Settings / Global* |
| `varCanEditSettings`, `varCanReview` | Permission **hints** (`DataSourceInfo`) |
| `varUserName`, `varUserEmail`, `varUserInitials` | Header |
| `colCourierMap` | Courier code → name (from *Courier Companies*) |

## 3. Screen anatomy (identical on all screens)

```
Screen
├─ <p>Root (horizontal auto-layout)
│  ├─ <p>Side        floating sidebar: brand, nav gallery (NavItems), collapse toggle
│  └─ <p>Main
│     ├─ <p>Hdr      page title, status pill (spinner / dot + "Opdateret hh:mm"), auto-refresh indicator,
│     │              refresh, theme toggle, user name, avatar
│     └─ <p>Body     vertical scroll container with the screen's cards
├─ overlays          side panels / dialogs (screen-specific)
├─ <p>Leave          unsaved-changes dialog (SMS-kontrol, Indstillinger)
├─ <p>BtnLoad        hidden button = the screen's data loader
├─ <p>BtnApply …     hidden buttons for local recalculation
└─ <p>Timer          automatic refresh timer
```

### Loader pattern

```
OnVisible:  set defaults once (IsBlank(locInit)); load only if never loaded or cache older than RefreshMinutes
BtnLoad:    If(!locBusy, locBusy := true; With(bounds, IfError(<partitioned loads>; <normalise>;
            locLoaded := true; locLastRefresh := Now(); Select(BtnApply), locError := FirstError.Message));
            locBusy := false)
BtnApply:   local filtering + aggregation of already-loaded collections (no server calls)
Timer:      Start = locActive && varCfg.RefreshEnabled && !locBusy && !<pause>
            Duration = RefreshMinutes × 60 000; OnTimerEnd = Select(BtnLoad)
OnHidden:   locActive := false   → the timer of an inactive screen stops
```

* `locLastRefresh` is set **only after** a successful load → the header timestamp is truthful.
* `locBusy` prevents overlapping loads (manual refresh + timer).
* Filters are context variables → they survive navigation; date changes trigger a reload, other filter changes
  only a local recalculation.
* KPI cards show "–" and *Henter data…* until the first load completes – never a misleading 0.

## 4. Data access layer

All SharePoint reads go through three generated loader templates in `tools/fx.py`:

| Loader | Source | Server filter (delegated) | Output |
|---|---|---|---|
| `load_stats` | Delivery Statistics | `StatisticsDate` range per partition | `d, dep, cc, ccName, rt, typ, tot, comp, pend, rated, rsum, r1..r5, resp, comm, calc` |
| `load_accepted` | Master Deliveries | `DeliveryDate` day + `SurveyStatus = Received` | `id, ship, d, dep, cc, ccName, rt, typ, sender, rating, hasRating, comment, respAt` |
| SMS loader | Survey Responses | `ReceivedDate` day | `id, ship, phone, rating, msg, recvAt, st, uiSt, mdId, notes, reviewed, reviewedAt` |

Each partition is one delegable query (`Filter` with `ShowColumns` column selection). The number of rows per
partition is recorded (`pN`); if any partition returns `RowLimit` (2,000) rows the screen sets `locIncomplete`,
shows a warning and — on Bonusoversigt — refuses to evaluate eligibility. Data is never silently truncated.

Changing storage later (Dataverse/SQL) means re-implementing these loaders with the same output shape; the
screens consume only the normalised collections.

## 5. Business rules implemented in the app

| Rule | Where |
|---|---|
| Average = Σ ratings / count; combined averages = Σ RatingSum / Σ RatedResponses | all screens (`rs / rn`) |
| Coverage = valid rated deliveries / confirmed completed stops (Done/Delivered) | Dashboard, Feedback, Vognmænd |
| Valid rating = accepted (`SurveyStatus = Received`), 1 ≤ r ≤ 5, delivery Done/Delivered | `load_accepted` |
| Distribution bins 1:<1.5, 2:<2.5, 3:<3.5, 4:<4.5, 5:≥4.5 (display only) | Feedback, Reports preview |
| Quality signal: ≥ QualityMinReplies AND average **strictly below** QualityThreshold | Dashboard, Feedback, Vognmænd |
| Bonus: ≥ BonusMinReplies AND raw average **strictly above** BonusThreshold; unknown route never qualifies; incomplete data → not evaluated | Bonusoversigt |
| Month rule `Bonus-YYYY-MM` overrides Global; defaults if neither exists | Bonusoversigt, Indstillinger |
| Manual rating: 1–5, comma or dot decimals, re-read before write, only `ReviewedRating` | SMS-kontrol |

The survey parser, phone normalisation and matching rules live in the backend and are specified executable in
`reference/survey_logic.py` (tested) and `backend/office-scripts/ParseSurveyReply.ts` (tested against the same
cases).

## 6. Source layout

```
START_HERE.md                     read first
PROJECT_ARCHITECTURE.md           this file
DATABASE_SCHEMA.md                lists, columns, indexes, assumptions
DESIGN_SYSTEM.md                  tokens, typography, spacing, icons, components
App_Formulas.powerfx.txt          App.Formulas (named formulas)
App_OnStart.powerfx.txt           App.OnStart
App_StartScreen.powerfx.txt       App.StartScreen
screens/0N_<screen>_Paste.yaml    complete screens (Power Apps Source Code YAML, paste format)
onvisible/0N_<screen>_OnVisible.powerfx.txt   OnVisible + loader + action formulas for review
tools/                            generator (pa.py, shell.py, fx.py, scr_*.py), build.py, validate.py
reference/                        executable business-rule specification + tests
backend/office-scripts/           SMS parser for Power Automate (+ tests)
backend/pdf/                      PDF HTML template + synthetic sample renderer
docs/                             setup, flows, performance, tests, limitations, deployment, validation
```

The YAML files are **generated**. Change the Python in `tools/` and run `python3 tools/build.py` followed by
`python3 tools/validate.py`; do not hand-edit generated YAML (changes would be lost on the next build).
