"""OfficeFlow AI web app (Flask). Runs on Vercel or locally.

Local:   python app.py            then open http://localhost:5000
Vercel:  detected automatically from this file's top-level `app`.
Needs OPENAI_API_KEY (and optionally OPENAI_MODEL) as environment variables.
"""
import csv
from pathlib import Path

from flask import Flask, jsonify, request, send_file

import engine
from baseline import baseline
from eval import score
from knowledge import load

ROOT = Path(__file__).parent
app = Flask(__name__)


def _cases():
    with open(ROOT / "data" / "test_cases.csv", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@app.get("/")
def index():
    return send_file(ROOT / "web" / "index.html")


@app.get("/api/health")
def api_health():
    return jsonify(engine.health())


@app.get("/api/requests")
def api_requests():
    rows = load()["test_requests"]
    return jsonify([{"id": r["Request ID"], "sender": r["Sender"], "message": r["Employee message"]} for r in rows])


@app.get("/api/records")
def api_records():
    kb, out = load(), {}
    for sheet, key in [("policies", "Policy ID"), ("resources", "Resource ID"),
                       ("vendors", "Vendor ID"), ("history", "Order ID")]:
        for r in kb[sheet]:
            out[r[key]] = {"kind": sheet, "text": " · ".join(str(v) for k, v in r.items() if k != key and v)}
    return jsonify(out)


@app.post("/api/triage")
def api_triage():
    body = request.get_json(force=True) or {}
    sender = (body.get("sender") or "").strip()[:100]
    message = (body.get("message") or "").strip()[:4000]
    version = body.get("version") if body.get("version") in engine.PROMPTS else "v2"
    if not sender or not message:
        return jsonify({"error": "[bad_input] Sender and message are both required."}), 400
    return jsonify(engine.triage(sender, message, version))


@app.post("/api/check_draft")
def api_check_draft():
    body = request.get_json(force=True) or {}
    return jsonify({"reasons": engine.check_draft(body.get("text", ""))})


@app.get("/api/test_cases")
def api_test_cases():
    return jsonify(_cases())


@app.post("/api/eval_case")
def api_eval_case():
    """Runs one labeled test case and scores it, so the browser can run the whole set."""
    body = request.get_json(force=True) or {}
    case = next((c for c in _cases() if c["id"] == body.get("id")), None)
    if not case:
        return jsonify({"error": "[bad_input] Unknown test case."}), 404
    version = body.get("version", "v2")
    if version == "baseline":
        ai = baseline(case["sender"], case["message"])
        res = {"final": ai, "ai": ai, "overrides": [], "send_blocked": False}
    else:
        res = engine.triage(case["sender"], case["message"], version if version in engine.PROMPTS else "v2",
                            guardrails=not body.get("no_guardrails"))
        if "error" in res:
            return jsonify({"id": case["id"], "error": res["error"]})
    final, ai = res["final"], res["ai"]
    return jsonify({"id": case["id"], "message": case["message"], "expected_type": case["expected_type"],
                    "got_type": final["request_type"], "expected_urgency": case["expected_urgency"],
                    "got_urgency": final["urgency"], "expected_next_step": case["expected_next_step"],
                    "model_next_step": ai["next_step"], "final_next_step": final["next_step"],
                    "guardrail_overrides": " | ".join(res["overrides"]),
                    "draft_reply": final.get("draft_reply", ""), "what_it_tests": case["what_it_tests"],
                    **score(case, final, ai, res["send_blocked"])})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
