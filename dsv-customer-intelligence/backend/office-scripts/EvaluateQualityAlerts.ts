/**
 * Office Script: EvaluateQualityAlerts
 *
 * Alert engine for the daily Power Automate flow "DSV Quality Alerts" (docs/QUALITY_ALERT_FLOW_GUIDE.md).
 * The flow reads the last 60 days of Delivery Statistics (30-day window + the 30 days before it, for the trend)
 * and the alert state list, passes them here as JSON, writes back the state changes this script returns and sends
 * ONE summary e-mail when `notices` is non-empty. The workbook the script runs against is not read or written.
 *
 * Rules (same quality rule as the app):
 *  - Window: the 30 whole days before `today` (windowStart <= date < today, Danish dates).
 *    The 30 days before the window are used only for the trend shown in the e-mail.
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
 *  - No personal data: only courier companies, routes, depots, averages and counts. Survey comments (SMS texts)
 *    are never put in the e-mail; the reader opens them in the app.
 *
 * Tested by backend/office-scripts/test_alerts.js (node).
 */

/** Compact Delivery Statistics row. r1..r5 = rating bins (1 <1.5, 2 <2.5, 3 <3.5, 4 <4.5, 5 >=4.5). */
interface AlertStatRow {
  d: string; cc: string; dep: string; rt: string; rated: number; rsum: number;
  r1: number; r2: number; r3: number; r4: number; r5: number;
}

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

interface AlertRoute { route: string; depot: string; rated: number; average: number; low: number; }

interface AlertNotice {
  kind: string; code: string; name: string; average: number; rated: number; since: string; relapses: number;
  prevAverage: number; prevRated: number; dist: number[]; low: number; routes: AlertRoute[]; routeCount: number;
  depots: string; actions: string[];
}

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
const MAX_ROUTES = 5;

/**
 * Recommended actions per event. DSV can change these texts here (then paste the script into Excel again).
 * {name} = courier name, {relapses} = relapse number. Data-based hints about routes are added automatically.
 */
const ACTIONS: { [kind: string]: string[] } = {
  New: [
    "Kontakt {name} og gennemgå resultatet sammen – start med ruterne i tabellen.",
    "Læs kommentarerne til de lave vurderinger i appen (knappen Åbn i appen) for at finde årsagen, fx forsinkelse, håndtering af gods eller kommunikation med modtageren.",
    "Aftal konkrete forbedringer og en opfølgningsdato. Er gennemsnittet stadig under tærsklen om 30 dage, får I en påmindelse.",
  ],
  Reminder: [
    "Der er gået 30 dage uden forbedring – indkald {name} til et opfølgningsmøde.",
    "Gennemgå, om de aftalte forbedringer er gennemført, og om de lave vurderinger kommer fra de samme ruter som sidst.",
    "Aftal en skriftlig handlingsplan med ansvarlig og frist.",
  ],
  Relapse: [
    "{name} var genoprettet, men er igen under tærsklen (tilbagefald nr. {relapses}).",
    "Tag fat i de tidligere aftaler: hvad er ændret siden sidst – nye chauffører, nye ruter eller mere travlhed?",
    "Følg tættere op end ved første advarsel, fx ugentligt i appen.",
  ],
  Recovery: [
    "Giv {name} en positiv tilbagemelding – gennemsnittet er nu på eller over tærsklen.",
    "Ingen yderligere handling. Advarslen er lukket; falder gennemsnittet igen, registreres det som tilbagefald.",
  ],
};

interface Acc { rated: number; rsum: number; dist: number[]; }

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
  const prevStart = addDaysIso(today, -2 * WINDOW_DAYS);

  // ---- aggregate per courier (window and previous window) and per courier+route (window) ------------
  const cur: { [code: string]: Acc } = {};
  const prev: { [code: string]: Acc } = {};
  const routes: { [code: string]: { [route: string]: Acc } } = {};
  const routeDepots: { [code: string]: { [route: string]: string[] } } = {};
  const add = (a: Acc, r: AlertStatRow, rated: number): void => {
    a.rated += rated; a.rsum += Number(r.rsum) || 0;
    const b = [r.r1, r.r2, r.r3, r.r4, r.r5];
    for (let i = 0; i < 5; i++) { a.dist[i] += Number(b[i]) || 0; }
  };
  const acc = (): Acc => ({ rated: 0, rsum: 0, dist: [0, 0, 0, 0, 0] });
  for (const r of rows) {
    const code = norm(r.cc);
    const d = dateOnly(r.d);
    const rated = Number(r.rated) || 0;
    if (!code || !d || rated <= 0 || d < prevStart || d >= today) { continue; }
    if (d < windowStart) {
      if (!prev[code]) { prev[code] = acc(); }
      add(prev[code], r, rated);
      continue;
    }
    if (!cur[code]) { cur[code] = acc(); routes[code] = {}; routeDepots[code] = {}; }
    add(cur[code], r, rated);
    const rk = routeLabel(r.rt);
    if (!routes[code][rk]) { routes[code][rk] = acc(); routeDepots[code][rk] = []; }
    add(routes[code][rk], r, rated);
    const dep = (r.dep || "").trim();
    if (dep && routeDepots[code][rk].indexOf(dep) < 0) { routeDepots[code][rk].push(dep); }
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

  const codes = Object.keys(cur).concat(Object.keys(byCode).filter((c) => !cur[c])).sort();
  const changes: AlertChange[] = [];
  const notices: AlertNotice[] = [];
  for (const code of codes) {
    const a = cur[code];
    if (!a || a.rated < settings.qualityMinReplies) { continue; }          // no signal -> unchanged
    const avg = a.rsum / a.rated;
    const below = avg < settings.qualityThreshold;
    const p = byCode[code];
    const name = nameOf(code);
    const base: AlertChange = {
      id: p ? p.id : 0, code: code, name: name, state: p ? p.state : "OK", since: p ? p.since : "",
      lastAlert: p ? p.lastAlert : "", lastNotice: p ? p.lastNotice : "", recovered: p ? p.recovered : "",
      relapses: p ? p.relapses : 0, event: "", eventDate: today, average: round2(avg), rated: a.rated, notify: false,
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
      notices.push(buildNotice(base, a, prev[code], routes[code], routeDepots[code]));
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
    const rec = count("Recovery");
    const warn = notices.length - rec;
    const parts: string[] = [];
    if (warn > 0) { parts.push(warn + (warn === 1 ? " vognmand under tærsklen" : " vognmænd under tærsklen")); }
    if (rec > 0) { parts.push(rec + " genoprettet"); }
    res.subject = "DSV kvalitetsadvarsler " + dkDate(today) + ": " + parts.join(", ");
    res.html = alertMail(notices, settings, windowStart, today, appUrl);
  }
  return res;
}

function buildNotice(c: AlertChange, a: Acc, p: Acc | undefined, rts: { [r: string]: Acc },
                     deps: { [r: string]: string[] }): AlertNotice {
  const list: AlertRoute[] = Object.keys(rts).map((k) => ({
    route: k, depot: deps[k].join(", "), rated: rts[k].rated, average: round2(rts[k].rsum / rts[k].rated),
    low: rts[k].dist[0] + rts[k].dist[1],
  }));
  list.sort((x, y) => x.average - y.average || y.low - x.low || y.rated - x.rated || (x.route < y.route ? -1 : 1));
  const low = a.dist[0] + a.dist[1];
  const allDeps: string[] = [];
  for (const k of Object.keys(deps)) { for (const d of deps[k]) { if (allDeps.indexOf(d) < 0) { allDeps.push(d); } } }
  allDeps.sort();
  const fill = (t: string): string => t.replace(/\{name\}/g, c.name).replace(/\{relapses\}/g, String(c.relapses));
  const actions = (ACTIONS[c.event] || []).map(fill);
  if (c.event !== "Recovery" && low > 0) {
    const withLow = list.filter((r) => r.low > 0).sort((x, y) => y.low - x.low || x.average - y.average);
    const top = withLow[0];
    if (top.low >= 2 && top.low * 2 >= low) {
      actions.splice(1, 0, top.route + " står for " + top.low + " af " + low +
        (low === 1 ? " lav vurdering (1–2)" : " lave vurderinger (1–2)") + " – start med chaufføren og leveringerne på denne rute.");
    } else if (withLow.length >= 3) {
      actions.splice(1, 0, "De lave vurderinger er spredt over " + withLow.length +
        " ruter – det peger på et generelt forhold hos vognmanden snarere end én rute eller én chauffør.");
    }
  }
  return {
    kind: c.event, code: c.code, name: c.name, average: c.average, rated: a.rated, since: c.since, relapses: c.relapses,
    prevAverage: p && p.rated > 0 ? round2(p.rsum / p.rated) : -1, prevRated: p ? p.rated : 0,
    dist: a.dist.slice(), low: low, routes: list.slice(0, MAX_ROUTES), routeCount: list.length,
    depots: allDeps.join(", "), actions: actions,
  };
}

// ---- e-mail (inline styles and tables only: Outlook ignores <style> blocks and flexbox) --------------------

function alertMail(notices: AlertNotice[], s: AlertSettings, windowStart: string, today: string, appUrl: string): string {
  const meta: { [k: string]: { title: string; short: string; color: string; soft: string } } = {
    New: { title: "Ny advarsel", short: "Ny advarsel", color: "#B42318", soft: "#FEF3F2" },
    Relapse: { title: "Tilbagefald", short: "Tilbagefald", color: "#B42318", soft: "#FEF3F2" },
    Reminder: { title: "Påmindelse – stadig under tærsklen efter 30 dage", short: "Påmindelse", color: "#B54708", soft: "#FFFAEB" },
    Recovery: { title: "Genoprettet", short: "Genoprettet", color: "#067647", soft: "#ECFDF3" },
  };
  const F = "font-family:Segoe UI,Arial,sans-serif;";
  const td = "padding:5px 8px;border-bottom:1px solid #E4E7EC;font-size:13px;" + F;
  const th = "padding:5px 8px;border-bottom:1px solid #98A2B3;font-size:11px;text-align:left;color:#475467;font-weight:600;" + F;
  const muted = "font-size:12px;color:#475467;" + F;
  const u = (appUrl || "").trim();
  const appLink = (code: string): string => /^https:\/\//i.test(u)
    ? "<a href=\"" + mailEsc(u + (u.indexOf("?") >= 0 ? "&" : "?") + "courier=" + encodeURIComponent(code)) +
      "\" style=\"display:inline-block;padding:7px 16px;background:#002664;color:#FFFFFF;text-decoration:none;border-radius:4px;font-size:13px;" +
      F + "\">Åbn i appen</a>"
    : "";
  const thr = s.qualityThreshold;

  let overview = "";
  for (const n of notices) {
    const m = meta[n.kind];
    overview += "<tr><td style=\"" + td + "color:" + m.color + ";font-weight:600;\">" + mailEsc(m.short) + "</td><td style=\"" + td + "\">" +
      mailEsc(n.name) + "</td><td style=\"" + td + "text-align:right;\">" + dkNum2(n.average) + "</td><td style=\"" + td +
      "text-align:right;\">" + n.rated + "</td></tr>";
  }
  let html = "<div style=\"" + F + "color:#101828;max-width:680px;\">" +
    "<table style=\"border-collapse:collapse;width:100%;\"><tr><td style=\"background:#002664;padding:14px 18px;\">" +
    "<span style=\"color:#FFFFFF;font-size:18px;font-weight:600;" + F + "\">Kvalitetsadvarsler for vognmænd</span><br>" +
    "<span style=\"color:#C7D2E5;font-size:13px;" + F + "\">Periode " + dkDate(windowStart) + " – " + dkDate(addDaysIso(today, -1)) +
    " (30 dage) · Regel: mindst " + s.qualityMinReplies + " gyldige vurderinger og gennemsnit under " + dkNum2(thr) + "</span></td></tr></table>" +
    "<p style=\"font-size:13px;font-weight:600;margin:16px 0 4px;" + F + "\">Overblik</p>" +
    "<table style=\"border-collapse:collapse;width:100%;\"><tr><th style=\"" + th + "\">Hændelse</th><th style=\"" + th +
    "\">Vognmand</th><th style=\"" + th + "text-align:right;\">Gennemsnit</th><th style=\"" + th + "text-align:right;\">Vurderinger</th></tr>" +
    overview + "</table>";

  for (const n of notices) {
    const m = meta[n.kind];
    let trend = "Ingen vurderinger i de 30 dage før.";
    if (n.prevAverage >= 0) {
      const diff = round2(Math.abs(n.average - n.prevAverage) + 1e-9);
      trend = "De 30 dage før: " + dkNum2(n.prevAverage) + " (" + n.prevRated + " vurderinger)" +
        (diff === 0 ? " – uændret." : " – " + (n.average < n.prevAverage ? "▼ faldet " : "▲ steget ") + dkNum2(diff) + ".");
    }
    const lowPct = n.rated > 0 ? Math.round(100 * n.low / n.rated) : 0;
    const sub = n.kind === "Reminder" ? "Under tærsklen siden " + dkDate(n.since)
      : n.kind === "Relapse" ? "Tilbagefald nr. " + n.relapses : "";
    const bar = ["#D92D20", "#F97066", "#FDB022", "#47CD89", "#079455"];
    let dist = "";
    for (let i = 0; i < 5; i++) {
      dist += "<td style=\"padding:0 2px;text-align:center;" + F + "\"><div style=\"background:" + bar[i] + ";color:" +
        (i === 2 ? "#101828" : "#FFFFFF") + ";border-radius:3px;padding:3px 0;font-size:12px;font-weight:600;\">" + n.dist[i] +
        "</div><div style=\"font-size:11px;color:#475467;padding-top:2px;\">" + (i + 1) + " ★</div></td>";
    }
    let routeRows = "";
    for (const r of n.routes) {
      const bad = r.average < thr;
      routeRows += "<tr><td style=\"" + td + "\">" + mailEsc(r.route) + "</td><td style=\"" + td + "\">" + mailEsc(r.depot || "–") +
        "</td><td style=\"" + td + "text-align:right;\">" + r.rated + "</td><td style=\"" + td + "text-align:right;" +
        (bad ? "color:#B42318;font-weight:600;" : "") + "\">" + dkNum2(r.average) + "</td><td style=\"" + td + "text-align:right;\">" +
        (r.low > 0 ? String(r.low) : "–") + "</td></tr>";
    }
    const more = n.routeCount > n.routes.length
      ? "<p style=\"" + muted + "margin:4px 0 0;\">+ " + (n.routeCount - n.routes.length) + " ruter mere med vurderinger – se dem i appen.</p>" : "";
    const fewNote = n.routes.some((r) => r.rated < 3)
      ? "<p style=\"font-size:11px;color:#667085;margin:4px 0 0;" + F + "\">Ruter med 1–2 vurderinger er kun et pejlemærke.</p>" : "";
    const kpi = (label: string, value: string, unit: string, color: string): string =>
      "<td style=\"width:33%;vertical-align:top;padding:0;" + F + "\"><div style=\"font-size:11px;color:#475467;\">" + label + "</div>" +
      "<span style=\"font-size:22px;font-weight:600;color:" + color + ";\">" + value + "</span>" +
      "<span style=\"font-size:12px;color:#475467;\">" + unit + "</span></td>";

    html += "<table style=\"border-collapse:collapse;width:100%;margin-top:22px;border:1px solid #D0D5DD;\">" +
      "<tr><td style=\"padding:12px 16px;background:" + m.soft + ";border-left:4px solid " + m.color + ";\">" +
      "<div style=\"font-size:11px;font-weight:600;color:" + m.color + ";text-transform:uppercase;letter-spacing:.5px;" + F + "\">" + mailEsc(m.title) + "</div>" +
      "<span style=\"font-size:17px;font-weight:600;" + F + "\">" + mailEsc(n.name) + "</span> " +
      "<span style=\"" + muted + "font-size:13px;\">(" + mailEsc(n.code) + (n.depots ? " · " + mailEsc(n.depots) : "") + ")</span>" +
      (sub ? "<div style=\"" + muted + "\">" + mailEsc(sub) + "</div>" : "") +
      "</td></tr><tr><td style=\"padding:12px 16px;border-left:4px solid " + m.color + ";\">" +
      "<table style=\"border-collapse:collapse;width:100%;\"><tr>" +
      kpi("Gennemsnit 30 dage", dkNum2(n.average), " / 5", n.average < thr ? "#B42318" : "#067647") +
      kpi("Gyldige vurderinger", String(n.rated), "", "#101828") +
      kpi("Lave vurderinger (1–2)", String(n.low), " (" + lowPct + " %)", "#101828") +
      "</tr></table>" +
      "<p style=\"" + muted + "margin:6px 0 10px;\">" + mailEsc(trend) + "</p>" +
      "<table style=\"border-collapse:collapse;width:300px;max-width:100%;\"><tr>" + dist + "</tr></table>" +
      (n.routes.length > 0
        ? "<p style=\"font-size:13px;font-weight:600;margin:14px 0 4px;" + F + "\">" +
          (n.kind === "Recovery" ? "Ruter (lavest først)" : "Ruter med lavest gennemsnit") + "</p>" +
          "<table style=\"border-collapse:collapse;width:100%;\"><tr><th style=\"" + th + "\">Rute</th><th style=\"" + th + "\">Depot</th>" +
          "<th style=\"" + th + "text-align:right;\">Vurderinger</th><th style=\"" + th + "text-align:right;\">Gennemsnit</th>" +
          "<th style=\"" + th + "text-align:right;\">Lave (1–2)</th></tr>" + routeRows + "</table>" + more + fewNote
        : "") +
      "<p style=\"font-size:13px;font-weight:600;margin:14px 0 4px;" + F + "\">" +
      (n.kind === "Recovery" ? "Næste skridt" : "Hvad skal du gøre?") + "</p>" +
      "<ol style=\"margin:0 0 12px 20px;padding:0;font-size:13px;" + F + "\">" +
      n.actions.map((a) => "<li style=\"margin:0 0 4px;\">" + mailEsc(a) + "</li>").join("") + "</ol>" +
      appLink(n.code) +
      "</td></tr></table>";
  }

  html += "<p style=\"font-size:11px;color:#667085;margin-top:22px;" + F + "\">Sendt automatisk af flowet \"DSV Quality Alerts\". " +
    "En vognmand, der stadig er under tærsklen, nævnes igen tidligst efter 30 dage. Tallene er foreløbige og kan ændre sig, " +
    "når vurderinger gennemgås. Modtagernes kommentarer vises kun i appen.</p></div>";
  return html;
}

// ---- helpers -------------------------------------------------------------------------------------------

/** Route name without the date suffix ("Skanikast7 - 02-12" -> "Skanikast7"); a bare number gets "Rute ". */
function routeLabel(rt: string): string {
  const v0 = (rt || "").trim();
  const i = v0.indexOf(" - ");
  const v = (i > 0 ? v0.substring(0, i) : v0).trim();
  if (!v || v === "Ukendt") { return "Ukendt rute"; }
  return /^\d+$/.test(v) ? "Rute " + v : v;
}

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
