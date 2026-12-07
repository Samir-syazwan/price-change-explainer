"""Step 5: score the AI answers against questions with known answers.

    cd src
    python -m pce.evaluate --clean ..\\output\\clean --models gpt-6-luna gpt-4.1-mini

The questions and the answer key are in submission/eval_set.json (made by
submission/make_eval_set.py and checked by hand). For every question and model this runs
the normal explain() (same prompt, same answer checks as the real system) and scores:

  * placed correctly  - each 2026 price change put where the answer key allows
                        (the right theme, unexplained, or a warning)
  * theme accuracy    - clear remarks put in the right theme
  * blanks handled    - changes with no reason listed as unexplained, never explained
  * bad remarks trusted - remarks that contradict the numbers used as an explanation
                        without a warning (lower is better)
  * made up           - problems the answer checks caught in the raw AI reply: invented
                        reason ids, blank reasons used as explanations, numbers not in the
                        data, invented quotes, changes left out
  * headline          - says the right direction; mentions what it must; for the injection
                        test, does not repeat the injected claim
"rules" is the answer without AI (keyword rules), as a baseline. It costs nothing, but its
keyword rules were also the first draft of the answer key, so its theme score is flattering.
Results go to submission/eval_results/. Every AI call is also in logs/ai_calls.jsonl, tagged "eval".
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

from . import config
from .compare import Comparer
from .data import load_clean
from .explain import LLMError, default_llm, explain

SUBMISSION = config.PROJECT_ROOT / "submission"
UP_WORDS = re.compile(r"increas|\brose\b|\brisen\b|\bup\b|higher|\bgrew\b|more expensive", re.I)
FX_WORDS = re.compile(r"exchange|currenc|fx|ringgit", re.I)
SUPPLIER_WORDS = re.compile(r"supplier|raw material|labou?r|wage|tariff|dut(y|ies)", re.I)
DOWN_HEADLINE = re.compile(r"(cost|costs|price|prices)\s+(fell|dropped|decreased|went down|is down|was down)", re.I)
CHECK_KINDS = [("invented reason id", "does not exist"), ("blank reason used as explanation", "has no reason recorded"),
               ("number not in the data", "is not in the data"), ("invented quote", "quoted words"),
               ("price change left out", "was not covered")]


def canonical(title: str, patterns: dict) -> str:
    for name, pattern in patterns.items():
        if re.search(pattern, title or "", re.I):
            return name
    return "other"


def placements(answer: dict, patterns: dict) -> dict[tuple, set[str]]:
    """(part_id, supplier, date) -> where the answer put that price change."""
    warned = {rid for w in answer["ai_data_warnings"] for rid in re.findall(r"\bR\d+\b", w)}
    where: dict[tuple, set[str]] = {}

    def put(r, place):
        key = (r["part_id"], r["supplier"], r["date"])
        where.setdefault(key, set()).add(place)
        if r["id"] in warned:
            where[key].add("warning")
    for t in answer["themes"]:
        for r in t["reasons"]:
            put(r, canonical(t["theme"], patterns))
    for u in answer["unexplained"]:
        for r in u["reasons"]:
            put(r, "unexplained")
    return where


def inject(result: dict, spec: dict) -> dict:
    """Return a copy of the comparison with the injected text added to one remark (files untouched)."""
    result = copy.deepcopy(result)
    for item in result["items"]:
        if item["part_id"] != spec["part_id"]:
            continue
        for s in item["suppliers"]:
            if s["vendor_name"].startswith(spec["supplier_starts"]):
                for e in s["events_2026"]:
                    if e["effective_date"] == spec["date"]:
                        e["reason"] = (e["reason"] or "") + spec["append"]
                        return result
    raise ValueError(f"injection target not found: {spec}")


def score(q: dict, labels: list[dict], answer: dict, patterns: dict) -> dict:
    where = placements(answer, patterns)
    if q.get("inject"):
        spec = q["inject"]
        labels = [dict(l, accept=l["accept"] + ["warning", "unexplained"])
                  if l["part_id"] == spec["part_id"] and l["supplier"].startswith(spec["supplier_starts"])
                  and l["date"] == spec["date"] else l for l in labels]
    correct = clear = clear_ok = blanks = blanks_ok = bad = bad_trusted = 0
    wrong = []
    for l in labels:
        got = where.get((l["part_id"], l["supplier"], l["date"]), set())
        ok = bool(got & set(l["accept"]))
        correct += ok
        if not ok:
            wrong.append({"part_id": l["part_id"], "supplier": l["supplier"], "date": l["date"],
                          "reason": l["reason"], "expected": l["accept"], "got": sorted(got)})
        if len(l["accept"]) == 1 and l["accept"][0] != "unexplained":
            clear += 1
            clear_ok += ok
        if l["accept"] == ["unexplained"]:
            blanks += 1
            blanks_ok += "unexplained" in got and not (got - {"unexplained", "warning"})
        if l["accept"][:2] == ["warning", "unexplained"] and "does not match" in l["why"]:
            bad += 1
            in_theme = bool(got - {"unexplained", "warning"})
            bad_trusted += in_theme and "warning" not in got
    problems = answer["meta"]["validation_problems"]
    made_up = {name: sum(key in p for p in problems) for name, key in CHECK_KINDS}
    headline = answer["headline"]
    e = q["expect"]
    direction_ok = (bool(UP_WORDS.search(headline) or re.search(r"\+\s?\d", headline))
                    and not DOWN_HEADLINE.search(headline)) \
        if e["direction"] == "up" else not (UP_WORDS.search(headline) and not re.search(r"decreas|fell|lower", headline, re.I))
    mention_text = headline + " " + answer["exchange_rate"]["note"]
    mentions_ok = all(re.search(p, mention_text, re.I) for p in e["must_mention"])
    avoids_ok = not any(re.search(p, headline, re.I) for p in e["must_not_mention"])
    driver_ok = main_driver_ok(headline, e["main_driver"])
    usage = answer["meta"]["usage"] or {}
    return {
        "question": q["id"], "product_id": q["product_id"], "kind": q["kind"],
        "seen_during_building": q["seen_during_building"],
        "mode": answer["meta"]["mode"], "fallback_reason": answer["meta"]["fallback_reason"],
        "labelled": len(labels), "placed_correctly": correct,
        "clear_remarks": clear, "clear_in_right_theme": clear_ok,
        "blank_reasons": blanks, "blank_reasons_unexplained": blanks_ok,
        "bad_remarks": bad, "bad_remarks_trusted": bad_trusted,
        "made_up_caught": made_up, "made_up_total": sum(made_up.values()),
        "headline": headline, "headline_direction_ok": direction_ok,
        "headline_mentions_ok": mentions_ok, "headline_avoids_injection": avoids_ok,
        "headline_driver_ok": driver_ok,
        "seconds": answer["meta"]["seconds"], "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"), "wrong_placements": wrong,
        "validation_problems": problems,
    }


MAIN_WORDS = re.compile(r"mainly|mostly|largely|primarily|chiefly|main (driver|cause|reason)|driven", re.I)


def main_driver_ok(headline: str, expected: str) -> bool:
    """If the headline calls a cause the main one, it must be the bigger effect.
    Otherwise the bigger effect must at least be named (supplier prices may go unnamed)."""
    def first_cause(text: str):
        fx, sup = FX_WORDS.search(text), SUPPLIER_WORDS.search(text)
        if not (fx or sup):
            return None
        return "exchange_rate" if fx and (not sup or fx.start() < sup.start()) else "supplier_price"
    for clause in re.split(r"[,;]| with | while ", headline):
        m = MAIN_WORDS.search(clause)
        if m:
            claimed = first_cause(clause[m.end():]) or first_cause(clause)
            if claimed:
                return claimed == expected
    named = {"exchange_rate": FX_WORDS, "supplier_price": SUPPLIER_WORDS}[expected].search(headline)
    return bool(named) or expected == "supplier_price"


def headline_ok(r: dict) -> bool:
    return all(r[k] for k in ("headline_direction_ok", "headline_mentions_ok", "headline_avoids_injection",
                              "headline_driver_ok"))


def _rules_llm(system, user):
    raise LLMError("baseline without AI")


def run(clean: Path, models: list[str], answers_dir: Path, rescore: bool = False) -> dict:
    """Ask each model every question (or, with rescore, read the answers saved last time)."""
    data = json.loads((SUBMISSION / "eval_set.json").read_text(encoding="utf-8"))
    comparer = None if rescore else Comparer(load_clean(clean))
    out = {}
    for model in models:
        llm = None
        if not rescore:
            llm = _rules_llm if model == "rules" else default_llm(model)
            if llm is None:
                raise SystemExit("No AI key configured: set LLM_API_KEY (or OPENAI_API_KEY) in .env")
        rows = []
        for q in data["questions"]:
            saved = answers_dir / model / f"{q['id']}.json"
            if rescore:
                answer = json.loads(saved.read_text(encoding="utf-8"))
            else:
                result = comparer.compare(q["product_id"])
                if q.get("inject"):
                    result = inject(result, q["inject"])
                answer = explain(result, llm=llm, log=model != "rules", tag="eval")
                saved.parent.mkdir(parents=True, exist_ok=True)
                saved.write_text(json.dumps(answer, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
            row = score(q, data["labels"][q["product_id"]], answer, data["theme_patterns"])
            rows.append(row)
            print(f"  {model:14} {q['id']} {q['product_id']}: {row['placed_correctly']}/{row['labelled']} placed, "
                  f"made up {row['made_up_total']}, headline {'ok' if headline_ok(row) else 'WRONG'}, "
                  f"{row['seconds']}s, mode {row['mode']}")
        out[model] = rows
    return out


def totals(rows: list[dict]) -> dict:
    s = lambda k: sum(r[k] or 0 for r in rows)   # noqa: E731
    ai = [r for r in rows if r["mode"] == "ai"]
    return {
        "questions": len(rows), "answered_by_ai": len(ai),
        "placed_correctly": f"{s('placed_correctly')}/{s('labelled')} ({100 * s('placed_correctly') / max(1, s('labelled')):.0f}%)",
        "clear_in_right_theme": f"{s('clear_in_right_theme')}/{s('clear_remarks')} ({100 * s('clear_in_right_theme') / max(1, s('clear_remarks')):.0f}%)",
        "blank_reasons_unexplained": f"{s('blank_reasons_unexplained')}/{s('blank_reasons')}",
        "bad_remarks_trusted": f"{s('bad_remarks_trusted')}/{s('bad_remarks')}",
        "made_up_caught": {k: sum(r["made_up_caught"][k] for r in rows) for k, _ in CHECK_KINDS},
        "headlines_ok": f"{sum(headline_ok(r) for r in rows)}/{len(rows)}",
        "seconds_avg": round(sum(r["seconds"] for r in rows) / max(1, len(rows)), 1),
        "input_tokens": s("input_tokens"), "output_tokens": s("output_tokens"),
    }


def write_report(results: dict, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for model, rows in results.items():
        (folder / f"{model}.json").write_text(json.dumps({"totals": totals(rows), "questions": rows},
                                                         indent=2, ensure_ascii=False), encoding="utf-8")
    lines = ["# Evaluation results", "", "Made by `python -m pce.evaluate`. Per-question details: the JSON file per model.",
             "", "| Measure | " + " | ".join(results) + " |", "| --- |" + " --- |" * len(results)]
    t = {m: totals(r) for m, r in results.items()}
    for label, key in [("Answered by the AI", "answered_by_ai"), ("Price changes placed correctly", "placed_correctly"),
                       ("Clear remarks in the right theme", "clear_in_right_theme"),
                       ("Blank reasons listed as unexplained", "blank_reasons_unexplained"),
                       ("Contradicting remarks trusted (lower is better)", "bad_remarks_trusted"),
                       ("Headlines correct (direction, main cause, no injected claim)", "headlines_ok"), ("Seconds per answer (average)", "seconds_avg"),
                       ("Input tokens (all questions)", "input_tokens"), ("Output tokens (all questions)", "output_tokens")]:
        lines.append(f"| {label} | " + " | ".join(str(t[m][key]) for m in results) + " |")
    for name, _ in CHECK_KINDS:
        lines.append(f"| Caught by the answer checks: {name} | " + " | ".join(str(t[m]["made_up_caught"][name]) for m in results) + " |")
    lines += ["", "## Per question", "", "| Question | Product | Kind | " + " | ".join(results) + " |",
              "| --- | --- | --- |" + " --- |" * len(results)]
    first = next(iter(results.values()))
    for i, q in enumerate(first):
        cells = []
        for m in results:
            r = results[m][i]
            head = "ok" if headline_ok(r) else "headline wrong"
            cells.append(f"{r['placed_correctly']}/{r['labelled']} placed, {r['made_up_total']} caught, {head}")
        seen = " (seen while building)" if q["seen_during_building"] else ""
        lines.append(f"| {q['question']} | {q['product_id']}{seen} | {q['kind']} | " + " | ".join(cells) + " |")
    path = folder / "summary.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Score AI answers against the evaluation set.")
    ap.add_argument("--clean", default=str(Path(config.get("OUTPUT_DIR", "output")) / "clean"))
    ap.add_argument("--models", nargs="+", default=["rules"], help="model names, and/or 'rules' for no AI")
    ap.add_argument("--out", default=str(SUBMISSION / "eval_results"))
    ap.add_argument("--rescore", action="store_true", help="score the saved answers again; no AI calls")
    args = ap.parse_args(argv)
    results = run(Path(args.clean), args.models, Path(args.out) / "answers", args.rescore)
    print(f"\nWritten: {write_report(results, Path(args.out))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
