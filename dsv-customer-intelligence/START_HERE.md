# DSV Customer Intelligence — start here

Customer satisfaction and delivery intelligence for DSV Last Mile (Skanderborg, Vejen, Roskilde).
A Power Apps canvas app on SharePoint with Power Automate as the backend. Release 1.0.0.

## What is in this folder

| Path | What it is |
|---|---|
| `START_HERE.md` | This page |
| `PROJECT_ARCHITECTURE.md` | Architecture, screen anatomy, loader pattern, data-access layer, business rules |
| `DATABASE_SCHEMA.md` | All lists/columns/indexes, internal-name quirks, **assumptions to verify** |
| `DESIGN_SYSTEM.md` | Tokens (dark/light), typography, spacing, icons, shared component specifications, responsive rules |
| `App_Formulas.powerfx.txt` | App.Formulas – themes, 58 Lucide-style icons, navigation, lookup tables |
| `App_OnStart.powerfx.txt` | App.OnStart – minimal (theme, user, Global settings, courier map) |
| `App_StartScreen.powerfx.txt` | App.StartScreen |
| `screens/01…07_*_Paste.yaml` | The seven complete screens (Power Apps Source Code YAML, paste format) |
| `onvisible/01…07_*_OnVisible.powerfx.txt` | Each screen's OnVisible + loader + action formulas, for review |
| `docs/SHAREPOINT_SETUP.md` | Lists, indexes, groups, permissions, GDPR notes |
| `docs/FLOW_INTEGRATION_GUIDE.md` | The six existing flows: idempotency, parser, matching, early replies, concurrency, statistics optimisation |
| `docs/PDF_FLOW_GUIDE.md` | The new on-demand PDF flow, step by step with expressions |
| `docs/QUALITY_ALERTS_RULES.md` | Rules, recipients, e-mail contents and GDPR notes for the alert flow |
| `docs/QUALITY_ALERT_FLOW_GUIDE.md` | The daily quality-alert flow (30 days, repeat suppression, relapse/recovery, e-mail to the courier) |
| `docs/PERFORMANCE_GUIDE.md` | Delegation, partitions, settings, benchmark procedure |
| `docs/ACCEPTANCE_TESTS.md` | 35 acceptance tests (none marked as passed at runtime) |
| `docs/KNOWN_LIMITATIONS.md` | Limitations and assumptions |
| `docs/DEPLOYMENT.md` | Step-by-step deployment and rollback |
| `docs/VALIDATION_RESULTS.md` | What was validated, how, and what still needs Studio/runtime testing |
| `reference/` | Executable specification of the survey rules (parser, phone, matching, bonus) + tests |
| `backend/office-scripts/` | Office Scripts for Power Automate: SMS parser and the PDF report engine `BuildDsvReport.ts` (+ tests) |
| `backend/pdf/` | PDF A4 template and sample reports with synthetic data |
| `preview/demo.html` | Interactive HTML design preview of all seven screens with synthetic data (+ `preview/screenshots/`) |
| `tools/` | Generator for the screens (`build.py`), the validator (`validate.py`) and the preview builder (`build_preview.py`) |

## The seven screens

| Screen | Danish title | Purpose |
|---|---|---|
| scrDashboard | Dashboard | Executive KPIs with change versus the previous period, *Afventer bekræftelse* follow-up list (stops without final status > 2 days, click opens the courier), satisfaction trend, rating distribution, depot and courier performance, response volume, quality signals (from pre-aggregated statistics) |
| scrFeedback | Kundetilfredshed | Live accepted ratings from Master Deliveries (weekly reads): 6 KPIs, searchable feedback table with detail side panel. Charts live on the Dashboard only |
| scrCouriers | Vognmænd | All couriers with stops, completion, ratings, coverage, status; detail view with type donut, daily trend, routes, preliminary bonus progress, on-demand comments, *Opret PDF* |
| scrBonus | Bonusoversigt | Monthly **preliminary** route-group eligibility (≥ 21 ratings and raw average > 4,70 by default, month overrides), progress bars, never shown as approved payouts |
| scrSMS | SMS-kontrol | Review queue (default: *Kræver kontrol*, last 30 days), status KPIs, search, review panel with original SMS, matching shipments, validated *Indsend karakter* (writes only ReviewedRating) |
| scrReports | Kunderapporter | Request customer/courier/internal PDFs, history with live status, cancel, safe open (approved library only) and retry |
| scrSettings | Indstillinger | Monthly bonus rules, automatic refresh (Dashboard and SMS-kontrol), quality rules, system information – saved to DSV App Settings. Theme and sidebar are switched from the header and the sidebar |

## Quick path

1. Read `DATABASE_SCHEMA.md` → verify the marked assumptions against the live lists (test copy).
2. `docs/SHAREPOINT_SETUP.md` → create the two new lists, the library, indexes and permissions.
3. `docs/DEPLOYMENT.md` → import the packed `.msapp` (built by `tools/pack_msapp.py` from a skeleton of your
   environment), or create the app and paste the seven screens.
4. `docs/FLOW_INTEGRATION_GUIDE.md` and `docs/PDF_FLOW_GUIDE.md` → harden the flows and add the PDF flow.
5. `docs/ACCEPTANCE_TESTS.md` and `docs/PERFORMANCE_GUIDE.md` §6 → test and benchmark; record in
   `docs/VALIDATION_RESULTS.md`.

## Changing the app

The screen YAML is **generated** so that the shared shell, theme and naming stay consistent:

```bash
python3 tools/build.py
```

```bash
python3 tools/validate.py
```

Edit `tools/*.py` (never the generated YAML), rebuild, validate, then re-paste the changed screen.
Business-rule changes start in `reference/survey_logic.py` and its tests:

```bash
python3 reference/tests/test_survey_logic.py
```

```bash
node backend/office-scripts/test_parse.js
```

## Important honesty notes

* The source has been **statically validated only** (YAML, structure, references, lexical Power Fx, business-rule
  tests). It has not been pasted into Power Apps Studio or run against SharePoint from this project. Expect a
  short round of fixes in Studio.
* No live DSV data or environment was accessed. Sample outputs use synthetic data only.
* Bonus results are preliminary route-group analyses; routes are not vehicles and nothing is paid out.
