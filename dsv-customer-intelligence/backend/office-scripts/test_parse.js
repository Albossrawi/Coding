// Runs the reference acceptance cases against ParseSurveyReply.ts (node test_parse.js).
const fs = require("fs");
const path = require("path");
const ts = require("typescript");
const src = fs.readFileSync(path.join(__dirname, "ParseSurveyReply.ts"), "utf8");
const js = ts.transpileModule(src, { compilerOptions: { target: ts.ScriptTarget.ES2020 } }).outputText;
const mod = {};
new Function("exports", js + "\nexports.parseReply = parseReply; exports.normalizePhone = normalizePhone; exports.main = main;")(mod);
const cases = JSON.parse(fs.readFileSync(path.join(__dirname, "cases.json"), "utf8"));
let fail = 0;
for (const c of cases.parse) {
  const r = mod.parseReply(c.msg);
  const ok = r.status === c.status && r.rating === c.rating && (c.comment === undefined || r.comment === c.comment) &&
             (c.reason === undefined || r.reason === c.reason);
  if (!ok) { fail++; console.log("FAIL parse", JSON.stringify(c), "->", JSON.stringify(r)); }
}
for (const c of cases.phone) {
  const r = mod.normalizePhone(c.in);
  if (r !== c.out) { fail++; console.log("FAIL phone", c.in, "->", r, "want", c.out); }
}
console.log(`${cases.parse.length + cases.phone.length - fail}/${cases.parse.length + cases.phone.length} cases passed`);
process.exit(fail ? 1 : 0);
