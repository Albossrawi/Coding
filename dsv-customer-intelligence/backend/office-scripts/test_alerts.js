// Tests EvaluateQualityAlerts.ts with SYNTHETIC data and writes a sample e-mail.
//   node backend/office-scripts/test_alerts.js [outdir]
const fs = require("fs");
const path = require("path");
const ts = require("typescript");
const src = fs.readFileSync(path.join(__dirname, "EvaluateQualityAlerts.ts"), "utf8");
const js = ts.transpileModule(src, { compilerOptions: { target: ts.ScriptTarget.ES2020 } }).outputText;
const mod = {};
new Function("exports", js + "\nexports.evaluateAlerts = evaluateAlerts;")(mod);
const couriers = [{ code: "ikast", name: "Ikast Flytteforretning" }, { code: "dk", name: "D&K <Transport>" }, { code: "vt", name: "Vejen Trans" }];
const run = (rows, state, today, opt = {}) => mod.evaluateAlerts(JSON.stringify(rows), opt.count ?? rows.length, opt.limit ?? 5000,
  JSON.stringify(state), JSON.stringify(couriers), JSON.stringify(opt.settings ?? { qualityMinReplies: 6, qualityThreshold: 4 }),
  today, opt.appUrl ?? "");

let fails = 0;
const check = (name, got, want) => { const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g !== w) { fails++; console.log("FAIL", name, "got", g, "want", w); } else console.log("ok  ", name); };

// rows: rated ratings with average avg on date d
const R = (cc, d, rated, avg) => ({ d, cc, rated, rsum: rated * avg });
const T = "2026-12-03";                                  // window 2026-11-03 .. 2026-12-02

// 1. new alert, healthy, too few, outside window, blank code, case/space normalisation
let r = run([
  R(" IKAST ", "2026-11-20", 4, 3.5), R("ikast", "2026-12-02", 3, 3.5),   // 7 ratings, 3.5 -> below
  R("dk", "2026-11-10", 10, 4.8),                                          // healthy, no history -> nothing
  R("vt", "2026-11-15", 5, 2.0),                                           // 5 < 6 -> no signal
  R("vt", "2026-11-02", 10, 1.0), R("vt", "2026-12-03", 10, 1.0),           // outside window (before / today)
  R("", "2026-11-15", 10, 1.0),
], [], T);
check("new ok", r.ok, true);
check("new changes", r.changes.map((c) => [c.id, c.code, c.event, c.state, c.since, c.lastAlert, c.lastNotice, c.notify]),
  [[0, "ikast", "New", "Alert", T, T, "Alert", true]]);
check("new notices", r.notices.map((n) => [n.kind, n.code, n.average, n.rated]), [["New", "ikast", 3.5, 7]]);
check("new subject", r.subject, "DSV kvalitetsadvarsler – 1 ændring (03/12/2026)");
check("new html period", r.html.includes("Periode 03/11/2026 – 02/12/2026 (30 dage)"), true);
check("new html rule", r.html.includes("mindst 6 gyldige vurderinger og et gennemsnit under 4,00"), true);
check("new html avg", r.html.includes(">3,50<"), true);

// 2. exactly at threshold is NOT below; just under is below and never shown as 4,00
r = run([R("dk", "2026-11-10", 6, 4.0)], [], T);
check("threshold equal -> nothing", r.changeCount, 0);
r = run([{ d: "2026-11-10", cc: "dk", rated: 1000, rsum: 3996 }], [], T);
check("3.996 below", r.notices.map((n) => n.average), [3.99]);
check("escaped name", r.html.includes("D&amp;K &lt;Transport&gt;") && !r.html.includes("<Transport>"), true);
check("no link without appUrl", r.html.includes("<a "), false);

// 3. still below within 30 days -> silent; at 30 days -> reminder
const alertState = (lastAlert, extra = {}) => [{ id: 7, code: "ikast", state: "Alert", since: "2026-11-01", lastAlert,
  lastNotice: "Alert", recovered: "", relapses: 0, ...extra }];
const below = [R("ikast", "2026-11-20", 8, 3.0)];
r = run(below, alertState("2026-11-04"), T);                               // 29 days
check("suppressed within 30 days", [r.changeCount, r.noticeCount, r.subject], [0, 0, ""]);
r = run(below, alertState("2026-11-03"), T);                               // 30 days
check("reminder after 30 days", r.changes.map((c) => [c.id, c.event, c.state, c.since, c.lastAlert, c.notify]),
  [[7, "Reminder", "Alert", "2026-11-01", T, true]]);
r = run(below, alertState("2026-11-03T00:00:00Z"), T);
check("date with time accepted", r.changes.map((c) => c.event), ["Reminder"]);

// 4. recovery: mailed after a mailed warning
const healthy = [R("ikast", "2026-11-20", 8, 4.5)];
r = run(healthy, alertState("2026-11-25"), T);
check("recovery", r.changes.map((c) => [c.event, c.state, c.recovered, c.lastAlert, c.lastNotice, c.since, c.notify]),
  [["Recovery", "OK", T, "2026-11-25", "Recovery", "2026-11-01", true]]);
check("recovery notice", r.notices.map((n) => [n.kind, n.average]), [["Recovery", 4.5]]);

// 5. relapse within 30 days of the last warning -> recorded silently; after 30 days -> mailed
const okState = (lastAlert, lastNotice) => [{ id: 7, code: "ikast", state: "OK", since: "2026-11-01", lastAlert, lastNotice,
  recovered: "2026-11-28", relapses: 2 }];
r = run(below, okState("2026-11-25", "Recovery"), T);
check("relapse silent", r.changes.map((c) => [c.event, c.state, c.since, c.relapses, c.lastAlert, c.lastNotice, c.notify]),
  [["Relapse", "Alert", T, 3, "2026-11-25", "Recovery", false]]);
check("relapse silent no mail", [r.noticeCount, r.subject], [0, ""]);
r = run(below, okState("2026-10-01", "Recovery"), T);
check("relapse mailed", r.changes.map((c) => [c.event, c.relapses, c.lastAlert, c.lastNotice, c.notify]),
  [["Relapse", 3, T, "Alert", true]]);

// 6. flapping: silent relapse then recovery again -> recovery not mailed (last e-mail was a recovery)
r = run(healthy, [{ id: 7, code: "ikast", state: "Alert", since: "2026-12-01", lastAlert: "2026-11-25", lastNotice: "Recovery",
  recovered: "2026-11-28", relapses: 3 }], T);
check("flap recovery silent", r.changes.map((c) => [c.event, c.state, c.recovered, c.notify]), [["Recovery", "OK", T, false]]);
check("flap no mail", r.noticeCount, 0);

// 7. too few ratings never changes an Alert (no reminder, no recovery); no data at all -> unchanged
r = run([R("ikast", "2026-11-20", 3, 5)], alertState("2026-10-01"), T);
check("insufficient keeps state", r.changeCount, 0);
r = run([], alertState("2026-10-01"), T);
check("no data keeps state", r.changeCount, 0);

// 8. read limit and bad input are refused without changes
r = run(below, [], T, { count: 5000, limit: 5000 });
check("read limit refused", [r.ok, r.changeCount, r.error.includes("læsegrænsen")], [false, 0, true]);
check("bad today", run(below, [], "03-12-2026").ok, false);
check("bad json", mod.evaluateAlerts("{x", 1, 5000, "[]", "[]", "{}", T, "").ok, false);

// 9. settings, sort order, app link, duplicates in state list
r = run([R("dk", "2026-11-10", 6, 4.5), R("vt", "2026-11-10", 6, 3.9), R("ikast", "2026-11-10", 6, 3.2)],
  [{ id: 3, code: "VT", state: "OK", since: "", lastAlert: "", lastNotice: "", recovered: "", relapses: 0 },
   { id: 9, code: "vt", state: "Alert", since: "", lastAlert: "", lastNotice: "", recovered: "", relapses: 0 }], T,
  { settings: { qualityMinReplies: 6, qualityThreshold: 4.6 }, appUrl: "https://apps.powerapps.com/play/e/x/a/y?tenantId=t" });
check("custom threshold", r.notices.map((n) => [n.kind, n.code]), [["New", "ikast"], ["New", "vt"], ["New", "dk"]]);
check("first duplicate wins", r.changes.find((c) => c.code === "vt").id, 3);
check("deep link", r.html.includes("?tenantId=t&amp;courier=ikast"), true);
check("no placeholders/undefined", /undefined|NaN|\{\{/.test(r.html), false);
check("summary", r.summary, "3 ændring(er), 3 i e-mail (ny 3, tilbagefald 0, påmindelse 0, genoprettet 0)");

// 10. idempotent: running twice the same day changes nothing the second time
const first = run(below, [], T);
const st = first.changes.map((c) => ({ id: 1, code: c.code, state: c.state, since: c.since, lastAlert: c.lastAlert,
  lastNotice: c.lastNotice, recovered: c.recovered, relapses: c.relapses }));
check("rerun same day", run(below, st, T).changeCount, 0);

// sample e-mail with every section
const out = process.argv[2] || "/tmp";
fs.mkdirSync(out, { recursive: true });
r = run([R("ikast", "2026-11-10", 9, 3.4), R("dk", "2026-11-10", 12, 3.8), R("vt", "2026-11-10", 20, 4.6)],
  [{ id: 2, code: "dk", state: "Alert", since: "2026-10-20", lastAlert: "2026-11-01", lastNotice: "Alert", recovered: "", relapses: 1 },
   { id: 3, code: "vt", state: "Alert", since: "2026-11-20", lastAlert: "2026-11-20", lastNotice: "Alert", recovered: "", relapses: 0 }],
  T, { appUrl: "https://apps.powerapps.com/play/e/x/a/y" });
fs.writeFileSync(path.join(out, "alert-email-sample.html"), "<!-- " + r.subject + " -->\n" + r.html);
console.log(r.subject, "|", r.summary);
console.log(fails ? fails + " FAILED" : "all passed");
process.exit(fails ? 1 : 0);
