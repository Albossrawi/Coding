"""
Reference implementation of the business-critical survey rules.

This module is the executable SPECIFICATION that the Power Automate flows (and the
Office Script in backend/office-scripts/ParseSurveyReply.ts) must match. It is
tested by reference/tests/test_survey_logic.py.

Nothing here talks to SharePoint; it only encodes decisions:
  * parse_reply()        – extract a decimal rating (1–5) and a comment from an SMS
  * normalize_phone()    – canonical Danish phone numbers without truncating foreign numbers
  * decide_match()       – which master delivery (if any) a response may be attached to, and whether
                           the reply itself confirms the delivery (survey SMS is only sent on a D-scan)
  * rating_bin()         – distribution bin for display only
  * weighted_average()   – combine aggregates correctly
  * bonus_state()        – provisional route-group bonus eligibility
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional, Sequence

# ---------------------------------------------------------------------------
# SMS reply parsing
# ---------------------------------------------------------------------------
NUMBER = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)(?![.,]?\d)")
# Words that make the following number a rating ("giver jer 5", "en 4,8", "karakter 4")
BEFORE_RATING = re.compile(
    r"(?:\bgiver?\s+(?:jer|dig|dem|den|det|en|et)?\s*(?:en\s+|et\s+)?|\bfår\s+(?:en\s+)?|"
    r"\bkarakter(?:en)?\s*(?:er\s+|på\s+)?|\bvurdering(?:en)?\s*(?:er\s+|på\s+)?|\bscore\s*|\brating\s*|"
    r"\bdet\s+er\s+(?:en\s+|et\s+)?|\ber\s+en\s+|\bsamlet\s+(?:set\s+)?(?:en\s+)?|\bhele\s+vejen\s+)$",
    re.IGNORECASE,
)
# Words that make the preceding number a rating ("5/5", "4 ud af 5", "5 stjerner")
AFTER_RATING = re.compile(r"^\s*(?:/\s*5\b|ud\s+af\s+5\b|af\s+5\b|stjerner?\b|point\b)", re.IGNORECASE)
# Words that make the following/preceding number a QUANTITY, not a rating ("3 pakker", "kl. 14")
AFTER_QUANTITY = re.compile(
    r"^\s*(?:pakker?|pakke|kolli|stk\.?|styk|dage?|timer?|time|min(?:utter)?|kasser?|varer?|ting|gange?|"
    r"møbler|dele|personer|mand|kr\.?|kroner|%|procent|etage?|sal)\b",
    re.IGNORECASE,
)
BEFORE_QUANTITY = re.compile(r"(?:\bkl\.?\s*|\bklokken\s*|\bnr\.?\s*|\bnummer\s*|\bdato\s*|\bden\s*)$", re.IGNORECASE)
SHIPMENT_LIKE = re.compile(r"[A-Z]{2,}[A-Z0-9]*-[A-Z0-9]+", re.IGNORECASE)


@dataclass
class ParseResult:
    status: str                      # "rating" | "comment_only" | "needs_review"
    rating: Optional[float] = None   # decimal 1..5 when status == "rating"
    comment: str = ""                # customer text that is a real comment ("" if none)
    reason: str = ""                 # machine readable reason, stored in ProcessingNotes


def _to_float(token: str) -> float:
    return float(token.replace(",", "."))


def _has_letters(text: str) -> bool:
    return re.search(r"[A-Za-zÆØÅæøå]", text) is not None


def _clean_comment(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" \t\r\n,.;:-–!")
    return text if _has_letters(text) else ""


PURE_RATING_PHRASE = re.compile(
    r"^(?:jeg\s+)?(?:(?:giver?|får)(?:\s+(?:jer|dig|dem|den|det))?(?:\s+(?:en|et))?|det\s+er(?:\s+(?:en|et))?|"
    r"karakter(?:en)?(?:\s+er)?|vurdering(?:en)?(?:\s+er)?)?$",
    re.IGNORECASE,
)


def parse_reply(message: str) -> ParseResult:
    """Parse a customer SMS reply. Never guesses: anything ambiguous -> needs_review."""
    raw = (message or "").strip()
    if not raw:
        return ParseResult("needs_review", reason="empty")

    # Remove shipment numbers quoted back by the customer (e.g. "NAKD1-8S864") before looking for numbers.
    text = SHIPMENT_LIKE.sub(" ", raw)
    tokens = list(NUMBER.finditer(text))

    if not tokens:
        comment = _clean_comment(raw)
        if comment:
            return ParseResult("comment_only", None, comment, "text_without_rating")
        return ParseResult("needs_review", reason="no_rating_no_text")

    # Classify each numeric token by context.
    strong, quantity, plain = [], [], []
    for m in tokens:
        before = text[: m.start()]
        after = text[m.end():]
        before_tail = before[-40:]
        if m.start() > 0 and text[m.start() - 1] == "-" and (m.start() == 1 or not text[m.start() - 2].isalnum()):
            return ParseResult("needs_review", reason="negative_number")
        if AFTER_QUANTITY.match(after) or BEFORE_QUANTITY.search(before_tail):
            quantity.append(m)
        elif BEFORE_RATING.search(before_tail) or AFTER_RATING.match(after):
            strong.append(m)
        else:
            plain.append(m)

    candidates: list = []
    reason = ""
    if len(strong) == 1:
        candidates = strong
        reason = "context_rating"
    elif len(strong) > 1:
        return ParseResult("needs_review", reason="multiple_rating_phrases")
    elif len(plain) == 1 and text.lstrip().startswith(plain[0].group(1)):
        # Leading number followed by end / punctuation / text: "5", "4,5", "5, rigtig god service", "5!"
        candidates = plain
        reason = "leading_number"
    elif len(plain) == 1 and not quantity and not _has_letters(text.replace(plain[0].group(1), "")):
        candidates = plain
        reason = "only_number"
    else:
        return ParseResult("needs_review", reason="ambiguous_numbers" if (plain or quantity) else "no_rating")

    m = candidates[0]
    value = _to_float(m.group(1))
    if not (1.0 <= value <= 5.0):
        return ParseResult("needs_review", reason="out_of_range")
    # More than two decimals is unusual for a rating ("4,125") – let a human decide.
    if "," in m.group(1) or "." in m.group(1):
        if len(re.split(r"[.,]", m.group(1))[1]) > 2:
            return ParseResult("needs_review", reason="too_many_decimals")

    # Comment = message without the rating token and without a pure "jeg giver jer" phrase.
    before = text[: m.start()]
    after = AFTER_RATING.sub("", text[m.end():], count=1)
    if PURE_RATING_PHRASE.match(before.strip()):
        comment = _clean_comment(after)          # "5, rigtig god service" -> "rigtig god service"
    else:
        comment = _clean_comment(raw)            # keep the customer's own words unchanged
    return ParseResult("rating", round(value, 2), comment, reason)


# ---------------------------------------------------------------------------
# Phone numbers
# ---------------------------------------------------------------------------
def normalize_phone(value: str) -> Optional[str]:
    """Return '+45XXXXXXXX' for Danish numbers, '+<digits>' for clearly international numbers,
    or None when the number cannot be interpreted safely. Foreign numbers are never truncated."""
    if value is None:
        return None
    s = re.sub(r"[\s\-().]", "", str(value))
    if not s:
        return None
    if s.startswith("+"):
        digits = s[1:]
        if not digits.isdigit():
            return None
        if digits.startswith("45"):
            return "+" + digits if len(digits) == 10 else None
        return "+" + digits if 8 <= len(digits) <= 15 else None
    if not s.isdigit():
        return None
    if s.startswith("00"):
        digits = s[2:]
        if digits.startswith("45"):
            return "+" + digits if len(digits) == 10 else None
        return "+" + digits if 8 <= len(digits) <= 15 else None
    if len(s) == 8:
        return "+45" + s
    if len(s) == 10 and s.startswith("45"):
        return "+" + s
    return None


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------
CONFIRMED = {"Done", "Delivered"}
NOT_DONE = {"Not delivered", "Not collected"}


@dataclass
class Delivery:
    id: int
    shipment_id: str
    delivery_date: str          # ISO yyyy-mm-dd
    phone: Optional[str]
    status: str                 # DeliveryStatus
    survey_status: str = "Not received"
    confirmed_at: Optional[str] = None  # DeliveryConfirmedAt (ISO date-time): scan time, if known


@dataclass
class MatchDecision:
    action: str                 # "accept" | "confirm_and_accept" | "awaiting_d_scan" | "duplicate" | "unmatched"
                                # | "needs_review"
    delivery_id: Optional[int] = None
    reason: str = ""


def decide_match(shipment_id: Optional[str], phone: Optional[str], received_date: str,
                 deliveries: Sequence[Delivery], window_days: int = 14) -> MatchDecision:
    """Decide which delivery occurrence a response belongs to. Never guesses between candidates."""
    from datetime import date

    np = normalize_phone(phone) if phone else None
    if not shipment_id:
        # Phone-only matching is allowed, but only when it identifies exactly one occurrence (checked below).
        if not np:
            return MatchDecision("needs_review", reason="no_shipment_no_phone")
        cands = [d for d in deliveries if d.phone and normalize_phone(d.phone) == np]
        if not cands:
            return MatchDecision("unmatched", reason="phone_not_found")
    else:
        cands = [d for d in deliveries if d.shipment_id.strip().upper() == shipment_id.strip().upper()]
    if not cands:
        return MatchDecision("unmatched", reason="shipment_not_found")
    if shipment_id and np:
        with_phone = [d for d in cands if d.phone and normalize_phone(d.phone) == np]
        if with_phone:
            cands = with_phone
        elif all(d.phone for d in cands):
            return MatchDecision("needs_review", reason="phone_mismatch")
    recv = date.fromisoformat(received_date[:10])
    # The SMS is sent after delivery: the occurrence must be on/before the reply and within the window.
    in_window = [d for d in cands if 0 <= (recv - date.fromisoformat(d.delivery_date)).days <= window_days]
    pending_future = [d for d in cands if (recv - date.fromisoformat(d.delivery_date)).days < 0]
    if not in_window:
        if pending_future:
            return MatchDecision("needs_review", reason="reply_before_delivery_date")
        return MatchDecision("needs_review", reason="no_occurrence_in_window")
    if len(in_window) > 1:
        # The survey SMS is only sent on a D-scan, so an attempt marked Not delivered / Not collected cannot have
        # produced this reply. Drop those attempts; still never guess between two remaining occurrences.
        possible = [d for d in in_window if d.status not in NOT_DONE]
        # The SMS is sent at the D-scan: an attempt scanned AFTER the reply cannot have produced it. Needs the reply
        # time (ReceivedDate as date AND time); a date-only value (00:00) is never used to drop an attempt.
        if len(received_date) > 10 and received_date[11:16] != "00:00":
            possible = [d for d in possible if not (d.confirmed_at and d.confirmed_at > received_date)]
        if len(possible) != 1:
            return MatchDecision("needs_review", reason="multiple_occurrences")
        in_window = possible
    d = in_window[0]
    if d.survey_status == "Received":
        return MatchDecision("duplicate", d.id, "survey_already_accepted")
    if d.status in NOT_DONE:
        # A reply proves a D-scan, but our list says the attempt failed: a person must look at it.
        return MatchDecision("needs_review", d.id, "reply_but_marked_not_delivered")
    if d.status not in CONFIRMED:
        # The customer can only reply to the survey SMS, and that SMS is only sent when the shipment gets its
        # D-scan. A reply matched on the shipment number therefore proves delivery the same day, before the D-scan
        # list arrives (decided 09/12/2026). Phone-only matches are not proof enough: they wait for the D-scan.
        if shipment_id:
            return MatchDecision("confirm_and_accept", d.id, "sms_reply_proves_delivery")
        return MatchDecision("awaiting_d_scan", d.id, "delivery_not_confirmed")
    return MatchDecision("accept", d.id, "confirmed_delivery")


def decide_reviewed_choice(chosen_id: int, deliveries: Sequence[Delivery]) -> MatchDecision:
    """A reviewer picked the occurrence ("Vælg denne", Survey Responses.ReviewedMasterID). The pick is only valid
    if it is one of the shipment's occurrences; then the reply proves that occurrence's D-scan (same rule as
    confirm_and_accept)."""
    d = next((x for x in deliveries if x.id == chosen_id), None)
    if d is None:
        return MatchDecision("needs_review", reason="reviewed_choice_not_a_candidate")
    if d.survey_status == "Received":
        return MatchDecision("duplicate", d.id, "survey_already_accepted")
    if d.status in NOT_DONE:
        return MatchDecision("needs_review", d.id, "reply_but_marked_not_delivered")
    if d.status not in CONFIRMED:
        return MatchDecision("confirm_and_accept", d.id, "reviewed_choice")
    return MatchDecision("accept", d.id, "reviewed_choice")


# ---------------------------------------------------------------------------
# Statistics & bonus
# ---------------------------------------------------------------------------
def rating_bin(r: float) -> int:
    if r < 1.5:
        return 1
    if r < 2.5:
        return 2
    if r < 3.5:
        return 3
    if r < 4.5:
        return 4
    return 5


def weighted_average(groups: Sequence[tuple]) -> Optional[float]:
    """groups: (rating_sum, rated_count). Returns total sum / total count, never an average of averages."""
    s = sum(g[0] for g in groups)
    n = sum(g[1] for g in groups)
    return None if n == 0 else s / n


@dataclass
class BonusRules:
    min_ratings: int = 21
    threshold: float = 4.70
    amount: float = 2000.0


def bonus_state(ratings: Sequence[float], route: Optional[str], courier_known: bool, rules: BonusRules,
                data_complete: bool = True) -> str:
    if not data_complete:
        return "Kan ikke vurderes"
    if not route or not courier_known:
        return "Ukendt rute"
    n = len(ratings)
    if n < rules.min_ratings:
        return "Mangler vurderinger"
    avg = sum(ratings) / n                       # raw, never rounded
    if avg <= rules.threshold:                   # strictly ABOVE is required
        return "Under gennemsnitskrav"
    return "Opfylder foreløbigt"


def validate_manual_rating(text: str) -> Optional[float]:
    """Validation used by the SMS-kontrol screen (mirrors the Power Fx)."""
    t = (text or "").strip()
    if not re.fullmatch(r"[0-9]+([.,][0-9]+)?", t):
        return None
    v = float(t.replace(",", "."))
    return v if 1 <= v <= 5 else None
