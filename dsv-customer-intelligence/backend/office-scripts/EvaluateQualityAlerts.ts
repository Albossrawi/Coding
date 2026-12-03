/**
 * Office Script: EvaluateQualityAlerts
 *
 * Alert engine for the daily Power Automate flow "DSV Quality Alerts" (docs/QUALITY_ALERT_FLOW_GUIDE.md).
 * The flow reads the last 30 days of Delivery Statistics and the alert state list, passes them here as JSON,
 * writes back the state changes this script returns and sends ONE summary e-mail when `notices` is non-empty.
 * The workbook the script runs against is not read or written.
 *
 * Rules (same quality rule as the app):
 *  - Window: the 30 whole days before `today` (windowStart <= date < today, Danish dates).
 *  - Per courier code (trimmed, lower case): rated = sum RatedResponses, sum = sum RatingSum.
 *    Below  = rated >= qualityMinReplies and sum / rated < qualityThreshold (strictly below).
 *    Healthy = rated >= qualityMinReplies and average >= threshold.
 *    Fewer ratings than the minimum = no signal: the state is left unchanged.
 *  - Transitions (an "e-mail" means the courier is listed in today's summary e-mail):
 *    New       OK/no history -> below.           State Alert, e-mail.
 *    Relapse   recovered earlier -> below again.  State Alert, RelapseCount + 1. E-mail only if the last
 *              e-mailed warning is at least 30 days old; otherwise recorded silently (repeat suppression).
 *    Reminder  still below and the last e-mailed warning is at least 30 days old. E-mail.
 *    Recovery  Alert -> healthy.                  State OK. E-mail only if the last e-mail about this courier
 *              was a warning (so a courier flapping around the threshold does not produce daily e-mails).
 *  - Nothing is written for healthy couriers without history, so the state list stays small.
 *  - Incomplete data is refused: if the statistics read returned as many rows as the pagination limit the
 *    result may be truncated; the script then returns ok=false and the flow changes nothing.
 *  - No personal data: only courier companies, averages and counts.
 *
 * Tested by backend/office-scripts/test_alerts.js (node).
 */

interface AlertStatRow { d: string; cc: string; rated: number; rsum: number; }

/** One item of the SharePoint list "DSV Quality Alerts" (dates as yyyy-mm-dd or ""). */
interface AlertState {
  id: number; code: string; state: string; since: string; lastAlert: string; lastNotice: string;
  recovered: string; relapses: number;
}

interface AlertCourier { code: string; name: string; }
interface AlertSettings { qualityMinReplies: number; qualityThreshold: number; }

/** A write the flow must perform. id > 0: Update item; id = 0: Create item. Dates are "" when blank. */
interface AlertChange {
  id: number; code: string; name: string; state: string; since: string; lastAlert: string; lastNotice: string;
  recovered: string; relapses: number; event: string; eventDate: string; average: number; rated: number;
  notify: boolean;
}

interface AlertNotice { kind: string; code: string; name: string; average: number; rated: number; since: string; }

interface AlertResult {
  ok: boolean; error: string; changes: AlertChange[]; changeCount: number; notices: AlertNotice[]; noticeCount: number;
  subject: string; html: string; summary: string;
}

function main(
  workbook: ExcelScript.Workbook,
  statsJson: string,
  rowCount: number,
  pageLimit: number,
  stateJson: string,
  couriersJson: string,
  settingsJson: string,
  today: string,
  appUrl: string
): AlertResult {
  return evaluateAlerts(statsJson, rowCount, pageLimit, stateJson, couriersJson, settingsJson, today, appUrl);
}

const REPEAT_DAYS = 30;
const WINDOW_DAYS = 30;

function alertFail(msg: string): AlertResult {
  return { ok: false, error: msg, changes: [], changeCount: 0, notices: [], noticeCount: 0, subject: "", html: "", summary: msg };
}

function evaluateAlerts(
  statsJson: string, rowCount: number, pageLimit: number, stateJson: string, couriersJson: string,
  settingsJson: string, today: string, appUrl: string
): AlertResult {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(today || "")) { return alertFail("today skal være en dato (yyyy-MM-dd)."); }
  if (pageLimit > 0 && rowCount >= pageLimit) {
    return alertFail("Statistikken ramte læsegrænsen på " + pageLimit + " rækker og kan være ufuldstændig. Intet er ændret.");
  }
  let rows: AlertStatRow[] = [];
  let states: AlertState[] = [];
  try { rows = JSON.parse(statsJson || "[]") as AlertStatRow[]; } catch (e) { return alertFail("Statistikken kunne ikke læses (statsJson)."); }
  try { states = JSON.parse(stateJson || "[]") as AlertState[]; } catch (e) { return alertFail("Advarselslisten kunne ikke læses (stateJson)."); }
  let couriers: AlertCourier[] = [];
  try { couriers = JSON.parse(couriersJson || "[]") as AlertCourier[]; } catch (e) { couriers = []; }
  const settings: AlertSettings = { qualityMinReplies: 6, qualityThreshold: 4 };
  try {
    const s = JSON.parse(settingsJson || "{}") as AlertSettings;
    if (s && Number(s.qualityMinReplies) > 0) { settings.qualityMinReplies = Number(s.qualityMinReplies); }
    if (s && Number(s.qualityThreshold) > 0) { settings.qualityThreshold = Number(s.qualityThreshold); }
  } catch (e) { /* defaults */ }

  const norm = (c: string): string => (c || "").trim().toLowerCase();
  const nameOf = (code: string): string => {
    for (const x of couriers) { if (norm(x.code) === code) { return (x.name || "").trim() || code; } }
    return "Ukendt vognmand (" + code + ")";
  };
  const windowStart = addDaysIso(today, -WINDOW_DAYS);

  // ---- aggregate the window per courier -------------------------------------------------------------
  const agg: { [code: string]: { rated: number; rsum: number } } = {};
  for (const r of rows) {
    const code = norm(r.cc);
    const d = dateOnly(r.d);
    if (!code || !d || d < windowStart || d >= today) { continue; }
    const rated = Number(r.rated) || 0;
    const rsum = Number(r.rsum) || 0;
    if (rated <= 0) { continue; }
    if (!agg[code]) { agg[code] = { rated: 0, rsum: 0 }; }
    agg[code].rated += rated;
    agg[code].rsum += rsum;
  }

  // ---- current state per courier (first item wins if the list has duplicates) -----------------------
  const byCode: { [code: string]: AlertState } = {};
  for (const s of states) {
    const code = norm(s.code);
    if (code && !byCode[code]) {
      byCode[code] = {
        id: Number(s.id) || 0, code: code, state: (s.state || "").trim() === "Alert" ? "Alert" : "OK",
        since: dateOnly(s.since), lastAlert: dateOnly(s.lastAlert), lastNotice: (s.lastNotice || "").trim(),
        recovered: dateOnly(s.recovered), relapses: Number(s.relapses) || 0,
      };
    }
  }

  const codes = Object.keys(agg).concat(Object.keys(byCode).filter((c) => !agg[c])).sort();
  const changes: AlertChange[] = [];
  const notices: AlertNotice[] = [];
  for (const code of codes) {
    const a = agg[code];
    if (!a || a.rated < settings.qualityMinReplies) { continue; }          // no signal -> unchanged
    const avg = a.rsum / a.rated;
    const below = avg < settings.qualityThreshold;
    const prev = byCode[code];
    const name = nameOf(code);
    const base: AlertChange = {
      id: prev ? prev.id : 0, code: code, name: name, state: prev ? prev.state : "OK", since: prev ? prev.since : "",
      lastAlert: prev ? prev.lastAlert : "", lastNotice: prev ? prev.lastNotice : "", recovered: prev ? prev.recovered : "",
      relapses: prev ? prev.relapses : 0, event: "", eventDate: today, average: round2(avg), rated: a.rated, notify: false,
    };
    const repeatOk = !base.lastAlert || daysBetween(base.lastAlert, today) >= REPEAT_DAYS;
    if (base.state === "Alert") {
      if (below && repeatOk) {
        base.event = "Reminder"; base.notify = true;
      } else if (!below) {
        base.event = "Recovery"; base.state = "OK"; base.recovered = today;
        base.notify = base.lastNotice === "Alert";
        if (base.notify) { base.lastNotice = "Recovery"; }
      }
    } else if (below) {
      const relapse = !!base.lastAlert;
      base.event = relapse ? "Relapse" : "New";
      base.state = "Alert"; base.since = today;
      if (relapse) { base.relapses += 1; }
      base.notify = !relapse || repeatOk;
    }
    if (!base.event) { continue; }
    if (base.notify && base.event !== "Recovery") { base.lastAlert = today; base.lastNotice = "Alert"; }
    changes.push(base);
    if (base.notify) {
      notices.push({ kind: base.event, code: code, name: name, average: base.average, rated: a.rated, since: base.since });
    }
  }

  const order = ["New", "Relapse", "Reminder", "Recovery"];
  notices.sort((x, y) => order.indexOf(x.kind) - order.indexOf(y.kind) || x.average - y.average || (x.code < y.code ? -1 : 1));
  const res: AlertResult = {
    ok: true, error: "", changes: changes, changeCount: changes.length, notices: notices, noticeCount: notices.length,
    subject: "", html: "", summary: "",
  };
  const count = (k: string): number => notices.filter((n) => n.kind === k).length;
  res.summary = changes.length + " ændring(er), " + notices.length + " i e-mail (ny " + count("New") + ", tilbagefald " +
    count("Relapse") + ", påmindelse " + count("Reminder") + ", genoprettet " + count("Recovery") + ")";
  if (notices.length > 0) {
    res.subject = "DSV kvalitetsadvarsler – " + notices.length + (notices.length === 1 ? " ændring" : " ændringer") +
      " (" + dkDate(today) + ")";
    res.html = alertMail(notices, settings, windowStart, today, appUrl);
  }
  return res;
}

// ---- e-mail --------------------------------------------------------------------------------------------

function alertMail(notices: AlertNotice[], s: AlertSettings, windowStart: string, today: string, appUrl: string): string {
  const titles: { [k: string]: string } = {
    New: "Nye advarsler", Relapse: "Tilbagefald (under tærsklen igen)", Reminder: "Påmindelse – stadig under tærsklen efter 30 dage",
    Recovery: "Genoprettet (nu på eller over tærsklen)",
  };
  const colors: { [k: string]: string } = { New: "#B42318", Relapse: "#B42318", Reminder: "#B54708", Recovery: "#067647" };
  const td = "padding:6px 10px;border-bottom:1px solid #E4E7EC;font-size:13px;";
  const th = "padding:6px 10px;border-bottom:2px solid #002664;font-size:12px;text-align:left;color:#475467;";
  const link = (code: string, name: string): string => {
    const u = (appUrl || "").trim();
    if (!/^https:\/\//i.test(u)) { return mailEsc(name); }
    return "<a href=\"" + mailEsc(u + (u.indexOf("?") >= 0 ? "&" : "?") + "courier=" + encodeURIComponent(code)) +
      "\" style=\"color:#002664;\">" + mailEsc(name) + "</a>";
  };
  let body = "";
  for (const k of ["New", "Relapse", "Reminder", "Recovery"]) {
    const list = notices.filter((n) => n.kind === k);
    if (list.length === 0) { continue; }
    body += "<h3 style=\"font-size:15px;margin:20px 0 6px;color:" + colors[k] + ";\">" + mailEsc(titles[k]) + " (" + list.length + ")</h3>" +
      "<table style=\"border-collapse:collapse;width:640px;max-width:100%;table-layout:fixed;\"><tr>" +
      "<th style=\"" + th + "width:36%;\">Vognmand</th><th style=\"" + th + "width:14%;\">Kode</th>" +
      "<th style=\"" + th + "width:15%;text-align:right;\">Gennemsnit</th>" +
      "<th style=\"" + th + "width:15%;text-align:right;\">Vurderinger</th>" +
      "<th style=\"" + th + "width:20%;\">" + (k === "Recovery" ? "" : "Under siden") + "</th></tr>" +
      list.map((n) => "<tr><td style=\"" + td + "\">" + link(n.code, n.name) + "</td><td style=\"" + td + "\">" + mailEsc(n.code) +
        "</td><td style=\"" + td + "text-align:right;\">" + dkNum2(n.average) + "</td><td style=\"" + td + "text-align:right;\">" +
        n.rated + "</td><td style=\"" + td + "\">" + (k === "Recovery" ? "" : dkDate(n.since)) + "</td></tr>").join("") +
      "</table>";
  }
  const last = addDaysIso(today, -1);
  return "<div style=\"font-family:Segoe UI,Arial,sans-serif;color:#101828;\">" +
    "<p style=\"font-size:14px;margin:0 0 4px;\"><b>Kvalitetsadvarsler for vognmænd</b></p>" +
    "<p style=\"font-size:13px;color:#475467;margin:0;\">Periode " + dkDate(windowStart) + " – " + dkDate(last) +
    " (30 dage). Regel: mindst " + s.qualityMinReplies + " gyldige vurderinger og et gennemsnit under " +
    dkNum2(s.qualityThreshold) + ".</p>" + body +
    "<p style=\"font-size:12px;color:#667085;margin-top:20px;\">Sendt automatisk af flowet \"DSV Quality Alerts\". " +
    "En vognmand, der stadig er under tærsklen, nævnes igen tidligst efter 30 dage. " +
    "Tallene er foreløbige og kan ændre sig, når vurderinger gennemgås.</p></div>";
}

// ---- helpers -------------------------------------------------------------------------------------------

function dateOnly(v: string): string {
  const s = (v || "").toString().trim();
  return /^\d{4}-\d{2}-\d{2}/.test(s) ? s.substring(0, 10) : "";
}

function isoToUtc(d: string): number {
  return Date.UTC(Number(d.substring(0, 4)), Number(d.substring(5, 7)) - 1, Number(d.substring(8, 10)));
}

function addDaysIso(d: string, n: number): string {
  return new Date(isoToUtc(d) + n * 86400000).toISOString().substring(0, 10);
}

function daysBetween(a: string, b: string): number { return Math.round((isoToUtc(b) - isoToUtc(a)) / 86400000); }

// Truncated (not rounded) so that e.g. 3.996 – which is below 4.00 – is never shown as "4,00".
function round2(x: number): number { return Math.floor(x * 100 + 1e-9) / 100; }

function dkNum2(x: number): string { return round2(x).toFixed(2).replace(".", ","); }

function dkDate(d: string): string { return d ? d.substring(8, 10) + "/" + d.substring(5, 7) + "/" + d.substring(0, 4) : ""; }

function mailEsc(s: string): string {
  return (s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
