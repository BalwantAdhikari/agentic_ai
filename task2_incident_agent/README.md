# Task 2 – ShopNow Smart Incident Response Agent (n8n)

An n8n workflow that tells a non-technical front-desk agent **which team should handle a production incident and what to do first**. It runs on self-hosted n8n (Docker), uses Google Gemini as the LLM, and reads a Google Sheets "Team Directory".

```
Start → Incident Input → Redact Sensitive Text → Enrich Context → Incident Routing Agent ─→ Load Team Directory (verify) → Validate Decision → Front Desk Summary
                                                                   ├ Gemini Chat Model
                                                                   ├ Team Directory (Google Sheets tool)
                                                                   └ Structured Output Parser
```

## Files

| File | What it is |
|---|---|
| `workflow/incident_routing_workflow.json` | Workflow export (the deliverable). Import it into n8n. |
| `team_directory.csv` | Team Directory data for the Google Sheet (6 teams) |
| `docker-compose.yml` | Self-hosted n8n |

## Setup

### 1. Start n8n

```bash
cd task2_incident_agent
docker compose up -d
```

Open http://localhost:5678 and create the owner account (local only).

### 2. Google Sheet

1. Create a Google Sheet named **ShopNow Support Data**.
2. Choose *File → Import → Upload* `team_directory.csv`, then *Replace current sheet*.
3. Rename the tab to exactly **Team Directory**.

### 3. Google Sheets credential (service account)

1. In https://console.cloud.google.com, create a project (or pick an existing one).
2. Enable the **Google Sheets API** and the **Google Drive API** (*APIs & Services → Library*).
3. Go to *IAM & Admin → Service Accounts → Create service account*. No roles are needed.
4. Open the new account and choose *Keys → Add key → JSON*. A key file downloads.
5. Share the Google Sheet with the service account's email (`...@...iam.gserviceaccount.com`) as **Viewer**.
6. In n8n, go to *Credentials → Create → Google Service Account API*. Paste the `client_email` and `private_key` from the JSON file, then save.

### 4. Workflow

1. Import `workflow/incident_routing_workflow.json` (*Workflows → Import from File*). Skip this if it's already there.
2. In **Team Directory** and **Load Team Directory (verify)**:
   - select the Google service account credential;
   - set *Document* to your sheet's URL and *Sheet* to `Team Directory`.
3. In **Gemini Chat Model**, select a Gemini credential. Create one from a free key at https://aistudio.google.com/apikey.
4. Click **Execute workflow** and open **Front Desk Summary**.

## How each step works

### Redact Sensitive Text (guardrail)
This Code node runs before the agent and masks:
- **Emails** → `[EMAIL]`
- **Token-like strings**: 20+ characters mixing letters and digits, such as API keys and session ids → `[TOKEN]`
- **Long numbers** with 13+ digits, such as card or account numbers → `[LONG_NUMBER]`
- **Phone numbers**: 10–12 digits, or anything starting with `+` → `[PHONE]`

Short numbers like "error 500" are kept. Only the masked text is passed on. The node also counts the masks, and the summary reports that count.

### Enrich Context – thresholds

| Value | Rule | Why |
|---|---|---|
| `severity_hint` | under 10 customers is **low**, 10–99 is **medium**, 100 or more is **high** | The front desk only sees complaints, so these counts are rough. These bands separate "a few people", "a noticeable group" and "widespread". |
| | **+1 level** (up to high) if the report mentions payments, checkout, refunds, cards, login, or the site or app being down | These cost money or trust right away, even before many people have complained. |
| `urgency` | under 15 min is **new**, 15–59 min is **ongoing**, 60 min or more is **prolonged** | 15 minutes roughly matches the first-response target. After an hour, customers expect an apology and updates. |

### Incident Routing Agent
- **AI Agent node:** runs up to 5 iterations, with intermediate steps returned so the validation step can confirm the directory tool was used.
- **System prompt:** acts as the job description. It covers the routing rules, how severity and urgency map to the first action, one decisive answer, plain language, and never guessing masked values.
- **Tool:** the **Team Directory** Google Sheets tool, with a clear description of every column.
- **Output:** forced into a fixed JSON shape by the Structured Output Parser.

### Validate Decision (simple rules, no second LLM)
1. The agent must have called the directory tool.
2. The team must exist in the sheet. The on-call contact and channel are **always overwritten with the sheet's values**, so nothing the model invents can reach the front desk. An unknown team is routed to Platform and infrastructure for triage.
3. **First action vs severity:** for high severity, the first action must say to contact or escalate *now*; for low severity, it must not page anyone or sound alarming. If the action doesn't fit, it's rewritten.
4. **Tone vs urgency:** for prolonged incidents, the customer message must apologise; for new, low-severity ones, it must not sound alarming.

### Front Desk Summary
Plain text, not JSON: severity and urgency, the team to contact with its on-call contact and channel, any additional team, the first action, next steps, a message for customers, the reason, the check results, and a privacy note.

## Test scenarios

Paste these into **Incident Input**:

| # | error_summary | specific_error | users | minutes | Expected |
|---|---|---|---|---|---|
| 1 (default) | Checkout fails when paying; a customer pastes her email, phone and card number, and says she was charged twice | Payment could not be completed (ref: sess_9fK2mQ7xLp4Rt8Vw3Yz6) | 250 | 35 | High / ongoing → Payments backend; all personal data masked |
| 2 | A few customers say search shows the wrong prices on some shoes | | 5 | 10 | Low / new → Catalog and search; normal ticket |
| 3 | Customers say the whole website is very slow and pages won't load, on both app and web | 503 Service Unavailable | 600 | 75 | High / prolonged → Platform and infrastructure; apologetic message |
| 4 | People can't log in on the iPhone app but the website works. Customer: rahul@example.com, +1 415 555 0134 | | 40 | 20 | High / ongoing (login raises it one level) → Accounts and login, plus Mobile app |
