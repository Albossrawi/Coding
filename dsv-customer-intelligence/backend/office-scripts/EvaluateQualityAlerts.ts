/**
 * Office Script: EvaluateQualityAlerts
 *
 * Alert engine for the daily Power Automate flow "DSV Quality Alerts" (docs/QUALITY_ALERT_FLOW_GUIDE.md).
 * The flow passes SharePoint's Get items output as JSON: 60 days of Delivery Statistics (30-day window + the 30 days
 * before it, for the trend), the settings, the couriers, the alert state (one JSON text) and – through a Select
 * that keeps only non-personal columns – the individual ratings of the window from Master Deliveries. The flow
 * sends the e-mails in `mails` (one per courier, to the courier with DSV in CC) and, when `changeCount` > 0, saves
 * `newStateJson` back. The workbook the script runs against is not read or written.
 *
 * Rules (same quality rule as the app):
 *  - Window: the 30 whole days before `today` (windowStart <= date < today, Danish dates).
 *  - Per courier code (trimmed, lower case): rated = sum RatedResponses, sum = sum RatingSum.
 *    Below  = rated >= qualityMinReplies and sum / rated < qualityThreshold (strictly below).
 *    Healthy = rated >= qualityMinReplies and average >= threshold.
 *    Fewer ratings than the minimum = no signal: the state is left unchanged.
 *  - Transitions (an "e-mail" means the courier gets an e-mail today):
 *    New       OK/no history -> below.           State Alert, e-mail.
 *    Relapse   recovered earlier -> below again.  State Alert, RelapseCount + 1. E-mail only if the last
 *              e-mailed warning is at least 30 days old; otherwise recorded silently (repeat suppression).
 *    Reminder  still below and the last e-mailed warning is at least 30 days old. E-mail.
 *    Recovery  Alert -> healthy.                  State OK. E-mail only if the last e-mail to this courier
 *              was a warning (so a courier flapping around the threshold does not get daily e-mails).
 *  - Worst ratings: up to MAX_RATINGS valid ratings below the threshold from the window (lowest first, newest
 *    first on ties). Valid = SurveyStatus Received on a Done/Delivered stop, 1 <= rating <= 5 (same as the app).
 *  - The e-mail goes to the courier (Courier Companies.AlertEmail) with `ccRecipients` (DSV) in CC. A courier
 *    without an address gets no direct mail: the mail goes to `ccRecipients` with a note to forward it.
 *    `testRecipient` (if set) receives every mail instead, with a TEST banner naming the real recipients.
 *  - Incomplete data is refused: if a read returned as many rows as the pagination limit the result may be
 *    truncated; the script then returns ok=false and the flow sends nothing and changes nothing.
 *  - Personal data: the e-mail contains date, route, stop number, shipment number and rating per delivery – data
 *    the courier already has for its own deliveries. Recipient names, addresses, phone numbers and the
 *    recipients' comments/SMS texts are NOT read by the flow and never put in the e-mail.
 *
 * Tested by backend/office-scripts/test_alerts.js (node).
 */

/** Delivery Statistics row after normalisation. r1..r5 = rating bins (1 <1.5, 2 <2.5, 3 <3.5, 4 <4.5, 5 >=4.5). */
interface AlertStatRow {
  d: string; cc: string; dep: string; rt: string; rated: number; rsum: number;
  r1: number; r2: number; r3: number; r4: number; r5: number;
}

/** A raw SharePoint item (Get items → value[]): any column, read by name. */
interface SpItem { [column: string]: string | number | boolean | null | SpChoice | undefined; }
interface SpChoice { Value: string; }

/** Compact Master Deliveries row with a rating (no recipient data). */
interface AlertRatingRow { d: string; cc: string; dep: string; rt: string; stop: number | null; ship: string; st: string; ss: string; r: number | null; }

/** One courier in the saved state (DSV Quality Alerts → StateJson). Dates as yyyy-mm-dd or "". */
interface AlertState {
  code: string; name: string; state: string; since: string; lastAlert: string; lastNotice: string;
  recovered: string; relapses: number; event: string; eventDate: string; average: number; rated: number;
}

/**
 * One recorded event (the app shows the log under Vognmænd). mail: "Vognmand" (sent to the courier), "DSV" (no
 * courier address – sent to DSV), "Test" (test mode – sent to the test recipient only) or "" (recorded, no e-mail).
 */
interface AlertEvent { date: string; code: string; name: string; event: string; average: number; rated: number; mail: string; }

/** Saved state: StateJson = { couriers, log } (log newest first). A bare array (first version) is read as couriers. */
interface AlertStore { couriers: AlertState[]; log: AlertEvent[]; }

interface AlertCourier { code: string; name: string; email: string; }
interface AlertSettings { qualityMinReplies: number; qualityThreshold: number; }

/** One state change made today (also merged into newStateJson). */
interface AlertChange {
  code: string; name: string; state: string; since: string; lastAlert: string; lastNotice: string;
  recovered: string; relapses: number; event: string; eventDate: string; average: number; rated: number;
  notify: boolean;
}

interface AlertRoute { route: string; depot: string; rated: number; average: number; low: number; }
interface AlertRating { date: string; route: string; depot: string; stop: string; shipment: string; rating: number; }

interface AlertNotice {
  kind: string; code: string; name: string; email: string; average: number; rated: number; since: string; relapses: number;
  prevAverage: number; prevRated: number; dist: number[]; low: number; routes: AlertRoute[]; routeCount: number;
  depots: string; worst: AlertRating[]; worstTotal: number; actions: string[];
}

interface AlertMail { code: string; to: string; cc: string; subject: string; html: string; }

interface AlertResult {
  ok: boolean; error: string; changes: AlertChange[]; changeCount: number; notices: AlertNotice[]; noticeCount: number;
  mails: AlertMail[]; mailCount: number; newStateJson: string; summary: string;
}

function main(
  workbook: ExcelScript.Workbook,
  statsJson: string,
  statCount: number,
  ratingsJson: string,
  ratingCount: number,
  pageLimit: number,
  stateJson: string,
  couriersJson: string,
  settingsJson: string,
  today: string,
  ccRecipients: string,
  testRecipient: string
): AlertResult {
  return evaluateAlerts(statsJson, statCount, ratingsJson, ratingCount, pageLimit, stateJson, couriersJson, settingsJson,
                        today, ccRecipients, testRecipient);
}

const REPEAT_DAYS = 30;
const WINDOW_DAYS = 30;
const MAX_ROUTES = 5;
const MAX_RATINGS = 10;
const MAX_LOG = 300;              // events kept in the log (StateJson must stay well below 63,999 characters)

/** Signature at the bottom of every e-mail. */
const SIGNATURE = "Med venlig hilsen<br>DSV Last Mile – drift";

/**
 * Texts per event, written to the courier. DSV can change them here (then paste the script into Excel again).
 * {name} courier name, {avg} 30-day average, {n} ratings, {thr} threshold, {min} minimum ratings,
 * {since} date the courier fell below, {relapses} relapse number. Route hints are added automatically.
 */
const TEXTS: { [kind: string]: { subject: string; title: string; intro: string; actions: string[] } } = {
  New: {
    subject: "DSV kvalitetsadvarsel – {name}",
    title: "Kvalitetsadvarsel",
    intro: "Jeres gennemsnitlige kundevurdering på leveringer for DSV de seneste 30 dage er {avg} ud af 5 ({n} vurderinger). " +
      "Det er under DSV's krav på {thr}. Vi beder jer gennemgå vurderingerne nedenfor sammen med de berørte chauffører.",
    actions: [
      "Gennemgå de laveste vurderinger ovenfor med chaufførerne på de nævnte ruter og datoer.",
      "Find årsagen, fx levering uden for tidsvinduet, håndtering af godset eller manglende kontakt med modtageren før levering.",
      "Svar på denne e-mail (svar til alle) med, hvad I gør for at forbedre kvaliteten.",
    ],
  },
  Reminder: {
    subject: "DSV påmindelse – kvaliteten er stadig under kravet – {name}",
    title: "Påmindelse – stadig under kravet",
    intro: "Jeres gennemsnit har været under DSV's krav på {thr} siden {since}. De seneste 30 dage er det {avg} ud af 5 " +
      "({n} vurderinger). Vi beder jer om en skriftlig handlingsplan.",
    actions: [
      "Send en handlingsplan med ansvarlig person og frist – svar på denne e-mail (svar til alle).",
      "Gennemgå, om de tiltag, I har sat i gang, virker, og om de lave vurderinger kommer fra de samme ruter som før.",
      "DSV kontakter jer for at aftale et opfølgningsmøde.",
    ],
  },
  Relapse: {
    subject: "DSV kvalitetsadvarsel – gennemsnittet er igen under kravet – {name}",
    title: "Kvalitetsadvarsel – igen under kravet",
    intro: "Jeres gennemsnit var kommet over DSV's krav, men er nu igen under {thr}: {avg} ud af 5 de seneste 30 dage " +
      "({n} vurderinger).",
    actions: [
      "Gennemgå de laveste vurderinger ovenfor med chaufførerne på de nævnte ruter og datoer.",
      "Se på, hvad der har ændret sig siden sidst, fx nye chauffører, nye ruter eller flere stop pr. rute.",
      "Svar på denne e-mail (svar til alle) med, hvad I gør.",
    ],
  },
  Recovery: {
    subject: "DSV: kvaliteten er tilbage over kravet – tak, {name}",
    title: "Tilbage over kravet",
    intro: "Jeres gennemsnit de seneste 30 dage er nu {avg} ud af 5 ({n} vurderinger) og dermed på eller over DSV's krav " +
      "på {thr}. Tak for indsatsen – advarslen er lukket.",
    actions: [
      "Ingen handling nødvendig. Fortsæt det gode arbejde, og del gerne resultatet med chaufførerne.",
    ],
  },
};

interface Acc { rated: number; rsum: number; dist: number[]; }

function alertFail(msg: string): AlertResult {
  return { ok: false, error: msg, changes: [], changeCount: 0, notices: [], noticeCount: 0, mails: [], mailCount: 0, newStateJson: "", summary: msg };
}

function evaluateAlerts(
  statsJson: string, statCount: number, ratingsJson: string, ratingCount: number, pageLimit: number, stateJson: string,
  couriersJson: string, settingsJson: string, today: string, ccRecipients: string, testRecipient: string
): AlertResult {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(today || "")) { return alertFail("today skal være en dato (yyyy-MM-dd)."); }
  if (pageLimit > 0 && (statCount >= pageLimit || ratingCount >= pageLimit)) {
    return alertFail("En læsning ramte grænsen på " + pageLimit + " rækker, så data kan være ufuldstændige. Intet er sendt eller ændret.");
  }
  const cc = cleanAddresses(ccRecipients);
  const test = cleanAddresses(testRecipient);
  if (!cc) { return alertFail("ccRecipients (DSV-modtagere) skal udfyldes."); }
  let rows: AlertStatRow[] = [];
  let ratings: AlertRatingRow[] = [];
  let states: AlertState[] = [];
  try { rows = (JSON.parse(statsJson || "[]") as SpItem[]).map(statRow); } catch (e) { return alertFail("Statistikken kunne ikke læses (statsJson)."); }
  try { ratings = JSON.parse(ratingsJson || "[]") as AlertRatingRow[]; } catch (e) { return alertFail("Vurderingerne kunne ikke læses (ratingsJson)."); }
  let log: AlertEvent[] = [];
  try {
    const st = (stateJson || "").trim();
    const parsed = (st ? JSON.parse(st) : []) as AlertStore | AlertState[];
    if (Array.isArray(parsed)) { states = parsed; }
    else if (parsed && Array.isArray(parsed.couriers)) {
      states = parsed.couriers;
      log = Array.isArray(parsed.log) ? parsed.log : [];
    } else { return alertFail("StateJson i DSV Quality Alerts har et ukendt format. Sæt den til [] for at starte forfra."); }
  } catch (e) { return alertFail("StateJson i DSV Quality Alerts kunne ikke læses. Sæt den til [] for at starte forfra."); }
  let couriers: AlertCourier[] = [];
  try {
    couriers = (JSON.parse(couriersJson || "[]") as SpItem[]).map((x) => ({
      code: txt(x.CourierCode !== undefined ? x.CourierCode : x.code), name: txt(x.Title !== undefined ? x.Title : x.name),
      email: txt(x.AlertEmail !== undefined ? x.AlertEmail : x.email),
    }));
  } catch (e) { couriers = []; }
  const settings: AlertSettings = { qualityMinReplies: 6, qualityThreshold: 4 };
  try {
    const parsed = JSON.parse(settingsJson || "{}") as SpItem | SpItem[];
    const g: SpItem = Array.isArray(parsed) ? (parsed[0] || {}) : parsed;
    const minR = Number(g.QualityMinReplies !== undefined ? g.QualityMinReplies : g.qualityMinReplies);
    const thr = Number(g.QualityThreshold !== undefined ? g.QualityThreshold : g.qualityThreshold);
    if (minR > 0) { settings.qualityMinReplies = minR; }
    if (thr > 0) { settings.qualityThreshold = thr; }
  } catch (e) { /* defaults */ }

  const norm = (c: string): string => (c || "").trim().toLowerCase();
  const courierOf = (code: string): AlertCourier => {
    for (const x of couriers) {
      if (norm(x.code) === code) { return { code: code, name: (x.name || "").trim() || code, email: cleanAddresses(x.email) }; }
    }
    return { code: code, name: "Ukendt vognmand (" + code + ")", email: "" };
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

  // ---- individual valid ratings below the threshold, per courier --------------------------------------
  const lowRatings: { [code: string]: AlertRating[] } = {};
  for (const x of ratings) {
    const code = norm(x.cc);
    const d = cphDate(x.d);
    const r = typeof x.r === "number" ? x.r : Number(x.r);
    const done = ["Done", "Delivered"].indexOf((x.st || "").trim()) >= 0;
    if (!code || !d || d < windowStart || d >= today || !done || (x.ss || "").trim() !== "Received") { continue; }
    if (x.r === null || !isFinite(r) || r < 1 || r > 5 || r >= settings.qualityThreshold) { continue; }
    if (!lowRatings[code]) { lowRatings[code] = []; }
    lowRatings[code].push({
      date: d, route: routeLabel(x.rt), depot: (x.dep || "").trim(), stop: x.stop === null || x.stop === undefined ? "" : String(x.stop),
      shipment: (x.ship || "").trim(), rating: r,
    });
  }

  // ---- current state per courier (first item wins if the list has duplicates) -----------------------
  const byCode: { [code: string]: AlertState } = {};
  for (const s of states) {
    const code = norm(s.code);
    if (code && !byCode[code]) {
      byCode[code] = {
        code: code, name: txt(s.name), state: txt(s.state) === "Alert" ? "Alert" : "OK",
        since: dateOnly(s.since), lastAlert: dateOnly(s.lastAlert), lastNotice: txt(s.lastNotice),
        recovered: dateOnly(s.recovered), relapses: Number(s.relapses) || 0, event: txt(s.event),
        eventDate: dateOnly(s.eventDate), average: Number(s.average) || 0, rated: Number(s.rated) || 0,
      };
    }
  }

  const codes = Object.keys(cur).concat(Object.keys(byCode).filter((c) => !cur[c])).sort();
  const changes: AlertChange[] = [];
  const notices: AlertNotice[] = [];
  const newEvents: AlertEvent[] = [];
  for (const code of codes) {
    const a = cur[code];
    if (!a || a.rated < settings.qualityMinReplies) { continue; }          // no signal -> unchanged
    const avg = a.rsum / a.rated;
    const below = avg < settings.qualityThreshold;
    const p = byCode[code];
    const courier = courierOf(code);
    const base: AlertChange = {
      code: code, name: courier.name, state: p ? p.state : "OK", since: p ? p.since : "",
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
    newEvents.push({
      date: today, code: code, name: base.name, event: base.event, average: base.average, rated: base.rated,
      mail: !base.notify ? "" : test ? "Test" : courier.email ? "Vognmand" : "DSV",
    });
    byCode[code] = {
      code: code, name: base.name, state: base.state, since: base.since, lastAlert: base.lastAlert, lastNotice: base.lastNotice,
      recovered: base.recovered, relapses: base.relapses, event: base.event, eventDate: base.eventDate,
      average: base.average, rated: base.rated,
    };
    if (base.notify) {
      notices.push(buildNotice(base, courier.email, a, prev[code], routes[code], routeDepots[code], lowRatings[code] || [], settings));
    }
  }

  const order = ["New", "Relapse", "Reminder", "Recovery"];
  notices.sort((x, y) => order.indexOf(x.kind) - order.indexOf(y.kind) || x.average - y.average || (x.code < y.code ? -1 : 1));
  const mails: AlertMail[] = notices.map((n) => courierMail(n, settings, windowStart, today, cc, test));
  const count = (k: string): number => notices.filter((n) => n.kind === k).length;
  return {
    ok: true, error: "", changes: changes, changeCount: changes.length, notices: notices, noticeCount: notices.length,
    mails: mails, mailCount: mails.length,
    newStateJson: JSON.stringify({
      couriers: Object.keys(byCode).sort().map((k) => byCode[k]),
      log: newEvents.concat(log).slice(0, MAX_LOG),
    }),
    summary: changes.length + " ændring(er), " + mails.length + " e-mail(s) (ny " + count("New") + ", tilbagefald " +
      count("Relapse") + ", påmindelse " + count("Reminder") + ", genoprettet " + count("Recovery") + ")" +
      (notices.some((n) => !n.email) ? "; uden e-mail-adresse: " + notices.filter((n) => !n.email).map((n) => n.code).join(", ") : "") +
      (test ? "; TESTTILSTAND – alt sendt til " + test : ""),
  };
}

function buildNotice(c: AlertChange, email: string, a: Acc, p: Acc | undefined, rts: { [r: string]: Acc },
                     deps: { [r: string]: string[] }, low: AlertRating[], s: AlertSettings): AlertNotice {
  const list: AlertRoute[] = Object.keys(rts).map((k) => ({
    route: k, depot: deps[k].join(", "), rated: rts[k].rated, average: round2(rts[k].rsum / rts[k].rated),
    low: rts[k].dist[0] + rts[k].dist[1],
  }));
  list.sort((x, y) => x.average - y.average || y.low - x.low || y.rated - x.rated || (x.route < y.route ? -1 : 1));
  const lowCount = a.dist[0] + a.dist[1];
  const allDeps: string[] = [];
  for (const k of Object.keys(deps)) { for (const d of deps[k]) { if (allDeps.indexOf(d) < 0) { allDeps.push(d); } } }
  allDeps.sort();
  const t = TEXTS[c.event];
  const actions = t.actions.map((x) => fillText(x, c, s));
  if (c.event !== "Recovery" && lowCount > 0) {
    const withLow = list.filter((r) => r.low > 0).sort((x, y) => y.low - x.low || x.average - y.average);
    const top = withLow[0];
    if (top.low >= 2 && top.low * 2 >= lowCount) {
      actions.splice(1, 0, top.route + " står for " + top.low + " af " + lowCount +
        " lave vurderinger (1–2) – start med chaufføren og leveringerne på denne rute.");
    } else if (withLow.length >= 3) {
      actions.splice(1, 0, "De lave vurderinger er spredt over " + withLow.length +
        " ruter – det peger på noget generelt, fx instruktion af chaufførerne, snarere end én rute.");
    }
  }
  low.sort((x, y) => x.rating - y.rating || (x.date < y.date ? 1 : x.date > y.date ? -1 : 0) || (x.route < y.route ? -1 : 1));
  return {
    kind: c.event, code: c.code, name: c.name, email: email, average: c.average, rated: a.rated, since: c.since,
    relapses: c.relapses, prevAverage: p && p.rated > 0 ? round2(p.rsum / p.rated) : -1, prevRated: p ? p.rated : 0,
    dist: a.dist.slice(), low: lowCount, routes: list.slice(0, MAX_ROUTES), routeCount: list.length, depots: allDeps.join(", "),
    worst: c.event === "Recovery" ? [] : low.slice(0, MAX_RATINGS), worstTotal: c.event === "Recovery" ? 0 : low.length,
    actions: actions,
  };
}

function fillText(t: string, c: AlertChange, s: AlertSettings): string {
  return t.replace(/\{name\}/g, c.name).replace(/\{avg\}/g, dkNum2(c.average)).replace(/\{n\}/g, String(c.rated))
    .replace(/\{thr\}/g, dkNum2(s.qualityThreshold)).replace(/\{min\}/g, String(s.qualityMinReplies))
    .replace(/\{since\}/g, dkDate(c.since)).replace(/\{relapses\}/g, String(c.relapses));
}

// ---- e-mail to one courier (inline styles and tables only: Outlook ignores <style> blocks and flexbox) -----

function courierMail(n: AlertNotice, s: AlertSettings, windowStart: string, today: string, cc: string, test: string): AlertMail {
  const ch: AlertChange = {
    code: n.code, name: n.name, state: "", since: n.since, lastAlert: "", lastNotice: "", recovered: "",
    relapses: n.relapses, event: n.kind, eventDate: today, average: n.average, rated: n.rated, notify: true,
  };
  const t = TEXTS[n.kind];
  const color = n.kind === "Recovery" ? "#067647" : n.kind === "Reminder" ? "#B54708" : "#B42318";
  const soft = n.kind === "Recovery" ? "#ECFDF3" : n.kind === "Reminder" ? "#FFFAEB" : "#FEF3F2";
  const F = "font-family:Segoe UI,Arial,sans-serif;";
  const td = "padding:5px 8px;border-bottom:1px solid #E4E7EC;font-size:13px;" + F;
  const th = "padding:5px 8px;border-bottom:1px solid #98A2B3;font-size:11px;text-align:left;color:#475467;font-weight:600;" + F;
  const muted = "font-size:12px;color:#475467;" + F;
  const h = (x: string): string => "<p style=\"font-size:14px;font-weight:600;margin:18px 0 6px;" + F + "\">" + x + "</p>";
  const thr = s.qualityThreshold;

  const to = n.email || cc;
  const realCc = n.email ? cc : "";
  let banner = "";
  if (test) {
    banner += "<div style=\"background:#FFFAEB;border:1px solid #FEC84B;padding:8px 12px;margin-bottom:12px;font-size:12px;" + F + "\">" +
      "<b>TEST</b> – denne e-mail ville være sendt til: " + mailEsc(to) + (realCc ? " · CC: " + mailEsc(realCc) : "") + "</div>";
  }
  if (!n.email) {
    banner += "<div style=\"background:#FEF3F2;border:1px solid #FDA29B;padding:8px 12px;margin-bottom:12px;font-size:12px;" + F + "\">" +
      "<b>Til DSV:</b> " + mailEsc(n.name) + " (" + mailEsc(n.code) + ") har ingen e-mail-adresse i listen Courier Companies " +
      "(kolonnen AlertEmail). Videresend denne e-mail til vognmanden, og tilføj adressen.</div>";
  }

  let trend = "Ingen vurderinger i de 30 dage før.";
  if (n.prevAverage >= 0) {
    const diff = round2(Math.abs(n.average - n.prevAverage) + 1e-9);
    trend = "De 30 dage før: " + dkNum2(n.prevAverage) + " (" + n.prevRated + " vurderinger)" +
      (diff === 0 ? " – uændret." : " – " + (n.average < n.prevAverage ? "▼ faldet " : "▲ steget ") + dkNum2(diff) + ".");
  }
  const lowPct = n.rated > 0 ? Math.round(100 * n.low / n.rated) : 0;
  const bar = ["#D92D20", "#F97066", "#FDB022", "#47CD89", "#079455"];
  let dist = "";
  for (let i = 0; i < 5; i++) {
    dist += "<td style=\"padding:0 2px;text-align:center;" + F + "\"><div style=\"background:" + bar[i] + ";color:" +
      (i === 2 ? "#101828" : "#FFFFFF") + ";border-radius:3px;padding:3px 0;font-size:12px;font-weight:600;\">" + n.dist[i] +
      "</div><div style=\"font-size:11px;color:#475467;padding-top:2px;\">" + (i + 1) + " ★</div></td>";
  }
  const kpi = (label: string, value: string, unit: string, col: string): string =>
    "<td style=\"width:33%;vertical-align:top;padding:0;" + F + "\"><div style=\"font-size:11px;color:#475467;\">" + label + "</div>" +
    "<span style=\"font-size:22px;font-weight:600;color:" + col + ";\">" + value + "</span>" +
    "<span style=\"font-size:12px;color:#475467;\">" + unit + "</span></td>";

  let worst = "";
  if (n.worst.length > 0) {
    worst = h("De " + (n.worst.length === 1 ? "laveste vurdering" : n.worst.length + " laveste vurderinger") + " (under " + dkNum2(thr) + ")") +
      "<table style=\"border-collapse:collapse;width:100%;\"><tr><th style=\"" + th + "\">Dato</th><th style=\"" + th + "\">Rute</th>" +
      "<th style=\"" + th + "text-align:right;\">Stop</th><th style=\"" + th + "\">Forsendelse</th><th style=\"" + th + "\">Depot</th>" +
      "<th style=\"" + th + "text-align:right;\">Vurdering</th></tr>" +
      n.worst.map((w) => "<tr><td style=\"" + td + "white-space:nowrap;\">" + dkDate(w.date) + "</td><td style=\"" + td + "\">" + mailEsc(w.route) +
        "</td><td style=\"" + td + "text-align:right;\">" + mailEsc(w.stop || "–") + "</td><td style=\"" + td + "\">" + mailEsc(w.shipment || "–") +
        "</td><td style=\"" + td + "\">" + mailEsc(w.depot || "–") + "</td><td style=\"" + td + "text-align:right;font-weight:600;color:" +
        (w.rating < 2.5 ? "#B42318" : "#B54708") + ";\">" + dkNum1(w.rating) + "</td></tr>").join("") + "</table>" +
      (n.worstTotal > n.worst.length
        ? "<p style=\"" + muted + "margin:4px 0 0;\">+ " + (n.worstTotal - n.worst.length) + " vurderinger mere under " + dkNum2(thr) + " i perioden.</p>" : "");
  }

  let routeRows = "";
  for (const r of n.routes) {
    routeRows += "<tr><td style=\"" + td + "\">" + mailEsc(r.route) + "</td><td style=\"" + td + "\">" + mailEsc(r.depot || "–") +
      "</td><td style=\"" + td + "text-align:right;\">" + r.rated + "</td><td style=\"" + td + "text-align:right;" +
      (r.average < thr ? "color:#B42318;font-weight:600;" : "") + "\">" + dkNum2(r.average) + "</td><td style=\"" + td + "text-align:right;\">" +
      (r.low > 0 ? String(r.low) : "–") + "</td></tr>";
  }
  const routes = n.routes.length === 0 ? "" :
    h("Ruter med lavest gennemsnit") +
    "<table style=\"border-collapse:collapse;width:100%;\"><tr><th style=\"" + th + "\">Rute</th><th style=\"" + th + "\">Depot</th>" +
    "<th style=\"" + th + "text-align:right;\">Vurderinger</th><th style=\"" + th + "text-align:right;\">Gennemsnit</th>" +
    "<th style=\"" + th + "text-align:right;\">Lave (1–2)</th></tr>" + routeRows + "</table>" +
    (n.routeCount > n.routes.length ? "<p style=\"" + muted + "margin:4px 0 0;\">+ " + (n.routeCount - n.routes.length) + " ruter mere med vurderinger.</p>" : "") +
    (n.routes.some((r) => r.rated < 3) ? "<p style=\"font-size:11px;color:#667085;margin:4px 0 0;" + F + "\">Ruter med 1–2 vurderinger er kun et pejlemærke.</p>" : "");

  const html = "<div style=\"" + F + "color:#101828;max-width:680px;\">" + banner +
    "<table style=\"border-collapse:collapse;width:100%;\"><tr><td style=\"background:#002664;padding:14px 18px;\">" +
    "<span style=\"color:#FFFFFF;font-size:18px;font-weight:600;" + F + "\">DSV kundevurderinger – " + mailEsc(n.name) + "</span><br>" +
    "<span style=\"color:#C7D2E5;font-size:13px;" + F + "\">Periode " + dkDate(windowStart) + " – " + dkDate(addDaysIso(today, -1)) +
    " (30 dage)</span></td></tr>" +
    "<tr><td style=\"background:" + soft + ";border-left:4px solid " + color + ";padding:10px 18px;font-size:14px;font-weight:600;color:" + color + ";" + F + "\">" +
    mailEsc(t.title) + "</td></tr></table>" +
    "<p style=\"font-size:14px;margin:16px 0 6px;" + F + "\">Kære " + mailEsc(n.name) + "</p>" +
    "<p style=\"font-size:14px;margin:0 0 14px;line-height:1.45;" + F + "\">" + mailEsc(fillText(t.intro, ch, s)) + "</p>" +
    "<table style=\"border-collapse:collapse;width:100%;\"><tr>" +
    kpi("Gennemsnit 30 dage", dkNum2(n.average), " / 5", n.average < thr ? "#B42318" : "#067647") +
    kpi("Gyldige vurderinger", String(n.rated), "", "#101828") +
    kpi("Lave vurderinger (1–2)", String(n.low), " (" + lowPct + " %)", "#101828") +
    "</tr></table>" +
    "<p style=\"" + muted + "margin:6px 0 10px;\">" + mailEsc(trend) + " DSV's krav: gennemsnit på mindst " + dkNum2(thr) +
    " (vurderes ved mindst " + s.qualityMinReplies + " vurderinger).</p>" +
    "<table style=\"border-collapse:collapse;width:300px;max-width:100%;\"><tr>" + dist + "</tr></table>" +
    worst + routes +
    h(n.kind === "Recovery" ? "Næste skridt" : "Hvad beder vi jer om?") +
    "<ol style=\"margin:0 0 12px 20px;padding:0;font-size:14px;line-height:1.45;" + F + "\">" +
    n.actions.map((a) => "<li style=\"margin:0 0 4px;\">" + mailEsc(a) + "</li>").join("") + "</ol>" +
    "<p style=\"font-size:14px;margin:16px 0 0;" + F + "\">" + SIGNATURE + "</p>" +
    "<p style=\"font-size:11px;color:#667085;margin-top:22px;" + F + "\">Sendt automatisk af DSV. Vurderingerne kommer fra modtagernes " +
    "svar på DSV's SMS efter levering. Tallene er foreløbige og kan ændre sig, når vurderinger gennemgås. " +
    (n.kind === "Recovery" ? "" : "Er gennemsnittet stadig under kravet, sender vi en påmindelse tidligst om 30 dage.") + "</p></div>";

  return {
    code: n.code, to: test || to, cc: test ? "" : realCc,
    subject: (test ? "[TEST] " : "") + fillText(t.subject, ch, s), html: html,
  };
}

// ---- helpers -------------------------------------------------------------------------------------------

/** "a@x.dk, b@x.dk;;" -> "a@x.dk;b@x.dk" (only entries that look like e-mail addresses). */
function cleanAddresses(v: string): string {
  return (v || "").split(/[;,\s]+/).map((x) => x.trim()).filter((x) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(x)).join(";");
}

/** Route name without the date suffix ("Skanikast7 - 02-12" -> "Skanikast7"); a bare number gets "Rute ". */
function routeLabel(rt: string): string {
  const v0 = (rt || "").trim();
  const i = v0.indexOf(" - ");
  const v = (i > 0 ? v0.substring(0, i) : v0).trim();
  if (!v || v === "Ukendt") { return "Ukendt rute"; }
  return /^\d+$/.test(v) ? "Rute " + v : v;
}

/** Raw Delivery Statistics item (or an already compact row) → AlertStatRow. */
function statRow(x: SpItem): AlertStatRow {
  const g = (raw: string, compact: string): string | number | boolean | null | SpChoice | undefined =>
    x[raw] !== undefined ? x[raw] : x[compact];
  return {
    d: cphDate(g("StatisticsDate", "d")), cc: txt(g("CourierCompany", "cc")), dep: txt(g("Depot", "dep")),
    rt: txt(g("RouteNumber", "rt")), rated: Number(g("RatedResponses", "rated")) || 0, rsum: Number(g("RatingSum", "rsum")) || 0,
    r1: Number(g("Rating1", "r1")) || 0, r2: Number(g("Rating2", "r2")) || 0, r3: Number(g("Rating3", "r3")) || 0,
    r4: Number(g("Rating4", "r4")) || 0, r5: Number(g("Rating5", "r5")) || 0,
  };
}

/** Text of a SharePoint value: plain text, number or a Choice ({ Value }). */
function txt(v: string | number | boolean | null | SpChoice | undefined): string {
  if (v === null || v === undefined) { return ""; }
  if (typeof v === "object") { return ((v as SpChoice).Value || "").toString().trim(); }
  return v.toString().trim();
}

/**
 * Danish calendar date of a SharePoint date value. "2026-11-10" stays as is; a UTC timestamp such as
 * "2026-11-09T23:00:00Z" (a date-only column on a Danish site) becomes 2026-11-10 (CET/CEST rules).
 */
function cphDate(v: string | number | boolean | null | SpChoice | undefined): string {
  const s = txt(v);
  if (!/^\d{4}-\d{2}-\d{2}/.test(s)) { return ""; }
  if (!/T\d{2}:\d{2}/.test(s) || !/(Z|[+-]\d{2}:?\d{2})$/.test(s)) { return s.substring(0, 10); }
  const t = Date.parse(s);
  if (isNaN(t)) { return s.substring(0, 10); }
  const y = new Date(t).getUTCFullYear();
  const lastSunday = (month: number): number => {           // 01:00 UTC on the last Sunday of the month
    const d = new Date(Date.UTC(y, month + 1, 0, 1));
    return d.getTime() - d.getUTCDay() * 86400000;
  };
  const summer = t >= lastSunday(2) && t < lastSunday(9);
  return new Date(t + (summer ? 2 : 1) * 3600000).toISOString().substring(0, 10);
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

/** Single rating: 2 -> "2", 2.5 -> "2,5", 3.25 -> "3,25". */
function dkNum1(x: number): string { return String(Math.round(x * 100) / 100).replace(".", ","); }

function dkDate(d: string): string { return d ? d.substring(8, 10) + "/" + d.substring(5, 7) + "/" + d.substring(0, 4) : ""; }

function mailEsc(s: string): string {
  return (s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
