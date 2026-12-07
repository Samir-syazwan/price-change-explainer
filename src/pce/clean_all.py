"""Step 1 of the pipeline: clean every legacy file into tidy CSV tables.

Run:
    python -m pce.clean_all --exports <folder> --company <folder> [--out output/clean]

Without arguments the folders come from SAP_EXPORT_DIR / COMPANY_FILES_DIR
(.env or settings.json). The source files are only read, never changed.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from . import config
from .clean_oldbom import clean_all_old_boms
from .clean_pricelists import clean_all_price_lists
from .clean_sap import clean_all_sap
from .issues import IssueLog
from .parsing import safe_csv_value
from .reconcile import find_conflicts
from .suppliers import SupplierMatcher


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields: list[str] = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:   # utf-8-sig: Excel opens it correctly
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: safe_csv_value(v.isoformat() if isinstance(v, date) else v)
                        for k, v in r.items()})


def fill_per_from_sap(price_rows: list[dict], conditions: list[dict], issues: IssueLog) -> None:
    """Some price list layouts have no 'per' column. SAP knows whether a vendor
    quotes an item per 1, 100 or 1000 units, so we take it from there."""
    per_by_pair: dict[tuple, Counter] = {}
    per_by_item: dict[str, Counter] = {}
    for c in conditions:
        per_by_pair.setdefault((c["material_id"], c["vendor_id"]), Counter())[c["per"]] += 1
        per_by_item.setdefault(c["material_id"], Counter())[c["per"]] += 1
    for r in price_rows:
        if r["per"] is not None:
            continue
        pair = per_by_pair.get((r["item_id"], r["vendor_id"]))
        item = per_by_item.get(r["item_id"])
        if pair:
            r["per"], r["per_source"] = pair.most_common(1)[0][0], "SAP info record"
        elif item:
            r["per"], r["per_source"] = item.most_common(1)[0][0], "SAP, other vendor of the item"
            issues.add("info", r["source_file"], r["source_sheet"], r["source_row"],
                       "'per' taken from another vendor of this item in SAP")
        else:
            r["per"], r["per_source"] = 1, "assumed 1"
            issues.add("warning", r["source_file"], r["source_sheet"], r["source_row"],
                       "no 'per' in file or SAP: assumed per 1")
    for r in price_rows:
        r.setdefault("per_source", "price list")


def run(exports: Path, company: Path, out: Path) -> IssueLog:
    issues = IssueLog()
    sap = clean_all_sap(exports, issues)
    matcher = SupplierMatcher(sap.get("sap_vendors", []))

    price_rows = clean_all_price_lists(company / "price_lists", matcher, issues)
    fill_per_from_sap(price_rows, sap.get("sap_price_conditions", []), issues)

    conflicts = find_conflicts(price_rows, sap.get("sap_price_conditions", []), issues)

    products, lines, suppliers, fx = clean_all_old_boms(company / "Old Product Bom", matcher, issues)

    tables = dict(sap)
    tables["price_list_entries"] = price_rows
    tables["price_conflicts"] = conflicts
    tables["old_bom_products"] = products
    tables["old_bom_lines"] = lines
    tables["old_bom_supplier_prices"] = suppliers
    tables["old_bom_fx_rates"] = fx
    for name, rows in tables.items():
        write_csv(out / f"{name}.csv", rows)
    write_csv(out / "issues.csv", issues.as_rows())

    print(f"Cleaned data written to {out}")
    for name, rows in tables.items():
        print(f"  {name:28s} {len(rows):5d} rows")
    print(f"  issues: {issues.count('error')} errors, {issues.count('warning')} warnings, "
          f"{issues.count('info')} info (see issues.csv)")
    return issues


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Clean the legacy SAP exports and company Excel files.")
    ap.add_argument("--exports", default=config.get("SAP_EXPORT_DIR"), help="folder with SAP export files")
    ap.add_argument("--company", default=config.get("COMPANY_FILES_DIR"), help="folder with company Excel files")
    ap.add_argument("--out", default=str(Path(config.get("OUTPUT_DIR", "output")) / "clean"))
    args = ap.parse_args(argv)
    if not args.exports or not args.company:
        ap.error("give --exports and --company, or set SAP_EXPORT_DIR and COMPANY_FILES_DIR in .env")
    issues = run(Path(args.exports), Path(args.company), Path(args.out))
    return 1 if issues.count("error") else 0


if __name__ == "__main__":
    sys.exit(main())
