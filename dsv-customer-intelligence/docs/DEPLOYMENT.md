# Deployment instructions

Deploy to a **test environment with test lists first**. Promote to production only after the acceptance tests pass.

## 1. Prepare SharePoint
Follow `SHAREPOINT_SETUP.md` (verify existing lists, create *DSV App Settings*, *DSV Report Requests*,
*DSV Reports*, indexes, groups and permissions). Create the `Global` settings item.

If any column differs from `DATABASE_SCHEMA.md`, adjust the indicated place in `tools/` and rebuild:

```bash
python3 tools/build.py
```

```bash
python3 tools/validate.py
```

## 2A. Recommended: import the packed app (.msapp)

`tools/pack_msapp.py` builds a complete `.msapp` (App formulas + all seven screens) from a **skeleton** exported
from your environment, using Microsoft's Power Platform CLI (`pac canvas pack`, preview feature):

1. Skeleton (once per environment): blank canvas app (Tablet) → add the six SharePoint lists → Save →
   File → Save as → This computer. The file contains list metadata only, no list items.
2. Build:

   ```bash
   PAC=/path/to/pac python3 tools/pack_msapp.py --skeleton skeleton.msapp --out build/DSV_Customer_Intelligence.msapp
   ```

   The script validates every `.pa.yaml` against Microsoft's official schema (`pac` itself does not), sets the
   data row limit to 2000 and turns *Scale to fit* off, then packs. Optionally run
   `python3 tools/check_schema.py skeleton.msapp` first to compare the list columns with the formulas.
3. make.powerapps.com → Apps → **Import app → From file (.msapp)** → choose the built file.
4. Open the app **for editing** in Studio (Microsoft requires this for apps packed from YAML), let it load,
   check *App checker*, then **Save** and **Publish**. Reconnect the SharePoint connection if Studio asks.
5. To move between environments, add the app to a solution (Solutions → your solution → Add existing → App →
   Canvas app) and export/import the solution.

If the import fails, fall back to 2B (paste) – the screens are identical.

## 2B. Alternative: create the app and paste the screens
1. make.powerapps.com → select the environment → **Create → Blank app → Blank canvas app**, name
   `DSV Customer Intelligence`, format **Tablet**.
2. **Settings**
   * Display: *Scale to fit* **off**, *Lock aspect ratio* **off**, *Lock orientation* off.
   * General: *Data row limit* **2000**; *Delayed load* on.
   * Updates: make sure *Named formulas* and *Formula-level error management* are on (on by default in current
     Studio).
3. **Data** → Add data → SharePoint → `https://dsvcorp.sharepoint.com/teams/LastmileDrift2` → select
   Master Deliveries, Survey Responses, Delivery Statistics, Courier Companies, DSV App Settings,
   DSV Report Requests. The data source names in Studio must be exactly these names (rename if Studio adds a
   suffix).

## 3. Paste the App-level formulas
1. Tree view → **App** → property **Formulas** → paste the content of `App_Formulas.powerfx.txt`.
2. **OnStart** → paste `App_OnStart.powerfx.txt`.
3. **StartScreen** → paste `App_StartScreen.powerfx.txt` (after step 4, when `scrDashboard` exists).

## 4. Paste the seven screens
For each file in `screens/` in order 01 → 07:
1. Open the file, select all, copy.
2. In Studio's **Tree view**, select the app root (or any screen), right-click → **Paste** (or Ctrl+V). Studio
   recognises Power Apps YAML on the clipboard and creates the screen with all controls and formulas.
3. Check the screen name (`scrDashboard`, `scrFeedback`, `scrCouriers`, `scrBonus`, `scrSMS`, `scrReports`,
   `scrSettings`) and that the formula bar shows no errors (App checker → Formulas).

Then delete the default `Screen1` and set *StartScreen* (3.3). Each screen's OnVisible and action formulas are
already included; the `onvisible/` files are for review or to repair a screen without re-pasting it.

If Studio refuses a control version on paste, remove the `@x.y.z` suffixes in `tools/pa.py` (constants at the top),
rebuild, and paste again.

## 5. Run and check
* **Run OnStart**, then preview each screen with the test lists.
* App checker: resolve errors; review delegation warnings against `PERFORMANCE_GUIDE.md` §3.
* Execute `ACCEPTANCE_TESTS.md`.

## 6. Backend
1. Office Script: Excel for the web → Automate → New script → paste `backend/office-scripts/ParseSurveyReply.ts`
   → save as **ParseSurveyReply** in the service account's OneDrive (or share it with the flow owner).
2. Update the existing flows per `FLOW_INTEGRATION_GUIDE.md` (test copies first, then production one by one;
   keep the old version exported as a backup).
3. Build the PDF flow per `PDF_FLOW_GUIDE.md`; upload `backend/pdf/report-template.html` to
   `DSV Reports/_templates/`.

## 7. Publish and share
* File → Save → **Publish**.
* Share the app with the Entra ID security group(s) that correspond to `DSV CI Readers`. App sharing does **not**
  grant data access – SharePoint group membership does.
* Communicate the support contact and the "foreløbig bonus" disclaimer to users.

## 8. Rollback
The app is new and independent; rollback = unshare/disable it. Flow changes: re-import the exported previous
version. New lists can stay (they are only used by this app).

## 9. Updating the app later
Change the generator in `tools/`, rebuild, validate, and re-paste only the changed screen (delete the old screen
first, or rename it, because control names must be unique).
