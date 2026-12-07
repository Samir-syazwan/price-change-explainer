"""Check a supplier's written reason against what the numbers actually did.

These are simple word rules, not AI. They catch reasons that cannot be right,
so procurement (and the AI step) are warned instead of repeating them:
  * 'price up' written next to a price that went down (or the reverse)
  * 'no change' written next to a price that changed
  * a reason about a currency the supplier does not quote in
    (e.g. 'RMB exchange rate adjustment' from a German supplier quoting EUR)
"""
from __future__ import annotations

import re

_UP = re.compile(r"\b(up|increase\w*|higher|surcharge|surge|hike|naik|tariff|duty|dtuy|inflation|"
                 r"rais\w*|rise|risen|costlier|expensive)\b")
_DOWN = re.compile(r"\b(discount|down|promo\w*|prom|proom|prmoo|promop|lower\w*|reduc\w*|cheaper|"
                   r"competitive|better price|decrease\w*|drop\w*|cut)\b")
_SAME = re.compile(r"\b(no change|same|hold|unchanged|maintain\w*|freeze)\b")

_CURRENCY_WORDS = {
    "CNY": re.compile(r"\b(rmb|cny|yuan|renminbi)\b"),
    "USD": re.compile(r"\b(usd|us dollar|dollar)\b"),
    "EUR": re.compile(r"\b(eur|euro)\b"),
    "MYR": re.compile(r"\b(myr|ringgit|rm)\b"),
}


def claimed_direction(reason: str | None) -> str | None:
    """'up', 'down', 'same' or None when the words do not say."""
    text = (reason or "").lower()
    up, down, same = bool(_UP.search(text)), bool(_DOWN.search(text)), bool(_SAME.search(text))
    if same and not up and not down:
        return "same"
    if up and not down:
        return "up"
    if down and not up:
        return "down"
    return None


def actual_direction(old: float | None, new: float | None) -> str | None:
    if old is None or new is None:
        return None
    if abs(new - old) < 1e-9:
        return "same"
    return "up" if new > old else "down"


def check_reason(reason: str | None, old_price: float | None, new_price: float | None,
                 quote_currency: str | None) -> list[str]:
    """Return a list of plain-English warnings (empty list = nothing odd)."""
    flags = []
    said, did = claimed_direction(reason), actual_direction(old_price, new_price)
    if said and did and said != did:
        words = {"up": "went up", "down": "went down", "same": "did not change"}
        flags.append(f"reason suggests the price {words[said]}, but it {words[did]}")
    text = (reason or "").lower()
    for ccy, pattern in _CURRENCY_WORDS.items():
        if pattern.search(text) and quote_currency and ccy != quote_currency:
            flags.append(f"reason mentions {ccy} but this supplier quotes in {quote_currency}")
    return flags
