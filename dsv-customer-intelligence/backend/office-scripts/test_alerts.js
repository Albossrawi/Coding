// Tests EvaluateQualityAlerts.ts with SYNTHETIC data and writes sample e-mails.
//   node backend/office-scripts/test_alerts.js [outdir]
const fs = require("fs");
const path = require("path");
const ts = require("typescript");
const src = fs.readFileSync(path.join(__dirname, "EvaluateQualityAlerts.ts"), "utf8");
const js = ts.transpileModule(src, { compilerOptions: { target: ts.ScriptTarget.ES2020 } }).outputText;
const mod = {};
new Function("exports", js + "\nexports.evaluateAlerts = evaluateAlerts; exports.cphDate = cphDate;")(mod);
const couriers = [{ code: "ikast", name: "Ikast Flytteforretning", email: "drift@ikast.example" },
  { code: "dk", name: "D&K <Transport>", email: "" }, { code: "vt", name: "Vejen Trans", email: "leder@vt.example; ,kontor@vt.example" }];
const CC = "driftleder@dsv.example";
const run = (rows, state, today, opt = {}) => mod.evaluateAlerts(JSON.stringify(rows), opt.count ?? rows.length,
  JSON.stringify(opt.ratings ?? []), opt.rcount ?? (opt.ratings ?? []).length, opt.limit ?? 5000,
  JSON.stringify(state), JSON.stringify(couriers), JSON.stringify(opt.settings ?? { qualityMinReplies: 6, qualityThreshold: 4 }),
  today, opt.cc ?? CC, opt.test ?? "");

let fails = 0;
const check = (name, got, want) => { const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g !== w) { fails++; console.log("FAIL", name, "got", g, "want", w); } else console.log("ok  ", name); };

const binOf = (x) => (x < 1.5 ? 0 : x < 2.5 ? 1 : x < 3.5 ? 2 : x < 4.5 ? 3 : 4);
// statistics row: `rated` ratings, all equal to avg
const R = (cc, d, rated, avg, rt = "Rute 1 - 02-12", dep = "Vejen") => {
  const b = [0, 0, 0, 0, 0]; b[binOf(avg)] = rated;
  return { d, cc, dep, rt, rated, rsum: rated * avg, r1: b[0], r2: b[1], r3: b[2], r4: b[3], r5: b[4] };
};
// statistics row from individual ratings
const RR = (cc, d, ratings, rt, dep = "Vejen") => {
  const b = [0, 0, 0, 0, 0]; ratings.forEach((x) => b[binOf(x)]++);
  return { d, cc, dep, rt, rated: ratings.length, rsum: ratings.reduce((a, x) => a + x, 0), r1: b[0], r2: b[1], r3: b[2], r4: b[3], r5: b[4] };
};
// Master Deliveries rating row
const M = (cc, d, r, rt, stop, ship, dep = "Vejen", st = "Delivered", ss = "Received") => ({ d, cc, dep, rt, stop, ship, st, ss, r });
const T = "2026-12-03";                                  // window 2026-11-03 .. 2026-12-02

// 1. new alert, healthy, too few, outside window, blank code, case/space normalisation
let r = run([
  R(" IKAST ", "2026-11-20", 4, 3.5), R("ikast", "2026-12-02", 3, 3.5),
  R("dk", "2026-11-10", 10, 4.8),
  R("vt", "2026-11-15", 5, 2.0),
  R("vt", "2026-10-02", 10, 1.0), R("vt", "2026-12-03", 10, 1.0),
  R("", "2026-11-15", 10, 1.0),
], [], T);
check("new ok", r.ok, true);
check("new changes", r.changes.map((c) => [c.code, c.event, c.state, c.since, c.lastAlert, c.lastNotice, c.notify]),
  [["ikast", "New", "Alert", T, T, "Alert", true]]);
check("new notices", r.notices.map((n) => [n.kind, n.code, n.average, n.rated]), [["New", "ikast", 3.5, 7]]);
check("one mail to courier, DSV in cc", r.mails.map((m) => [m.code, m.to, m.cc]), [["ikast", "drift@ikast.example", CC]]);
check("subject", r.mails[0].subject, "DSV kvalitetsadvarsel – Ikast Flytteforretning");
const h0 = r.mails[0].html;
check("greeting + intro", h0.includes("Kære Ikast Flytteforretning") && h0.includes("de seneste 30 dage er 3,50 ud af 5 (7 vurderinger)"), true);
check("period", h0.includes("Periode 03/11/2026 – 02/12/2026 (30 dage)"), true);
check("requirement", h0.includes("DSV's krav: gennemsnit på mindst 4,00 (vurderes ved mindst 6 vurderinger)"), true);
check("no test banner", h0.includes("TEST"), false);

// 2. threshold edge; escaping; courier without e-mail -> to DSV with note
r = run([R("dk", "2026-11-10", 6, 4.0)], [], T);
check("threshold equal -> nothing", r.changeCount, 0);
r = run([{ d: "2026-11-10", cc: "dk", rated: 1000, rsum: 3996 }], [], T);
check("3.996 below", r.notices.map((n) => n.average), [3.99]);
check("escaped name", r.mails[0].html.includes("D&amp;K &lt;Transport&gt;") && !r.mails[0].html.includes("<Transport>"), true);
check("no address -> DSV", [r.mails[0].to, r.mails[0].cc], [CC, ""]);
check("no address note", r.mails[0].html.includes("har ingen e-mail-adresse i listen Courier Companies"), true);
check("summary names missing", r.summary.includes("uden e-mail-adresse: dk"), true);

// 3. suppression / reminder
const alertState = (lastAlert, extra = {}) => [{ code: "ikast", state: "Alert", since: "2026-11-01", lastAlert,
  lastNotice: "Alert", recovered: "", relapses: 0, ...extra }];
const below = [R("ikast", "2026-11-20", 8, 3.0)];
r = run(below, alertState("2026-11-04"), T);
check("suppressed within 30 days", [r.changeCount, r.mailCount], [0, 0]);
r = run(below, alertState("2026-11-03"), T);
check("reminder after 30 days", r.changes.map((c) => [c.event, c.state, c.since, c.lastAlert, c.notify]),
  [["Reminder", "Alert", "2026-11-01", T, true]]);
check("reminder text", r.mails[0].html.includes("under DSV's krav på 4,00 siden 01/11/2026"), true);
r = run(below, alertState("2026-11-03T00:00:00Z"), T);
check("date with time accepted", r.changes.map((c) => c.event), ["Reminder"]);

// 4. recovery
const healthy = [R("ikast", "2026-11-20", 8, 4.5)];
r = run(healthy, alertState("2026-11-25"), T);
check("recovery", r.changes.map((c) => [c.event, c.state, c.recovered, c.lastAlert, c.lastNotice, c.since, c.notify]),
  [["Recovery", "OK", T, "2026-11-25", "Recovery", "2026-11-01", true]]);
check("recovery mail", [r.mails[0].subject, r.mails[0].html.includes("Næste skridt"), r.mails[0].html.includes("påmindelse")],
  ["DSV: kvaliteten er tilbage over kravet – tak, Ikast Flytteforretning", true, false]);

// 5. relapse
const okState = (lastAlert, lastNotice) => [{ code: "ikast", state: "OK", since: "2026-11-01", lastAlert, lastNotice,
  recovered: "2026-11-28", relapses: 2 }];
r = run(below, okState("2026-11-25", "Recovery"), T);
check("relapse silent", r.changes.map((c) => [c.event, c.state, c.since, c.relapses, c.lastAlert, c.lastNotice, c.notify]),
  [["Relapse", "Alert", T, 3, "2026-11-25", "Recovery", false]]);
check("relapse silent no mail", r.mailCount, 0);
r = run(below, okState("2026-10-01", "Recovery"), T);
check("relapse mailed", r.changes.map((c) => [c.event, c.relapses, c.lastAlert, c.lastNotice, c.notify]),
  [["Relapse", 3, T, "Alert", true]]);

// 6. flapping
r = run(healthy, [{ code: "ikast", state: "Alert", since: "2026-12-01", lastAlert: "2026-11-25", lastNotice: "Recovery",
  recovered: "2026-11-28", relapses: 3 }], T);
check("flap recovery silent", r.changes.map((c) => [c.event, c.state, c.recovered, c.notify]), [["Recovery", "OK", T, false]]);
check("flap no mail", r.mailCount, 0);

// 7. insufficient / no data
r = run([R("ikast", "2026-11-20", 3, 5)], alertState("2026-10-01"), T);
check("insufficient keeps state", r.changeCount, 0);
r = run([], alertState("2026-10-01"), T);
check("no data keeps state", r.changeCount, 0);

// 8. refusals
r = run(below, [], T, { count: 5000 });
check("stats read limit refused", [r.ok, r.changeCount, r.mailCount, r.error.includes("grænsen")], [false, 0, 0, true]);
r = run(below, [], T, { rcount: 5000 });
check("ratings read limit refused", r.ok, false);
check("missing cc refused", run(below, [], T, { cc: "ingen adresse" }).ok, false);
check("bad today", run(below, [], "03-12-2026").ok, false);
check("bad json", mod.evaluateAlerts("{x", 1, "[]", 0, 5000, "[]", "[]", "{}", T, CC, "").ok, false);

// 9. settings, sort, duplicates, address cleaning, test mode
r = run([R("dk", "2026-11-10", 6, 4.5), R("vt", "2026-11-10", 6, 3.9), R("ikast", "2026-11-10", 6, 3.2)],
  [{ code: "VT", state: "OK", since: "", lastAlert: "", lastNotice: "", recovered: "", relapses: 0 },
   { code: "vt", state: "Alert", since: "", lastAlert: "", lastNotice: "", recovered: "", relapses: 0 }], T,
  { settings: { qualityMinReplies: 6, qualityThreshold: 4.6 }, cc: "a@dsv.example, b@dsv.example" });
check("custom threshold order", r.notices.map((n) => [n.kind, n.code]), [["New", "ikast"], ["New", "vt"], ["New", "dk"]]);
check("first duplicate wins", r.changes.find((c) => c.code === "vt").event, "New");
check("addresses cleaned", r.mails.find((m) => m.code === "vt").to, "leder@vt.example;kontor@vt.example");
check("cc cleaned", r.mails[0].cc, "a@dsv.example;b@dsv.example");
check("no undefined/NaN", r.mails.some((m) => /undefined|NaN|\{[a-z]+\}/.test(m.html + m.subject)), false);
r = run(below, [], T, { test: "mig@dsv.example" });
check("test mode redirects", [r.mails[0].to, r.mails[0].cc, r.mails[0].subject.startsWith("[TEST] ")], ["mig@dsv.example", "", true]);
check("test banner names real recipients", r.mails[0].html.includes("ville være sendt til: drift@ikast.example · CC: " + CC), true);
check("summary test mode", r.summary.includes("TESTTILSTAND"), true);

// 10. idempotent
const first = run(below, [], T);
const again = run(below, JSON.parse(first.newStateJson), T);
check("rerun same day", [again.changeCount, again.mailCount], [0, 0]);
check("state carried over", again.newStateJson, first.newStateJson);

// 10b. state JSON: merge keeps untouched couriers, stores event details; empty/invalid state
r = run(below, [{ code: "zzz", name: "Old", state: "OK", since: "", lastAlert: "2026-01-01", lastNotice: "Recovery",
  recovered: "2026-02-01", relapses: 1, event: "Recovery", eventDate: "2026-02-01", average: 4.2, rated: 9 }], T);
check("merged state", JSON.parse(r.newStateJson).couriers.map((x) => [x.code, x.state, x.event, x.eventDate, x.average, x.rated]),
  [["ikast", "Alert", "New", T, 3, 8], ["zzz", "OK", "Recovery", "2026-02-01", 4.2, 9]]);
check("empty state text ok", mod.evaluateAlerts(JSON.stringify(below), 1, "[]", 0, 5000, "", "[]", "{}", T, CC, "").ok, true);
check("invalid state refused", mod.evaluateAlerts(JSON.stringify(below), 1, "[]", 0, 5000, "{x", "[]", "{}", T, CC, "").error.includes("Sæt den til []"), true);

// 10d. log: one event per change, newest first, mail target recorded, kept across runs, capped
const C = (r) => JSON.parse(r.newStateJson).couriers, L = (r) => JSON.parse(r.newStateJson).log;
let h1 = run(below, [], T);
check("log new", L(h1), [{ date: T, code: "ikast", name: "Ikast Flytteforretning", event: "New", average: 3, rated: 8, mail: "Vognmand" }]);
let st2 = JSON.parse(h1.newStateJson); st2.couriers[0].lastAlert = "2026-10-01";
let h2 = run(healthy, st2, "2026-12-04");
check("log appended", L(h2).map((e) => [e.date, e.event, e.mail]), [["2026-12-04", "Recovery", "Vognmand"], [T, "New", "Vognmand"]]);
check("log silent relapse", L(run(below, okState("2026-11-25", "Recovery"), T))[0].mail, "");
check("log test mode", L(run(below, [], T, { test: "mig@dsv.example" }))[0].mail, "Test");
check("log no address", L(run([R("dk", "2026-11-10", 7, 3)], [], T))[0].mail, "DSV");
const bigLog = { couriers: [], log: Array.from({ length: 400 }, () => ({ date: "2026-01-01", code: "x", name: "X", event: "New", average: 3, rated: 6, mail: "" })) };
check("log capped at 300", L(run(below, bigLog, T)).length, 300);
check("legacy array state read", C(run(below, okState("2026-10-01", "Recovery"), T))[0].relapses, 3);
check("unknown state format refused", mod.evaluateAlerts("[]", 0, "[]", 0, 5000, '{"x":1}', "[]", "{}", T, CC, "").ok, false);
check("state size (16 couriers, full log) < 40k chars", JSON.stringify({ couriers: Array.from({ length: 16 }, () => C(h1)[0]),
  log: bigLog.log.slice(0, 300) }).length < 40000, true);

// 10c. raw SharePoint shapes (Get items value[] passed directly)
const rawStats = [{ "@odata.etag": "\"1\"", ID: 4, StatisticsDate: "2026-11-09T23:00:00Z", CourierCompany: "ikast",
  Depot: { "@odata.type": "#x", Id: 1, Value: "Vejen" }, RouteNumber: "Skanikast7 - 10-11", RatedResponses: 8, RatingSum: 24,
  Rating1: 0, Rating2: 0, Rating3: 8, Rating4: 0, Rating5: 0 }];
const rawCouriers = [{ ID: 1, Title: "Ikast Flytteforretning", CourierCode: "ikast", AlertEmail: "a@ikast.example", Active: true }];
const rawSettings = [{ ID: 1, Title: "Global", QualityMinReplies: 8, QualityThreshold: 3.5 }];
r = mod.evaluateAlerts(JSON.stringify(rawStats), 1, "[]", 0, 5000, "[]", JSON.stringify(rawCouriers), JSON.stringify(rawSettings), T, CC, "");
check("raw: settings used (3,00 < 3,50, 8 ratings)", r.notices.map((n) => [n.code, n.name, n.average, n.rated, n.depots]),
  [["ikast", "Ikast Flytteforretning", 3, 8, "Vejen"]]);
check("raw: route + date converted", [r.notices[0].routes[0].route, r.mails[0].to], ["Skanikast7", "a@ikast.example"]);
check("raw: min 9 -> no signal", mod.evaluateAlerts(JSON.stringify(rawStats), 1, "[]", 0, 5000, "[]", "[]",
  JSON.stringify([{ QualityMinReplies: 9 }]), T, CC, "").changeCount, 0);
check("cphDate", ["2026-11-09T23:00:00Z", "2026-06-30T22:00:00Z", "2026-06-30T21:59:00Z", "2026-03-29T00:30:00Z",
  "2026-10-25T00:30:00Z", "2026-11-10", "2026-11-10T00:00:00", "", "x"].map(mod.cphDate),
  ["2026-11-10", "2026-07-01", "2026-06-30", "2026-03-29", "2026-10-25", "2026-11-10", "2026-11-10", "", ""]);
// window edge with UTC timestamps: 2026-11-02T23:00Z = 3 Nov (in window), 2026-12-02T23:00Z = 3 Dec (today, excluded)
r = run([{ ...R("ikast", "x", 7, 3), d: "2026-11-02T23:00:00Z" }], [], T);
check("UTC edge start in window", r.changeCount, 1);
r = run([{ ...R("ikast", "x", 7, 3), d: "2026-12-02T23:00:00Z" }], [], T);
check("UTC edge today excluded", r.changeCount, 0);

// 11. details: routes, trend, distribution, route hints
r = run([
  RR("ikast", "2026-11-10", [1, 2, 1.5], "Skanikast7 - 10-11", "Vejen"), RR("ikast", "2026-11-24", [2], "Skanikast7 - 24-11", "Vejen"),
  RR("ikast", "2026-11-12", [4, 5], "Skanikast3 - 12-11", "Vejen"), RR("ikast", "2026-11-20", [3], "12", "Skanderborg"),
  RR("ikast", "2026-10-20", [4.5, 4.5, 5, 4, 4.5, 5], "Skanikast7 - 20-10"),
  RR("ikast", "2026-10-03", [1, 1, 1], "Old"),
], [], T);
let n = r.notices[0];
check("detail avg", [n.average, n.rated, n.low], [2.64, 7, 4]);
check("detail dist", n.dist, [1, 3, 1, 1, 1]);
check("detail routes", n.routes.map((x) => [x.route, x.depot, x.rated, x.average, x.low]),
  [["Skanikast7", "Vejen", 4, 1.62, 4], ["Rute 12", "Skanderborg", 1, 3, 0], ["Skanikast3", "Vejen", 2, 4.5, 0]]);
check("detail trend", [n.prevAverage, n.prevRated], [4.58, 6]);
check("detail depots", n.depots, "Skanderborg, Vejen");
check("detail route hint", n.actions[1], "Skanikast7 står for 4 af 4 lave vurderinger (1–2) – start med chaufføren og leveringerne på denne rute.");
check("detail html trend", r.mails[0].html.includes("De 30 dage før: 4,58 (6 vurderinger) – ▼ faldet 1,94."), true);
r = run([RR("dk", "2026-11-10", [1, 4, 4], "A"), RR("dk", "2026-11-11", [2, 4, 4], "B"), RR("dk", "2026-11-12", [1, 4, 4], "C")], [], T);
check("spread hint", r.notices[0].actions[1].startsWith("De lave vurderinger er spredt over 3 ruter"), true);
r = run([RR("dk", "2026-11-10", [2, 4, 4, 4, 3.5, 3.5], "A")], [], T);
check("weak hint skipped", r.notices[0].actions.length, 3);

// 12. worst individual ratings from Master Deliveries
const ratings = [
  M("ikast", "2026-11-10", 1, "Skanikast7 - 10-11", 14, "SHP100"),
  M("IKAST", "2026-11-20", 1, "Skanikast7 - 20-11", 3, "SHP101"),        // same rating, newer -> first
  M("ikast", "2026-11-11", 2.5, "Skanikast2 - 11-11", 7, "SHP102", "Skanderborg"),
  M("ikast", "2026-11-12", 4, "Skanikast2 - 12-11", 8, "SHP103"),        // not below threshold
  M("ikast", "2026-11-13", 1, "X", 1, "SHP104", "Vejen", "Pending"),     // not completed
  M("ikast", "2026-11-13", 1, "X", 1, "SHP105", "Vejen", "Done", "Not received"),
  M("ikast", "2026-11-13", null, "X", 1, "SHP106"),                       // comment-only
  M("ikast", "2026-11-02", 1, "X", 1, "SHP107"),                          // before window
  M("ikast", "2026-12-03", 1, "X", 1, "SHP108"),                          // today
  M("ikast", "2026-11-14", 6, "X", 1, "SHP109"),                          // invalid rating
  M("dk", "2026-11-14", 1, "X", 1, "SHP110"),                             // other courier
  M("ikast", "2026-11-15", 3.25, "77 - 15-11", null, "", "Vejen", "Done"),
];
r = run(below, [], T, { ratings });
check("worst ratings", r.notices[0].worst.map((w) => [w.date, w.route, w.stop, w.shipment, w.depot, w.rating]), [
  ["2026-11-20", "Skanikast7", "3", "SHP101", "Vejen", 1], ["2026-11-10", "Skanikast7", "14", "SHP100", "Vejen", 1],
  ["2026-11-11", "Skanikast2", "7", "SHP102", "Skanderborg", 2.5], ["2026-11-15", "Rute 77", "", "", "Vejen", 3.25]]);
check("worst html", r.mails[0].html.includes("De 4 laveste vurderinger (under 4,00)") && r.mails[0].html.includes(">3,25<") &&
  r.mails[0].html.includes(">2,5<"), true);
const many = [];
for (let i = 0; i < 14; i++) { many.push(M("ikast", "2026-11-" + String(10 + i), 1 + (i % 3) * 0.5, "R" + i, i, "S" + i)); }
r = run(below, [], T, { ratings: many });
check("max 10 + more", [r.notices[0].worst.length, r.notices[0].worstTotal, r.mails[0].html.includes("+ 4 vurderinger mere")], [10, 14, true]);
r = run(healthy, alertState("2026-11-25"), T, { ratings });
check("recovery has no worst table", [r.notices[0].worst.length, r.mails[0].html.includes("laveste vurderinger")], [0, false]);
check("no recipient data in output", /comment|Receiver|phone/i.test(JSON.stringify(r)), false);

// ---- sample e-mails (one per event) -------------------------------------------------------------------
const out = process.argv[2] || "/tmp";
fs.mkdirSync(out, { recursive: true });
couriers.splice(0, couriers.length, { code: "ikast", name: "Ikast Flytteforretning", email: "drift@ikast.example" },
  { code: "dk", name: "D&K Transport", email: "kontor@dktransport.example" }, { code: "vt", name: "Vejen Trans", email: "" });
const sample = [
  RR("ikast", "2026-11-06", [1, 2], "Skanikast7 - 06-11", "Vejen"), RR("ikast", "2026-11-18", [1.5, 4], "Skanikast7 - 18-11", "Vejen"),
  RR("ikast", "2026-11-27", [2], "Skanikast7 - 27-11", "Vejen"), RR("ikast", "2026-11-12", [3, 4.5], "Skanikast2 - 12-11", "Vejen"),
  RR("ikast", "2026-11-21", [5, 4], "Skanikast4 - 21-11", "Vejen"), RR("ikast", "2026-11-25", [5], "Skanikast9 - 25-11", "Skanderborg"),
  RR("ikast", "2026-10-15", [4.5, 5, 4, 4.5, 5, 3, 4.5], "Skanikast7 - 15-10", "Vejen"),
  RR("dk", "2026-11-05", [3, 4], "DK12 - 05-11", "Roskilde"), RR("dk", "2026-11-09", [2, 3.5], "DK14 - 09-11", "Roskilde"),
  RR("dk", "2026-11-16", [4, 3], "DK15 - 16-11", "Roskilde"), RR("dk", "2026-11-22", [1.5, 4.5], "DK12 - 22-11", "Roskilde"),
  RR("dk", "2026-11-29", [4, 5], "DK18 - 29-11", "Roskilde"), RR("dk", "2026-10-25", [3, 4, 3.5, 4, 3], "DK12 - 25-10", "Roskilde"),
  RR("vt", "2026-11-08", [5, 4.5, 5], "Vejen21 - 08-11", "Vejen"), RR("vt", "2026-11-19", [4, 5, 4.5], "Vejen22 - 19-11", "Vejen"),
  RR("vt", "2026-11-28", [4.5, 3, 5], "Vejen23 - 28-11", "Vejen"), RR("vt", "2026-10-28", [3, 3.5, 4, 2, 4, 3.5], "Vejen21 - 28-10", "Vejen"),
];
const sampleRatings = [
  M("ikast", "2026-11-06", 1, "Skanikast7 - 06-11", 12, "40012345"), M("ikast", "2026-11-06", 2, "Skanikast7 - 06-11", 15, "40012388"),
  M("ikast", "2026-11-18", 1.5, "Skanikast7 - 18-11", 4, "40019021"), M("ikast", "2026-11-27", 2, "Skanikast7 - 27-11", 22, "40023310"),
  M("ikast", "2026-11-12", 3, "Skanikast2 - 12-11", 9, "40016670"),
  M("dk", "2026-11-09", 2, "DK14 - 09-11", 6, "40014452", "Roskilde"), M("dk", "2026-11-22", 1.5, "DK12 - 22-11", 18, "40021987", "Roskilde"),
  M("dk", "2026-11-05", 3, "DK12 - 05-11", 3, "40011203", "Roskilde"), M("dk", "2026-11-16", 3, "DK15 - 16-11", 11, "40017734", "Roskilde"),
  M("dk", "2026-11-09", 3.5, "DK14 - 09-11", 9, "40014460", "Roskilde"),
];
r = run(sample,
  [{ code: "dk", state: "Alert", since: "2026-10-20", lastAlert: "2026-11-01", lastNotice: "Alert", recovered: "", relapses: 1 },
   { code: "vt", state: "Alert", since: "2026-11-20", lastAlert: "2026-11-20", lastNotice: "Alert", recovered: "", relapses: 0 }],
  T, { ratings: sampleRatings });
for (const m of r.mails) {
  fs.writeFileSync(path.join(out, "alert-email-" + m.code + ".html"),
    "<!-- Til: " + m.to + " | CC: " + m.cc + " | Emne: " + m.subject + " -->\n" + m.html);
}
console.log(r.summary);
console.log(fails ? fails + " FAILED" : "all passed");
process.exit(fails ? 1 : 0);
