/**
 * Office Script: BuildDsvReport
 *
 * Report engine for the Power Automate flow "Generate DSV Report PDF" (docs/PDF_FLOW_GUIDE.md).
 * The flow reads the data from SharePoint and passes it here as JSON; this script validates the request,
 * calculates all figures and returns a complete, print-ready A4 HTML document. The flow converts the HTML
 * to PDF (OneDrive "Convert file") and stores it in the restricted library DSV Reports.
 * The workbook the script runs against is not read or written.
 *
 * Business rules (same as the app):
 *  - Completed = DeliveryStatus Done/Delivered. Everything else is "afventer bekræftelse" (never a failure).
 *  - Valid rating = accepted (SurveyStatus Received) on a completed delivery, 1 <= rating <= 5.
 *  - Averages are weighted: sum of ratings / number of ratings (never an average of averages).
 *  - Distribution bins: 1 <1.5, 2 <2.5, 3 <3.5, 4 <4.5, 5 >=4.5 (display only).
 *  - No personal data (recipients, addresses, phone numbers, SMS texts) is ever placed in a report.
 *  - Provisional route bonuses are not shown in reports.
 *  - Incomplete data is refused: if the flow's read returned as many rows as its pagination limit, the
 *    result may be truncated and no report is produced.
 *
 * Tested by backend/office-scripts/test_report.js (node), which also renders sample PDFs.
 */

interface ReportRequest {
  key: string;
  kind: string;          // Customer | Courier | Internal
  sender: string;        // Customer reports
  codes: string;         // Courier reports: comma separated courier codes
  depot: string;         // "Alle depoter" or a depot name
  monthStart: string;    // yyyy-mm-dd (first day of month)
  requestedBy: string;
}

/** Compact Master Deliveries row (customer reports). */
interface DeliveryRow { d: string; dep: string; st: string; ss: string; r: number | null; snd?: string; }

/** Customer group: "Ellos Denmark A/S (2)" -> "Ellos Denmark A/S" (same rule as the app). */
function senderGroup(s: string): string {
  const t = (s || "").trim();
  const m = /^(.+?)\s*\(\d+\)$/.exec(t);
  return m ? m[1].trim() : t;
}

/** Compact Delivery Statistics row (courier and internal reports). */
interface StatRow {
  d: string; dep: string; cc: string; rt: string;
  tot: number; comp: number; pend: number; rated: number; rsum: number;
  r1: number; r2: number; r3: number; r4: number; r5: number;
}

interface Courier { code: string; name: string; }
interface Settings { qualityMinReplies: number; qualityThreshold: number; }

interface Agg {
  key: string; tot: number; comp: number; pend: number; rated: number; rsum: number; dist: number[];
}

interface ReportResult { ok: boolean; html: string; fileName: string; error: string; summary: string; }

function main(
  workbook: ExcelScript.Workbook,
  requestJson: string,
  rowsJson: string,
  rowCount: number,
  pageLimit: number,
  couriersJson: string,
  settingsJson: string,
  generatedAt: string
): ReportResult {
  return buildReport(requestJson, rowsJson, rowCount, pageLimit, couriersJson, settingsJson, generatedAt);
}

function fail(msg: string): ReportResult {
  return { ok: false, html: "", fileName: "", error: msg, summary: "" };
}

function buildReport(
  requestJson: string, rowsJson: string, rowCount: number, pageLimit: number,
  couriersJson: string, settingsJson: string, generatedAt: string
): ReportResult {
  let req: ReportRequest;
  try {
    req = JSON.parse(requestJson) as ReportRequest;
  } catch (e) {
    return fail("Ugyldig anmodning (requestJson kunne ikke læses).");
  }
  const kind = (req.kind || "").trim();
  if (kind !== "Customer" && kind !== "Courier" && kind !== "Internal") { return fail("Ukendt rapporttype: " + kind); }
  if (!/^\d{4}-\d{2}-01/.test(req.monthStart || "")) { return fail("MonthStart skal være den første dag i en måned."); }
  if (kind === "Customer" && !(req.sender || "").trim()) { return fail("Kunderapport kræver en afsender."); }
  if (kind === "Courier" && !(req.codes || "").trim()) { return fail("Vognmandsrapport kræver mindst én vognmandskode."); }
  const depot = (req.depot || "Alle depoter").trim();
  if (["Alle depoter", "Skanderborg", "Vejen", "Roskilde"].indexOf(depot) < 0) { return fail("Ukendt depot: " + depot); }
  if (pageLimit > 0 && rowCount >= pageLimit) {
    return fail("Datagrundlaget ramte læsegrænsen på " + pageLimit + " rækker og kan være ufuldstændigt. Rapporten er ikke lavet.");
  }

  let couriers: Courier[] = [];
  let settings: Settings = { qualityMinReplies: 6, qualityThreshold: 4 };
  try { couriers = (JSON.parse(couriersJson || "[]") as Courier[]); } catch (e) { couriers = []; }
  try {
    const s = JSON.parse(settingsJson || "{}") as Settings;
    if (s && s.qualityMinReplies > 0) { settings.qualityMinReplies = s.qualityMinReplies; }
    if (s && s.qualityThreshold > 0) { settings.qualityThreshold = s.qualityThreshold; }
  } catch (e) { /* defaults */ }
  const courierName = (code: string): string => {
    const c = (code || "").trim().toLowerCase();
    if (!c) { return "Ukendt vognmand"; }
    for (const x of couriers) { if ((x.code || "").trim().toLowerCase() === c) { return x.name; } }
    return "Ukendt vognmand (" + c + ")";
  };

  const monthStart = req.monthStart.substring(0, 10);
  const monthEnd = lastDayOfMonth(monthStart);
  const inMonth = (d: string): boolean => { const x = (d || "").substring(0, 10); return x >= monthStart && x <= monthEnd; };
  const depotOk = (dep: string): boolean => depot === "Alle depoter" || dep === depot;

  // ---- normalise rows into one aggregate shape -----------------------------------------------------
  interface Unit { d: string; dep: string; cc: string; rt: string; tot: number; comp: number; pend: number; rated: number; rsum: number; dist: number[]; }
  const units: Unit[] = [];
  let parsed: (DeliveryRow | StatRow)[];
  try { parsed = JSON.parse(rowsJson || "[]") as (DeliveryRow | StatRow)[]; } catch (e) { return fail("Data kunne ikke læses (rowsJson)."); }

  if (kind === "Customer") {
    // The flow reads with startswith(Sender, group); keep only this group (drops other names with the same prefix)
    const group = senderGroup(req.sender);
    for (const raw of parsed as DeliveryRow[]) {
      if (typeof raw.snd === "string" && senderGroup(raw.snd) !== group) { continue; }
      if (!inMonth(raw.d) || !depotOk(raw.dep || "Ukendt")) { continue; }
      const done = raw.st === "Done" || raw.st === "Delivered";
      const r = typeof raw.r === "number" ? raw.r : null;
      const valid = done && raw.ss === "Received" && r !== null && r >= 1 && r <= 5;
      const dist = [0, 0, 0, 0, 0];
      if (valid && r !== null) { dist[bin(r) - 1] = 1; }
      units.push({ d: raw.d.substring(0, 10), dep: raw.dep || "Ukendt", cc: "", rt: "", tot: 1, comp: done ? 1 : 0,
                   pend: done ? 0 : 1, rated: valid ? 1 : 0, rsum: valid && r !== null ? r : 0, dist: dist });
    }
  } else {
    const codes = (req.codes || "").split(",").map(x => x.trim().toLowerCase()).filter(x => x.length > 0);
    for (const raw of parsed as StatRow[]) {
      if (!inMonth(raw.d) || !depotOk(raw.dep || "Ukendt")) { continue; }
      if (kind === "Courier" && codes.indexOf((raw.cc || "").trim().toLowerCase()) < 0) { continue; }
      units.push({ d: raw.d.substring(0, 10), dep: raw.dep || "Ukendt", cc: (raw.cc || "").trim().toLowerCase(),
                   rt: routeKey(raw.rt), tot: num(raw.tot), comp: num(raw.comp), pend: num(raw.pend),
                   rated: num(raw.rated), rsum: num(raw.rsum),
                   dist: [num(raw.r1), num(raw.r2), num(raw.r3), num(raw.r4), num(raw.r5)] });
    }
  }

  const total = aggregate(units.map(u => ({ key: "", u: u })))[0] || emptyAgg("");
  const byDepot = aggregate(units.map(u => ({ key: u.dep, u: u }))).sort((a, b) => b.tot - a.tot);
  const byWeek = aggregate(units.map(u => ({ key: isoWeekKey(u.d), u: u }))).sort((a, b) => a.key < b.key ? -1 : 1);

  // ---- titles and scope ------------------------------------------------------------------------------
  const monthLabel = danishMonth(monthStart);
  let title = "";
  let scope = "";
  let scopeNote = "";
  if (kind === "Customer") {
    title = "Kunderapport – " + req.sender.trim();
    scope = "Afsender: " + req.sender.trim();
    scopeNote = "Indeholder udelukkende leveringer fra den valgte afsender. Ingen modtageroplysninger eller SMS-tekster.";
  } else if (kind === "Courier") {
    const names = uniq((req.codes || "").split(",").map(x => courierName(x)).filter(x => x.length > 0));
    title = "Vognmandsrapport – " + names.join(", ");
    scope = "Vognmand: " + names.join(", ");
    scopeNote = "Månedlig performance for vognmanden. Foreløbige rutebonusser indgår ikke og er ikke godkendte udbetalinger.";
  } else {
    title = "Intern rapport – Last Mile";
    scope = "Alle kunder og vognmænd";
    scopeNote = "Intern rapport. Kvalitetssignaler: mindst " + settings.qualityMinReplies +
      " vurderinger og gennemsnit under " + dec(settings.qualityThreshold, 2) + ".";
  }

  // ---- extra section ---------------------------------------------------------------------------------
  let extra = "";
  if (kind === "Courier") {
    const routes = aggregate(units.map(u => ({ key: u.dep + "|" + (u.rt || "Ukendt"), u: u })))
      .sort((a, b) => b.tot - a.tot).slice(0, 15);
    extra = section("Ruter (top 15 efter antal stop)",
      table(["Rute", "Depot", "Stop", "Gennemført", "Vurderinger", "Snit"], routes.map(a => {
        const parts = a.key.split("|");
        return [esc(routeLabel(parts[1])), esc(parts[0]), int(a.tot), int(a.comp),
                int(a.rated), a.rated ? dec(a.rsum / a.rated, 2) : "–"];
      }), [false, false, true, true, true, true]));
  } else if (kind === "Internal") {
    const byCourier = aggregate(units.map(u => ({ key: courierName(u.cc), u: u }))).sort((a, b) => b.tot - a.tot);
    const signals = byCourier.filter(a => a.rated >= settings.qualityMinReplies && a.rsum / a.rated < settings.qualityThreshold);
    extra = section("Vognmænd",
      table(["Vognmand", "Stop", "Gennemført", "Vurderinger", "Snit"], byCourier.map(a => [esc(a.key), int(a.tot), int(a.comp),
        int(a.rated), a.rated ? dec(a.rsum / a.rated, 2) : "–"]), [false, true, true, true, true])) +
      section("Kvalitetssignaler", signals.length === 0
        ? "<p class=\"note\">Ingen vognmænd ligger under tærsklen i perioden.</p>"
        : table(["Vognmand", "Vurderinger", "Snit"], signals.map(a => [esc(a.key), int(a.rated), dec(a.rsum / a.rated, 2)]),
                [false, true, true]));
  }

  // ---- distribution ----------------------------------------------------------------------------------
  const distTotal = total.dist.reduce((a, b) => a + b, 0);
  const distRows = [5, 4, 3, 2, 1].map(k => {
    const n = total.dist[k - 1];
    const pct = distTotal ? n / distTotal * 100 : 0;
    return "<tr><td>Karakter " + k + "</td><td><div class=\"track\">" +
      (pct > 0 ? "<div class=\"fill c" + k + "\" style=\"width:" + pct.toFixed(1) + "%\"></div>" : "") +
      "</div></td><td class=\"num\">" + int(n) + " · " + dec(pct, 1) + " %</td></tr>";
  }).join("");

  const depotRows = byDepot.length
    ? byDepot.map(a => "<tr><td>" + esc(a.key) + "</td><td class=\"num\">" + int(a.tot) + "</td><td class=\"num\">" +
        int(a.comp) + "</td><td class=\"num\">" + (a.rated ? dec(a.rsum / a.rated, 2) : "–") + "</td></tr>").join("")
    : "<tr><td colspan=\"4\" class=\"note\">Ingen data</td></tr>";
  const weekRows = byWeek.length
    ? byWeek.map(a => "<tr><td>" + esc(a.key.replace(/^\d{4}-W0?/, "Uge ")) + "</td><td class=\"num\">" + int(a.tot) +
        "</td><td class=\"num\">" + int(a.comp) + "</td><td class=\"num\">" + int(a.rated) + "</td><td class=\"num\">" +
        (a.rated ? dec(a.rsum / a.rated, 2) : "–") + "</td></tr>").join("")
    : "<tr><td colspan=\"5\" class=\"note\">Ingen data</td></tr>";

  const html = TEMPLATE
    .split("{{REPORT_TITLE}}").join(esc(title))
    .split("{{PERIOD}}").join(dmy(monthStart) + " – " + dmy(monthEnd))
    .split("{{SCOPE}}").join(esc(scope))
    .split("{{DEPOT_SCOPE}}").join(esc(depot))
    .split("{{GENERATED_AT}}").join(esc(generatedAt || ""))
    .split("{{TOTAL_STOPS}}").join(int(total.tot))
    .split("{{COMPLETED_STOPS}}").join(int(total.comp))
    .split("{{COMPLETED_PCT}}").join(total.tot ? dec(total.comp / total.tot * 100, 1) + " %" : "–")
    .split("{{PENDING_STOPS}}").join(int(total.pend))
    .split("{{EXCEPTIONS}}").join("ikke tilgængelige endnu")
    .split("{{AVG_RATING}}").join(total.rated ? dec(total.rsum / total.rated, 2) + " / 5" : "–")
    .split("{{RATED_COUNT}}").join(int(total.rated))
    .split("{{DISTRIBUTION_ROWS}}").join(distRows)
    .split("{{DEPOT_ROWS}}").join(depotRows)
    .split("{{WEEK_ROWS}}").join(weekRows)
    .split("{{EXTRA_SECTION}}").join(extra)
    .split("{{SCOPE_NOTE}}").join(esc(scopeNote) + (total.tot === 0 ? " Der er ingen data for perioden." : ""))
    .split("{{REQUEST_KEY}}").join(esc(req.key || ""))
    .split("{{REQUESTED_BY}}").join(esc(req.requestedBy || ""));
  if (html.indexOf("{{") >= 0) { return fail("Skabelonfejl: en pladsholder blev ikke udfyldt."); }

  const safeKey = (req.key || "rapport").replace(/[^A-Za-z0-9\-_]/g, "_");
  return {
    ok: true, html: html, fileName: safeKey + ".pdf", error: "",
    summary: int(total.tot) + " stop, " + int(total.rated) + " vurderinger, snit " +
      (total.rated ? dec(total.rsum / total.rated, 2) : "–")
  };
}

// ---- aggregation helpers -------------------------------------------------------------------------------
function emptyAgg(key: string): Agg { return { key: key, tot: 0, comp: 0, pend: 0, rated: 0, rsum: 0, dist: [0, 0, 0, 0, 0] }; }

function aggregate(items: { key: string; u: { tot: number; comp: number; pend: number; rated: number; rsum: number; dist: number[] } }[]): Agg[] {
  const map: { [k: string]: Agg } = {};
  const order: string[] = [];
  for (const it of items) {
    if (!map[it.key]) { map[it.key] = emptyAgg(it.key); order.push(it.key); }
    const a = map[it.key];
    a.tot += it.u.tot; a.comp += it.u.comp; a.pend += it.u.pend; a.rated += it.u.rated; a.rsum += it.u.rsum;
    for (let i = 0; i < 5; i++) { a.dist[i] += it.u.dist[i]; }
  }
  return order.map(k => map[k]);
}

/** Route name without the date suffix: "Skanikast7 - 02-12" -> "Skanikast7" (same rule as the app's RT_KEY). */
function routeKey(rt: string): string {
  const v = (rt || "").trim();
  const i = v.indexOf(" - ");
  return (i > 0 ? v.substring(0, i) : v).trim();
}

/** Display: the route name as is; only a bare number gets "Rute " ("7" -> "Rute 7"); blank -> "Ukendt rute". */
function routeLabel(rt: string): string {
  const v = routeKey(rt);
  if (!v || v === "Ukendt") { return "Ukendt rute"; }
  return /^\d+$/.test(v) ? "Rute " + v : v;
}

function bin(r: number): number { return r < 1.5 ? 1 : r < 2.5 ? 2 : r < 3.5 ? 3 : r < 4.5 ? 4 : 5; }
function num(x: number | null | undefined): number { return typeof x === "number" && isFinite(x) ? x : 0; }
function uniq(a: string[]): string[] { const o: string[] = []; for (const x of a) { if (o.indexOf(x) < 0) { o.push(x); } } return o; }

// ---- dates (ISO strings, no time-zone arithmetic) ------------------------------------------------------
function lastDayOfMonth(ymd: string): string {
  const y = parseInt(ymd.substring(0, 4), 10);
  const m = parseInt(ymd.substring(5, 7), 10);
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate();
  return ymd.substring(0, 8) + (days < 10 ? "0" : "") + days;
}

function isoWeekKey(ymd: string): string {
  const d = new Date(Date.UTC(parseInt(ymd.substring(0, 4), 10), parseInt(ymd.substring(5, 7), 10) - 1, parseInt(ymd.substring(8, 10), 10)));
  const day = (d.getUTCDay() + 6) % 7;
  d.setUTCDate(d.getUTCDate() - day + 3);
  const year = d.getUTCFullYear();
  const jan4 = new Date(Date.UTC(year, 0, 4));
  const week = 1 + Math.round(((d.getTime() - jan4.getTime()) / 86400000 - 3 + ((jan4.getUTCDay() + 6) % 7)) / 7);
  return year + "-W" + (week < 10 ? "0" : "") + week;
}

function dmy(ymd: string): string { return ymd.substring(8, 10) + "/" + ymd.substring(5, 7) + "/" + ymd.substring(0, 4); }

function danishMonth(ymd: string): string {
  const names = ["januar", "februar", "marts", "april", "maj", "juni", "juli", "august", "september", "oktober", "november", "december"];
  return names[parseInt(ymd.substring(5, 7), 10) - 1] + " " + ymd.substring(0, 4);
}

// ---- Danish number formatting (no Intl dependency) -------------------------------------------------------
function int(n: number): string {
  const s = Math.round(n).toString();
  const neg = s.startsWith("-");
  const digits = neg ? s.substring(1) : s;
  let out = "";
  for (let i = 0; i < digits.length; i++) {
    if (i > 0 && (digits.length - i) % 3 === 0) { out += "."; }
    out += digits[i];
  }
  return (neg ? "-" : "") + out;
}

function dec(n: number, places: number): string {
  const fixed = (Math.round(n * Math.pow(10, places)) / Math.pow(10, places)).toFixed(places);
  const parts = fixed.split(".");
  return int(parseInt(parts[0], 10)) + (places > 0 ? "," + parts[1] : "");
}

function esc(s: string): string {
  return (s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function section(title: string, body: string): string { return "<h2>" + esc(title) + "</h2>" + body; }

function table(head: string[], rows: string[][], numeric: boolean[]): string {
  if (rows.length === 0) { return "<p class=\"note\">Ingen data</p>"; }
  return "<table class=\"data\"><tr>" + head.map((h, i) => "<th" + (numeric[i] ? " class=\"num\"" : "") + ">" + esc(h) + "</th>").join("") +
    "</tr>" + rows.map(r => "<tr>" + r.map((c, i) => "<td" + (numeric[i] ? " class=\"num\"" : "") + ">" + c + "</td>").join("") + "</tr>").join("") +
    "</table>";
}

// ---- A4 template (embedded from backend/pdf/report-template.html by tools/build_report_script.py) ----
const TEMPLATE: string = "__TEMPLATE__";
