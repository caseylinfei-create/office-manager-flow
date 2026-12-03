"""OfficeFlow AI: the office manager's view.

Run locally:  streamlit run app.py
Needs OPENAI_API_KEY in the environment or in .streamlit/secrets.toml.
"""
import csv
import io
import os

import streamlit as st

# Secrets must be in the environment before the engine creates its client.
for key in ("OPENAI_API_KEY", "OPENAI_MODEL"):
    try:
        if key in st.secrets and not os.getenv(key):
            os.environ[key] = st.secrets[key]
    except Exception:
        pass

import engine  # noqa: E402
from knowledge import load  # noqa: E402

st.set_page_config(page_title="OfficeFlow AI", layout="wide")

STEP_LABEL = {
    "ask_employee": "Ask the employee for details",
    "answer_question": "Answer the question",
    "route_for_approval": "Send for approval",
    "route_to_it": "Send to IT",
    "route_to_facilities": "Send to Facilities",
    "escalate_security": "Alert Security now",
    "escalate_office_manager": "Office Manager decides",
    "decline": "Decline politely",
}
ROLES = ["Front desk admin", "Office Manager", "Finance approver"]

# ------------------------------------------------------------------ state
ss = st.session_state
if "inbox" not in ss:
    ss.inbox = [{"id": r["Request ID"], "sender": r["Sender"], "message": r["Employee message"]}
                for r in load()["test_requests"]]
    ss.results, ss.log, ss.feedback, ss.status = {}, {}, [], {}


def log(rid, text):
    ss.log.setdefault(rid, []).append(f"{ss.role}: {text}")


def record_lookup(i):
    kb = load()
    for sheet, k in [("policies", "Policy ID"), ("resources", "Resource ID"),
                     ("vendors", "Vendor ID"), ("history", "Order ID")]:
        for r in kb[sheet]:
            if r[k] == i:
                return " · ".join(str(v) for kk, v in r.items() if kk != k and v)
    return ""


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("OfficeFlow AI")
    st.caption("Simulated clock: Mon, Nov 2, 2026, 10:00 a.m. ET")
    ss.role = st.selectbox("Acting as", ROLES)
    version = st.selectbox("Prompt version", ["v2", "v1"],
                           help="v1 is our first naive prompt, kept for comparison.")
    st.caption(f"Model: `{engine.MODEL}`")
    if not os.getenv("OPENAI_API_KEY"):
        st.error("No OPENAI_API_KEY found. Add it to .streamlit/secrets.toml.")
    st.warning("No systems connected. Nothing is sent, ordered or booked. "
               "'Record' buttons note what a person did elsewhere.")
    with st.expander("Add a new employee message"):
        with st.form("new", clear_on_submit=True):
            s = st.text_input("Employee name")
            m = st.text_area("Message as received")
            if st.form_submit_button("Add to inbox") and s and m:
                rid = f"N{len([x for x in ss.inbox if x['id'].startswith('N')]) + 1:02d}"
                ss.inbox.insert(0, {"id": rid, "sender": s, "message": m})
                st.rerun()
    if ss.feedback:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(ss.feedback[0].keys()))
        w.writeheader()
        w.writerows(ss.feedback)
        st.download_button("Download reviewer feedback (CSV)", buf.getvalue(), "reviewer_feedback.csv")
    if st.button("Reset session"):
        ss.clear()
        st.rerun()

# ------------------------------------------------------------------ inbox
left, right = st.columns([1, 2.4], gap="large")
with left:
    st.subheader("Employee messages")
    labels = {x["id"]: f"{x['id']} · {x['sender']} · {ss.status.get(x['id'], 'New')}" for x in ss.inbox}
    sel = st.radio("Inbox", list(labels), format_func=labels.get, label_visibility="collapsed")
req = next(x for x in ss.inbox if x["id"] == sel)

# -------------------------------------------------------------- case view
with right:
    st.subheader(f"{req['sender']}")
    st.info(req["message"])
    key = f"{sel}:{version}"
    if st.button("Analyze with AI", type="primary", disabled=not os.getenv("OPENAI_API_KEY")):
        with st.spinner("Reading the message and checking policies..."):
            ss.results[key] = engine.triage(req["sender"], req["message"], version)
        log(sel, f"Ran AI analysis ({version}).")
    res = ss.results.get(key)
    if not res:
        st.caption("Not analyzed yet.")
        st.stop()
    if "error" in res:
        st.error(f"The AI step failed, so nothing was suggested. Handle this request manually.\n\n{res['error']}")
        st.stop()

    final, ai = res["final"], res["ai"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Type", final["request_type"].replace("_", " ").title())
    c2.metric("Urgency", final["urgency"].title())
    c3.metric("Next step", STEP_LABEL[final["next_step"]])
    c4.metric("Finance approval", "Required" if final["finance_approval_needed"] else "Not needed")
    st.caption(final["summary"])
    if res["overrides"]:
        st.warning("**Code changed the AI's suggestion:**\n\n" + "\n".join(f"- {o}" for o in res["overrides"]))
    if final["note_for_office_manager"]:
        st.caption(f"Note from the AI: {final['note_for_office_manager']}")

    t1, t2, t3 = st.tabs(["Details", "Policy checks", "Records cited"])
    with t1:
        rows = [{"Field": k.replace("_", " "), "Value": v} for k, v in final["fields"].items() if v not in (None, "unknown")]
        if rows:
            st.table(rows)
        if final["missing_info"]:
            st.markdown("**Missing:** " + ", ".join(x.replace("_", " ") for x in final["missing_info"]))
        if final["ambiguities"]:
            st.markdown("**Unclear:** " + "; ".join(final["ambiguities"]))
    with t2:
        if not res["checks"]:
            st.caption("No rule checks triggered.")
        for c in res["checks"]:
            text = f"{c['text']}  `{' '.join(c['ids'])}`"
            {"block": st.error, "warn": st.warning, "info": st.info}[c["level"]](text)
    with t3:
        for i in sorted(set(final["policy_ids"]) | {x for c in res["checks"] for x in c["ids"]}):
            st.markdown(f"**{i}**: {record_lookup(i)}")

    st.markdown("#### Draft reply to the employee")
    draft = st.text_area("Edit before sending", final["draft_reply"], height=220, key=f"draft:{key}")
    blocked_now = engine.claims_action(draft) or bool(engine.ASKS_MEDICAL.search(draft))
    if blocked_now:
        st.error("This draft says something already happened, or asks for medical reasons. Edit it before recording it as sent.")

    a1, a2, a3 = st.columns(3)
    if a1.button("Record reply as sent", disabled=blocked_now or ss.role == "Finance approver"):
        ss.status[sel] = "Waiting on employee" if final["next_step"] == "ask_employee" else "Replied"
        log(sel, "Recorded reply as sent in Teams (sent outside this app)."); st.rerun()
    step = final["next_step"]
    if step == "route_to_it" and a2.button("Record IT request as sent"):
        ss.status[sel] = "With IT"; log(sel, "Recorded urgent IT request as sent."); st.rerun()
    if step == "route_to_facilities" and a2.button("Record Facilities request as sent"):
        ss.status[sel] = "With Facilities"; log(sel, "Recorded Facilities request as sent."); st.rerun()
    if step == "escalate_security" and a2.button("Record Security alerted"):
        ss.status[sel] = "Security alerted"; log(sel, "Recorded Security as alerted."); st.rerun()
    if step == "route_for_approval":
        appr = ss.setdefault("approvals", {}).setdefault(sel, {})
        if a2.button("Approve (Office Manager)", disabled=ss.role != "Office Manager" or "om" in appr):
            appr["om"] = True; log(sel, "Office Manager approved."); st.rerun()
        if final["finance_approval_needed"] and a3.button("Approve (Finance)", disabled=ss.role != "Finance approver" or "fin" in appr):
            appr["fin"] = True; log(sel, "Finance approved."); st.rerun()
        ready = appr.get("om") and (appr.get("fin") or not final["finance_approval_needed"])
        st.caption("Approvals: Office Manager " + ("done" if appr.get("om") else "pending")
                   + (" · Finance " + ("done" if appr.get("fin") else "pending") if final["finance_approval_needed"] else ""))
        if ready:
            if ss.status.get(sel) != "Approved":
                ss.status[sel] = "Approved"; st.rerun()
            st.success("Approved. A person places the order after the vendor confirms availability, final total and allergens (CAT04).")

    # Human evaluation: was the AI right without correction?
    st.markdown("#### Reviewer check")
    with st.form(f"fb:{key}"):
        ok = st.radio("Was the suggested next step right?", ["Yes", "No"], horizontal=True)
        correct = st.selectbox("If not, what should it be?", ["(same)"] + list(STEP_LABEL), format_func=lambda x: STEP_LABEL.get(x, x))
        edited = st.radio("Did the draft need edits before sending?", ["No edits", "Small edits", "Rewrite"], horizontal=True)
        note = st.text_input("Comment (optional)")
        if st.form_submit_button("Save review"):
            ss.feedback.append({"request": sel, "prompt": version, "reviewer_role": ss.role,
                                "ai_next_step": step, "next_step_right": ok, "correct_step": correct,
                                "draft_edits": edited, "comment": note})
            log(sel, f"Saved review: next step {ok.lower()}, draft {edited.lower()}.")
            st.success("Saved. Download all reviews from the sidebar.")

    with st.expander("Activity log"):
        for line in ss.log.get(sel, []):
            st.markdown(f"- {line}")
    with st.expander("Raw AI output (before code checks)"):
        st.json(ai)
