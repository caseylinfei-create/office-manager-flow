# OfficeFlow AI

An assistant for front desk administrators. An employee request comes in, the AI reads it, pulls out the details, checks them against office policy, proposes a next step and drafts a reply. An administrator reviews everything before anything leaves the office.

All data is fictional (`data/Office_Manager_Mock_Data.xlsx`). No real system is connected: nothing is sent, ordered, booked or ticketed.

## How the work is split

| Step | Done by | Why |
|---|---|---|
| Read the message, extract details, spot what is missing or unclear, draft a reply | LLM (`engine.py`, `call_model`) | Employee messages are messy ("next Thursday", "like last time", "that thing again"). Rules cannot cover them. |
| Policies, contacts, vendors, past orders | Workbook loaded into the prompt (`knowledge.py`) | Small enough to give the model the full context. No retrieval system needed. |
| Safety escalation, $35 per person cap, Finance approval, room capacity, lead time, urgency under 30 minutes, "never claim it was sent" | Python rules (`engine.py`, `apply_guardrails`) | These must be right every time, so they do not depend on the model. |
| Sending, ordering, approving | A person, in the web app (`web/index.html`) | Irreversible actions stay with people. Approve buttons only work for the matching role. |

## Files

| File | Purpose |
|---|---|
| `app.py` | Flask server: serves the page and the API (`/api/triage`, `/api/eval_case`, `/api/health`) |
| `web/index.html` | The office manager's view: inbox, AI analysis, policy checks, editable draft, approvals, reviewer feedback, and an Evaluation page |
| `engine.py` | Prompts (v1 naive, v2 structured), JSON output schema, OpenAI call, guardrails |
| `knowledge.py` | Loads policies, contacts, vendors and past orders from the workbook |
| `baseline.py` | Keyword rules, roughly our mid-quarter prototype, used as the comparison |
| `eval.py` | Runs the labeled test set and scores each version |
| `data/test_cases.csv` | 27 labeled requests: expected type, urgency, next step and Finance approval |
| `results/` | Output of each evaluation run, plus `summary.csv` comparing runs |

## Deploy on Vercel (recommended)

Vercel runs `app.py` as serverless functions, so the link does not go to sleep the way free Streamlit apps do.

1. Sign in at vercel.com with GitHub.
2. Add New > Project > import `office-manager-flow`. Vercel detects Flask from `requirements.txt` and `app.py`.
3. Under Environment Variables add ONE of:
   - `ANTHROPIC_API_KEY` to use Claude (default model `claude-sonnet-5-5`, change with `ANTHROPIC_MODEL`)
   - `OPENAI_API_KEY` to use OpenAI (default model `gpt-6.2-astra`, change with `OPENAI_MODEL`)

   If both are set, OpenAI is used unless `AI_PROVIDER=anthropic`. Then Deploy. After changing a variable, redeploy.
4. Open the link. The chip at the top says "AI connected" when the key works, or explains what is wrong.

## Run it locally or in Codespaces

```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # then paste your OpenAI key
python app.py                                                # open http://localhost:5000
```

The app works with Claude or OpenAI. Both use structured outputs, so the model must return JSON that matches the schema in `engine.py`.

## Run the evaluation

Easiest: open the **Evaluation** tab in the web app, pick a version and click **Run test set**. Results can be downloaded as CSV, and every run is kept in a comparison table in your browser.

From the command line (uses the key in `.streamlit/secrets.toml`):

```bash
python eval.py --version baseline            # keyword rules, no API cost
python eval.py --version v1                  # naive prompt
python eval.py --version v2 --no-guardrails  # structured prompt, model alone
python eval.py --version v2                  # structured prompt + code guardrails
```

Each run prints a per-case table, saves `results/results_<run>_<time>.csv` and adds a row to `results/summary.csv`.

The main metric is the share of requests where the system proposes the right next step with no correction needed: right next step, right request type, and a draft that passes the checks.

## Using your own office data

Open **Office data**, download the template (it is the sample workbook), replace the rows with your office's policies, contacts, rooms, caterers and past orders, and upload it. The file is parsed by `/api/knowledge/parse`, kept in the browser, and sent with each analysis. Nothing is stored on the server. The per-person cap is read from a policy that says "$NN per attendee", and room sizes from text like "32 seats".

## Using the app

1. Choose your role at the top (Front desk admin, Office Manager, Finance approver).
2. Pick a message from the inbox, or add a new one.
3. Click **Analyze with AI**. Check the next step, the details, the policy checks and the records cited. If the code changed the AI's suggestion, a yellow box says what changed and why.
4. Edit the draft. If it claims something already happened, the app blocks it.
5. Record what you did. Approval buttons only work for the right role.
6. Before the end of a shift, click **Shift handover** to get a summary of open requests to paste to the next admin.
7. Fill in **Reviewer check** to rate the AI's suggestion. Download all reviews as a CSV.

## Known limits

- Fictional data only. No calendar, so room availability is never checked.
- Vendor prices exclude tax and service. Past orders show their final all-in totals (fictional 10% service charge and 8.875% tax), which help estimate, but a new order still needs a vendor quote.
- The policies do not define how vendor lead days are counted. We count business days strictly between today and the event.
- The keyword guardrails can miss unusual wording. They back up the model; they do not replace human review.
- The test set was written by our team. A real office manager's review is the stronger evidence.
