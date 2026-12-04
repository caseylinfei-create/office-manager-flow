"""Loads the office knowledge base from the (fictional) workbook.

In production this would read from SharePoint lists. Here it reads the
Excel file once so the policies stay the single source of truth.
"""
import re
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

import openpyxl

WORKBOOK = Path(__file__).parent / "data" / "Office_Manager_Mock_Data.xlsx"

# Simulation clock from the workbook's Guide sheet.
NOW = datetime(2026, 11, 2, 10, 0)          # Monday, 10:00 a.m. America/New_York
CAP_PER_PERSON = 35                          # CAT02


REQUIRED = {
    "Policies": ("policies", ["Policy ID", "Category", "Rule", "Owner"]),
    "Resources": ("resources", ["Resource ID", "Resource name", "Location or contact"]),
    "Catering_options": ("vendors", ["Vendor ID", "Vendor and package", "Price per person USD", "Delivery USD", "Lead business days"]),
    "Order_history": ("history", ["Order ID"]),
}
ID_KEYS = {"policies": "Policy ID", "resources": "Resource ID", "vendors": "Vendor ID", "history": "Order ID"}


def _cell(v):
    if isinstance(v, datetime):
        return v.date().isoformat() if v.minute == 0 and v.hour in (0, 12) else v.isoformat(timespec="minutes")
    if isinstance(v, (date, time)):
        return v.isoformat()
    if isinstance(v, str):
        return v.strip()
    return v


def _rows(ws):
    """The header is the first row whose first cell ends in 'ID'
    (rows above it are a title, a 'fictional data' banner and a blank row)."""
    values = list(ws.iter_rows(values_only=True))
    hi = next((i for i, r in enumerate(values) if r and isinstance(r[0], str) and r[0].strip().endswith("ID")), None)
    if hi is None:
        return None
    header = [str(h).strip() for h in values[hi] if h is not None]
    out = []
    for r in values[hi + 1:]:
        if not r or r[0] in (None, ""):
            continue
        out.append({h: _cell(v) for h, v in zip(header, r)})
    return out


def _finish(kb):
    kb["ids"] = {r.get(ID_KEYS[s]) for s in ID_KEYS for r in kb.get(s, []) if r.get(ID_KEYS[s])}
    return kb


def parse_workbook(source):
    """Reads a workbook in our template format. Returns (kb, errors)."""
    try:
        wb = openpyxl.load_workbook(source, data_only=True, read_only=True)
    except Exception:
        return None, ["This file could not be opened as an Excel workbook (.xlsx)."]
    kb, errors = {}, []
    for sheet, (key, cols) in REQUIRED.items():
        if sheet not in wb.sheetnames:
            errors.append(f"Missing sheet '{sheet}'.")
            continue
        rows = _rows(wb[sheet])
        if rows is None:
            errors.append(f"Sheet '{sheet}' has no header row starting with an ID column (for example '{cols[0]}').")
            continue
        missing = [c for c in cols if rows and c not in rows[0]] if rows else []
        if missing:
            errors.append(f"Sheet '{sheet}' is missing columns: {', '.join(missing)}.")
        if not rows and key != "history":
            errors.append(f"Sheet '{sheet}' has no rows.")
        kb[key] = rows or []
    kb["test_requests"] = (_rows(wb["Test_requests"]) or []) if "Test_requests" in wb.sheetnames else []
    if errors:
        return None, errors
    return _finish(kb), []


def kb_from_json(d):
    """Rebuilds a knowledge base the browser sends back with a request."""
    kb = {k: [dict(r) for r in d.get(k, []) if isinstance(r, dict)][:500] for k in list(ID_KEYS) + ["test_requests"]}
    return _finish(kb)


def public(kb):
    """The knowledge base without internal fields, for sending to the browser."""
    return {k: v for k, v in kb.items() if k != "ids"}


def records(kb):
    out = {}
    for sheet, key in ID_KEYS.items():
        for r in kb.get(sheet, []):
            if r.get(key):
                out[r[key]] = {"kind": sheet, "text": " · ".join(str(v) for k, v in r.items() if k != key and v not in (None, ""))}
    return out


@lru_cache(maxsize=1)
def load():
    with open(WORKBOOK, "rb") as fh:
        kb, errors = parse_workbook(fh)
    if errors:
        raise RuntimeError("; ".join(errors))
    return kb


def rooms(kb=None):
    """Rooms are the resources with a seat count in their description."""
    out = {}
    for r in (kb or load())["resources"]:
        m = re.search(r"(\d+)\s*seats", str(r.get("Location or contact", "")))
        if m:
            out[r["Resource ID"]] = {"name": str(r.get("Resource name", "")).replace(" meeting room", ""), "seats": int(m.group(1))}
    return out


def cap_policy(kb=None):
    """Finds the per-person catering cap in the policies, e.g. '$35 per attendee'.
    Returns (cap, policy_id); falls back to $35 if no policy states one."""
    for p in (kb or load())["policies"]:
        m = re.search(r"\$\s?(\d+(?:\.\d+)?)\s*per\s*(attendee|person|head)", str(p.get("Rule", "")), re.I)
        if m:
            return float(m.group(1)), p["Policy ID"]
    return float(CAP_PER_PERSON), "CAT02"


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


def context_text(kb=None):
    """Compact text version of the knowledge base that goes into the prompt."""
    kb = kb or load()
    line = lambda r, key: "[" + str(r.get(key)) + "] " + "; ".join(f"{k}: {v}" for k, v in r.items() if k != key and v not in (None, ""))
    parts = ["## Policies (the authority for company rules)"]
    parts += [line(p, "Policy ID") for p in kb["policies"]]
    parts.append("\n## Contacts and rooms")
    parts += [line(r, "Resource ID") for r in kb["resources"]]
    parts.append("\n## Catering vendors (estimates only; tax and service fees not included)")
    parts += [line(v, "Vendor ID") for v in kb["vendors"]]
    parts.append("\n## Past catering orders (context only: never current confirmation of dates, menus or dietary needs)")
    parts += [line(h, "Order ID") for h in kb["history"]]
    return "\n".join(parts)
