// Renders report-template.html with SYNTHETIC test data to sample-report.pdf/.png for design review.
// No production data is used. Run: node backend/pdf/render_sample.js
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const dist = [[5, 412], [4, 96], [3, 21], [2, 7], [1, 9]];
const total = dist.reduce((a, b) => a + b[1], 0);
const distRows = dist.map(([k, n]) =>
  `<tr><td>Karakter ${k}</td><td><div class="track"><div class="fill c${k}" style="width:${(n / total * 100).toFixed(1)}%"></div></div></td>` +
  `<td class="num">${n.toLocaleString("da-DK")} · ${(n / total * 100).toLocaleString("da-DK", { maximumFractionDigits: 1 })} %</td></tr>`).join("");
const depots = [["Skanderborg", 1840, 1792, "4,71"], ["Vejen", 1210, 1170, "4,64"], ["Roskilde", 980, 951, "4,58"]];
const depotRows = depots.map(d => `<tr><td>${d[0]}</td><td class="num">${d[1].toLocaleString("da-DK")}</td><td class="num">${d[2].toLocaleString("da-DK")}</td><td class="num">${d[3]}</td></tr>`).join("");
const weeks = [[45, 940, 915, 128, "4,69"], [46, 1012, 984, 131, "4,66"], [47, 1055, 1020, 140, "4,70"], [48, 1023, 994, 146, "4,63"]];
const weekRows = weeks.map(w => `<tr><td>Uge ${w[0]}</td><td class="num">${w[1].toLocaleString("da-DK")}</td><td class="num">${w[2].toLocaleString("da-DK")}</td><td class="num">${w[3]}</td><td class="num">${w[4]}</td></tr>`).join("");

const values = {
  REPORT_TITLE: "Kunderapport – EKSEMPELKUNDE A/S",
  PERIOD: "01/11/2026 – 30/11/2026",
  SCOPE: "Afsender: EKSEMPELKUNDE A/S",
  DEPOT_SCOPE: "Alle depoter",
  GENERATED_AT: "01/12/2026 09:14",
  TOTAL_STOPS: "4.030", COMPLETED_STOPS: "3.913", COMPLETED_PCT: "97,1 %", PENDING_STOPS: "117",
  EXCEPTIONS: "ikke tilgængelige endnu", AVG_RATING: "4,66 / 5", RATED_COUNT: total.toLocaleString("da-DK"),
  DISTRIBUTION_ROWS: distRows, DEPOT_ROWS: depotRows, WEEK_ROWS: weekRows, EXTRA_SECTION: "",
  SCOPE_NOTE: "Indeholder udelukkende leveringer fra den valgte afsender. SYNTETISKE TESTDATA – eksempel på layout.",
  REQUEST_KEY: "RPT-20261201-091400-ab12cd34", REQUESTED_BY: "Testbruger",
};
let html = fs.readFileSync(path.join(__dirname, "report-template.html"), "utf8");
for (const [k, v] of Object.entries(values)) html = html.split(`{{${k}}}`).join(v);
const left = html.match(/\{\{[A-Z_]+\}\}/g);
if (left) { console.error("Unreplaced placeholders:", left); process.exit(1); }

(async () => {
  const out = process.argv[2] || __dirname;
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 794, height: 1123 }, deviceScaleFactor: 1 });
  await page.setContent(html, { waitUntil: "load" });
  await page.pdf({ path: path.join(out, "sample-report.pdf"), format: "A4", printBackground: true,
                   margin: { top: "16mm", bottom: "16mm", left: "14mm", right: "14mm" } });
  await page.screenshot({ path: path.join(out, "sample-report.png"), fullPage: true });
  await browser.close();
  console.log("written to", out);
})();
