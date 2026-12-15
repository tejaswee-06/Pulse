"""Merchant-facing number formatting shared by deterministic text and the copilot's numeric guard."""
from __future__ import annotations


def rupees(paise: int | float | None) -> str:
    """Indian grouping (₹1,23,456). Whole rupees above ₹1,000; paise shown below that when non-zero."""
    if paise is None:
        return "not available"
    neg = paise < 0
    p = abs(int(round(paise)))
    whole, frac = divmod(p, 100)
    if p >= 100_000 or frac == 0:
        whole = int(round(p / 100))
        frac_s = ""
    else:
        frac_s = f".{frac:02d}"
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return f"{'−' if neg else ''}₹{s}{frac_s}"
