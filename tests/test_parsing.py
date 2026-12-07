from datetime import date, datetime

import pytest

from pce.parsing import (FileRejected, check_file, parse_excel_date, parse_inverted_date,
                         parse_per, parse_price, parse_sap_number, safe_csv_value, strip_zeros)


@pytest.mark.parametrize("text, expected", [
    ("13,02820", 13.0282),
    ("1,000", 1.0),            # one, not one thousand
    ("14,000", 14.0),
    ("1.234,50", 1234.5),
    ("3,45-", -3.45),          # SAP puts the minus sign at the end
    ("", None),
    ("abc", None),
])
def test_sap_numbers(text, expected):
    assert parse_sap_number(text) == expected


def test_strip_zeros():
    assert strip_zeros("000000000000100009") == "100009"
    assert strip_zeros(" 0000100001 ") == "100001"


def test_inverted_date():
    assert parse_inverted_date("79738998") == date(2026, 10, 1)
    assert parse_inverted_date("79759898") == date(2024, 1, 1)
    assert parse_inverted_date("x") is None


@pytest.mark.parametrize("value, expected", [
    (datetime(2026, 1, 1), date(2026, 1, 1)),
    ("01-Jan-26", date(2026, 1, 1)),
    ("01/09/2024", date(2024, 9, 1)),      # day first (Malaysia): 1 September
    ("01-Sep-26", date(2026, 9, 1)),
    ("not a date", None),
    (None, None),
])
def test_excel_dates(value, expected):
    assert parse_excel_date(value) == expected


def test_price_text():
    assert parse_price(2.65) == (2.65, None)
    assert parse_price("CNY 21.58") == (21.58, "CNY")
    assert parse_price("EUR 1.82") == (1.82, "EUR")
    assert parse_price(None) == (None, None)
    assert parse_price("TBC") == (None, None)


def test_per():
    assert parse_per(1000) == 1000
    assert parse_per("pc") == 1
    assert parse_per(None) is None


def test_formula_injection_is_neutralised():
    assert safe_csv_value("=HYPERLINK(\"http://x\")").startswith("'")
    assert safe_csv_value("+1+1") == "'+1+1"
    assert safe_csv_value("@SUM(A1)") == "'@SUM(A1)"
    assert safe_csv_value("-") == "-"
    assert safe_csv_value("labour cost") == "labour cost"
    assert safe_csv_value(-3.45) == -3.45


def test_file_type_and_size_limits(tmp_path):
    bad = tmp_path / "evil.exe"
    bad.write_bytes(b"x")
    with pytest.raises(FileRejected):
        check_file(bad)
    big = tmp_path / "big.csv"
    big.write_bytes(b"0" * (10 * 1024 * 1024 + 1))
    with pytest.raises(FileRejected):
        check_file(big)
