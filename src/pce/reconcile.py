"""Compare the item manager's Excel price lists with SAP's price conditions.

Both should hold the same prices: the item manager types each supplier's new
price into SAP. When they disagree, SAP's costed BOM (the official cost) uses
the SAP number, and procurement must be told about the conflict.

Known harmless differences, not reported:
  * SAP's export shows net prices with 2 decimals (0.5714 -> 0.57).
  * A 'no change' row in Excel (same price as before) needs no new SAP record.
"""
from __future__ import annotations

from datetime import date

from .issues import IssueLog

ROUNDING = 0.005 + 1e-9   # SAP's list shows 2 decimals


def _as_date(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def sap_condition_on(conditions: list[dict], item: str, vendor: str, on: date) -> dict | None:
    for c in conditions:
        if c["material_id"] == item and c["vendor_id"] == vendor \
                and _as_date(c["valid_from"]) <= on <= _as_date(c["valid_to"]):
            return c
    return None


def find_conflicts(price_rows: list[dict], conditions: list[dict], issues: IssueLog,
                   up_to_year: int = 2026) -> list[dict]:
    by_key = {(c["material_id"], c["vendor_id"], _as_date(c["valid_from"])): c for c in conditions}
    previous: dict[tuple, float] = {}
    conflicts = []
    ordered = sorted(price_rows, key=lambda r: (r["item_id"], r["vendor_id"] or "", _as_date(r["effective_date"])))
    for r in ordered:
        if not r["vendor_id"] or r["price"] in (None, "") or int(r["year"]) > up_to_year:
            continue
        price, per = float(r["price"]), int(r["per"])
        key = (r["item_id"], r["vendor_id"])
        eff = _as_date(r["effective_date"])
        c = by_key.get((r["item_id"], r["vendor_id"], eff))
        problem = None
        sap_price = sap_per = None
        if c is None:
            prev = previous.get(key)
            if prev is None or abs(prev - price) > 1e-9:
                in_force = sap_condition_on(conditions, r["item_id"], r["vendor_id"], eff)
                sap_price = in_force and float(in_force["net_price"])
                sap_per = in_force and int(in_force["per"])
                if in_force is None or abs(sap_price - price) > ROUNDING:
                    problem = "price change in Excel was never entered in SAP"
        else:
            sap_price, sap_per = float(c["net_price"]), int(c["per"])
            if sap_per != per:
                problem = f"price per {per} in Excel but per {sap_per} in SAP"
            elif abs(sap_price - price) > ROUNDING:
                problem = "Excel and SAP show different prices"
        previous[key] = price
        if problem:
            conflicts.append({
                "item_id": r["item_id"], "vendor_id": r["vendor_id"], "vendor_name": r["vendor_name"],
                "effective_date": eff, "excel_price": price, "excel_per": per,
                "sap_price": sap_price, "sap_per": sap_per, "currency": r["currency"],
                "problem": problem,
                "source_file": r["source_file"], "source_sheet": r["source_sheet"], "source_row": r["source_row"],
            })
            issues.add("warning", r["source_file"], r["source_sheet"], int(r["source_row"]),
                       f"{problem}: Excel {price}/{per}, SAP {sap_price}/{sap_per} "
                       f"({r['vendor_name']}, {eff})")
    return conflicts
