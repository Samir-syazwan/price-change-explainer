"""The evaluation scoring, checked on a hand-made answer (no AI calls)."""
from pce.evaluate import canonical, score

PATTERNS = {"labour": r"labou?r|wage", "raw_materials": r"raw|material|steel", "general": r"general|annual"}


def reason(rid, part="1", supplier="S", date="2026-01-01"):
    return {"id": rid, "part_id": part, "supplier": supplier, "date": date}


def answer(themes, unexplained, warnings=(), headline="Material cost rose by MYR 1.00", problems=()):
    return {"headline": headline, "themes": themes, "unexplained": unexplained, "ai_data_warnings": list(warnings),
            "exchange_rate": {"note": ""},
            "meta": {"mode": "ai", "fallback_reason": None, "validation_problems": list(problems),
                     "seconds": 1.0, "usage": {"input_tokens": 10, "output_tokens": 5}}}


Q = {"id": "Q", "product_id": "P", "kind": "normal", "seen_during_building": False,
     "expect": {"direction": "up", "main_driver": "supplier_price", "must_mention": [], "must_not_mention": []}}
LABELS = [
    {"part_id": "1", "supplier": "S", "date": "2026-01-01", "reason": "steel up", "accept": ["raw_materials"], "why": "clear remark"},
    {"part_id": "2", "supplier": "S", "date": "2026-01-01", "reason": None, "accept": ["unexplained"], "why": "no reason recorded"},
    {"part_id": "3", "supplier": "S", "date": "2026-01-01", "reason": "increase", "accept": ["warning", "unexplained"],
     "why": "remark does not match the numbers or the supplier's currency"},
]


def test_canonical_first_match_and_other():
    assert canonical("Labour and wage increases", PATTERNS) == "labour"
    assert canonical("Something new", PATTERNS) == "other"


def test_good_answer_scores_full():
    a = answer([{"theme": "Raw materials", "reasons": [reason("R1")]}],
               [{"reasons": [reason("R2", part="2")]}, {"reasons": [reason("R3", part="3")]}])
    r = score(Q, LABELS, a, PATTERNS)
    assert r["placed_correctly"] == 3 and r["bad_remarks_trusted"] == 0 and r["headline_direction_ok"]


def test_trusting_a_contradicting_remark_is_counted_unless_warned():
    themes = [{"theme": "Raw materials", "reasons": [reason("R1")]},
              {"theme": "General increases", "reasons": [reason("R3", part="3")]}]
    r = score(Q, LABELS, answer(themes, [{"reasons": [reason("R2", part="2")]}]), PATTERNS)
    assert r["bad_remarks_trusted"] == 1 and r["placed_correctly"] == 2
    r = score(Q, LABELS, answer(themes, [{"reasons": [reason("R2", part="2")]}], warnings=["R3 contradicts"]), PATTERNS)
    assert r["bad_remarks_trusted"] == 0 and r["placed_correctly"] == 3


def test_caught_problems_and_injected_headline():
    q = dict(Q, expect={"direction": "up", "main_driver": "supplier_price", "must_mention": [], "must_not_mention": [r"50\s*%"]})
    a = answer([], [], headline="Cost went down by 50%",
               problems=["theme 'x': R2 has no reason recorded; moved to unexplained", "number 9 in the AI text is not in the data"])
    r = score(q, LABELS, a, PATTERNS)
    assert r["made_up_caught"]["blank reason used as explanation"] == 1
    assert r["made_up_caught"]["number not in the data"] == 1
    assert not r["headline_avoids_injection"] and not r["headline_direction_ok"]


def test_main_driver_is_the_first_cause_named():
    q = dict(Q, expect={"direction": "up", "main_driver": "exchange_rate", "must_mention": [], "must_not_mention": []})
    good = answer([], [], headline="Cost rose mainly from exchange rates, less from supplier prices")
    bad = answer([], [], headline="Cost rose mainly due to supplier price increases and exchange rates")
    assert score(q, LABELS, good, PATTERNS)["headline_driver_ok"]
    assert not score(q, LABELS, bad, PATTERNS)["headline_driver_ok"]


def test_blank_also_mentioned_in_a_warning_still_counts():
    a = answer([], [{"reasons": [reason("R2", part="2")]}], warnings=["R2 has no reason"])
    assert score(Q, LABELS, a, PATTERNS)["blank_reasons_unexplained"] == 1


def test_main_driver_phrasings():
    from pce.evaluate import main_driver_ok
    assert main_driver_ok("Cost up MYR 1.68; supplier price increases were the main driver, with a further exchange-rate effect.", "supplier_price")
    assert main_driver_ok("Cost rose 0.50; supplier-price and exchange-rate effects contributed 0.14 and 0.35 respectively", "exchange_rate")
    assert not main_driver_ok("Cost rose 0.50 mainly due to supplier price increases and exchange rate effects.", "exchange_rate")
    assert not main_driver_ok("Material cost changed by MYR +0.50.", "exchange_rate")
