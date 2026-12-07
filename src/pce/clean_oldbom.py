"""Clean last year's frozen product costing sheets (company_files/Old Product Bom).

Each workbook has three sheets:
    'Costing FY2025'  one block per item: the item row, then one row per extra supplier
    'FX Rates'        the exchange rates used
    'Summary'         totals by category (only used as a cross-check)

The sheet itself states the costing rule:
    unit cost = simple average of all suppliers' prices valid on the costing
    date, converted to MYR at that date's rate.
We re-check that rule on every item so wrong or edited numbers are reported.
"""
from __future__ import annotations

import re
from pathlib import Path

import openpyxl

from .issues import IssueLog
from .parsing import check_file, clean_text, parse_excel_date, parse_per, parse_price
from .suppliers import SupplierMatcher

COLUMNS = {
    "item": "item_no", "part no": "part_id", "part description": "description",
    "qty": "qty", "uom": "uom", "supplier": "supplier", "origin": "origin", "cur": "currency",
    "price": "price", "per": "per", "myr / unit": "myr_per_unit",
    "unit cost (avg)": "unit_cost_avg", "ext. cost": "ext_cost", "% of matl": "pct_of_material",
}
TOTAL_LABELS = {
    "total material cost": "total_material_cost",
    "assembly labour": "labour",
    "factory overhead": "overhead",
    "total product cost": "total_product_cost",
}


def _num(value) -> float | None:
    price, _ = parse_price(value)
    return price


def _find_header(ws):
    for row in ws.iter_rows(min_row=1, max_row=15):
        mapping = {}
        for cell in row:
            name = clean_text(cell.value)
            if name and name.lower() in COLUMNS:
                mapping[cell.column] = COLUMNS[name.lower()]
        if {"part_id", "supplier", "price"}.issubset(mapping.values()):
            return row[0].row, mapping
    return None


def _label_value(ws, label: str, max_row: int):
    """Find a cell whose text starts with label and return the next filled cell to its right."""
    for row in ws.iter_rows(min_row=1, max_row=max_row):
        for i, cell in enumerate(row):
            if clean_text(cell.value) and clean_text(cell.value).lower().startswith(label.lower()):
                for other in row[i + 1:]:
                    if other.value is not None:
                        return other.value
    return None


def clean_old_bom(path: Path, matcher: SupplierMatcher, issues: IssueLog):
    check_file(path)
    wb = openpyxl.load_workbook(path, data_only=True)
    m = re.match(r"OldBOM_FY(\d{4})_(\d+)_", path.name)
    fiscal_year = int(m.group(1)) if m else None
    product_from_name = m.group(2) if m else None

    costing = next((ws for ws in wb.worksheets if ws.title.lower().startswith("costing")), wb.worksheets[0])
    found = _find_header(costing)
    if not found:
        issues.add("error", path.name, costing.title, None, "no costing table header found")
        return None, [], [], []
    header_row, columns = found

    product_id = clean_text(_label_value(costing, "Product", header_row))
    if product_id and product_from_name and product_id != product_from_name:
        issues.add("warning", path.name, costing.title, 2,
                   f"file name says product {product_from_name} but sheet says {product_id}")
    product_id = product_id or product_from_name
    costing_date = parse_excel_date(_label_value(costing, "Costing date", header_row))

    product = {"product_id": product_id, "fiscal_year": fiscal_year, "costing_date": costing_date,
               "description": None, "source_file": path.name, "source_sheet": costing.title}
    # Product description sits on row 2 next to the product number
    for row in costing.iter_rows(min_row=1, max_row=header_row):
        texts = [clean_text(c.value) for c in row if clean_text(c.value)]
        if texts and texts[0] == "Product" and len(texts) >= 3:
            product["description"] = texts[2]

    lines: list[dict] = []
    supplier_rows: list[dict] = []
    current = None
    category = None
    for row in costing.iter_rows(min_row=header_row + 1):
        r = row[0].row
        v = {field: row[col - 1].value for col, field in columns.items() if col - 1 < len(row)}
        first = clean_text(row[0].value)
        part_id = clean_text(v.get("part_id"))
        supplier = clean_text(v.get("supplier"))

        if first and not part_id and not supplier:
            low = first.lower()
            label = next((key for txt, key in TOTAL_LABELS.items() if low.startswith(txt)), None)
            if label:
                product[label] = _num(v.get("ext_cost"))
                product[label + "_row"] = r
            elif low.startswith("sub-total"):
                pass                                   # checked through the line totals instead
            elif low.startswith("unit cost ="):
                product["costing_rule_text"] = first
            else:
                category = first                       # e.g. 'METAL PARTS'
            continue

        if part_id:                                    # a new item block starts
            current = {
                "product_id": product_id,
                "item_no": clean_text(v.get("item_no")),
                "part_id": part_id,
                "description": clean_text(v.get("description")),
                "category": category,
                "qty": _num(v.get("qty")),
                "uom": clean_text(v.get("uom")),
                "unit_cost_avg": _num(v.get("unit_cost_avg")),
                "ext_cost": _num(v.get("ext_cost")),
                "supplier_count": 0,
                "source_file": path.name, "source_sheet": costing.title, "source_row": r,
            }
            lines.append(current)

        if supplier and current:
            vendor_id, vendor_name, how = matcher.match(supplier)
            if vendor_id is None:
                issues.add("warning", path.name, costing.title, r,
                           f"supplier '{supplier}' not found in SAP vendors ({how}): kept, flagged")
            supplier_rows.append({
                "product_id": product_id,
                "part_id": current["part_id"],
                "supplier_raw": supplier,
                "vendor_id": vendor_id,
                "vendor_name": vendor_name,
                "origin": clean_text(v.get("origin")),
                "currency": (clean_text(v.get("currency")) or "").upper() or None,
                "price": _num(v.get("price")),
                "per": parse_per(v.get("per")),
                "myr_per_unit": _num(v.get("myr_per_unit")),
                "source_file": path.name, "source_sheet": costing.title, "source_row": r,
            })
            current["supplier_count"] += 1

    # FX sheet
    fx_rows = []
    fx_ws = next((ws for ws in wb.worksheets if "fx" in ws.title.lower()), None)
    if fx_ws is not None:
        for row in fx_ws.iter_rows(min_row=1):
            cur = clean_text(row[0].value)
            rate = _num(row[1].value) if len(row) > 1 else None
            if cur and re.fullmatch(r"[A-Z]{3}", cur) and rate:
                fx_rows.append({"product_id": product_id, "currency": cur, "rate": rate,
                                "valid_from": parse_excel_date(row[2].value) if len(row) > 2 else None,
                                "source_file": path.name, "source_sheet": fx_ws.title,
                                "source_row": row[0].row})

    _check(product, lines, supplier_rows, fx_rows, path.name, costing.title, issues)
    return product, lines, supplier_rows, fx_rows


def _check(product, lines, supplier_rows, fx_rows, file, sheet, issues: IssueLog) -> None:
    """Re-do the sheet's own arithmetic and report anything that does not add up."""
    rates = {f["currency"]: f["rate"] for f in fx_rows}
    rates["MYR"] = 1.0
    for s in supplier_rows:
        if None in (s["price"], s["per"]) or s["currency"] not in rates:
            issues.add("warning", file, sheet, s["source_row"], "supplier price, per or currency missing")
            continue
        expected = s["price"] / s["per"] * rates[s["currency"]]
        if s["myr_per_unit"] is not None and abs(expected - s["myr_per_unit"]) > 0.0002:
            issues.add("warning", file, sheet, s["source_row"],
                       f"MYR/unit shows {s['myr_per_unit']} but price/per x rate = {expected:.5f}")
    for line in lines:
        mine = [s["myr_per_unit"] for s in supplier_rows
                if s["part_id"] == line["part_id"] and s["myr_per_unit"] is not None]
        if mine and line["unit_cost_avg"] is not None:
            avg = sum(mine) / len(mine)
            if abs(avg - line["unit_cost_avg"]) > 0.0002:
                issues.add("warning", file, sheet, line["source_row"],
                           f"average of suppliers = {avg:.5f} but sheet shows {line['unit_cost_avg']}")
        if None not in (line["qty"], line["unit_cost_avg"], line["ext_cost"]):
            if abs(line["qty"] * line["unit_cost_avg"] - line["ext_cost"]) > 0.0006:
                issues.add("warning", file, sheet, line["source_row"],
                           f"qty x unit cost = {line['qty'] * line['unit_cost_avg']:.4f}, ext. cost shows {line['ext_cost']}")
    total = product.get("total_material_cost")
    if total is not None:
        line_sum = sum(l["ext_cost"] or 0 for l in lines)
        if abs(line_sum - total) > 0.001 * max(1, len(lines)):
            issues.add("warning", file, sheet, product.get("total_material_cost_row"),
                       f"total material cost {total} but lines add up to {line_sum:.4f}")
    else:
        issues.add("error", file, sheet, None, "TOTAL MATERIAL COST not found")


def clean_all_old_boms(folder: Path, matcher: SupplierMatcher, issues: IssueLog):
    products, lines, suppliers, fx = [], [], [], []
    files = sorted(folder.glob("*.xlsx"))
    if not files:
        issues.add("error", str(folder), "", None, "no old BOM workbooks found")
    for path in files:
        if path.name.startswith("~$"):
            continue
        try:
            p, l, s, f = clean_old_bom(path, matcher, issues)
        except Exception as exc:
            issues.add("error", path.name, "", None, f"could not read workbook: {exc}")
            continue
        if p:
            products.append(p)
            lines += l
            suppliers += s
            fx += f
    return products, lines, suppliers, fx
