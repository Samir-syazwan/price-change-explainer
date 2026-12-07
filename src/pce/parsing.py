"""Small helpers that turn messy text from the legacy files into clean values.

Every helper returns None when a value is missing, so callers can decide how to
report it. None of them ever guess silently: anything odd is reported by the
caller as an "issue" with its file, sheet and row.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB: the real files are well under 100 KB
ALLOWED_SUFFIXES = {".csv", ".txt", ".xlsx"}


class FileRejected(Exception):
    """A file we refuse to read (wrong type, too big)."""


def check_file(path: Path) -> None:
    """Security: only read the file types we expect, and only up to a size limit."""
    if path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise FileRejected(f"{path.name}: file type {path.suffix} is not allowed")
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise FileRejected(f"{path.name}: {size} bytes is over the {MAX_FILE_BYTES} byte limit")


def clean_text(value) -> str | None:
    """Strip spaces; empty text becomes None."""
    if value is None:
        return None
    text = str(value).strip()
    text = re.sub(r"\s+", " ", text)
    return text or None


def strip_zeros(code: str | int | None) -> str | None:
    """SAP pads codes with zeros: '000000000000100009' -> '100009'."""
    text = clean_text(code)
    if text is None:
        return None
    text = text.lstrip("0")
    return text or "0"


def parse_sap_number(text: str | None) -> float | None:
    """SAP list output uses European numbers.

    '13,02820' -> 13.0282   '1,000' -> 1.0 (NOT one thousand)
    '1.234,50' -> 1234.5    '3,45-' -> -3.45 (minus sign at the end)
    """
    text = clean_text(text)
    if text is None:
        return None
    negative = text.endswith("-") or text.startswith("-")
    text = text.strip("-").replace(".", "").replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        return None
    return -number if negative else number


def parse_sap_date(text: str | None) -> date | None:
    """SAP dates look like '01.12.2026' (day.month.year)."""
    text = clean_text(text)
    if text is None:
        return None
    try:
        return datetime.strptime(text, "%d.%m.%Y").date()
    except ValueError:
        return None


def parse_inverted_date(text: str | None) -> date | None:
    """SAP stores exchange-rate dates 'inverted': 99999999 minus YYYYMMDD.

    '79738998' -> 99999999 - 79738998 = 20261001 -> 1 Oct 2026
    """
    text = clean_text(text)
    if text is None or not text.isdigit():
        return None
    real = str(99999999 - int(text))
    try:
        return datetime.strptime(real, "%Y%m%d").date()
    except ValueError:
        return None


# Date formats seen in the Excel files. Malaysia writes the day first,
# so '01/09/2024' is 1 September 2024, never 9 January.
_EXCEL_DATE_FORMATS = ("%d-%b-%y", "%d-%b-%Y", "%d/%m/%Y", "%d/%m/%y", "%d.%m.%Y", "%Y-%m-%d")


def parse_excel_date(value) -> date | None:
    """Excel cells hold either a real date or text like '01-Jan-26' or '01/09/2024'."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = clean_text(value)
    if text is None:
        return None
    for fmt in _EXCEL_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


_PRICE_WITH_CURRENCY = re.compile(r"^\s*([A-Z]{3})\s*([0-9]+(?:[.,][0-9]+)?)\s*$")


def parse_price(value) -> tuple[float | None, str | None]:
    """A price cell may be a number, empty, or text like 'CNY 21.58'.

    Returns (price, currency_written_in_the_cell). The currency is only set when
    the cell itself carried one, so the caller can check it against the
    currency column.
    """
    if value is None:
        return None, None
    if isinstance(value, (int, float)):
        return float(value), None
    text = clean_text(value)
    if text is None:
        return None, None
    match = _PRICE_WITH_CURRENCY.match(text.upper())
    if match:
        return float(match.group(2).replace(",", ".")), match.group(1)
    try:
        return float(text.replace(",", "")), None
    except ValueError:
        return None, None


def parse_per(value) -> int | None:
    """'Price per' quantity: 1, 100 or 1000. 'pc' (piece) means 1."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else None
    text = clean_text(value)
    if text is None:
        return None
    if text.lower() in {"pc", "pcs", "ea", "each", "unit"}:
        return 1
    digits = re.sub(r"[^0-9]", "", text)
    return int(digits) if digits else None


def safe_csv_value(value):
    """Stop spreadsheet formula injection when our CSVs are opened in Excel.

    A cell starting with = + @ (or - followed by a letter) could run as a
    formula, so it gets a leading apostrophe. Numbers are left alone.
    """
    if not isinstance(value, str) or not value:
        return value
    if value[0] in "=+@\t\r" or (value[0] == "-" and len(value) > 1 and not value[1].isdigit()
                                 and value[1] not in ". "):
        return "'" + value
    return value
