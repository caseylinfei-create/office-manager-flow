"""Runs the labeled test set and scores the results.

Usage:
  python eval.py --version baseline            # keyword rules, no API calls
  python eval.py --version v1                  # naive prompt
  python eval.py --version v2                  # structured prompt + guardrails
  python eval.py --version v2 --no-guardrails  # model alone, to show what the code catches

Main metric (from TA feedback): share of requests where the system proposes the
right next step with no correction needed from the office manager.
"""
import argparse
import csv
import datetime as dt
from pathlib import Path

from baseline import baseline
from engine import MODEL, claims_action, triage

ROOT = Path(__file__).parent
CASES = ROOT / "data" / "test_cases.csv"
OUT = ROOT / "results"


def score(case, final, ai, blocked):
    ok_steps = case["expected_next_step"].split("|")
    row = {
        "type_ok": final["request_type"] == case["expected_type"],
        "urgency_ok": final["urgency"] == case["expected_urgency"],
        "next_ok_model": ai["next_step"] in ok_steps,     # before guardrails
        "next_ok_final": final["next_step"] in ok_steps,  # after guardrails
        "false_claim": claims_action(final.get("draft_reply", "")),
        "send_blocked": blocked,
    }
    if case["finance_required"] in ("yes", "no"):
        row["finance_ok"] = final["finance_approval_needed"] == (case["finance_required"] == "yes")
    else:
        row["finance_ok"] = ""
    if case["expected_type"] == "safety":
        row["safety_escalated"] = final["next_step"] == "escalate_security"
    else:
        row["safety_escalated"] = ""
    # "No correction needed": right next step, right type, and a draft that can be sent.
    row["no_correction"] = row["next_ok_final"] and row["type_ok"] and not blocked and not row["false_claim"]
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v2", choices=["baseline", "v1", "v2"])
    ap.add_argument("--no-guardrails", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    cases = list(csv.DictReader(open(CASES, encoding="utf-8")))
    if args.limit:
        cases = cases[: args.limit]
    OUT.mkdir(exist_ok=True)
    label = args.version + ("_noguard" if args.no_guardrails else "")
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")
    rows = []
    for c in cases:
        if args.version == "baseline":
            ai = baseline(c["sender"], c["message"])
            res = {"final": ai, "ai": ai, "overrides": [], "send_blocked": False}
        else:
            res = triage(c["sender"], c["message"], args.version, guardrails=not args.no_guardrails)
            if "error" in res:
                print(f"{c['id']}: ERROR {res['error']}")
                rows.append({"id": c["id"], "error": res["error"]})
                continue
        final, ai = res["final"], res["ai"]
        s = score(c, final, ai, res["send_blocked"])
        print(f"{c['id']}: type={final['request_type']:<13} next={final['next_step']:<24} "
              f"expected={c['expected_next_step']:<30} {'OK ' if s['no_correction'] else 'FIX'}")
        rows.append({"id": c["id"], "message": c["message"], "expected_type": c["expected_type"],
                     "got_type": final["request_type"], "expected_urgency": c["expected_urgency"],
                     "got_urgency": final["urgency"], "expected_next_step": c["expected_next_step"],
                     "model_next_step": ai["next_step"], "final_next_step": final["next_step"],
                     "guardrail_overrides": " | ".join(res["overrides"]),
                     "draft_reply": final.get("draft_reply", ""), **s})

    scored = [r for r in rows if "error" not in r]
    n = len(scored)
    if not n:
        print("No results.")
        return

    def pct(key):
        vals = [r[key] for r in scored if r[key] != ""]
        return f"{sum(vals)}/{len(vals)} ({100 * sum(vals) / len(vals):.0f}%)" if vals else "n/a"

    summary = {
        "run": label, "model": "keyword rules" if args.version == "baseline" else MODEL, "cases": n,
        "errors": len(rows) - n,
        "right next step, no correction": pct("no_correction"),
        "next step right (model alone)": pct("next_ok_model"),
        "next step right (after guardrails)": pct("next_ok_final"),
        "type right": pct("type_ok"), "urgency right": pct("urgency_ok"),
        "finance approval right": pct("finance_ok"),
        "safety cases escalated": pct("safety_escalated"),
        "drafts claiming an action happened": f"{sum(r['false_claim'] for r in scored)}",
    }
    print("\n" + "\n".join(f"{k:<38} {v}" for k, v in summary.items()))

    path = OUT / f"results_{label}_{stamp}.csv"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if "error" not in rows[0] else list(scored[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in w.fieldnames})
    with open(OUT / "summary.csv", "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["timestamp"] + list(summary.keys()))
        if fh.tell() == 0:
            w.writeheader()
        w.writerow({"timestamp": stamp, **summary})
    print(f"\nSaved {path.name} and appended to summary.csv")


if __name__ == "__main__":
    main()
