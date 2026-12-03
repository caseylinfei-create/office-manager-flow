# OfficeFlow AI

An assistant for front desk administrators. An employee request comes in, the AI reads it, pulls out the details, checks them against office policy, proposes a next step and drafts a reply. An administrator reviews everything before anything leaves the office.

All data is fictional (`data/Office_Manager_Mock_Data.xlsx`). No real system is connected: nothing is sent, ordered, booked or ticketed.

## How the work is split

| Step | Done by | Why |
|---|---|---|
| Read the message, extract details, spot what is missing or unclear, draft a reply | LLM (`engine.py`, `call_model`) | Employee messages are messy ("next Thursday", "like last time", "that thing again"). Rules cannot cover them. |
| Policies, contacts, vendors, past orders | Workbook loaded into the prompt (`knowledge.py`) | Small enough to give the model the full context. No retrieval system needed. |
| Safety escalation, $35 per person cap, Finance approval, room capacity, lead time, urgency under 30 minutes, "never claim it was sent" | Python rules (`engine.py`, `apply_guardrails`) | These must be right every time, so they do not depend on the model. |
| Sending, ordering, approving | A person, in the app (`app.py`) | Irreversible actions stay with people. Approve buttons only work for the matching role. |

## Files

| File | Purpose |
|---|---|
| `app.py` | Streamlit app: the office manager's view (inbox, AI analysis, policy checks, editable draft, approvals, reviewer feedback) |
| `engine.py` | Prompts (v1 naive, v2 structured), JSON output schema, OpenAI call, guardrails |
| `knowledge.py` | Loads policies, contacts, vendors and past orders from the workbook |
| `baseline.py` | Keyword rules, roughly our mid-quarter prototype, used as the comparison |
| `eval.py` | Runs the labeled test set and scores each version |
| `data/test_cases.csv` | 27 labeled requests: expected type, urgency, next step and Finance approval |
| `results/` | Output of each evaluation run, plus `summary.csv` comparing runs |

## Run it locally

```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # then paste your OpenAI key
streamlit run app.py
```

Set `OPENAI_MODEL` in `secrets.toml` to any OpenAI model that supports Structured Outputs. The default is `gpt-6.2-astra`, the model OpenAI's Structured Outputs guide recommends for new projects.

## Run the evaluation

```bash
# uses the key in .streamlit/secrets.toml
python eval.py --version baseline            # keyword rules, no API cost
python eval.py --version v1                  # naive prompt
python eval.py --version v2 --no-guardrails  # structured prompt, model alone
python eval.py --version v2                  # structured prompt + code guardrails
```

Each run prints a per-case table, saves `results/results_<run>_<time>.csv` (including every draft reply) and adds a row to `results/summary.csv`.

The main metric is the share of requests where the system proposes the right next step with no correction needed: right next step, right request type, and a draft that passes the checks.

## Using the app

1. Choose your role in the sidebar (Front desk admin, Office Manager, Finance approver).
2. Pick a message from the inbox, or add a new one.
3. Click **Analyze with AI**. Check the next step, the details, the policy checks and the records cited. If the code changed the AI's suggestion, a yellow box says what changed and why.
4. Edit the draft. If it claims something already happened, the app blocks it.
5. Record what you did. Approval buttons only work for the right role.
6. Fill in **Reviewer check** to rate the AI's suggestion. Download all reviews from the sidebar as a CSV.

## Known limits

- Fictional data only. No calendar, so room availability is never checked.
- Vendor prices exclude tax and service, so no all-in quote is possible.
- The policies do not define how vendor lead days are counted. We count business days strictly between today and the event.
- The keyword guardrails can miss unusual wording. They back up the model; they do not replace human review.
- The test set was written by our team. A real office manager's review is the stronger evidence.
