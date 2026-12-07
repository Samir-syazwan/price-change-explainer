"""Clean the item manager's Excel price lists (company_files/price_lists).

There is one workbook per item, but at least four different layouts:

  A  No. | Date | Vendor | Curr | Before | After | Chg | Remarks
  B  Date | Supplier | Cur | Price | Why                       (newest first, no 'Per')
  C  Supplier | Local/OS | Effective | Cur | Per | Old Price | New Price | % | Reason (supplier) | Date rec'd
     (supplier name in a merged cell over several rows)
  D  Eff. Date | Supplier Name | Origin | CCY | UOM Qty | Unit Price | chg % | Supplier remarks | Recv
     (with '--- 2026 ---' divider rows)

Instead of four separate readers we find the header row, then map each column
name to one standard field. A new layout with familiar column names needs no
code change. Every output row keeps its source file, sheet and row number, so
each reason can be traced back.
"""
from __future__ import annotations

import re
from pathlib import Path

import openpyxl
from openpyxl.cell.cell import MergedCell

from .issues import IssueLog
from .parsing import (check_file, clean_text, parse_excel_date, parse_per, parse_price)
from .suppliers import SupplierMatcher

# Column name in the file (lower case) -> our standard field name.
COLUMN_MAP = {
    "no.": "line_no",
    "date": "effective_date", "eff. date": "effective_date", "effective": "effective_date",
    "vendor": "supplier", "supplier": "supplier", "supplier name": "supplier",
    "local/os": "origin", "origin": "origin",
    "curr": "currency", "cur": "currency", "ccy": "currency",
    "per": "per", "uom qty": "per",
    "before": "old_price", "old price": "old_price",
    "after": "price", "price": "price", "new price": "price", "unit price": "price",
    "chg": "chg_pct", "%": "chg_pct", "chg %": "chg_pct",
    "remarks": "reason", "why": "reason", "reason (supplier)": "reason", "supplier remarks": "reason",
    "date rec'd": "received", "recv": "received",
}
REQUIRED = {"effective_date", "supplier", "currency", "price"}
YELLOW = "00FFF2CC"   # the files say: yellow = no reply yet from supplier

# How a reason reads, decided by simple rules (no AI). The AI step later uses
# this so that a blank or vague remark is reported as such, never filled in.
_BLANK = {"", "-", "--", "n/a", "na", "nil", "none"}
_PENDING = ("tbc", "to revert", "chasing", "no reply", "awaiting", "pending")
# Vague: says that (or when) the price moved, not why.
_VAGUE = {"price up", "increase", "price increase", "supplier said cost up", "cost up",
          "general cost increase", "price revision", "adjustment", "annual price review",
          "price revision for next year", "annual increment", "yearly adjustment",
          "cost up across the board", "see email", "price down", "new price", "revised price"}


def classify_reason(reason: str | None) -> str:
    """'blank', 'pending', 'unsure' (has a '?'), 'vague' or 'stated'."""
    text = (reason or "").strip().lower()
    if text in _BLANK:
        return "blank"
    if any(p in text for p in _PENDING):
        return "pending"
    if "?" in text:
        return "unsure"
    if text in _VAGUE:
        return "vague"
    return "stated"


def _item_from_filename(path: Path) -> str | None:
    m = re.match(r"PriceList_(\d+)_", path.name)
    return m.group(1) if m else None


def _item_from_sheet(ws) -> str | None:
    """The item code also appears near the top: 'Part No: 100002', 'Material 100001', '100009  INNER POT'."""
    for row in ws.iter_rows(min_row=1, max_row=5):
        for cell in row:
            m = re.search(r"\b(1\d{5})\b", str(cell.value or ""))
            if m:
                return m.group(1)
    return None


def _find_header(ws) -> tuple[int, dict[int, str]] | None:
    """Look in the first 10 rows for the row whose cells are known column names."""
    for row in ws.iter_rows(min_row=1, max_row=10):
        mapping = {}
        for cell in row:
            name = clean_text(cell.value)
            if name and name.lower() in COLUMN_MAP:
                mapping[cell.column] = COLUMN_MAP[name.lower()]
        if REQUIRED.issubset(mapping.values()):
            return row[0].row, mapping
    return None


def clean_price_list(path: Path, matcher: SupplierMatcher, issues: IssueLog) -> list[dict]:
    check_file(path)
    wb = openpyxl.load_workbook(path, data_only=True)   # data_only: read values, never run formulas
    item_id = _item_from_filename(path)
    rows: list[dict] = []

    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            issues.add("warning", path.name, ws.title, None, "hidden sheet skipped")
            continue
        found = _find_header(ws)
        if not found:
            continue
        header_row, columns = found

        in_sheet = _item_from_sheet(ws)
        if item_id and in_sheet and in_sheet != item_id:
            issues.add("warning", path.name, ws.title, None,
                       f"file name says item {item_id} but the sheet says {in_sheet}")
        item_id = item_id or in_sheet

        last_supplier, last_origin = None, None
        for row in ws.iter_rows(min_row=header_row + 1):
            values = {field: row[col - 1].value for col, field in columns.items() if col - 1 < len(row)}
            first = clean_text(row[0].value)
            if all(clean_text(v) is None for v in values.values()):
                continue                                         # empty row
            if first and first.startswith("---"):
                continue                                         # '--- 2026 ---' divider
            r = row[0].row
            notes: list[str] = []

            # Layout C writes the supplier once in a merged cell: carry it down,
            # but only when the empty cell really is part of a merged block.
            supplier_raw = clean_text(values.get("supplier"))
            supplier_col = next(c for c, f in columns.items() if f == "supplier")
            origin_carry = None
            if supplier_raw is None and last_supplier and isinstance(row[supplier_col - 1], MergedCell):
                supplier_raw, origin_carry = last_supplier, last_origin
            elif supplier_raw is None:
                issues.add("warning", path.name, ws.title, r, "no supplier on this row: kept, flagged")
            origin = clean_text(values.get("origin")) or origin_carry
            last_supplier, last_origin = supplier_raw, origin

            eff_date = parse_excel_date(values.get("effective_date"))
            if eff_date is None:
                issues.add("error", path.name, ws.title, r,
                           f"unreadable date {values.get('effective_date')!r}: row skipped")
                continue

            currency = clean_text(values.get("currency"))
            currency = currency.upper() if currency else None
            price, price_ccy = parse_price(values.get("price"))
            if price_ccy and currency and price_ccy != currency:
                notes.append(f"price cell says {price_ccy} but currency column says {currency}")
            elif price_ccy:
                notes.append(f"price written as text '{values.get('price')}'")
            old_price, _ = parse_price(values.get("old_price"))

            per_raw = values.get("per")
            per = parse_per(per_raw)
            if isinstance(per_raw, str):
                notes.append(f"'per' written as '{per_raw}'")

            vendor_id, vendor_name, how = matcher.match(supplier_raw)
            if vendor_id is None and supplier_raw:
                issues.add("warning", path.name, ws.title, r,
                           f"supplier '{supplier_raw}' not found in SAP vendors ({how}): kept, flagged")
            no_reply = any(c.fill is not None and c.fill.fill_type and c.fill.fgColor.rgb == YELLOW
                           for c in row)
            if price is None:
                notes.append("no price")

            reason = clean_text(values.get("reason"))
            chg = values.get("chg_pct")
            if isinstance(chg, str):                       # layout A writes '+2.6%'
                m = re.search(r"[-+]?\d+(\.\d+)?", chg)
                chg = float(m.group()) / 100 if m else None

            for n in notes:
                issues.add("info", path.name, ws.title, r, n)

            rows.append({
                "item_id": item_id,
                "effective_date": eff_date,
                "year": eff_date.year,
                "supplier_raw": supplier_raw,
                "vendor_id": vendor_id,
                "vendor_name": vendor_name,
                "supplier_match": how,
                "origin": origin,
                "currency": currency,
                "per": per,                      # None = file has no 'per' column; filled from SAP later
                "price": price,
                "old_price": old_price,
                "chg_pct_in_file": round(chg, 6) if isinstance(chg, (int, float)) else None,
                "reason": reason,
                "reason_status": classify_reason(reason),
                "no_reply_yet": no_reply,
                "received": parse_excel_date(values.get("received")),
                "notes": "; ".join(notes),
                "source_file": path.name,
                "source_sheet": ws.title,
                "source_row": r,
            })

    if not rows:
        issues.add("error", path.name, "", None, "no price table found in this workbook")
    rows.sort(key=lambda x: (x["vendor_id"] or x["supplier_raw"] or "", x["effective_date"]))
    return rows


def clean_all_price_lists(folder: Path, matcher: SupplierMatcher, issues: IssueLog) -> list[dict]:
    all_rows: list[dict] = []
    files = sorted(folder.glob("*.xlsx"))
    if not files:
        issues.add("error", str(folder), "", None, "no .xlsx price lists found")
    for path in files:
        if path.name.startswith("~$"):
            continue                                  # Excel's temporary lock file
        try:
            all_rows.extend(clean_price_list(path, matcher, issues))
        except Exception as exc:                      # a broken file must not stop the rest
            issues.add("error", path.name, "", None, f"could not read workbook: {exc}")
    return all_rows
