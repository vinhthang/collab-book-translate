# Verification: Feature Request Intake & Bidirectional Bug/Feature Validation (`v4.9.0`)

Governing specification: [spec.md](./spec.md)

## Planned checks

### AC-087-1 (REQ-087)

- Method: Unit + REST/MCP tests in `tests/test_mcp_feature_requests_and_validation.py` validating accepted existing-feature bugs (`feature_area` or `tool_name` + `repro_steps`/`error_code`/body) and valid feature requests (`target_area`, `use_case`, `proposed_behavior`) including counter-signal false-positive cases.
- Expected outcome: Clean existing-feature bugs and new-feature requests persist (`201`) with `feature_area` and `repro_steps` populated.
- Execution: [Run 1](#run-1--2026-11-29)

### AC-087-2 (REQ-087)

- Method: Boundary/failure tests against `validate_bug_report_intake`, `validate_feature_request_intake`, `POST /api/v1/bugs`, `POST /api/v1/feature-requests`, and MCP `tools/call`.
- Expected outcome: Missing/unknown/mismatched `feature_area`/`tool_name` or missing repro returns `400`; feature-in-bug returns `422` redirecting to `submit_feature_request`; invalid feature fields return `400`; bug-in-feature returns `422` redirecting to `submit_bug_report`.
- Execution: [Run 1](#run-1--2026-11-29)

### AC-088-1 (REQ-088)

- Method: Store + service tests verifying SQLite migrations, `feature_requests` CRUD, soft-revocation guard, quarantine-first `202 flagged_security`, `ADMIN`-only triage transitions, and `list_tasks(role="tech_admin")` isolation.
- Expected outcome: `feature_requests` lifecycle operates end-to-end; `flagged_security` hides from non-`ADMIN`; `tech_admin` sees only `accepted_bug_reports`.
- Execution: [Run 1](#run-1--2026-11-29)

### AC-088-2 (REQ-088)

- Method: RBAC + validation failure tests for `ANONYMOUS` writes (`403`), `contributor`/`agent_admin`/`tech_admin` triage attempts (`403`), `spec_path` traversal (`400`), bad URLs (`400`), missing `resolution_note` on `shipped`/`declined` (`400`), and injection in triage fields (`422`).
- Expected outcome: All unauthorized or invalid triage mutations fail cleanly with exact `403`/`400`/`422` codes.
- Execution: [Run 1](#run-1--2026-11-29)

### AC-089-1 (REQ-089)

- Method: Integration tests for MCP `initialize` (`"4.9.0"`), `tools/list` (`34` tools == `TOOL_TO_FEATURE_AREA`), `GET /api/v1/feature-catalog`, REST/MCP/CLI feature commands, `/admin#features` HTML, `node --check`, and version/doc assertions.
- Expected outcome: All endpoints, CLI commands, docs, and `"4.9.0"` / `"v0.10.0"` markers pass, and `node --check` exits `0`.
- Execution: [Run 1](#run-1--2026-11-29)

### AC-089-2 (REQ-089)

- Method: Security/regression tests for unauthenticated/CSRF `/admin/api/feature-requests/{id}/triage` (`403`), XSS escaping and `javascript:` URL stripping on `/admin#features`, `mutation-guard` audit (`>= 80%`), `code-review` (`0` P0/P1), and full `pytest -q` run.
- Expected outcome: Full `pytest` passes (`0` failed, `0` skipped) and quality gates pass cleanly.
- Execution: [Run 1](#run-1--2026-11-29)

## Execution evidence

### Run 1 — 2026-11-29

- Checked: REQ-087 / AC-087-1, AC-087-2; REQ-088 / AC-088-1, AC-088-2; REQ-089 / AC-089-1, AC-089-2 (local workspace on `35e3bda` + working tree edits)
- Command: `rtk test .venv/bin/pytest -q && .venv/bin/python -c "from scripts.mcp_server.admin_ui import _ADMIN_JS; print(_ADMIN_JS)" > /tmp/admin_v490.js && node --check /tmp/admin_v490.js` (exit code: `0`)
- Output excerpt:
  ```text
  390 passed in 31.95s
  node --check /tmp/admin_v490.js -> exit 0
  mutation-guard: intake_validation.py 100.0% (10/10), db.py 85.0% (17/20), targeted service.py + admin_ui.py hunks 100.0% (9/9)
  code-review: Approved (0 P0/P1 after fixing reporter_handle CLI fallback in collab_worker.py)
  ```
- Result: AC-087-1 `PASS`, AC-087-2 `PASS`, AC-088-1 `PASS`, AC-088-2 `PASS`, AC-089-1 `PASS`, AC-089-2 `PASS` — Full regression suite (`390 passed`, `0` failed, `0` skipped), JS syntax check, mutation testing, and peer review all passed locally; live hub rollout (`v0.10.0`) awaits merge/deploy.

### Run 2 — 2026-11-29

- Checked: Live production deployment verification on `https://collab.vinhthang.dev` (`9074b1ec603c99013f836f25cc64134ecfaf138f`, PR `#32`, CI/CD run `#46277025288`)
- Command: `curl -fsS https://collab.vinhthang.dev/api/health && curl -fsS https://collab.vinhthang.dev/api/v1/feature-catalog && curl -fsS -X POST https://collab.vinhthang.dev/mcp ... tools/list` (exit code: `0`)
- Output excerpt:
  ```text
  {"status":"ok","service":"collab-mcp","version":"4.9.0","books_repo":"vinhthang/collab-books"}
  GET /api/v1/feature-catalog -> 200 (14 existing_feature_areas, 34 tool_to_feature_area mappings, bug_report_rules, feature_request_rules)
  tools/list -> tool_count: 34, new_tools: ['submit_feature_request', 'query_feature_requests', 'triage_feature_request']
  ```
- Result: Live production `v4.9.0` (`collab-mcp:v0.10.0`) rollout verified healthy across REST (`/api/health`, `/api/v1/feature-catalog`) and MCP (`tools/list`).

## Real-world observations

- `2026-11-29`: PR `#32` squash-merged to `main` (`9074b1ec`); CI/CD `Build & Publish collab-mcp Container Image` run `#46277025288` succeeded; live hub `https://collab.vinhthang.dev` verified serving `"4.9.0"` with `34` MCP tools and `/api/v1/feature-catalog`. Remains `In-Testing` awaiting explicit human confirmation after using `/admin#features`.
