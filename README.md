# NAGP Agentic-AI Assignment (Band 2 – 3.1)

| Task | Folder | Stack |
|---|---|---|
| 1. Hostel Concierge Agent (single agent) | [task1_hostel_agent/](task1_hostel_agent/) | Python, MCP server and client, Google Gemini, hand-written agent loop |
| 2. Smart Incident Response Agent | [task2_incident_agent/](task2_incident_agent/) | n8n (self-hosted, Docker), Gemini, Google Sheets |

## Deliverables

### Task 1 – Hostel Concierge Agent

| Deliverable | Link |
|---|---|
| Working code | [task1_hostel_agent/](task1_hostel_agent/) (MCP server: [server/mcp_server.py](task1_hostel_agent/server/mcp_server.py), agent loop: [agent/loop.py](task1_hostel_agent/agent/loop.py)) |
| README | [task1_hostel_agent/README.md](task1_hostel_agent/README.md) |
| Mock data file | [task1_hostel_agent/data/bookings.json](task1_hostel_agent/data/bookings.json) |
| Output for reference prompts R1–R4 | [traces/reference_prompts_R1-R4.txt](task1_hostel_agent/traces/reference_prompts_R1-R4.txt) (console output), [traces/session-20261213-103149.jsonl](task1_hostel_agent/traces/session-20261213-103149.jsonl) (JSONL trace) |
| Design note | [task1_hostel_agent/DESIGN.md](task1_hostel_agent/DESIGN.md) |
| Demo video (R1, R2 with approval, step limit) | [task1_hostel_agent/demo/task1_demo.mp4](task1_hostel_agent/demo/task1_demo.mp4) |

### Task 2 – Smart Incident Response Agent (n8n)

| Deliverable | Link |
|---|---|
| JSON export of workflow | [task2_incident_agent/workflow/incident_routing_workflow.json](task2_incident_agent/workflow/incident_routing_workflow.json) |
| README (setup, thresholds, validation rules, test scenarios) | [task2_incident_agent/README.md](task2_incident_agent/README.md) |
| Team Directory data (Google Sheet) | [task2_incident_agent/team_directory.csv](task2_incident_agent/team_directory.csv) |
| Demo video | [task2_incident_agent/demo/](task2_incident_agent/demo/) – *to be added* |
