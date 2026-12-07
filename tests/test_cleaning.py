"""Tests on small, made-up files that copy the tricky parts of the real ones."""
from datetime import date, datetime

import openpyxl
from openpyxl.styles import PatternFill

from pce.clean_pricelists import classify_reason, clean_price_list
from pce.clean_sap import clean_costed_bom
from pce.issues import IssueLog
from pce.reconcile import find_conflicts
from pce.suppliers import SupplierMatcher

VENDORS = [
    {"vendor_id": "100006", "name": "HARMONI INDUSTRIAL SDN BHD"},
    {"vendor_id": "100018", "name": "HO CHI MINH HARDWARE JSC"},
    {"vendor_id": "100012", "name": "NINGBO SUNRISE METAL CO LTD"},
]


def test_supplier_names_match_sap_vendors():
    m = SupplierMatcher(VENDORS)
    assert m.match("HARMONI INDUSTRIAL SDN BHD")[0] == "100006"
    assert m.match("Harmoni Industrial")[0] == "100006"
    assert m.match("Ho Chi")[0] == "100018"
    assert m.match("FOSHAN GREENLINE MOULDING CO LTD") == (None, None, "none")


def test_reason_classes():
    assert classify_reason(None) == "blank"
    assert classify_reason("-") == "blank"
    assert classify_reason("TBC") == "pending"
    assert classify_reason("Chasing, no reply yet") == "pending"
    assert classify_reason("labour cost ?") == "unsure"
    assert classify_reason("price up") == "vague"
    assert classify_reason("Aluminium price increase") == "stated"


COSTED = """Costed Bill of Material - current prices;;;;;;;;;
Plant: 1000   Costing date: 01.12.2026;;;;;;;;;
;;;;;;;;;
Product;Product description;Item;Component;Component description;Qty;UoM;Unit cost;Value;Crcy
-------;-------------------;----;---------;---------------------;---;---;---------;-----;----
000000000000200001;RICE COOKER ;0010;000000000000100005;SEAL RING ;1,000;EA;0,70012;0,7001;MYR

Costed Bill of Material - current prices;;;;;;;;;
Product;Product description;Item;Component;Component description;Qty;UoM;Unit cost;Value;Crcy
-------;-------------------;----;---------;---------------------;---;---;---------;-----;----
000000000000200001;RICE COOKER ;0020;000000000000100043;SCREW ;12,000;EA;0,02000;0,2400;MYR
*;;;;Material cost 000000000000200001:;;;;0,9401;MYR
**;;;;Total lines;2;;;;
"""


def test_costed_bom_skips_page_headers_and_checks_totals(tmp_path):
    f = tmp_path / "SAP_EXPORT_COSTED_BOM.csv"
    f.write_text(COSTED, encoding="utf-8")
    issues = IssueLog()
    rows, totals = clean_costed_bom(f, issues)
    assert len(rows) == 2                         # repeated page header was skipped
    assert rows[1]["qty"] == 12.0                 # '12,000' is twelve
    assert rows[0]["component_id"] == "100005"
    assert totals[0]["material_cost"] == 0.9401
    assert issues.count("error") == 0 and issues.count("warning") == 0


def _layout_c_workbook(path):
    """Layout C: supplier in a merged cell, a yellow 'no reply' row, a text price."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "prices"
    ws.append(["MASTER PRICE LIST"])
    ws.append(["Item Code", "100009"])
    ws.append(["Description", "INNER POT"])
    ws.append([])
    ws.append(["Supplier", "Local/OS", "Effective", "Cur", "Per", "Old Price", "New Price", "%",
               "Reason (supplier)", "Date rec'd"])
    ws.append(["Harmoni Industrial", "Local", datetime(2025, 1, 1), "MYR", 1, None, 11.92, None, None])
    ws.append([None, None, "01/09/2026", "MYR", "pc", 11.92, 12.83, 0.07, "Aluminium price increase"])
    ws.append([None, None, datetime(2027, 1, 1), "MYR", 1, 12.83, None, None, "TBC"])
    ws.merge_cells("A6:A8")
    for cell in ws[8]:
        cell.fill = PatternFill("solid", fgColor="FFF2CC")
    ws.append(["NINGBO SUNRISE METAL CO LTD", "Overseas", "01-Jan-26", "CNY", 1, None, "CNY 19.76", None, "-"])
    wb.save(path)


def test_price_list_layout_c(tmp_path):
    path = tmp_path / "PriceList_100009_INNER_POT.xlsx"
    _layout_c_workbook(path)
    issues = IssueLog()
    rows = clean_price_list(path, SupplierMatcher(VENDORS), issues)
    assert len(rows) == 4
    harmoni = [r for r in rows if r["vendor_id"] == "100006"]
    assert len(harmoni) == 3                                  # merged supplier carried down
    sep = next(r for r in harmoni if r["effective_date"] == date(2026, 9, 1))
    assert sep["per"] == 1 and sep["price"] == 12.83
    assert sep["source_row"] == 7 and sep["source_sheet"] == "prices"
    pending = next(r for r in harmoni if r["year"] == 2027)
    assert pending["no_reply_yet"] is True and pending["reason_status"] == "pending"
    ningbo = next(r for r in rows if r["vendor_id"] == "100012")
    assert ningbo["price"] == 19.76 and ningbo["reason_status"] == "blank"


def test_conflict_between_excel_and_sap_is_reported():
    issues = IssueLog()
    prices = [{"item_id": "100040", "vendor_id": "100005", "vendor_name": "UTAMA", "price": 82.41,
               "per": 1000, "year": 2026, "effective_date": date(2026, 1, 1), "currency": "MYR",
               "source_file": "f.xlsx", "source_sheet": "s", "source_row": 14}]
    sap = [{"material_id": "100040", "vendor_id": "100005", "net_price": 82.14, "per": 1000,
            "valid_from": date(2026, 1, 1), "valid_to": date(9999, 12, 31)}]
    conflicts = find_conflicts(prices, sap, issues)
    assert len(conflicts) == 1 and conflicts[0]["sap_price"] == 82.14
    # SAP showing 2 decimals is NOT a conflict
    prices[0]["price"] = 82.1449
    assert find_conflicts(prices, sap, IssueLog()) == []
