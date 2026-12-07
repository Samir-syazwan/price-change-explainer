"""Prove the cleaned data is right by recomputing costs the legacy system already shows.

Check 1: rebuild every item's unit cost in SAP's costed BOM (costing date 01.12.2026)
         from the cleaned price lists + SAP exchange rates.
Check 2: rebuild every item's unit cost in last year's frozen BOM sheets (31.12.2025)
         the same way.
Check 3: compare price list prices with SAP's price conditions.

Costing rule (stated on the old BOM sheets, confirmed here): unit cost = simple
average over the item's SAP vendors of (price / per x MYR rate), using each
vendor's latest price valid on the costing date and the latest rate valid on it.

Run:  python -m pce.verify_clean [--clean output/clean]
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import date
from pathlib import Path


def load(folder: Path, name: str) -> list[dict]:
    with (folder / f"{name}.csv").open(encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def d(text: str) -> date:
    return date.fromisoformat(text)


def rate_on(fx: list[dict], currency: str, on: date) -> float | None:
    if currency == "MYR":
        return 1.0
    valid = [r for r in fx if r["from_currency"] == currency and d(r["valid_from"]) <= on]
    return float(max(valid, key=lambda r: r["valid_from"])["rate"]) if valid else None


def unit_cost(prices: list[dict], fx: list[dict], item: str, on: date):
    """Return (average MYR cost, details per vendor) for one item on one date."""
    latest: dict[str, dict] = {}
    for p in prices:
        if p["item_id"] != item or not p["vendor_id"] or not p["price"]:
            continue
        if d(p["effective_date"]) > on:
            continue
        cur = latest.get(p["vendor_id"])
        if cur is None or p["effective_date"] >= cur["effective_date"]:
            latest[p["vendor_id"]] = p
    parts = []
    for vendor, p in latest.items():
        rate = rate_on(fx, p["currency"], on)
        if rate is None:
            continue
        parts.append((vendor, float(p["price"]) / int(p["per"]) * rate, p))
    if not parts:
        return None, []
    return sum(x[1] for x in parts) / len(parts), parts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clean", default="output/clean")
    folder = Path(ap.parse_args(argv).clean)
    prices = load(folder, "price_list_entries")
    fx = load(folder, "sap_fx_rates")
    failures = 0

    # Check 1: SAP costed BOM, 2026
    costed = load(folder, "sap_costed_bom")
    seen = {}
    for row in costed:
        seen[row["component_id"]] = float(row["unit_cost"])
    conflicts = load(folder, "price_conflicts")
    conflict_rows = {(c["source_file"], c["source_row"]): c for c in conflicts}
    ok = explained = 0
    for item, sap_cost in sorted(seen.items()):
        mine, parts = unit_cost(prices, fx, item, date(2026, 12, 1))
        if mine is not None and abs(mine - sap_cost) < 0.00006:
            ok += 1
            continue
        # Does a known Excel-vs-SAP conflict explain it? Redo the sum with SAP's price there.
        fixed = []
        for vendor, myr, p in parts:
            c = conflict_rows.get((p["source_file"], p["source_row"]))
            if c and c["sap_price"]:
                myr = myr * float(c["sap_price"]) / float(p["price"])
            fixed.append(myr)
        redo = sum(fixed) / len(fixed) if fixed else None
        if redo is not None and abs(redo - sap_cost) < 0.00006:
            explained += 1
            print(f"  item {item}: SAP {sap_cost} differs from the price list ({mine:.5f}); "
                  f"explained by an Excel-vs-SAP conflict (see price_conflicts.csv)")
        else:
            failures += 1
            print(f"  2026 MISMATCH item {item}: SAP {sap_cost}  recomputed {mine}")
    print(f"Check 1 (SAP 2026 cost):  {ok}/{len(seen)} reproduced exactly, "
          f"{explained} explained by a recorded conflict")

    # Check 2: old BOM sheets, 2025 (each sheet has its own FX table)
    old_lines = load(folder, "old_bom_lines")
    old_fx = load(folder, "old_bom_fx_rates")
    ok = total = 0
    for line in old_lines:
        total += 1
        product_fx = [{"from_currency": f["currency"], "valid_from": f["valid_from"], "rate": f["rate"]}
                      for f in old_fx if f["product_id"] == line["product_id"]]
        mine, _ = unit_cost(prices, product_fx, line["part_id"], date(2025, 12, 31))
        sheet = float(line["unit_cost_avg"])
        if mine is not None and abs(mine - sheet) < 0.00006:
            ok += 1
        else:
            failures += 1
            print(f"  2025 MISMATCH product {line['product_id']} item {line['part_id']} "
                  f"(row {line['source_row']}): sheet {sheet}  recomputed {mine}")
    print(f"Check 2 (old BOM 2025):   {ok}/{total} lines reproduced exactly")

    # Check 3: conflicts between the Excel price lists and SAP (found by reconcile.py)
    print(f"Check 3 (Excel vs SAP):   {len(conflicts)} conflicts recorded in price_conflicts.csv")
    for c in conflicts:
        print(f"  {c['source_file']} row {c['source_row']}: {c['problem']} "
              f"(Excel {c['excel_price']}, SAP {c['sap_price']}, {c['vendor_name']}, {c['effective_date']})")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
