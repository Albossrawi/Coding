# Design preview

`demo.html` is an interactive **HTML replica** of the Power Apps design, so the look and flow can be reviewed
before the app is assembled in Power Apps Studio. Open it in any browser (no server or internet needed).

* Same colour tokens and icons as the app: they are read from `App_Formulas.powerfx.txt` by
  `tools/build_preview.py`, so the preview cannot drift from the app's design tokens.
* Same layout sizes, Danish texts and business rules (averages, coverage, bonus states, SMS validation).
* **All data is synthetic** (random but deterministic). Courier names come from the mapping in the specification;
  customers, recipients, shipment numbers and phone numbers are invented.
* It is not the app: it is plain HTML/JS. Power Apps renders fonts, dropdowns and date pickers with its own
  classic controls, so small visual differences are expected. Backend actions (flows, PDF generation, saving
  to SharePoint) are simulated.

Rebuild after changing the template or the design tokens:

```bash
python3 tools/build_preview.py
```

`screenshots/` contains 2× screenshots of every screen (DSV light theme, the navy dark theme and a 390 px phone width).
