"""Match the many spellings of a supplier name to one SAP vendor number.

The Excel files write the same supplier in different ways:
    'HARMONI INDUSTRIAL SDN BHD', 'Harmoni Industrial', 'Ho Chi', 'Texas Polymer'
SAP's vendor table (SE16_LFA1) has one official name per vendor number.
We compare simplified names; if a name matches no vendor, or more than one,
we report it instead of guessing.
"""
from __future__ import annotations

import re

# Company-type words that people leave out when they type a name.
_SUFFIXES = {"SDN", "BHD", "CO", "LTD", "GMBH", "INC", "JSC", "BERHAD", "PTE", "LIMITED", "CORP"}


def simplify(name: str) -> list[str]:
    """'Harmoni Industrial Sdn. Bhd.' -> ['HARMONI', 'INDUSTRIAL']"""
    words = re.sub(r"[^A-Z0-9 ]", " ", name.upper()).split()
    return [w for w in words if w not in _SUFFIXES]


class SupplierMatcher:
    def __init__(self, vendors: list[dict]) -> None:
        # vendors: rows from SE16_LFA1 with 'vendor_id' and 'name'
        self.vendors = [(v["vendor_id"], v["name"], simplify(v["name"])) for v in vendors]

    def match(self, raw_name: str | None) -> tuple[str | None, str | None, str]:
        """Return (vendor_id, official_name, how_matched).

        how_matched is 'exact', 'short name', 'none' or 'ambiguous'.
        """
        if not raw_name or not raw_name.strip():
            return None, None, "none"
        words = simplify(raw_name)
        if not words:
            return None, None, "none"

        exact = [v for v in self.vendors if v[2] == words]
        if len(exact) == 1:
            return exact[0][0], exact[0][1], "exact"

        # Short name: the typed words are the first words of the official name,
        # e.g. 'Ho Chi' -> 'HO CHI MINH HARDWARE'.
        starts = [v for v in self.vendors if v[2][: len(words)] == words]
        if len(starts) == 1:
            return starts[0][0], starts[0][1], "short name"
        if len(starts) > 1:
            return None, None, "ambiguous"
        return None, None, "none"
