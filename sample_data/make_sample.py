"""Cut a small sample out of the legacy system's files (SUBMISSION.md section 3.6).

    python sample_data/make_sample.py --exports <legacy exports folder> --company <legacy company_files folder>

Writes sample_data/exports and sample_data/company_files with the SAME layout and the
same messy formats as the real folders, so the normal code reads them unchanged:
  * only the products in SAMPLE_PRODUCTS (at most 3);
  * only the items, vendors, price conditions, price lists and old BOM sheets those
    products use;
  * SAP report lines are copied as they are; only the count and total lines are
    rewritten to match the smaller files.
The data is the course's fictional data. Products kept unseen for the evaluation
(EVALUATION_PRODUCTS) are never put in the sample.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

SAMPLE_PRODUCTS = ["200001", "200003", "200011"]
EVALUATION_PRODUCTS = ["200005", "200008", "200009", "200010", "200012"]   # never in the sample
HERE = Path(__file__).resolve().parent


def zeros(code: str, width: int = 18) -> str:
    return code.zfill(width)


def read(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8-sig").splitlines()


def write(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # SAP writes Windows line ends; newline="" stops Python adding a second \r
    path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8", newline="")


def split_report(lines: list[str]):
    """Return (title lines before the header, header line, dash line, data lines)."""
    dash = next(i for i, l in enumerate(lines) if set(l.split(";")[0].strip()) == {"-"})
    data = [l for l in lines if l.split(";")[0].strip().isdigit()]
    return lines[:dash - 1], lines[dash - 1], lines[dash], data


def sap_number(x: float, decimals: int) -> str:
    return f"{x:.{decimals}f}".replace(".", ",")


def cut_bom(src: Path, dst: Path, products: set[str]) -> set[str]:
    title, header, dash, data = split_report(read(src))
    width = len(header.split(";"))
    out, items = title + [header, dash], set()
    for p in sorted(products):
        rows = [l for l in data if l.split(";")[0].lstrip("0") == p]
        out += rows
        items |= {r.split(";")[3].lstrip("0") for r in rows}
        out.append(";".join(["*", "", "", f"Components for {zeros(p)}:", str(len(rows))] + [""] * (width - 5)))
    write(dst, out)
    return items


def cut_costed_bom(src: Path, dst: Path, products: set[str]) -> None:
    title, header, dash, data = split_report(read(src))
    out, total_lines = title + [header, dash], 0
    for p in sorted(products):
        rows = [l for l in data if l.split(";")[0].lstrip("0") == p]
        out += rows
        total_lines += len(rows)
        cost = sum(float(r.split(";")[8].replace(".", "").replace(",", ".")) for r in rows)
        out.append(f"*;;;;Material cost {zeros(p)}:;;;;{sap_number(cost, 4)};MYR")
    out.append(f"**;;;;Total lines;{total_lines};;;;")
    write(dst, out)


def cut_price_conditions(src: Path, dst: Path, items: set[str]) -> set[str]:
    title, header, dash, data = split_report(read(src))
    width = len(header.split(";"))
    rows = [l for l in data if l.split(";")[2].lstrip("0") in items]
    vendors = sorted({r.split(";")[0] for r in rows})
    out = title + [header, dash]
    for v in vendors:
        mine = [r for r in rows if r.split(";")[0] == v]
        out += mine
        out.append(";".join(["*", "", "", f"Vendor {v}:", str(len(mine))] + [""] * (width - 5)))
    write(dst, out)
    return {v.lstrip("0") for v in vendors}


def cut_se16(src: Path, dst: Path, keep) -> None:
    lines = read(src)
    head = next(i for i, l in enumerate(lines) if "\t" in l)        # the column header line
    rows = [l for l in lines[head + 1:] if l.strip() and keep(l.split("\t")[0].lstrip("0"))]
    out = []
    for l in lines[:head]:
        out.append(re.sub(r"\d+\s*$", str(len(rows)), l) if l.startswith("Number of entries") else l)
    write(dst, out + [lines[head]] + rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--exports", required=True, help="the legacy system's exports folder")
    ap.add_argument("--company", required=True, help="the legacy system's company_files folder")
    ap.add_argument("--out", default=str(HERE), help="where to write (default: this folder)")
    args = ap.parse_args(argv)
    exports, company, out = Path(args.exports), Path(args.company), Path(args.out)
    assert not set(SAMPLE_PRODUCTS) & set(EVALUATION_PRODUCTS), "a held-out product is in the sample"
    assert len(SAMPLE_PRODUCTS) <= 3, "the sample may hold at most 3 products"

    for sub in ("exports", "company_files"):
        shutil.rmtree(out / sub, ignore_errors=True)
    products = set(SAMPLE_PRODUCTS)
    items = cut_bom(exports / "SAP_EXPORT_BOM.csv", out / "exports" / "SAP_EXPORT_BOM.csv", products)
    cut_costed_bom(exports / "SAP_EXPORT_COSTED_BOM.csv", out / "exports" / "SAP_EXPORT_COSTED_BOM.csv", products)
    vendors = cut_price_conditions(exports / "SAP_EXPORT_PRICE_CONDITIONS.csv",
                                   out / "exports" / "SAP_EXPORT_PRICE_CONDITIONS.csv", items)
    cut_se16(exports / "SE16_MARA.txt", out / "exports" / "SE16_MARA.txt", lambda m: m in items | products)
    cut_se16(exports / "SE16_LFA1.txt", out / "exports" / "SE16_LFA1.txt", lambda v: v in vendors)
    shutil.copy2(exports / "SE16_TCURR.txt", out / "exports" / "SE16_TCURR.txt")

    copied = 0
    for f in sorted((company / "price_lists").glob("PriceList_*.xlsx")):
        m = re.match(r"PriceList_(\d+)_", f.name)
        if m and m.group(1) in items:
            (out / "company_files" / "price_lists").mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, out / "company_files" / "price_lists" / f.name)
            copied += 1
    boms = 0
    for f in sorted((company / "Old Product Bom").glob("OldBOM_*.xlsx")):
        m = re.match(r"OldBOM_FY\d{4}_(\d+)_", f.name)
        if m and m.group(1) in products:
            (out / "company_files" / "Old Product Bom").mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, out / "company_files" / "Old Product Bom" / f.name)
            boms += 1
    print(f"Sample written to {out}: {len(products)} products, {len(items)} items, {len(vendors)} vendors, "
          f"{copied} price lists, {boms} old BOM sheets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
