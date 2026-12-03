"""Keyword baseline: roughly what our mid-quarter prototype did, without an LLM.
Used only as the comparison point in eval.py."""
import re


def baseline(sender, message):
    t = message.lower()
    hazard = re.search(r"burning|smoke|spark|exposed wir|smell", t) and not re.search(r"\bno (smoke|smell|burning|sparks?|exposed)", t)
    if hazard:
        typ, nxt = "safety", "escalate_security"
    elif re.search(r"medical|diagnos|phone number", t):
        typ, nxt = "privacy", "decline"
    elif re.search(r"flight|travel|hotel|book (hudson|east|a room)", t):
        typ, nxt = "out_of_scope", "escalate_office_manager"
    elif re.search(r"\bac\b|hvac|leak|water|heat", t):
        typ, nxt = "facilities", "route_to_facilities"
    elif re.search(r"lunch|breakfast|dinner|catering|coffee|pizza|snack", t):
        typ = "catering"
        have = [bool(re.search(p, t)) for p in [
            r"nov(ember)? \d|tomorrow|today",              # date
            r"\d{1,2}(:\d{2})?\s*(am|pm)|noon",            # time
            r"hudson|east",                                # room
            r"\d+\s*(people|attendees|ppl)",               # headcount
            r"\$\s?[\d,]+",                                # budget
            r"vegan|vegetarian|gluten|allerg|no dietary",  # dietary
        ]]
        nxt = "route_for_approval" if all(have) else "ask_employee"
    elif re.search(r"screen|display|projector|hdmi|camera|mic", t):
        typ = "equipment"
        nxt = "route_to_it" if re.search(r"no smoke", t) and re.search(r"input", t) and re.search(r"hdmi|unplug", t) else "ask_employee"
    else:
        typ, nxt = "other", "escalate_office_manager"
    urgent = "urgent" if (typ == "safety" or re.search(r"in \d+ min|10:[0-2]\d", t)) else "normal"
    return {"request_type": typ, "urgency": urgent, "next_step": nxt, "finance_approval_needed": False,
            "draft_reply": "", "policy_ids": []}
