/**
 * Office Script: ParseSurveyReply
 *
 * Called from Power Automate ("Excel Online (Business) > Run script") by the flow
 * "Process Customer SMS Ratings", because Power Automate expressions have no regular
 * expressions. The workbook is not read or written – it only hosts the script.
 *
 * Mirrors reference/survey_logic.py (parse_reply + normalize_phone). Keep both in sync;
 * backend/office-scripts/test_parse.js runs the same acceptance cases against this file.
 *
 * Returns:
 *   status   "rating" | "comment_only" | "needs_review"
 *   rating   decimal 1–5 when status = "rating", otherwise null
 *   comment  the customer's own words ("" when none)
 *   reason   machine readable reason (store in ProcessingNotes)
 *   phone    canonical phone: "+45XXXXXXXX", "+<digits>" for foreign numbers, or "" if unusable
 */
function main(
  workbook: ExcelScript.Workbook,
  message: string,
  senderPhone: string
): { status: string; rating: number | null; comment: string; reason: string; phone: string } {
  const r = parseReply(message);
  return { status: r.status, rating: r.rating, comment: r.comment, reason: r.reason, phone: normalizePhone(senderPhone) };
}

interface ParseResult { status: string; rating: number | null; comment: string; reason: string; }

const NUMBER = /(?<![\d.,])(\d+(?:[.,]\d+)?)(?![.,]?\d)/g;
const BEFORE_RATING = new RegExp(
  "(?:\\bgiver?\\s+(?:jer|dig|dem|den|det|en|et)?\\s*(?:en\\s+|et\\s+)?|\\bfår\\s+(?:en\\s+)?|" +
  "\\bkarakter(?:en)?\\s*(?:er\\s+|på\\s+)?|\\bvurdering(?:en)?\\s*(?:er\\s+|på\\s+)?|\\bscore\\s*|\\brating\\s*|" +
  "\\bdet\\s+er\\s+(?:en\\s+|et\\s+)?|\\ber\\s+en\\s+|\\bsamlet\\s+(?:set\\s+)?(?:en\\s+)?|\\bhele\\s+vejen\\s+)$", "i");
const AFTER_RATING = /^\s*(?:\/\s*5\b|ud\s+af\s+5\b|af\s+5\b|stjerner?\b|point\b)/i;
const AFTER_QUANTITY = /^\s*(?:pakker?|pakke|kolli|stk\.?|styk|dage?|timer?|time|min(?:utter)?|kasser?|varer?|ting|gange?|møbler|dele|personer|mand|kr\.?|kroner|%|procent|etage?|sal)(?![A-Za-zÆØÅæøå])/i;
const BEFORE_QUANTITY = /(?:\bkl\.?\s*|\bklokken\s*|\bnr\.?\s*|\bnummer\s*|\bdato\s*|\bden\s*)$/i;
const SHIPMENT_LIKE = /[A-Z]{2,}[A-Z0-9]*-[A-Z0-9]+/gi;
const PURE_RATING_PHRASE = new RegExp(
  "^(?:jeg\\s+)?(?:(?:giver?|får)(?:\\s+(?:jer|dig|dem|den|det))?(?:\\s+(?:en|et))?|det\\s+er(?:\\s+(?:en|et))?|" +
  "karakter(?:en)?(?:\\s+er)?|vurdering(?:en)?(?:\\s+er)?)?$", "i");

function hasLetters(t: string): boolean { return /[A-Za-zÆØÅæøå]/.test(t); }

function cleanComment(t: string): string {
  const c = t.replace(/\s+/g, " ").replace(/^[\s,.;:\-–!]+|[\s,.;:\-–!]+$/g, "");
  return hasLetters(c) ? c : "";
}

function parseReply(message: string): ParseResult {
  const raw = (message || "").trim();
  if (!raw) { return { status: "needs_review", rating: null, comment: "", reason: "empty" }; }
  const text = raw.replace(SHIPMENT_LIKE, " ");
  const tokens: { start: number; end: number; value: string }[] = [];
  NUMBER.lastIndex = 0;
  let m: RegExpExecArray | null;
  while ((m = NUMBER.exec(text)) !== null) { tokens.push({ start: m.index, end: m.index + m[0].length, value: m[1] }); }

  if (tokens.length === 0) {
    const c = cleanComment(raw);
    return c ? { status: "comment_only", rating: null, comment: c, reason: "text_without_rating" }
             : { status: "needs_review", rating: null, comment: "", reason: "no_rating_no_text" };
  }

  const strong: typeof tokens = [], quantity: typeof tokens = [], plain: typeof tokens = [];
  for (const t of tokens) {
    if (t.start > 0 && text[t.start - 1] === "-" && (t.start === 1 || !/[A-Za-z0-9ÆØÅæøå]/.test(text[t.start - 2]))) {
      return { status: "needs_review", rating: null, comment: "", reason: "negative_number" };
    }
    const before = text.substring(0, t.start);
    const after = text.substring(t.end);
    const tail = before.slice(-40);
    if (AFTER_QUANTITY.test(after) || BEFORE_QUANTITY.test(tail)) { quantity.push(t); }
    else if (BEFORE_RATING.test(tail) || AFTER_RATING.test(after)) { strong.push(t); }
    else { plain.push(t); }
  }

  let cand: { start: number; end: number; value: string } | null = null;
  if (strong.length === 1) { cand = strong[0]; }
  else if (strong.length > 1) { return { status: "needs_review", rating: null, comment: "", reason: "multiple_rating_phrases" }; }
  else if (plain.length === 1 && text.replace(/^\s+/, "").startsWith(plain[0].value)) { cand = plain[0]; }
  else if (plain.length === 1 && quantity.length === 0 && !hasLetters(text.replace(plain[0].value, ""))) { cand = plain[0]; }
  else {
    return { status: "needs_review", rating: null, comment: "",
             reason: (plain.length || quantity.length) ? "ambiguous_numbers" : "no_rating" };
  }

  const value = parseFloat(cand.value.replace(",", "."));
  if (!(value >= 1 && value <= 5)) { return { status: "needs_review", rating: null, comment: "", reason: "out_of_range" }; }
  const parts = cand.value.split(/[.,]/);
  if (parts.length > 1 && parts[1].length > 2) {
    return { status: "needs_review", rating: null, comment: "", reason: "too_many_decimals" };
  }
  const before = text.substring(0, cand.start);
  const after = text.substring(cand.end).replace(AFTER_RATING, "");
  const comment = PURE_RATING_PHRASE.test(before.trim()) ? cleanComment(after) : cleanComment(raw);
  return { status: "rating", rating: Math.round(value * 100) / 100, comment: comment, reason: strong.length === 1 ? "context_rating" : "leading_number" };
}

function normalizePhone(value: string): string {
  if (value === null || value === undefined) { return ""; }
  const s = String(value).replace(/[\s\-().]/g, "");
  if (!s) { return ""; }
  const intl = (digits: string): string => {
    if (!/^\d+$/.test(digits)) { return ""; }
    if (digits.startsWith("45")) { return digits.length === 10 ? "+" + digits : ""; }
    return digits.length >= 8 && digits.length <= 15 ? "+" + digits : "";
  };
  if (s.startsWith("+")) { return intl(s.substring(1)); }
  if (!/^\d+$/.test(s)) { return ""; }
  if (s.startsWith("00")) { return intl(s.substring(2)); }
  if (s.length === 8) { return "+45" + s; }
  if (s.length === 10 && s.startsWith("45")) { return "+" + s; }
  return "";
}
