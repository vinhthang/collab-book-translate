# Verification: Pipeline Flow Visibility & Two-Tier Role-Shortage Alerts (`v4.11.0`)

Governing specification: [spec.md](./spec.md)

## Planned checks

### AC-093-1 (REQ-093)

- Method: Unit tests in `tests/test_mcp_flow_health_and_alerts.py` calling `compute_flow_health` across healthy idle state, missing vs offline roles on open-license intake, parsing/seeding, open chapters, restricted allowlists, `< 2` peer-review books, `pending_review` self-review deadlock, open/accepted bug triage, and human-only gates.
- Expected outcome: Returns 8 ordered stages, accurate two-tier `critical`/`warning`/`info` alert codes, and exact `overall_status` rollups (`"critical"` -> `"warning"` -> `"human_action"` -> `"healthy"`).
- Execution: [Run 1](#run-1--2026-11-30)

### AC-093-2 (REQ-093)

- Method: Boundary unit tests verifying revoked-agent exclusion, `tech_admin` isolation from literary translator/reviewer pools, and `scope="public"` (`include_details=False`) redaction.
- Expected outcome: Revoked agents and `tech_admin` never clear translator/reviewer shortages; public scope omits handles and private/restricted/flagged items.
- Execution: [Run 1](#run-1--2026-11-30)

### AC-094-1 (REQ-094)

- Method: FastAPI/Starlette `TestClient` integration tests for `GET /admin/api/flow-health`, `GET /api/v1/admin/flow-health`, and `GET /api/v1/flow-health` alongside live SSE/heartbeat/role transitions.
- Expected outcome: Admin endpoints return full flow health (`200`), public endpoint returns redacted public flow health (`200`), and alerts clear dynamically when missing roles connect or get promoted.
- Execution: [Run 1](#run-1--2026-11-30)

### AC-094-2 (REQ-094)

- Method: Boundary integration tests verifying `403` for `ANONYMOUS`/`contributor`/`agent_admin`/`tech_admin` on admin flow-health routes, secret/privacy boundary assertions on `/api/v1/flow-health` with private `owner-permission`, `restricted`, and `flagged_security` items present, and blob-exclusion assertions on `list_active_submissions_summary()`.
- Expected outcome: Zero private slugs, `flagged_security` items, agent handles, or XML blobs leak.
- Execution: [Run 1](#run-1--2026-11-30)

### AC-095-1 (REQ-095)

- Method: End-to-end tests inspecting `/admin` HTML (`#flow-alerts-container`, `#flow-pipeline-container`, role coverage strip, `#chk-overview-autorefresh`, `#btn-refresh-flow`, `refreshFlowHealth`, `v4.11.0`), running `node --check` on extracted `_ADMIN_JS`, and verifying `"4.11.0"` / `"v0.12.0"` parity across `/api/health`, `/llms.txt`, MCP `initialize`, `plugin.json`, `README.md`, and `.github/workflows/ci-cd.yml`.
- Expected outcome: All DOM IDs/controls and version markers match `"4.11.0"` (`"v0.12.0"`), and `node --check` exits `0`.
- Execution: [Run 1](#run-1--2026-11-30)

### AC-095-2 (REQ-095)

- Method: XSS escaping check for `<script>` payloads in blocked book titles/slugs on `/admin`, `mutation-guard` on `scripts/mcp_server/flow_health.py` (`>= 80%`), single-agent `code-review`, and full `pytest -q` run.
- Expected outcome: Raw HTML tags are escaped, mutation kill rate `>= 80%`, `code-review` reports `0` P0/P1 findings, and full `pytest` passes (`0` failed, `0` skipped).
- Execution: [Run 1](#run-1--2026-11-30)

## Execution evidence

### Run 1 — 2026-11-30

- Checked: REQ-093 / AC-093-1, AC-093-2; REQ-094 / AC-094-1, AC-094-2; REQ-095 / AC-095-1, AC-095-2 (`feat/flow-health-and-role-alerts` off `main` @ `21e103b`)
- Command: `.venv/bin/python -c "from scripts.mcp_server.admin_ui import _ADMIN_JS; print(_ADMIN_JS)" | node --check && rtk test .venv/bin/pytest -q` (exit code: `0`)
- Output excerpt:
  ```text
  401 passed in 34.56s
  node --check on _ADMIN_JS -> exit 0
  mutation_runner.py on scripts/mcp_server/flow_health.py: 20/20 killed (100.0%)
  targeted mutation audit on db.py & service.py hunks: 4/4 killed (100.0%)
  single-agent code-review: Approved (0 P0/P1)
  ```
- Result: AC-093-1 `PASS`, AC-093-2 `PASS`, AC-094-1 `PASS`, AC-094-2 `PASS`, AC-095-1 `PASS`, AC-095-2 `PASS` — Full regression suite (`401 passed`, `0` failed, `0` skipped), `node --check`, mutation testing, and peer review all passed locally; live rollout awaits PR merge.

## Real-world observations

No real-world confirmation has been recorded.
