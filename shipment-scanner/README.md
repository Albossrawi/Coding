# Shipment Scanner (Zebra TC77)

Android app for the Zebra TC77. You scan the SSCC and postal code barcodes on a parcel label,
and the app looks the SSCC up on myDSV (mydsv.dsv.com) to find the shipment ID.

## How it works

1. **Scanning.** On first start the app creates a DataWedge profile called `ShipmentScanner`,
   so the hardware scan button sends barcodes straight to the app. Keystroke output is turned
   off for this app only.
2. **Telling the barcodes apart.** A 20-digit value starting with `00` (or 18 digits) with a
   valid GS1 check digit is an SSCC. Anything short, or GS1 AI `420`/`421`, counts as the postal
   code. You can scan the two barcodes in either order.
3. **Lookup.** There's no API access, so the app drives the myDSV website in a built-in
   browser using your own login. Log in once (tap **Show myDSV browser**) and the session
   is kept. For each SSCC the app:
   - opens the start page,
   - types the SSCC into the search box and presses Enter,
   - reads the result page and pulls out the shipment ID with a pattern.

   If myDSV asks you to log in again, lookups pause and a yellow banner appears. Log in, then
   tap **Resume**.
4. **Results.** The list shows each scan, its postal code and the shipment ID. Tap a row to
   look it up again, open it in the browser, copy the ID or delete the row.
   **Export CSV** shares the whole list (email, Teams, Drive and so on).

## First-time tuning on the device (important)

The myDSV pages couldn't be inspected while building this, because they need a login. Expect
to adjust **⋮ → Settings** once, with a real SSCC:

| Setting | When to change it |
|---|---|
| Start page | If the shipment search box isn't on the myDSV home page, paste the URL of the page that has it. |
| Direct search URL | Search once by hand in the browser. If the address bar then contains your number, paste that URL here with the number replaced by `{code}`. This is the most reliable option. |
| Search box selector | Only needed if the app types into the wrong field. |
| Shipment ID pattern | Default: `Shipment ID/No/Number: XXXX`. If myDSV labels it differently, or the ID has a known format, adjust the pattern. For example, `(?i)shipment\s*id\D{0,5}(\w+)`. |

Send a screenshot of a myDSV result page (with sensitive data blurred) and the defaults can be
set properly in the code.

## Getting the APK

Every push to this folder runs the **Shipment Scanner APK** GitHub Actions workflow. Download
`shipment-scanner-apk` from the run's *Artifacts* section, copy `app-debug.apk` to the TC77
and install it. On the device, allow "Install unknown apps" for the file manager you use,
or install with `adb install app-debug.apk`.

To build locally with Android Studio, open the `shipment-scanner` folder and run.

## Note

The app automates the myDSV website, so it can break if DSV changes the site. Check that
automated use is fine under your myDSV agreement. If you later get access to DSV's tracking
API, only `DsvLookup.kt` needs replacing.
