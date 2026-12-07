"""Tests for the comparison on a tiny made-up product with two items."""
from datetime import date

import pytest

from pce.compare import Comparer
from pce.reasons import check_reason, claimed_direction

D25, D26 = date(2025, 12, 31), date(2026, 12, 1)
FAR = date(9999, 12, 31)


def _entry(item, vendor, eff, price, reason, row, currency="MYR", per=1):
    return {"item_id": item, "vendor_id": vendor, "supplier_raw": vendor, "effective_date": eff,
            "year": eff.year, "price": price, "per": per, "currency": currency, "reason": reason,
            "reason_status": "blank" if not reason else "stated", "no_reply_yet": False,
            "source_file": f"PriceList_{item}.xlsx", "source_sheet": "Sheet1", "source_row": row}


def tables():
    """Product P with items A (2 MYR suppliers) and B (1 USD supplier whose price did not change)."""
    return {
        "sap_vendors": [{"vendor_id": "V1", "name": "LOCAL ONE"}, {"vendor_id": "V2", "name": "LOCAL TWO"},
                        {"vendor_id": "V3", "name": "OVERSEAS"}],
        "sap_materials": [{"material_id": "A", "description": "PART A"},
                          {"material_id": "B", "description": "PART B"}],
        "sap_fx_rates": [{"from_currency": "USD", "valid_from": date(2026, 10, 1), "rate": 4.5}],
        "sap_costed_bom": [
            {"product_id": "P", "product_desc": "PRODUCT", "component_id": "A", "qty": 2.0, "uom": "EA",
             "unit_cost": 11.0, "value": 22.0, "source_file": "SAP_EXPORT_COSTED_BOM.csv", "source_row": 7},
            {"product_id": "P", "product_desc": "PRODUCT", "component_id": "B", "qty": 1.0, "uom": "EA",
             "unit_cost": 4.5, "value": 4.5, "source_file": "SAP_EXPORT_COSTED_BOM.csv", "source_row": 8},
        ],
        "sap_product_totals": [{"product_id": "P", "material_cost": 26.5,
                                "source_file": "SAP_EXPORT_COSTED_BOM.csv", "source_row": 9}],
        "sap_price_conditions": [
            {"material_id": "A", "vendor_id": "V1", "net_price": 12.0, "per": 1, "currency": "MYR",
             "valid_from": date(2026, 1, 1), "valid_to": FAR, "source_file": "c.csv", "source_row": 1},
            {"material_id": "A", "vendor_id": "V2", "net_price": 10.0, "per": 1, "currency": "MYR",
             "valid_from": date(2025, 1, 1), "valid_to": FAR, "source_file": "c.csv", "source_row": 2},
            {"material_id": "B", "vendor_id": "V3", "net_price": 1.0, "per": 1, "currency": "USD",
             "valid_from": date(2025, 1, 1), "valid_to": FAR, "source_file": "c.csv", "source_row": 3},
        ],
        "price_list_entries": [
            _entry("A", "V1", date(2025, 1, 1), 10.0, None, 5),
            _entry("A", "V1", date(2026, 1, 1), 12.0, "Aluminium price increase", 6),
            _entry("A", "V2", date(2025, 1, 1), 10.0, None, 7),
            _entry("A", "V2", date(2026, 1, 1), 10.0, "price up", 8),        # says up, did not change
            _entry("B", "V3", date(2025, 1, 1), 1.0, None, 5, currency="USD"),
            _entry("A", "V1", date(2027, 1, 1), 13.0, "labour cost", 9),     # 2027 quote
        ],
        "price_conflicts": [],
        "old_bom_products": [{"product_id": "P", "costing_date": D25, "total_material_cost": 24.2,
                              "total_material_cost_row": 30, "source_file": "OldBOM.xlsx",
                              "source_sheet": "Costing FY2025"}],
        "old_bom_lines": [
            {"product_id": "P", "part_id": "A", "qty": 2.0, "unit_cost_avg": 10.0, "ext_cost": 20.0,
             "uom": "EA", "source_file": "OldBOM.xlsx", "source_sheet": "Costing FY2025", "source_row": 9},
            {"product_id": "P", "part_id": "B", "qty": 1.0, "unit_cost_avg": 4.2, "ext_cost": 4.2,
             "uom": "EA", "source_file": "OldBOM.xlsx", "source_sheet": "Costing FY2025", "source_row": 12},
        ],
        "old_bom_supplier_prices": [
            {"product_id": "P", "part_id": "A", "vendor_id": "V1", "supplier_raw": "LOCAL ONE",
             "currency": "MYR", "price": 10.0, "per": 1, "source_file": "OldBOM.xlsx",
             "source_sheet": "Costing FY2025", "source_row": 9},
            {"product_id": "P", "part_id": "A", "vendor_id": "V2", "supplier_raw": "Local Two",
             "currency": "MYR", "price": 10.0, "per": 1, "source_file": "OldBOM.xlsx",
             "source_sheet": "Costing FY2025", "source_row": 10},
            {"product_id": "P", "part_id": "B", "vendor_id": "V3", "supplier_raw": "OVERSEAS",
             "currency": "USD", "price": 1.0, "per": 1, "source_file": "OldBOM.xlsx",
             "source_sheet": "Costing FY2025", "source_row": 12},
        ],
        "old_bom_fx_rates": [{"product_id": "P", "currency": "USD", "rate": 4.2, "valid_from": date(2025, 10, 1)}],
    }


@pytest.fixture
def result():
    return Comparer(tables()).compare("P")


def test_totals_and_checks(result):
    assert result["change"] == pytest.approx(2.3)
    assert result["all_checks_ok"]
    assert result["items_up"] == 2


def test_effects_add_up_to_the_change(result):
    e = result["effects"]
    assert e["supplier_price"] == pytest.approx(2.0)      # V1: +2 MYR / 2 suppliers x qty 2
    assert e["exchange_rate"] == pytest.approx(0.3)       # B: 1 USD x (4.5 - 4.2)
    total = sum(e.values())
    assert total == pytest.approx(result["change"])


def test_biggest_item_first_with_share(result):
    first = result["items"][0]
    assert first["part_id"] == "A"
    assert first["share_of_change_pct"] == pytest.approx(87.0, abs=0.1)


def test_reason_is_traceable(result):
    a = result["items"][0]
    v1 = next(s for s in a["suppliers"] if s["vendor_id"] == "V1")
    ev = v1["events_2026"][0]
    assert ev["reason"] == "Aluminium price increase"
    assert ev["source"] == "PriceList_A.xlsx, sheet 'Sheet1', row 6"
    assert ev["change_pct"] == pytest.approx(20.0)
    assert v1["quotes_2027"][0]["new_price"] == 13.0


def test_contradiction_and_fx_only_are_flagged(result):
    a = result["items"][0]
    v2 = next(s for s in a["suppliers"] if s["vendor_id"] == "V2")
    assert any("did not change" in f for f in v2["events_2026"][0]["flags"])
    b = result["items"][1]
    assert any("exchange rate" in f for f in b["suppliers"][0]["flags"])


def test_reason_rules():
    assert claimed_direction("gaji min naik, labour cost up") == "up"
    assert claimed_direction("Volume discount") == "down"
    assert claimed_direction("Promop rice") == "down"          # typo of 'Promo price'
    assert claimed_direction("labour cost") is None
    assert check_reason("supplier said cost up", 2.72, 2.61, "USD") == [
        "reason suggests the price went up, but it went down"]
    assert check_reason("RMB exchange rate adjustment", 1, 1.05, "EUR") == [
        "reason mentions CNY but this supplier quotes in EUR"]
