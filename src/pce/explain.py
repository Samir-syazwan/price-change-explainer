"""Step 3: the AI explanation for procurement, with every claim checked against the data.

How it works:
  1. compare.py has already done all the arithmetic for the product.
  2. build_ai_input() keeps only what the AI needs (the items that changed and their
     2026 remarks) and gives every remark an id such as R12.
  3. The AI (model chosen in .env) groups the remarks into themes and writes short text.
     It cites remarks by id only; it never quotes them and never calculates.
  4. validate() checks the reply: unknown ids are removed, blank reasons cannot be used
     as explanations, every changed item must be covered, any number in the text must
     come from the data, any quoted words must exist in a remark.
  5. The final answer is assembled by code: the original remark words, their source
     (file, sheet, row) and the MYR per theme come from the data, not from the AI.
  6. If the AI is slow, fails or has no key, a rule-based answer is given instead, so
     procurement always gets the comparison and the raw reasons.
Every call is logged to logs/ai_calls.jsonl (input, output, tokens, time; no key).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .compare import Comparer
from .data import load_clean

PROMPT_VERSION = "explain_v1"
PROMPT_FILE = config.resource_root() / "prompts" / f"{PROMPT_VERSION}.md"


def log_file() -> Path:
    """Developers: logs/ in the project. Installed system: the user's data folder."""
    default = config.user_data_dir() / "logs" if config.FROZEN else config.PROJECT_ROOT / "logs"
    return Path(config.get("LOG_DIR") or default) / "ai_calls.jsonl"
MAX_REASON_CHARS = 300
_SUSPICIOUS = re.compile(r"ignore (all|any|previous|the)|instruction|system prompt|you are (now|an?)|"
                         r"assistant|disregard|reveal|<\s*/?\s*(script|system)|forget (the|all|your)",
                         re.IGNORECASE)

# ----- 1. what the AI is allowed to see ---------------------------------------------


def sanitize_reason(text: str | None) -> tuple[str | None, list[str]]:
    """Untrusted supplier text: remove control characters, cap the length, flag instructions."""
    if text is None:
        return None, []
    flags = []
    clean = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" or ch == " ")
    if len(clean) > MAX_REASON_CHARS:
        clean = clean[:MAX_REASON_CHARS] + "..."
        flags.append("remark was cut to 300 characters")
    if _SUSPICIOUS.search(clean):
        flags.append("remark contains text that looks like an instruction; treated as data only")
    return clean, flags


def build_ai_input(result: dict) -> tuple[dict, dict]:
    """Return (payload for the AI, id_map: 'R1' -> full event details for the final answer)."""
    id_map: dict[str, dict] = {}
    items = []
    n = 0
    for item in result["items"]:
        if item["direction"] == "same":
            continue
        suppliers = []
        for s in item["suppliers"]:
            events = []
            for e in s["events_2026"]:
                if e["direction"] == "same" and not e["flags"]:
                    continue
                n += 1
                rid = f"R{n}"
                reason, extra = sanitize_reason(e["reason"])
                flags = e["flags"] + extra
                events.append({"id": rid, "date": e["effective_date"], "change_pct": e["change_pct"],
                               "myr_effect": e.get("myr_effect"), "reason": reason,
                               "reason_status": e["reason_status"], "flags": flags})
                id_map[rid] = {"id": rid, "part_id": item["part_id"], "part": item["description"],
                               "supplier": s["vendor_name"], "currency": s["currency"],
                               "date": e["effective_date"], "change_pct": e["change_pct"],
                               "direction": e["direction"], "myr_effect": e.get("myr_effect"),
                               "reason": e["reason"], "reason_status": e["reason_status"],
                               "flags": flags, "source": e["source"]}
            if events or abs(s["contribution_myr"]) >= 0.0001:
                suppliers.append({"supplier": s["vendor_name"], "currency": s["currency"],
                                  "price_change_pct": s["price_change_pct"],
                                  "contribution_myr": s["contribution_myr"],
                                  "exchange_rate_myr": s["effects_myr"]["exchange_rate"],
                                  "flags": s["flags"], "events": events})
        items.append({"part_id": item["part_id"], "description": item["description"],
                      "direction": item["direction"], "change_myr": item["delta"],
                      "share_of_change_pct": item["share_of_change_pct"],
                      "unit_cost_old": item["unit_old"], "unit_cost_new": item["unit_new"],
                      "exchange_rate_myr": item["effects"]["exchange_rate"],
                      "flags": item["flags"], "suppliers": suppliers})
    o = result["outlook_2027"]
    payload = {
        "product_id": result["product_id"], "product": result["description"], "currency": "MYR",
        "old_costing_date": result["old"]["costing_date"], "new_costing_date": result["new"]["costing_date"],
        "old_material_cost": result["old"]["material_cost"], "new_material_cost": result["new"]["material_cost"],
        "change": result["change"], "change_pct": result["change_pct"],
        "effects": result["effects"],
        "items_up": result["items_up"], "items_down": result["items_down"], "items_same": result["items_same"],
        "items": items,
        "outlook_2027": {"estimated_material_cost_2027": o["estimated_material_cost_2027"],
                         "change_vs_2026": o["change_vs_2026"], "change_pct": o["change_pct"],
                         "suppliers_without_a_2027_price": len(o["suppliers_without_a_2027_price"])},
        "product_flags": result["flags"],
    }
    return payload, id_map


# ----- 2. calling the model ---------------------------------------------------------


class LLMError(Exception):
    pass


def call_openai(system: str, user: str, model: str, api_key: str, timeout: float, retries: int) -> tuple[str, dict]:
    from openai import OpenAI          # imported here so tests and the fallback never need it
    client = OpenAI(api_key=api_key, timeout=timeout, max_retries=retries)
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        response_format={"type": "json_object"},
    )
    usage = {"input_tokens": getattr(response.usage, "prompt_tokens", None),
             "output_tokens": getattr(response.usage, "completion_tokens", None)}
    return response.choices[0].message.content or "", usage


def default_llm(model: str | None = None):
    """Pick the model call from settings (model= overrides LLM_MODEL). None when no AI is configured."""
    provider = (config.get("LLM_PROVIDER", "openai") or "openai").lower()
    key = config.get("LLM_API_KEY")
    model = model or config.get("LLM_MODEL")
    if provider in ("none", "off") or not key or not model:
        return None
    if provider != "openai":
        raise LLMError(f"LLM_PROVIDER '{provider}' is not supported (use 'openai')")
    timeout = float(config.get("LLM_TIMEOUT_SECONDS", "60"))
    retries = int(config.get("LLM_MAX_RETRIES", "2"))

    def llm(system: str, user: str) -> tuple[str, dict]:
        return call_openai(system, user, model, key, timeout, retries)
    llm.model = model                   # type: ignore[attr-defined]
    return llm


# ----- 3. checking the reply --------------------------------------------------------


def _numbers_in(payload) -> set[str]:
    """Every number in the data, written the ways a person might write it."""
    found: set[str] = set()

    def walk(x):
        if isinstance(x, bool):
            return
        if isinstance(x, (int, float)):
            for v in (x, abs(x)):
                for d in range(0, 5):
                    s = f"{v:.{d}f}"
                    found.add(s)
                    found.add(s.rstrip("0").rstrip(".") if "." in s else s)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            for m in re.findall(r"\d+(?:\.\d+)?", x):
                found.add(m)
    walk(payload)
    return found


def validate(ai: dict, payload: dict, id_map: dict) -> tuple[dict, list[str]]:
    """Clean the AI reply and list every problem found. The reply is never trusted blindly."""
    problems: list[str] = []
    if not isinstance(ai, dict):
        raise LLMError("reply is not a JSON object")
    out = {"headline": str(ai.get("headline") or "").strip(),
           "exchange_rate_note": str(ai.get("exchange_rate_note") or "").strip(),
           "outlook_2027": str(ai.get("outlook_2027") or "").strip(),
           "data_warnings": [str(w) for w in ai.get("data_warnings") or [] if str(w).strip()],
           "themes": [], "unexplained": []}
    if not out["headline"]:
        problems.append("AI gave no headline")

    used: set[str] = set()

    def take_ids(ids, where) -> list[str]:
        keep = []
        for rid in ids or []:
            rid = str(rid).strip()
            if rid not in id_map:
                problems.append(f"{where}: reason id {rid} does not exist; removed")
            elif rid in used:
                problems.append(f"{where}: reason id {rid} used twice; kept the first use")
            else:
                used.add(rid)
                keep.append(rid)
        return keep

    for t in ai.get("themes") or []:
        if not isinstance(t, dict):
            continue
        ids = take_ids(t.get("reason_ids"), f"theme '{t.get('theme')}'")
        blank = [r for r in ids if id_map[r]["reason_status"] in ("blank", "pending")]
        for r in blank:
            problems.append(f"theme '{t.get('theme')}': {r} has no reason recorded; moved to unexplained")
        ids = [r for r in ids if r not in blank]
        if blank:
            out["unexplained"].append({"part_id": id_map[blank[0]]["part_id"], "reason_ids": blank,
                                       "note": "no reason recorded"})
        if ids:
            out["themes"].append({"theme": str(t.get("theme") or "Other").strip(),
                                  "explanation": str(t.get("explanation") or "").strip(), "reason_ids": ids})
    for u in ai.get("unexplained") or []:
        if isinstance(u, dict):
            ids = take_ids(u.get("reason_ids"), "unexplained")
            out["unexplained"].append({"part_id": str(u.get("part_id") or ""), "reason_ids": ids,
                                       "note": str(u.get("note") or "").strip()})

    # Remarks the AI set aside as unreliable in its warnings (e.g. a contradiction) are
    # covered, but they explain nothing: list them as unexplained with that note.
    warned = {rid for w in out["data_warnings"] for rid in re.findall(r"\bR\d+\b", w)}
    for rid in sorted(warned - used, key=lambda r: int(r[1:])):
        if rid in id_map and id_map[rid]["direction"] in ("up", "down"):
            used.add(rid)
            out["unexplained"].append({"part_id": id_map[rid]["part_id"], "reason_ids": [rid],
                                       "note": "remark is not reliable; see the warnings"})

    # Every real price change must be covered: add what the AI left out.
    for rid, e in id_map.items():
        if rid not in used and e["direction"] in ("up", "down"):
            out["unexplained"].append({"part_id": e["part_id"], "reason_ids": [rid],
                                       "note": "not mentioned by the AI; see the original remark"})
            problems.append(f"{rid} ({e['supplier']}, {e['part']}) was not covered by the AI; added by code")

    # Numbers in the text must come from the data; quoted words must exist in a remark.
    allowed = _numbers_in(payload) | {"2024", "2025", "2026", "2027"}   # years are labels, not figures
    texts = [out["headline"], out["exchange_rate_note"], out["outlook_2027"], *out["data_warnings"],
             *(t["explanation"] for t in out["themes"]), *(u["note"] for u in out["unexplained"])]
    remarks = [(e["reason"] or "").lower() for e in id_map.values()]
    for text in texts:
        for num in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w])", text):
            if num not in allowed and not (num.isdigit() and int(num) <= 31):
                problems.append(f"number {num} in the AI text is not in the data: \"{text[:80]}\"")
        for quote in re.findall(r"[\"“']([^\"”']{4,})[\"”']", text):
            if not any(quote.lower().strip() in r for r in remarks):
                problems.append(f"quoted words \"{quote}\" are not in any remark")
    return out, problems


# ----- 4. the answer without AI (fallback) ------------------------------------------

THEME_RULES = [
    ("Raw materials", r"alumin|alu\b|steel|nickel|copper|metal|resin|\bpp\b|plastic|oil|petrochem|raw|ingot|material"),
    ("Labour and wages", r"labo|laboru|labuor|wage|gaji|worker|salary"),
    ("Import duty and tariffs", r"duty|dtuy|tariff|import|trade"),
    ("Freight and shipping", r"freight|shipping|container|red sea|ocean|sea "),
    ("Supplier exchange-rate adjustments", r"exchange|\bfx\b|f ximpact|rmb|usd|eur|currency|stronger"),
    ("Discounts and promotions", r"discount|promo|prom|proom|prmoo|competitive|volume|better price|commitment"),
    ("General or annual adjustment", r"annual|yearly|inflation|general|revision|increment|across the board"),
]


def rule_theme(reason: str | None) -> str:
    text = (reason or "").lower()
    for theme, pattern in THEME_RULES:
        if re.search(pattern, text):
            return theme
    return "Other remarks"


def fallback_answer(payload: dict, id_map: dict, why: str) -> dict:
    themes: dict[str, list[str]] = {}
    unexplained = []
    for rid, e in id_map.items():
        if e["direction"] not in ("up", "down"):
            continue
        if e["reason_status"] in ("blank", "pending"):
            unexplained.append({"part_id": e["part_id"], "reason_ids": [rid], "note": "no reason recorded"})
        else:
            themes.setdefault(rule_theme(e["reason"]), []).append(rid)
    fx = payload["effects"]["exchange_rate"]
    return {
        "headline": (f"Material cost changed by MYR {payload['change']:+.4f} ({payload['change_pct']:+.2f}%). "
                     f"Automatic summary without AI ({why}): reasons grouped by keywords."),
        "themes": [{"theme": t, "explanation": "Grouped by keywords in the supplier remarks.", "reason_ids": ids}
                   for t, ids in themes.items()],
        "exchange_rate_note": (f"Exchange-rate movements account for MYR {fx:+.4f}; suppliers did not change "
                               f"these prices in their own currency." if abs(fx) >= 0.0001 else ""),
        "unexplained": unexplained,
        "data_warnings": [],
        "outlook_2027": (f"2027 quotes received so far point to MYR "
                         f"{payload['outlook_2027']['estimated_material_cost_2027']:.4f} "
                         f"({payload['outlook_2027']['change_pct']:+.2f}%)."),
    }


# ----- 5. assembling the final answer -----------------------------------------------


def assemble(result: dict, payload: dict, id_map: dict, answer: dict) -> dict:
    """Attach the original words, sources and MYR (all from the data) to the AI's grouping."""
    def reasons(ids):
        return [id_map[r] for r in ids]

    themes = []
    for t in answer["themes"]:
        rs = reasons(t["reason_ids"])
        themes.append({"theme": t["theme"], "explanation": t["explanation"],
                       "myr": round(sum(r["myr_effect"] or 0 for r in rs), 4), "reasons": rs})
    themes.sort(key=lambda t: -abs(t["myr"]))
    unexplained = [{"part_id": u["part_id"], "note": u["note"], "reasons": reasons(u["reason_ids"]),
                    "myr": round(sum(r["myr_effect"] or 0 for r in reasons(u["reason_ids"])), 4)}
                   for u in answer["unexplained"]]
    checked = []
    for e in id_map.values():
        for f in e["flags"]:
            checked.append(f"{e['part_id']} {e['part']}, {e['supplier']}, {e['date']}: {f} ({e['source']})")
    for item in result["items"]:
        for f in item["flags"]:
            checked.append(f"{item['part_id']} {item['description']}: {f}")
        for s in item["suppliers"]:
            for f in s["flags"]:
                checked.append(f"{item['part_id']} {item['description']}, {s['vendor_name']}: {f}")
    return {
        "product_id": result["product_id"], "product": result["description"],
        "old_material_cost": result["old"]["material_cost"], "old_source": result["old"]["source"],
        "new_material_cost": result["new"]["material_cost"], "new_source": result["new"]["source"],
        "change": result["change"], "change_pct": result["change_pct"], "effects": result["effects"],
        "headline": answer["headline"],
        "themes": themes,
        "exchange_rate": {"myr": result["effects"]["exchange_rate"], "note": answer["exchange_rate_note"]},
        "unexplained": unexplained,
        "ai_data_warnings": answer["data_warnings"],
        "checked_warnings": list(dict.fromkeys(checked)),
        "outlook_2027": {**result["outlook_2027"], "note": answer["outlook_2027"]},
        "items": [{k: i[k] for k in ("part_id", "description", "direction", "delta", "share_of_change_pct",
                                     "unit_old", "unit_new")} for i in result["items"] if i["direction"] != "same"],
    }


def _log(entry: dict) -> None:
    path = log_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, default=str) + "\n")


def _cost(usage: dict) -> float | None:
    pin, pout = config.get("LLM_PRICE_INPUT_PER_M"), config.get("LLM_PRICE_OUTPUT_PER_M")
    if not (pin and pout and usage.get("input_tokens") is not None):
        return None
    return round(usage["input_tokens"] / 1e6 * float(pin) + usage["output_tokens"] / 1e6 * float(pout), 6)


def explain(result: dict, llm=None, log: bool = True, tag: str | None = None) -> dict:
    """Explain one product. llm(system, user) -> (text, usage); None = use the settings."""
    payload, id_map = build_ai_input(result)
    setup_error = "no AI key or model configured"
    if llm is None:
        try:
            llm = default_llm()
        except LLMError as exc:
            llm, setup_error = None, str(exc)
    system = PROMPT_FILE.read_text(encoding="utf-8")
    user = "PRODUCT_DATA:\n" + json.dumps(payload, ensure_ascii=False, default=str)
    model = getattr(llm, "model", "none") if llm else "none"
    started = time.perf_counter()
    raw, usage, problems, mode, why, detail = None, {}, [], "ai", "", None
    try:
        if llm is None:
            raise LLMError(setup_error)
        raw, usage = llm(system, user)
        answer, problems = validate(json.loads(raw), payload, id_map)
    except Exception as exc:          # any failure: the user still gets an answer
        mode = "fallback"
        why = _friendly_error(exc)
        detail = redact(f"{type(exc).__name__}: {exc}")[:300]   # for the log only (support), never shown
        answer = fallback_answer(payload, id_map, why)
    seconds = round(time.perf_counter() - started, 2)
    final = assemble(result, payload, id_map, answer)
    final["meta"] = {"mode": mode, "model": model, "prompt_version": PROMPT_VERSION,
                     "fallback_reason": why or None, "validation_problems": problems,
                     "seconds": seconds, "usage": usage, "cost_usd": _cost(usage)}
    if log:
        _log({"time": datetime.now(timezone.utc).isoformat(), "tag": tag, "product_id": result["product_id"],
              "model": model, "prompt_version": PROMPT_VERSION, "mode": mode, "fallback_reason": why or None,
              "error_detail": detail, "seconds": seconds, "usage": usage, "cost_usd": final["meta"]["cost_usd"],
              "validation_problems": problems, "input": payload, "output": raw})
    return final


_KEYLIKE = re.compile(r"\b(sk|key|api[_-]?key)[-_A-Za-z0-9*]{6,}", re.IGNORECASE)


def redact(text: str) -> str:
    """Remove anything key-like (the AI service may echo part of a rejected key in its error)."""
    key = config.get("LLM_API_KEY")
    if key:
        text = text.replace(key, "****")
    return _KEYLIKE.sub("****", text)


def _friendly_error(exc: Exception) -> str:
    name = type(exc).__name__
    if "Authentication" in name or "401" in str(exc):
        return "the AI service rejected the key"
    if "Timeout" in name:
        return "the AI service did not answer in time"
    if "RateLimit" in name or "429" in str(exc):
        return "the AI service is busy or out of credit"
    if "NotFound" in name or "model" in str(exc).lower() and "not" in str(exc).lower():
        return "the AI model name was not found"
    if isinstance(exc, json.JSONDecodeError):
        return "the AI reply was not valid JSON"
    if isinstance(exc, LLMError):
        return str(exc)
    return f"the AI call failed ({name})"


# ----- command line -----------------------------------------------------------------


def _pct(x) -> str:
    return "?%" if x is None else f"{x:+}%"


def print_answer(a: dict) -> None:
    m = a["meta"]
    print(f"\n{a['product_id']} {a['product']}")
    print(f"  2025: MYR {a['old_material_cost']:.4f} ({a['old_source']})")
    print(f"  2026: MYR {a['new_material_cost']:.4f} ({a['new_source']})")
    print(f"  Change: MYR {a['change']:+.4f} ({a['change_pct']:+.2f}%)")
    print(f"\n  {a['headline']}")
    print(f"  [{'AI: ' + m['model'] if m['mode'] == 'ai' else 'NO AI: ' + str(m['fallback_reason'])}, "
          f"prompt {m['prompt_version']}, {m['seconds']}s]")
    for t in a["themes"]:
        print(f"\n  {t['theme']}  (MYR {t['myr']:+.4f})")
        if t["explanation"]:
            print(f"    {t['explanation']}")
        for r in t["reasons"]:
            warn = " [!]" if r["flags"] else ""
            print(f"    - {r['id']} {r['part']} / {r['supplier']} {r['date']} {_pct(r['change_pct'])}: "
                  f"\"{r['reason']}\"{warn}  <- {r['source']}")
    if abs(a["exchange_rate"]["myr"]) >= 0.0001:
        print(f"\n  Exchange rates  (MYR {a['exchange_rate']['myr']:+.4f})")
        print(f"    {a['exchange_rate']['note']}")
    if a["unexplained"]:
        print("\n  Not explained by any recorded reason:")
        for u in a["unexplained"]:
            for r in u["reasons"]:
                print(f"    - {r['id']} {r['part']} / {r['supplier']} {r['date']} {_pct(r['change_pct'])} "
                      f"(MYR {r['myr_effect'] or 0:+.4f}): {u['note']}  <- {r['source']}")
    if a["ai_data_warnings"]:
        print("\n  Warnings (AI summary):")
        for w in a["ai_data_warnings"]:
            print(f"    - {w}")
    print(f"\n  Warnings found by code ({len(a['checked_warnings'])}): see the JSON output for the full list")
    print(f"\n  2027 outlook: {a['outlook_2027']['note']}")
    if m["validation_problems"]:
        print("\n  Answer checks (problems found in the AI reply and corrected):")
        for p in m["validation_problems"]:
            print(f"    - {p}")
    else:
        print("\n  Answer checks: all passed")
    if m["usage"]:
        print(f"  Tokens: {m['usage'].get('input_tokens')} in, {m['usage'].get('output_tokens')} out"
              + (f", USD {m['cost_usd']}" if m["cost_usd"] is not None else ""))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Explain why a product's cost changed.")
    ap.add_argument("--clean", default=str(Path(config.get("OUTPUT_DIR", "output")) / "clean"))
    ap.add_argument("--product", required=True, help="product number, e.g. 200001")
    ap.add_argument("--no-ai", action="store_true", help="skip the AI and use the rule-based answer")
    ap.add_argument("--out", help="write the full answer as JSON to this file")
    args = ap.parse_args(argv)
    comparer = Comparer(load_clean(Path(args.clean)))
    result = comparer.compare(args.product)
    llm = (lambda s, u: (_ for _ in ()).throw(LLMError("AI switched off (--no-ai)"))) if args.no_ai else None
    answer = explain(result, llm=llm)
    print_answer(answer)
    if args.out:
        Path(args.out).write_text(json.dumps(answer, indent=2, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
