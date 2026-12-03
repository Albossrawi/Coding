// Tests BuildDsvReport.ts with SYNTHETIC data and renders sample PDFs.
//   node backend/office-scripts/test_report.js [outdir]
const fs = require("fs");
const path = require("path");
const ts = require("typescript");
const src = fs.readFileSync(path.join(__dirname, "BuildDsvReport.ts"), "utf8");
const js = ts.transpileModule(src, { compilerOptions: { target: ts.ScriptTarget.ES2020 } }).outputText;
const mod = {};
new Function("exports", js + "\nexports.buildReport = buildReport;")(mod);
const run = (req, rows, count, limit) => mod.buildReport(JSON.stringify(req), JSON.stringify(rows), count ?? rows.length, limit ?? 100000,
  JSON.stringify([{ code: "ikast", name: "Ikast Flytteforretning" }, { code: "dk", name: "D&K Transport" }]),
  JSON.stringify({ qualityMinReplies: 6, qualityThreshold: 4 }), "02/12/2026 09:30");

let fails = 0;
const check = (name, got, want) => { if (got !== want) { fails++; console.log("FAIL", name, "got", JSON.stringify(got), "want", JSON.stringify(want)); } else console.log("ok  ", name); };

// ---- synthetic customer rows (Master Deliveries) -------------------------------------------------------
const cust = [];
for (let i = 0; i < 40; i++) {
  const day = 2 + (i % 27), done = i % 10 !== 0;                              // 36 done, 4 pending
  cust.push({ d: `2026-11-${String(day).padStart(2, "0")}T00:00:00Z`, dep: i % 2 ? "Vejen" : "Skanderborg",
              st: done ? "Delivered" : "Pending", ss: i % 4 === 0 ? "Received" : "Not received",
              r: i % 4 === 0 ? (i % 8 === 0 ? 5 : 4.5) : null });
}
cust.push({ d: "2026-10-31", dep: "Vejen", st: "Done", ss: "Received", r: 1 });   // outside month -> ignored
cust.push({ d: "2026-11-05", dep: "Vejen", st: "Pending", ss: "Received", r: 1 }); // rating on pending stop -> not valid
const req = { key: "RPT-TEST-1", kind: "Customer", sender: "Eksempel <Møbler> A/S", codes: "", depot: "Alle depoter", monthStart: "2026-11-01", requestedBy: "Test" };
let r = run(req, cust);
check("customer ok", r.ok, true);
// 41 rows in November (40 + 1 pending), completed 36; valid ratings: i%4==0 and done -> i in 0..39 step 4 except i%10==0 (0,20) -> 8
check("customer total", /Stop i alt<\/div><div class="kpi-value">41</.test(r.html), true);
check("customer completed", /Gennemførte stop<\/div><div class="kpi-value">36</.test(r.html), true);
check("customer rated", r.html.includes("8 gyldige vurderinger"), true);
// ratings: i=4(4.5),8(5),12(4.5),16(5),24(5),28(4.5),32(5),36(4.5) -> 38/8 = 4.75 -> "4,75 / 5"
check("customer average", r.html.includes("4,75 / 5"), true);
check("customer html-escaped", r.html.includes("Eksempel &lt;Møbler&gt; A/S") && !r.html.includes("<Møbler>"), true);
check("customer no placeholders", r.html.includes("{{"), false);
// customer group: "Ellos Denmark A/S (1)/(2)/(3)" form one customer; same-prefix names are dropped
const grp = [
  { d: "2026-11-03", dep: "Vejen", st: "Done", ss: "Received", r: 5, snd: "Ellos Denmark A/S (1)" },
  { d: "2026-11-04", dep: "Vejen", st: "Done", ss: "Received", r: 3, snd: "Ellos Denmark A/S (2)" },
  { d: "2026-11-05", dep: "Vejen", st: "Done", ss: "Not received", r: null, snd: "Ellos Denmark A/S(3)" },
  { d: "2026-11-05", dep: "Vejen", st: "Done", ss: "Received", r: 1, snd: "Ellos Denmark A/S" },
  { d: "2026-11-06", dep: "Vejen", st: "Done", ss: "Received", r: 1, snd: "Ellos Denmark A/S Retur" }];
r = run({ ...req, sender: "Ellos Denmark A/S", key: "RPT-TEST-G" }, grp);
check("group ok", r.ok, true);
check("group total (other prefix dropped)", /Stop i alt<\/div><div class="kpi-value">4</.test(r.html), true);
check("group average", r.html.includes("3,00 / 5"), true);
r = run({ ...req, sender: "Ellos Denmark A/S (2)", key: "RPT-TEST-G2" }, grp);
check("group from numbered name", /Stop i alt<\/div><div class="kpi-value">4</.test(r.html), true);

fs.mkdirSync(process.argv[2] || "/tmp", { recursive: true });
const out = process.argv[2] || "/tmp";
fs.writeFileSync(path.join(out, "report-customer.html"), r.html);

// ---- synthetic statistics rows -------------------------------------------------------------------------
const stats = [];
for (let day = 2; day <= 28; day++) {
  for (const [cc, dep, rt, mean] of [["ikast", "Skanderborg", "S10", 4.8], ["ikast", "Skanderborg", "S11", 4.7], ["dk", "Roskilde", "R20", 3.6]]) {
    const rated = 3, rsum = +(mean * rated).toFixed(2);
    stats.push({ d: `2026-11-${String(day).padStart(2, "0")}`, dep, cc, rt, tot: 14, comp: 13, pend: 1, rated, rsum,
                 r1: 0, r2: 0, r3: cc === "dk" ? 1 : 0, r4: cc === "dk" ? 2 : 1, r5: cc === "dk" ? 0 : 2 });
  }
}
r = run({ ...req, kind: "Courier", sender: "", codes: "ikast", key: "RPT-TEST-2" }, stats);
check("courier ok", r.ok, true);
check("courier only own rows", /Stop i alt<\/div><div class="kpi-value">756</.test(r.html), true);   // 27 days * 2 routes * 14
check("courier routes section", r.html.includes(">S10<") && !r.html.includes(">R20<"), true);
check("courier no bonus wording as payout", r.html.includes("ikke godkendte udbetalinger"), true);
fs.writeFileSync(path.join(out, "report-courier.html"), r.html);

r = run({ ...req, kind: "Internal", sender: "", key: "RPT-TEST-3" }, stats);
check("internal ok", r.ok, true);
check("internal quality signal D&K", /Kvalitetssignaler<\/h2><table[^]*D&amp;K Transport/.test(r.html), true);
// weighted: (14.4 + 14.1 + 10.8) * 27 / (9 * 27) = 39.3 / 9 = 4.3666… -> "4,37 / 5" (an average of averages would also be 4,37,
// so check the per-courier value too: Ikast (14.4 + 14.1) / 6 = 4,75)
check("internal weighted average", r.html.includes("4,37 / 5") && r.html.includes("4,75"), true);
fs.writeFileSync(path.join(out, "report-internal.html"), r.html);

r = run({ ...req, kind: "Internal", depot: "Roskilde", key: "RPT-TEST-4" }, stats);
check("depot filter", /Stop i alt<\/div><div class="kpi-value">378</.test(r.html), true);              // 27 * 14

// ---- refusals ------------------------------------------------------------------------------------------
check("refuses truncated read", run(req, cust, 5000, 5000).ok, false);
check("refuses unknown kind", run({ ...req, kind: "X" }, cust).ok, false);
check("refuses customer without sender", run({ ...req, sender: " " }, cust).ok, false);
check("refuses courier without code", run({ ...req, kind: "Courier", codes: "" }, stats).ok, false);
check("refuses bad month", run({ ...req, monthStart: "2026-11-15" }, cust).ok, false);
check("refuses unknown depot", run({ ...req, depot: "Odense" }, cust).ok, false);
const empty = run({ ...req, key: "RPT-EMPTY" }, []);
check("empty month still a valid report", empty.ok && empty.html.includes("Der er ingen data for perioden"), true);

// route labels: values that already contain "Rute" must not become "Rute Rute 7"
// route names: the date suffix is dropped and the same route on different days is one row
const routed = stats.map(x => ({ ...x, rt: x.rt === "S10" ? "Skanikast7 - " + x.d.substring(8, 10) + "-" + x.d.substring(5, 7)
                                       : x.rt === "S11" ? "7" : x.rt }));
r = run({ ...req, kind: "Courier", sender: "", codes: "ikast", key: "RPT-ROUTE" }, routed);
check("date suffix dropped", r.html.includes(">Skanikast7<") && !r.html.includes("Skanikast7 - "), true);
check("one row per route", (r.html.match(/>Skanikast7</g) || []).length, 1);
check("bare number gets prefix", r.html.includes("Rute 7") && !r.html.includes("Rute Rute"), true);

console.log(fails ? `${fails} FAILED` : "all report tests passed");
process.exit(fails ? 1 : 0);
