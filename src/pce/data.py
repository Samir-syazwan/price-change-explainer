"""Load the cleaned CSV tables (written by clean_all) back into typed Python values."""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

DATE_FIELDS = {"effective_date", "valid_from", "valid_to", "costing_date", "received"}
INT_FIELDS = {"per", "excel_per", "sap_per", "source_row", "year", "supplier_count"}
FLOAT_FIELDS = {"qty", "unit_cost", "value", "material_cost", "net_price", "rate", "price", "old_price",
                "myr_per_unit", "unit_cost_avg", "ext_cost", "total_material_cost", "labour", "overhead",
                "total_product_cost", "excel_price", "sap_price", "chg_pct", "chg_pct_in_file"}
BOOL_FIELDS = {"no_reply_yet"}

TABLES = ["sap_bom", "sap_costed_bom", "sap_product_totals", "sap_price_conditions", "sap_materials",
          "sap_vendors", "sap_fx_rates", "price_list_entries", "price_conflicts", "old_bom_products",
          "old_bom_lines", "old_bom_supplier_prices", "old_bom_fx_rates"]


def _convert(key: str, value: str):
    if value == "" or value is None:
        return None
    if value.startswith("'"):                 # undo the formula-injection guard
        value = value[1:]
    if key in DATE_FIELDS:
        return date.fromisoformat(value)
    if key in INT_FIELDS:
        return int(float(value))
    if key in FLOAT_FIELDS:
        return float(value)
    if key in BOOL_FIELDS:
        return value == "True"
    return value


def load_table(folder: Path, name: str) -> list[dict]:
    path = folder / f"{name}.csv"
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [{k: _convert(k, v) for k, v in row.items()} for row in csv.DictReader(fh)]


def load_clean(folder: Path) -> dict[str, list[dict]]:
    return {name: load_table(Path(folder), name) for name in TABLES}
