"""Loads the office knowledge base from the (fictional) workbook.

In production this would read from SharePoint lists. Here it reads the
Excel file once so the policies stay the single source of truth.
"""
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import openpyxl

WORKBOOK = Path(__file__).parent / "data" / "Office_Manager_Mock_Data.xlsx"

# Simulation clock from the workbook's Guide sheet.
NOW = datetime(2026, 11, 2, 10, 0)          # Monday, 10:00 a.m. America/New_York
CAP_PER_PERSON = 35                          # CAT02


def _rows(ws):
    """The header is the first row whose first cell ends in 'ID'
    (rows above it are a title, a 'fictional data' banner and a blank row)."""
    values = list(ws.iter_rows(values_only=True))
    hi = next(i for i, r in enumerate(values) if isinstance(r[0], str) and r[0].endswith("ID"))
    header = [h for h in values[hi] if h is not None]
    out = []
    for r in values[hi + 1:]:
        if r[0] is None:
            continue
        row = {}
        for h, v in zip(header, r):
            if isinstance(v, datetime):
                v = v.date().isoformat()
            row[h] = v
        out.append(row)
    return out


@lru_cache(maxsize=1)
def load():
    wb = openpyxl.load_workbook(WORKBOOK, data_only=True)
    kb = {
        "policies": _rows(wb["Policies"]),
        "resources": _rows(wb["Resources"]),
        "vendors": _rows(wb["Catering_options"]),
        "history": _rows(wb["Order_history"]),
        "test_requests": _rows(wb["Test_requests"]),
    }
    kb["ids"] = {
        r[k]
        for sheet, k in [("policies", "Policy ID"), ("resources", "Resource ID"),
                         ("vendors", "Vendor ID"), ("history", "Order ID")]
        for r in kb[sheet]
    }
    return kb


def rooms():
    """Rooms are the resources with a seat count in their description."""
    out = {}
    for r in load()["resources"]:
        loc = str(r["Location or contact"])
        if "seats" in loc:
            seats = int(loc.split(" seats")[0].split()[-1])
            out[r["Resource ID"]] = {"name": r["Resource name"].replace(" meeting room", ""), "seats": seats}
    return out


def calendar_hint(days=21):
    """A small date table for the prompt. Models are unreliable at weekday math,
    so we give them the dates instead of asking them to compute."""
    d0 = NOW.date()
    lines = []
    for i in range(days):
        d = d0 + timedelta(days=i)
        lines.append(f"{d.strftime('%a %b')} {d.day}, {d.year} ({d.isoformat()})")
    return "\n".join(lines)


def business_days_between(start: date, end: date) -> int:
    """Business days strictly between two dates (lead-time counting is not
    defined in the policies; this is our documented assumption)."""
    n, d = 0, start + timedelta(days=1)
    while d < end:
        if d.weekday() < 5:
            n += 1
        d += timedelta(days=1)
    return n


def context_text():
    """Compact text version of the knowledge base that goes into the prompt."""
    kb = load()
    parts = ["## Policies (the authority for company rules)"]
    for p in kb["policies"]:
        parts.append(f"[{p['Policy ID']}] ({p['Category']}, owner {p['Owner']}) {p['Rule']}")
    parts.append("\n## Contacts and rooms")
    for r in kb["resources"]:
        parts.append(f"[{r['Resource ID']}] {r['Resource name']}: {r['Location or contact']}. {r['Notes']}")
    parts.append("\n## Catering vendors (estimates only; tax and service fees not supplied)")
    for v in kb["vendors"]:
        parts.append(f"[{v['Vendor ID']}] {v['Vendor and package']}: ${v['Price per person USD']}/person, "
                     f"${v['Delivery USD']} delivery, {v['Lead business days']} business days lead. {v['Dietary information']}")
    parts.append("\n## Past catering orders (context only, never current confirmation; no requester is recorded)")
    for h in kb["history"]:
        parts.append(f"[{h['Order ID']}] {h['Event date']}: {h['Attendees']} people, {h['Vendor ID']}. "
                     f"{h['Historical food notes']} Dietary: {h['Historical dietary counts']} {h['Record status']}")
    return "\n".join(parts)
