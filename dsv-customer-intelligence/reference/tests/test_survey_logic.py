"""Executable acceptance tests for the survey business rules (run: python3 -m pytest reference/tests -q
or python3 reference/tests/test_survey_logic.py)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from survey_logic import (BonusRules, Delivery, bonus_state, decide_match, decide_reviewed_choice, normalize_phone, parse_reply,  # noqa: E402
                          rating_bin, validate_manual_rating, weighted_average)


def check(name, got, want):
    assert got == want, f"{name}: got {got!r}, want {want!r}"


# --- Parser: the examples from the specification -----------------------------------------
PARSER_CASES = [
    ("5", "rating", 5.0, ""),
    ("4", "rating", 4.0, ""),
    ("4,5", "rating", 4.5, ""),
    ("4.5", "rating", 4.5, ""),
    ("4,75", "rating", 4.75, ""),
    ("Jeg giver jer 5", "rating", 5.0, ""),
    ("Det er en 4,8", "rating", 4.8, ""),
    ("5, rigtig god service", "rating", 5.0, "rigtig god service"),
    ("Fantastisk service", "comment_only", None, "Fantastisk service"),
    ("Jeg fik 3 pakker, men giver jer 5", "rating", 5.0, "Jeg fik 3 pakker, men giver jer 5"),
    # extra safety cases
    ("5!", "rating", 5.0, ""),
    ("  4,5  ", "rating", 4.5, ""),
    ("5/5", "rating", 5.0, ""),
    ("4 stjerner", "rating", 4.0, ""),
    ("Kom kl. 14, men jeg giver 4", "rating", 4.0, "Kom kl. 14, men jeg giver 4"),
]
REVIEW_CASES = [
    ("6", "out_of_range"),
    ("0", "out_of_range"),
    ("-3", "negative_number"),
    ("5,5", "out_of_range"),
    ("Jeg fik 3 pakker", "ambiguous_numbers"),
    ("2 og 5", "ambiguous_numbers"),
    ("4,125", "too_many_decimals"),
    ("", "empty"),
    ("!!!", "no_rating_no_text"),
    ("Jeg giver 4 og min mand giver 5", "multiple_rating_phrases"),
]


def test_parser_accepts():
    for msg, status, rating, comment in PARSER_CASES:
        r = parse_reply(msg)
        check(f"status {msg!r}", r.status, status)
        check(f"rating {msg!r}", r.rating, rating)
        check(f"comment {msg!r}", r.comment, comment)


def test_parser_reviews():
    for msg, reason in REVIEW_CASES:
        r = parse_reply(msg)
        check(f"status {msg!r}", r.status, "needs_review")
        check(f"reason {msg!r}", r.reason, reason)
        assert r.rating is None


def test_shipment_number_is_not_a_rating():
    r = parse_reply("NAKD1-8S864")
    check("shipment only", r.status, "comment_only")
    r = parse_reply("5 NAKD1-8S864")
    check("leading rating with shipment", (r.status, r.rating), ("rating", 5.0))


# --- Phone normalisation --------------------------------------------------------------------
def test_phone():
    check("+45 spaced", normalize_phone("+45 12 34 56 78"), "+4512345678")
    check("0045", normalize_phone("0045 12345678"), "+4512345678")
    check("hyphens", normalize_phone("12-34-56-78"), "+4512345678")
    check("45 prefix no plus", normalize_phone("4512345678"), "+4512345678")
    check("swedish kept whole", normalize_phone("+46 70 123 45 67"), "+46701234567")
    check("00 foreign kept whole", normalize_phone("0046701234567"), "+46701234567")
    check("too short", normalize_phone("123"), None)
    check("+45 seven digits", normalize_phone("+45 1234567"), None)
    check("letters", normalize_phone("abc"), None)


# --- Matching ---------------------------------------------------------------------------------
def test_matching():
    pending = Delivery(1, "NAKD1-8S864", "2026-12-01", "12345678", "Pending")
    done = Delivery(1, "NAKD1-8S864", "2026-12-01", "12345678", "Done")
    accepted = Delivery(1, "NAKD1-8S864", "2026-12-01", "12345678", "Done", "Received")
    # A reply to the survey SMS proves the D-scan (the SMS is only sent on a D-scan): confirm the same day.
    check("before D-scan list", decide_match("NAKD1-8S864", "+4512345678", "2026-12-01T18:05", [pending]).action,
          "confirm_and_accept")
    check("phone-only match waits for D-scan", decide_match(None, "+4512345678", "2026-12-01T18:05", [pending]).action,
          "awaiting_d_scan")
    nd = Delivery(1, "S-2", "2026-12-01", "12345678", "Not delivered")
    check("reply but marked ND", decide_match("S-2", "12345678", "2026-12-01T19:00", [nd]).reason,
          "reply_but_marked_not_delivered")
    retry = [Delivery(1, "S-3", "2026-11-30", "12345678", "Not collected"),
             Delivery(2, "S-3", "2026-12-01", "12345678", "Pending")]
    got = decide_match("S-3", "12345678", "2026-12-01T19:00", retry)
    check("failed attempt dropped", (got.action, got.delivery_id), ("confirm_and_accept", 2))
    two_open = [Delivery(1, "S-4", "2026-11-30", "12345678", "Pending"),
                Delivery(2, "S-4", "2026-12-01", "12345678", "Pending")]
    check("two open attempts", decide_match("S-4", "12345678", "2026-12-01T19:00", two_open).reason,
          "multiple_occurrences")
    check("after D-scan", decide_match("NAKD1-8S864", "+4512345678", "2026-12-02T08:00", [done]).action, "accept")
    check("duplicate", decide_match("nakd1-8s864", "12 34 56 78", "2026-12-02", [accepted]).action, "duplicate")
    check("unmatched", decide_match("XX-1", "12345678", "2026-12-02", [done]).action, "unmatched")
    two = [Delivery(1, "S-1", "2026-11-30", "12345678", "Done"), Delivery(2, "S-1", "2026-12-01", "12345678", "Done")]
    check("two occurrences", decide_match("S-1", "12345678", "2026-12-02", two).reason, "multiple_occurrences")
    check("phone mismatch", decide_match("S-1", "87654321", "2026-12-02", two[:1]).reason, "phone_mismatch")
    check("phone only, two occurrences", decide_match(None, "12345678", "2026-12-02", two).reason, "multiple_occurrences")
    check("phone only, one occurrence", decide_match(None, "+45 12345678", "2026-12-02", [done]).action, "accept")
    check("phone only, unknown", decide_match(None, "87654321", "2026-12-02", [done]).action, "unmatched")
    check("nothing to match on", decide_match(None, None, "2026-12-02", [done]).reason, "no_shipment_no_phone")
    old = Delivery(9, "S-9", "2026-10-01", "12345678", "Done")
    check("outside window", decide_match("S-9", "12345678", "2026-12-02", [old]).reason, "no_occurrence_in_window")
    # NAKD1-8U198 (10/12/2026): Done on 09/12 (Rute 8), planned again 10/12 (Rute 10).
    two_routes = [Delivery(1, "NAKD1-8U198", "2026-12-09", "12345678", "Done", confirmed_at="2026-12-09T11:40"),
                  Delivery(2, "NAKD1-8U198", "2026-12-10", "12345678", "Pending")]
    got = decide_match("NAKD1-8U198", "12345678", "2026-12-09T19:10", two_routes)
    check("reply on 09/12 -> 09/12 attempt", (got.action, got.delivery_id), ("accept", 1))
    check("reply on 10/12 -> review", decide_match("NAKD1-8U198", "12345678", "2026-12-10T19:10", two_routes).reason,
          "multiple_occurrences")
    scanned_later = [Delivery(1, "S-5", "2026-12-09", "12345678", "Pending"),
                     Delivery(2, "S-5", "2026-12-09", "12345678", "Done", confirmed_at="2026-12-09T15:00")]
    got = decide_match("S-5", "12345678", "2026-12-09T12:00", scanned_later)
    check("scan after the reply is dropped", (got.action, got.delivery_id), ("confirm_and_accept", 1))
    check("date-only reply time drops nothing",
          decide_match("S-5", "12345678", "2026-12-09T00:00", scanned_later).reason, "multiple_occurrences")
    # Reviewer picks the occurrence ("Vælg denne")
    check("choice: open attempt", decide_reviewed_choice(2, two_routes).action, "confirm_and_accept")
    check("choice: done attempt", decide_reviewed_choice(1, two_routes).action, "accept")
    check("choice: unknown id", decide_reviewed_choice(99, two_routes).reason, "reviewed_choice_not_a_candidate")


# --- Statistics and bonus ---------------------------------------------------------------------
def test_bins_and_average():
    check("bins", [rating_bin(x) for x in (1, 1.49, 1.5, 2.49, 2.5, 3.49, 3.5, 4.49, 4.5, 5)],
          [1, 1, 2, 2, 3, 3, 4, 4, 5, 5])
    # two groups: 10 ratings averaging 5.0 and 1 rating of 1.0 -> 51/11, not (5+1)/2
    check("weighted", round(weighted_average([(50.0, 10), (1.0, 1)]), 6), round(51 / 11, 6))
    check("empty", weighted_average([]), None)


def test_bonus_table_from_spec():
    rules = BonusRules()
    cases = [
        ([5.0] * 20, "Mangler vurderinger"),                       # 20 ratings, 5.00 -> No
        ([4.70] * 21, "Under gennemsnitskrav"),                    # 21, exactly 4.70 -> No
        ([4.71] * 21, "Opfylder foreløbigt"),                      # 21, 4.71 -> Yes
        ([4.85] * 35, "Opfylder foreløbigt"),                      # 35, 4.85 -> Yes
        ([4.69] * 40, "Under gennemsnitskrav"),                    # 40, 4.69 -> No
    ]
    for ratings, want in cases:
        check(f"bonus {len(ratings)}x{ratings[0]}", bonus_state(ratings, "R12", True, rules), want)
    # raw average just above 4.70 that DISPLAYS as 4,70 still qualifies; just below does not
    just_above = [5.0] * 10 + [4.45] * 11       # avg 4.7119... (displays 4,71)
    check("just above", bonus_state(just_above, "R1", True, rules), "Opfylder foreløbigt")
    tiny_above = [4.70] * 20 + [4.71]            # avg 4.70047... (displays 4,70) -> qualifies
    check("tiny above", bonus_state(tiny_above, "R1", True, rules), "Opfylder foreløbigt")
    tiny_below = [4.70] * 20 + [4.69]            # avg 4.69952... (displays 4,70) -> does not
    check("tiny below", bonus_state(tiny_below, "R1", True, rules), "Under gennemsnitskrav")
    check("unknown route", bonus_state([5.0] * 30, None, True, rules), "Ukendt rute")
    check("unknown courier", bonus_state([5.0] * 30, "R1", False, rules), "Ukendt rute")
    check("incomplete data", bonus_state([5.0] * 30, "R1", True, rules, data_complete=False), "Kan ikke vurderes")
    check("monthly override", bonus_state([4.6] * 15, "R1", True, BonusRules(10, 4.5, 1500)), "Opfylder foreløbigt")


def test_manual_rating_validation():
    check("comma", validate_manual_rating("4,5"), 4.5)
    check("dot", validate_manual_rating("4.5"), 4.5)
    check("int", validate_manual_rating(" 5 "), 5.0)
    for bad in ("0", "-1", "6", "5,01", "abc", "", "4,5,1", "1e1"):
        check(f"reject {bad!r}", validate_manual_rating(bad), None)


if __name__ == "__main__":
    passed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            passed += 1
            print("PASS", name)
    print(f"{passed} test functions passed")
