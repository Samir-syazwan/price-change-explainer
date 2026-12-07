"""Step 2: compare a product's new BOM cost (SAP, 2026) with last year's (Old Product Bom, 2025).

For each product we answer, with numbers worked out in code (never by the AI):
  * how much the material cost changed, and which items went up or down;
  * how much each item contributes to the change;
  * for each item, why its MYR cost moved, split into
        supplier_price  a supplier changed its price (its own currency)
        exchange_rate   the currency moved, the supplier's price did not
        supplier_mix    a supplier was added or dropped (the cost is an average)
        quantity        the BOM uses more or fewer of the item
  * each supplier's 2026 price changes with the remark written for each, and a
    file / sheet / row reference so every reason can be traced;
  * warnings: blank or vague reasons, reasons that contradict the numbers,
    Excel-vs-SAP conflicts, suppliers SAP does not know;
  * the 2027 quotes already received (what is likely to change next).

Costing rule (stated on the old BOM sheets and checked by verify_clean.py):
    unit cost = average over the item's suppliers of  price / per x MYR rate
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import config
from .data import load_clean
from .reasons import actual_direction, check_reason
from .reconcile import ROUNDING

NEW_COSTING_DATE = date(2026, 12, 1)   # costing date printed on SAP_EXPORT_COSTED_BOM.csv
MATCH_TOLERANCE = 0.0006               # SAP and the old sheets round to 4-5 decimals


def _ref(row: dict) -> str:
    sheet = row.get("source_sheet")
    return f"{row['source_file']}" + (f", sheet '{sheet}'" if sheet else "") + f", row {row['source_row']}"


def _rate(fx: list[dict], currency: str, on: date, ccy_key="from_currency") -> float | None:
    if currency == "MYR":
        return 1.0
    valid = [r for r in fx if r[ccy_key] == currency and (r["valid_from"] is None or r["valid_from"] <= on)]
    return max(valid, key=lambda r: r["valid_from"] or date.min)["rate"] if valid else None


class Comparer:
    def __init__(self, tables: dict[str, list[dict]]):
        self.t = tables
        self.vendor_names = {v["vendor_id"]: v["name"] for v in tables["sap_vendors"]}
        self.material_names = {m["material_id"]: m["description"] for m in tables["sap_materials"]}
        self.conflict_by_row = {(c["source_file"], c["source_row"]): c for c in tables["price_conflicts"]}
        self.new_date = NEW_COSTING_DATE

    # ----- helpers ---------------------------------------------------------------
    def products(self) -> list[dict]:
        seen = {}
        for r in self.t["sap_costed_bom"]:
            seen.setdefault(r["product_id"], r["product_desc"])
        return [{"product_id": k, "description": v} for k, v in sorted(seen.items())]

    def _price_history(self, item: str, vendor: str | None) -> list[dict]:
        rows = [p for p in self.t["price_list_entries"] if p["item_id"] == item and p["vendor_id"] == vendor]
        return sorted(rows, key=lambda p: p["effective_date"])

    def _sap_condition(self, item: str, vendor: str, on: date) -> dict | None:
        for c in self.t["sap_price_conditions"]:
            if c["material_id"] == item and c["vendor_id"] == vendor and c["valid_from"] <= on <= c["valid_to"]:
                return c
        return None

    def _new_suppliers(self, item: str) -> list[dict]:
        """The suppliers SAP uses for the 2026 cost, with the exact price.

        SAP decides WHO is in the average (a valid price condition on the costing
        date). The price list gives the exact price and the reason; SAP's export
        only shows 2 decimals. When they truly disagree, SAP's price is used,
        because SAP's costed BOM is the official cost, and the conflict is flagged.
        """
        fx = self.t["sap_fx_rates"]
        out = []
        vendors = sorted({c["vendor_id"] for c in self.t["sap_price_conditions"]
                          if c["material_id"] == item and c["valid_from"] <= self.new_date <= c["valid_to"]})
        for v in vendors:
            sap = self._sap_condition(item, v, self.new_date)
            history = [p for p in self._price_history(item, v)
                       if p["effective_date"] <= self.new_date and p["price"] is not None]
            latest = history[-1] if history else None
            flags = []
            if latest and abs(latest["price"] - sap["net_price"]) <= ROUNDING and latest["per"] == sap["per"]:
                price, per, currency, source = latest["price"], latest["per"], latest["currency"], _ref(latest)
            else:
                price, per, currency = sap["net_price"], sap["per"], sap["currency"]
                source = _ref(sap)
                if latest:
                    flags.append(f"price list shows {latest['currency']} {latest['price']}/{latest['per']} "
                                 f"from {latest['effective_date']} ({_ref(latest)}) but SAP uses "
                                 f"{sap['currency']} {sap['net_price']}/{sap['per']}; SAP's price is used")
                else:
                    flags.append("no price list entry for this supplier: no reason can be found")
            rate = _rate(fx, currency, self.new_date)
            out.append({"vendor_id": v, "currency": currency, "price": price, "per": per, "rate": rate,
                        "myr": price / per * rate if rate else None, "source": source, "flags": flags})
        return out

    def _old_suppliers(self, product: str, item: str) -> list[dict]:
        fx = [f for f in self.t["old_bom_fx_rates"] if f["product_id"] == product]
        old_date = self._old_product(product)["costing_date"]
        out = []
        for s in self.t["old_bom_supplier_prices"]:
            if s["product_id"] == product and s["part_id"] == item:
                rate = _rate(fx, s["currency"], old_date, ccy_key="currency")
                out.append({"vendor_id": s["vendor_id"], "supplier_raw": s["supplier_raw"],
                            "currency": s["currency"], "price": s["price"], "per": s["per"], "rate": rate,
                            "myr": s["price"] / s["per"] * rate if rate and s["price"] and s["per"] else None,
                            "source": _ref(s)})
        return out

    def _old_product(self, product: str) -> dict:
        return next(p for p in self.t["old_bom_products"] if p["product_id"] == product)

    def _events(self, item: str, vendor: str, start: date, end: date, currency: str | None) -> list[dict]:
        """Price changes of one supplier for one item with start < effective date <= end."""
        history = [p for p in self._price_history(item, vendor) if p["price"] is not None or p["year"] > 2026]
        events, previous = [], None
        for p in history:
            if start < p["effective_date"] <= end:
                prev_price = previous["price"] / previous["per"] * p["per"] if previous else None
                change = (p["price"] / prev_price - 1) if (prev_price and p["price"] is not None) else None
                flags = check_reason(p["reason"], prev_price, p["price"], p["currency"] or currency)
                conflict = self.conflict_by_row.get((p["source_file"], p["source_row"]))
                if conflict:
                    flags.append(f"Excel and SAP disagree: {conflict['problem']} "
                                 f"(Excel {conflict['excel_price']}, SAP {conflict['sap_price']})")
                if p["no_reply_yet"]:
                    flags.append("marked yellow: no reply yet from supplier")
                events.append({
                    "effective_date": p["effective_date"].isoformat(),
                    "currency": p["currency"], "per": p["per"],
                    "old_price": prev_price, "new_price": p["price"],
                    "change_pct": round(change * 100, 2) if change is not None else None,
                    "direction": actual_direction(prev_price, p["price"]),
                    "reason": p["reason"],
                    "reason_status": p["reason_status"],
                    "flags": flags,
                    "source": _ref(p),
                    "source_file": p["source_file"], "source_sheet": p["source_sheet"],
                    "source_row": p["source_row"],
                })
            if p["price"] is not None and p["effective_date"] <= end:
                previous = p
        return events

    # ----- the comparison --------------------------------------------------------
    def compare(self, product: str) -> dict:
        new_lines = {r["component_id"]: r for r in self.t["sap_costed_bom"] if r["product_id"] == product}
        if not new_lines:
            raise KeyError(f"product {product} is not in the SAP costed BOM")
        old_lines = {r["part_id"]: r for r in self.t["old_bom_lines"] if r["product_id"] == product}
        old_product = self._old_product(product) if old_lines else None
        sap_total = next((t for t in self.t["sap_product_totals"] if t["product_id"] == product), None)
        old_date = old_product["costing_date"] if old_product else None

        items, checks, product_flags = [], [], []
        if not old_lines:
            product_flags.append("no Old Product Bom sheet for this product: cannot compare with last year")

        for part in sorted(set(new_lines) | set(old_lines)):
            items.append(self._compare_item(product, part, new_lines.get(part), old_lines.get(part), old_date))

        old_total = old_product["total_material_cost"] if old_product else None
        new_total = sap_total["material_cost"] if sap_total else sum(i["ext_new"] or 0 for i in items)
        change = new_total - old_total if old_total is not None else None

        # Checks: our item lines must add up to the totals shown in the source files.
        sum_old = sum(i["ext_old"] or 0 for i in items)
        sum_new = sum(i["ext_new"] or 0 for i in items)
        if old_total is not None:
            checks.append({"check": "old BOM lines add up to TOTAL MATERIAL COST",
                           "ok": abs(sum_old - old_total) < 0.001 * len(items),
                           "detail": f"{sum_old:.4f} vs {old_total}"})
        if sap_total:
            checks.append({"check": "SAP lines add up to SAP material cost",
                           "ok": abs(sum_new - new_total) < 0.001 * len(items),
                           "detail": f"{sum_new:.4f} vs {new_total}"})
        for i in items:
            if i["unit_check"]:
                checks.append(i.pop("unit_check"))
            else:
                i.pop("unit_check")

        for i in items:
            i["share_of_change_pct"] = (round(i["delta"] / change * 100, 1)
                                        if change and i["delta"] is not None else None)
        items.sort(key=lambda i: -abs(i["delta"] or 0))

        effects = {k: round(sum(i["effects"][k] for i in items), 4)
                   for k in ("supplier_price", "exchange_rate", "supplier_mix", "quantity", "rounding")}
        unknown = sorted({f for i in items for f in i["flags"] if "not known to SAP" in f})
        product_flags += unknown

        return {
            "product_id": product,
            "description": next(iter(new_lines.values()))["product_desc"],
            "currency": "MYR",
            "old": {"costing_date": old_date.isoformat() if old_date else None,
                    "material_cost": old_total,
                    "source": f"{old_product['source_file']}, sheet '{old_product['source_sheet']}', "
                              f"row {old_product.get('total_material_cost_row')}" if old_product else None},
            "new": {"costing_date": self.new_date.isoformat(), "material_cost": new_total,
                    "source": _ref(sap_total) if sap_total else None},
            "change": round(change, 4) if change is not None else None,
            "change_pct": round(change / old_total * 100, 2) if change is not None and old_total else None,
            "effects": effects,
            "items_up": sum(1 for i in items if i["direction"] == "up"),
            "items_down": sum(1 for i in items if i["direction"] == "down"),
            "items_same": sum(1 for i in items if i["direction"] == "same"),
            "items": items,
            "outlook_2027": self._outlook(items, new_total),
            "checks": checks,
            "all_checks_ok": all(c["ok"] for c in checks),
            "flags": product_flags,
        }

    def _compare_item(self, product, part, new, old, old_date) -> dict:
        qty_new = new["qty"] if new else 0.0
        qty_old = old["qty"] if old else 0.0
        new_sup = self._new_suppliers(part) if new else []
        old_sup = self._old_suppliers(product, part) if old else []
        flags: list[str] = []

        u_new = sum(s["myr"] for s in new_sup) / len(new_sup) if new_sup else 0.0
        u_old = sum(s["myr"] for s in old_sup) / len(old_sup) if old_sup else 0.0
        unit_check = None
        if new and abs(u_new - new["unit_cost"]) > MATCH_TOLERANCE:
            unit_check = {"check": f"item {part}: 2026 unit cost rebuilt from supplier prices",
                          "ok": False, "detail": f"rebuilt {u_new:.5f} vs SAP {new['unit_cost']}"}
            flags.append(f"could not rebuild SAP's unit cost ({u_new:.5f} vs {new['unit_cost']})")
        if old and abs(u_old - old["unit_cost_avg"]) > MATCH_TOLERANCE:
            unit_check = {"check": f"item {part}: 2025 unit cost rebuilt from supplier prices",
                          "ok": False, "detail": f"rebuilt {u_old:.5f} vs sheet {old['unit_cost_avg']}"}
            flags.append(f"could not rebuild last year's unit cost ({u_old:.5f} vs {old['unit_cost_avg']})")

        # Split the change into effects. For each supplier i (n = number of suppliers):
        #   in both years:  price effect = (p_new - p_old) x old rate / n_new
        #                   rate effect  = p_new x (new rate - old rate) / n_new
        #                   mix effect   = old MYR x (1/n_new - 1/n_old)
        #   only new:       mix effect   = new MYR / n_new
        #   only old:       mix effect   = - old MYR / n_old
        # The three add up exactly to (new unit cost - old unit cost).
        old_by_v = {s["vendor_id"] or s["supplier_raw"]: s for s in old_sup}
        new_by_v = {s["vendor_id"]: s for s in new_sup}
        n_old, n_new = len(old_sup), len(new_sup)
        suppliers = []
        eff = {"supplier_price": 0.0, "exchange_rate": 0.0, "supplier_mix": 0.0}
        for v in sorted(set(old_by_v) | set(new_by_v), key=str):
            o, n = old_by_v.get(v), new_by_v.get(v)
            price_e = rate_e = mix_e = 0.0
            if o and n:
                price_e = (n["price"] / n["per"] - o["price"] / o["per"]) * o["rate"] / n_new
                rate_e = n["price"] / n["per"] * (n["rate"] - o["rate"]) / n_new
                mix_e = o["myr"] * (1 / n_new - 1 / n_old)
                status = "both years"
            elif n:
                mix_e = n["myr"] / n_new
                status = "new supplier this year"
            else:
                mix_e = -o["myr"] / n_old
                status = "dropped this year"
            eff["supplier_price"] += price_e * qty_new
            eff["exchange_rate"] += rate_e * qty_new
            eff["supplier_mix"] += mix_e * qty_new
            vendor_id = n["vendor_id"] if n else o["vendor_id"]
            currency = (n or o)["currency"]
            events = self._events(part, vendor_id, old_date, self.new_date, currency) if vendor_id and old_date else []
            outlook = self._events(part, vendor_id, self.new_date, date(2027, 12, 31), currency) if vendor_id else []
            sflags = list(n["flags"]) if n else []
            if o and not o["vendor_id"]:
                sflags.append(f"supplier '{o['supplier_raw']}' in last year's sheet is not known to SAP")
            if o and n and abs(price_e) < 1e-12 and abs(rate_e) > 1e-9:
                sflags.append("supplier price unchanged: the MYR cost moved only because of the exchange rate")
            if o and n and abs(price_e) > 1e-9 and not events:
                sflags.append("price changed but no 2026 price-list entry explains it")
            # Share this supplier's price effect across its 2026 price changes, in
            # proportion to each change's size, so code can total MYR by theme.
            steps = [(e, (e["new_price"] - e["old_price"]) / e["per"]) for e in events
                     if e["new_price"] is not None and e["old_price"] is not None]
            total_step = sum(s for _, s in steps)
            for e in events:
                e["myr_effect"] = None
            if abs(total_step) > 1e-12:
                for e, s in steps:
                    e["myr_effect"] = round(price_e * qty_new * s / total_step, 4)
            for e in events:
                if e["reason_status"] in ("blank", "pending") and e["direction"] in ("up", "down"):
                    e["flags"].append("no reason recorded")
                elif e["reason_status"] in ("vague", "unsure") and e["direction"] in ("up", "down"):
                    e["flags"].append(f"reason is {e['reason_status']}: '{e['reason']}'")
            suppliers.append({
                "vendor_id": vendor_id,
                "vendor_name": self.vendor_names.get(vendor_id) or (o or {}).get("supplier_raw"),
                "status": status,
                "currency": currency,
                "old_price": o["price"] if o else None, "old_per": o["per"] if o else None,
                "old_rate": o["rate"] if o else None,
                "old_myr_per_unit": round(o["myr"], 5) if o else None,
                "old_source": o["source"] if o else None,
                "new_price": n["price"] if n else None, "new_per": n["per"] if n else None,
                "new_rate": n["rate"] if n else None,
                "new_myr_per_unit": round(n["myr"], 5) if n else None,
                "new_source": n["source"] if n else None,
                "price_change_pct": (round((n["price"] / n["per"]) / (o["price"] / o["per"]) * 100 - 100, 2)
                                     if o and n else None),
                "contribution_myr": round((price_e + rate_e + mix_e) * qty_new, 4),
                "effects_myr": {"supplier_price": round(price_e * qty_new, 4),
                                "exchange_rate": round(rate_e * qty_new, 4),
                                "supplier_mix": round(mix_e * qty_new, 4)},
                "events_2026": events,
                "quotes_2027": outlook,
                "flags": sflags,
            })

        # Price-list suppliers SAP does not know: shown, never used in the cost.
        for p in self.t["price_list_entries"]:
            if p["item_id"] == part and p["vendor_id"] is None and old_date and old_date < p["effective_date"] <= self.new_date:
                flags.append(f"supplier '{p['supplier_raw']}' quoted in the price list is not known to SAP "
                             f"and is not part of the cost ({_ref(p)})")

        ext_new = new["value"] if new else 0.0
        ext_old = old["ext_cost"] if old else 0.0
        quantity_e = (qty_new - qty_old) * u_old
        delta = ext_new - ext_old
        explained = eff["supplier_price"] + eff["exchange_rate"] + eff["supplier_mix"] + quantity_e
        effects = {k: round(v, 4) for k, v in eff.items()}
        effects["quantity"] = round(quantity_e, 4)
        effects["rounding"] = round(delta - explained, 4)     # SAP / sheet rounding, a few 0.0001
        if not new:
            direction = "removed"
            flags.append("item is no longer in this year's BOM")
        elif not old:
            direction = "added"
            flags.append("item is new in this year's BOM")
        else:
            direction = actual_direction(round(ext_old, 4), round(ext_new, 4))
        if new and old and qty_new != qty_old:
            flags.append(f"quantity changed from {qty_old:g} to {qty_new:g}")

        return {
            "part_id": part,
            "description": self.material_names.get(part) or (new or old).get("component_desc") or (old or {}).get("description"),
            "direction": direction,
            "qty_old": qty_old, "qty_new": qty_new,
            "uom": (new or old).get("uom"),
            "unit_old": round(u_old, 5) if old else None,
            "unit_new": round(new["unit_cost"], 5) if new else None,
            "unit_change_pct": round((new["unit_cost"] / u_old - 1) * 100, 2) if new and old and u_old else None,
            "ext_old": round(ext_old, 4), "ext_new": round(ext_new, 4),
            "delta": round(delta, 4),
            "effects": effects,
            "old_source": _ref(old) if old else None,
            "new_source": _ref(new) if new else None,
            "suppliers": suppliers,
            "flags": flags,
            "unit_check": unit_check,
        }

    def _outlook(self, items: list[dict], new_total: float) -> dict:
        """If the 2027 quotes received so far applied at today's exchange rates."""
        total = 0.0
        pending = []
        for i in items:
            if i["direction"] == "removed":
                continue
            myrs = []
            for s in i["suppliers"]:
                if s["new_myr_per_unit"] is None:
                    continue
                q = [e for e in s["quotes_2027"] if e["new_price"] is not None]
                if q:
                    last = q[-1]
                    myrs.append(last["new_price"] / last["per"] * s["new_rate"])
                else:
                    myrs.append(s["new_myr_per_unit"])
                if any(e["new_price"] is None or "no reply" in " ".join(e["flags"]) for e in s["quotes_2027"]) \
                        or not s["quotes_2027"]:
                    pending.append(f"{i['part_id']} {s['vendor_name']}")
            if myrs:
                total += sum(myrs) / len(myrs) * i["qty_new"]
        return {"estimated_material_cost_2027": round(total, 4),
                "change_vs_2026": round(total - new_total, 4),
                "change_pct": round((total / new_total - 1) * 100, 2) if new_total else None,
                "assumes": "2027 quotes received so far, today's exchange rates, today's suppliers",
                "suppliers_without_a_2027_price": pending}


# ----- command line --------------------------------------------------------------
def _money(x):
    return "-" if x is None else f"{x:,.4f}"


def print_report(r: dict) -> None:
    print(f"\n{r['product_id']}  {r['description']}")
    print(f"  Material cost 2025: MYR {_money(r['old']['material_cost'])}   ({r['old']['source']})")
    print(f"  Material cost 2026: MYR {_money(r['new']['material_cost'])}   ({r['new']['source']})")
    print(f"  Change:             MYR {r['change']:+,.4f}  ({r['change_pct']:+.2f}%)   "
          f"{r['items_up']} items up, {r['items_down']} down, {r['items_same']} unchanged")
    e = r["effects"]
    print(f"  Why, in MYR:  supplier prices {e['supplier_price']:+.4f} | exchange rates {e['exchange_rate']:+.4f} | "
          f"supplier changes {e['supplier_mix']:+.4f} | quantities {e['quantity']:+.4f}")
    print(f"  Checks: {'all OK' if r['all_checks_ok'] else 'SOME FAILED'}")
    for c in r["checks"]:
        if not c["ok"]:
            print(f"    FAILED {c['check']}: {c['detail']}")
    print("\n  Items that changed (largest first):")
    for i in r["items"]:
        if i["direction"] == "same":
            continue
        print(f"\n  {i['part_id']} {i['description']}: MYR {i['delta']:+.4f} "
              f"({i['share_of_change_pct']}% of the change), unit {i['unit_old']} -> {i['unit_new']}")
        for s in i["suppliers"]:
            if abs(s["contribution_myr"]) < 0.00005 and not s["events_2026"]:
                continue
            print(f"     {s['vendor_name']} ({s['currency']}): {s['old_price']} -> {s['new_price']} "
                  f"per {s['new_per'] or s['old_per']}, adds MYR {s['contribution_myr']:+.4f} "
                  f"[price {s['effects_myr']['supplier_price']:+.4f}, FX {s['effects_myr']['exchange_rate']:+.4f}]")
            for ev in s["events_2026"]:
                reason = ev["reason"] or "(no reason recorded)"
                print(f"        {ev['effective_date']}  {ev['change_pct'] if ev['change_pct'] is not None else '?'}%  "
                      f"\"{reason}\"  <- {ev['source']}")
                for f in ev["flags"]:
                    print(f"            ! {f}")
            for f in s["flags"]:
                print(f"        ! {f}")
        for f in i["flags"]:
            print(f"     ! {f}")
    o = r["outlook_2027"]
    print(f"\n  2027 outlook: MYR {_money(o['estimated_material_cost_2027'])} "
          f"({o['change_pct']:+.2f}% vs 2026; {o['assumes']})")
    if o["suppliers_without_a_2027_price"]:
        print(f"    still waiting on: {', '.join(o['suppliers_without_a_2027_price'])}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Compare a product's 2026 cost with last year's.")
    ap.add_argument("--clean", default=str(Path(config.get("OUTPUT_DIR", "output")) / "clean"))
    ap.add_argument("--product", help="product number, e.g. 200001 (default: all products)")
    ap.add_argument("--out", help="also write one JSON file per product to this folder")
    args = ap.parse_args(argv)
    comparer = Comparer(load_clean(Path(args.clean)))
    ids = [args.product] if args.product else [p["product_id"] for p in comparer.products()]
    failed = 0
    for pid in ids:
        result = comparer.compare(pid)
        failed += not result["all_checks_ok"]
        if args.product:
            print_report(result)
        else:
            print(f"{pid} {result['description']:<26} 2025 {result['old']['material_cost']:>9.4f}  "
                  f"2026 {result['new']['material_cost']:>9.4f}  {result['change']:+8.4f} "
                  f"({result['change_pct']:+.2f}%)  checks {'OK' if result['all_checks_ok'] else 'FAILED'}")
        if args.out:
            Path(args.out).mkdir(parents=True, exist_ok=True)
            (Path(args.out) / f"{pid}.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
