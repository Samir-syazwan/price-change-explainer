"""Clean the SAP export files from the legacy system's EXPORT screen.

Files (all read only, never changed):
    SAP_EXPORT_BOM.csv              which items go into each product
    SAP_EXPORT_COSTED_BOM.csv       the same, with today's unit cost of each item
    SAP_EXPORT_PRICE_CONDITIONS.csv every vendor price for every item, with validity dates
    SE16_MARA.txt                   material master (items and products)
    SE16_LFA1.txt                   vendor master
    SE16_TCURR.txt                  exchange rates

The CSVs are "printed reports": title lines and column headers repeat on every
page, '*' lines are subtotals and '**' is a grand total. We keep only real data
lines, and use the subtotal lines to prove that no data line was lost.
"""
from __future__ import annotations

import re
from pathlib import Path

from .issues import IssueLog
from .parsing import (check_file, clean_text, parse_inverted_date, parse_sap_date,
                      parse_sap_number, strip_zeros)


def _read_lines(path: Path) -> list[str]:
    check_file(path)
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding).splitlines()
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1").splitlines()


def read_sap_list(path: Path, issues: IssueLog):
    """Split a SAP list export into (header, data_rows, control_rows).

    data_rows and control_rows are lists of (line_number, fields).
    Line numbers start at 1, as in a text editor, so a person can find the line.
    """
    lines = _read_lines(path)
    header: list[str] | None = None
    data, control = [], []
    for i, line in enumerate(lines):
        line_no = i + 1
        fields = [f.strip() for f in line.split(";")]
        first = fields[0]
        if not line.strip() or all(f == "" for f in fields):
            continue                                   # blank line or ';;;;'
        if set(first) == {"-"}:
            header = header or [f.strip() for f in lines[i - 1].split(";")]
            continue                                   # '-------' under the header
        if first.isdigit():
            data.append((line_no, fields))
            continue
        if first.startswith("*"):
            control.append((line_no, fields))
            continue
        # Anything else is a page title, the plant line, the run date or the
        # repeated column header. These carry no data.
    if header is None:
        issues.add("error", path.name, "", None, "no column header found")
        header = []
    for line_no, fields in data:
        if len(fields) != len(header):
            issues.add("warning", path.name, "", line_no,
                       f"expected {len(header)} fields, found {len(fields)}")
    return header, data, control


def _control_number(fields: list[str]) -> tuple[str | None, float | None]:
    """'*;;;Components for 000000000000200001:;15' -> ('200001', 15.0)"""
    key, number = None, None
    for f in fields[1:]:
        m = re.search(r"(\d{6,})\s*:", f)
        if m:
            key = strip_zeros(m.group(1))
        elif f and key is not None and number is None:
            number = parse_sap_number(f)
    return key, number


def clean_bom(path: Path, issues: IssueLog) -> list[dict]:
    _, data, control = read_sap_list(path, issues)
    rows = []
    for line_no, f in data:
        if len(f) < 8:
            continue
        rows.append({
            "product_id": strip_zeros(f[0]),
            "product_desc": clean_text(f[1]),
            "item_no": clean_text(f[2]),
            "component_id": strip_zeros(f[3]),
            "component_desc": clean_text(f[4]),
            "qty": parse_sap_number(f[5]),
            "uom": clean_text(f[6]),
            "valid_from": parse_sap_date(f[7]),
            "source_file": path.name,
            "source_row": line_no,
        })
    # Check: SAP says how many components each product has.
    for line_no, f in control:
        product, expected = _control_number(f)
        if product and expected is not None:
            found = sum(1 for r in rows if r["product_id"] == product)
            if found != int(expected):
                issues.add("error", path.name, "", line_no,
                           f"product {product}: SAP lists {int(expected)} components, we read {found}")
    return rows


def clean_costed_bom(path: Path, issues: IssueLog) -> tuple[list[dict], list[dict]]:
    """Return (lines, product_totals)."""
    _, data, control = read_sap_list(path, issues)
    rows = []
    for line_no, f in data:
        if len(f) < 10:
            continue
        rows.append({
            "product_id": strip_zeros(f[0]),
            "product_desc": clean_text(f[1]),
            "item_no": clean_text(f[2]),
            "component_id": strip_zeros(f[3]),
            "component_desc": clean_text(f[4]),
            "qty": parse_sap_number(f[5]),
            "uom": clean_text(f[6]),
            "unit_cost": parse_sap_number(f[7]),
            "value": parse_sap_number(f[8]),
            "currency": clean_text(f[9]),
            "source_file": path.name,
            "source_row": line_no,
        })
    totals = []
    for line_no, f in control:
        if f[0] == "**":
            expected = next((parse_sap_number(x) for x in f[1:] if parse_sap_number(x) is not None), None)
            if expected is not None and int(expected) != len(rows):
                issues.add("error", path.name, "", line_no,
                           f"SAP total says {int(expected)} lines, we read {len(rows)}")
            continue
        product, total = _control_number(f)
        if product is None or total is None:
            continue
        line_sum = round(sum(r["value"] or 0 for r in rows if r["product_id"] == product), 4)
        if abs(line_sum - total) > 0.0005 * max(1, len([r for r in rows if r["product_id"] == product])):
            issues.add("warning", path.name, "", line_no,
                       f"product {product}: SAP total {total} but lines add up to {line_sum}")
        totals.append({"product_id": product, "material_cost": total, "currency": "MYR",
                       "lines_sum": line_sum, "source_file": path.name, "source_row": line_no})
    # Check each line: qty x unit cost = value (SAP rounds value to 4 decimals).
    for r in rows:
        if None in (r["qty"], r["unit_cost"], r["value"]):
            issues.add("error", path.name, "", r["source_row"], "missing qty, unit cost or value")
        elif abs(r["qty"] * r["unit_cost"] - r["value"]) > 0.0005:
            issues.add("warning", path.name, "", r["source_row"],
                       f"qty x unit cost = {r['qty'] * r['unit_cost']:.4f}, value shows {r['value']}")
    return rows, totals


def clean_price_conditions(path: Path, issues: IssueLog) -> list[dict]:
    _, data, control = read_sap_list(path, issues)
    rows = []
    for line_no, f in data:
        if len(f) < 11:
            continue
        rows.append({
            "vendor_id": strip_zeros(f[0]),
            "vendor_name": clean_text(f[1]),
            "material_id": strip_zeros(f[2]),
            "material_desc": clean_text(f[3]),
            "net_price": parse_sap_number(f[4]),
            "currency": clean_text(f[5]),
            "per": int(parse_sap_number(f[6]) or 1),
            "uom": clean_text(f[7]),
            "valid_from": parse_sap_date(f[8]),
            "valid_to": parse_sap_date(f[9]),
            "chg_pct": parse_sap_number(f[10]),
            "source_file": path.name,
            "source_row": line_no,
        })
    for line_no, f in control:
        vendor, expected = _control_number(f)
        if vendor and expected is not None:
            found = sum(1 for r in rows if r["vendor_id"] == vendor)
            if found != int(expected):
                issues.add("error", path.name, "", line_no,
                           f"vendor {vendor}: SAP lists {int(expected)} conditions, we read {found}")
    return rows


def read_se16(path: Path, issues: IssueLog) -> list[tuple[int, dict]]:
    """SE16 table dumps: 'Table:' line, 'Number of entries' line, then tab-separated rows."""
    lines = _read_lines(path)
    expected = None
    header = None
    rows = []
    for i, line in enumerate(lines):
        if line.startswith("Number of entries"):
            expected = int(re.sub(r"\D", "", line) or 0)
        elif line.startswith("Table:") or not line.strip():
            continue
        elif header is None:
            header = [h.strip() for h in line.split("\t")]
        else:
            values = [v.strip() for v in line.split("\t")]
            if len(values) != len(header):
                issues.add("warning", path.name, "", i + 1, f"expected {len(header)} columns, found {len(values)}")
                continue
            rows.append((i + 1, dict(zip(header, values))))
    if expected is not None and expected != len(rows):
        issues.add("error", path.name, "", None, f"header says {expected} entries, we read {len(rows)}")
    return rows


def clean_materials(path: Path, issues: IssueLog) -> list[dict]:
    return [{
        "material_id": strip_zeros(r["MATNR"]),
        "material_type": r["MTART"],            # ROH = raw material (bought), VERP = packaging, FERT = finished product
        "material_group": r["MATKL"],
        "description": clean_text(r["MAKTX"]),
        "uom": r["MEINS"],
        "source_file": path.name, "source_row": n,
    } for n, r in read_se16(path, issues)]


def clean_vendors(path: Path, issues: IssueLog) -> list[dict]:
    return [{
        "vendor_id": strip_zeros(r["LIFNR"]),
        "name": clean_text(r["NAME1"]),
        "country": r["LAND1"],
        "city": clean_text(r["ORT01"]),
        "currency": r["WAERS"],
        "source_file": path.name, "source_row": n,
    } for n, r in read_se16(path, issues)]


def clean_fx_rates(path: Path, issues: IssueLog) -> list[dict]:
    rows = []
    for n, r in read_se16(path, issues):
        valid_from = parse_inverted_date(r["GDATU"])
        rate = parse_sap_number(r["UKURS"].replace(".", ","))  # SE16 uses a dot here
        ffact = float(r["FFACT"] or 1)
        tfact = float(r["TFACT"] or 1)
        if valid_from is None or rate is None:
            issues.add("error", path.name, "", n, f"unreadable rate or date: {r}")
            continue
        rows.append({
            "from_currency": r["FCURR"],
            "to_currency": r["TCURR"],
            "valid_from": valid_from,
            "rate": round(rate * tfact / ffact, 6),   # MYR per 1 unit of from_currency
            "gdatu_raw": r["GDATU"],
            "source_file": path.name, "source_row": n,
        })
    return rows


def clean_all_sap(export_dir: Path, issues: IssueLog) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    files = {
        "bom": "SAP_EXPORT_BOM.csv",
        "costed_bom": "SAP_EXPORT_COSTED_BOM.csv",
        "price_conditions": "SAP_EXPORT_PRICE_CONDITIONS.csv",
        "materials": "SE16_MARA.txt",
        "vendors": "SE16_LFA1.txt",
        "fx_rates": "SE16_TCURR.txt",
    }
    for key, name in files.items():
        if not (export_dir / name).is_file():
            issues.add("error", name, "", None, f"file not found in {export_dir}")
    p = lambda key: export_dir / files[key]   # noqa: E731
    if p("bom").is_file():
        out["sap_bom"] = clean_bom(p("bom"), issues)
    if p("costed_bom").is_file():
        out["sap_costed_bom"], out["sap_product_totals"] = clean_costed_bom(p("costed_bom"), issues)
    if p("price_conditions").is_file():
        out["sap_price_conditions"] = clean_price_conditions(p("price_conditions"), issues)
    if p("materials").is_file():
        out["sap_materials"] = clean_materials(p("materials"), issues)
    if p("vendors").is_file():
        out["sap_vendors"] = clean_vendors(p("vendors"), issues)
    if p("fx_rates").is_file():
        out["sap_fx_rates"] = clean_fx_rates(p("fx_rates"), issues)
    return out
