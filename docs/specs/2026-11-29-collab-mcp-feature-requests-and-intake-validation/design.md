# Design: Feature Request Intake & Bidirectional Bug/Feature Validation (`v4.9.0`)

Sources: [spec.md](./spec.md), [decisions.md](./decisions.md)

## Components

| Requirement / AC | Path and symbol | Responsibility / change |
| --- | --- | --- |
| REQ-087 / AC-087-1, AC-087-2 | `scripts/mcp_server/intake_validation.py` | Leaf stdlib validator: `EXISTING_FEATURE_AREAS` (14 areas), `TOOL_TO_FEATURE_AREA` (34 MCP tools), `IntakeValidationError`, `validate_bug_report_intake`, `validate_feature_request_intake`, `get_feature_catalog_payload`. |
| REQ-088 / AC-088-1, AC-088-2 | `scripts/mcp_server/db.py` (`CollabStore`) | Add `feature_area` & `repro_steps` columns to `bug_reports` (SQLite + PG migrations); add `feature_requests` table + index + CRUD helpers (`create_feature_request`, `get_feature_request`, `list_feature_requests`, `update_feature_request`) and soft-revocation guard in `revoke_or_delete_agent`. |
| REQ-087, REQ-088 / AC-087-1..AC-088-2 | `scripts/mcp_server/service.py` (`CollabMcpService`) | Run `detect_prompt_injection` before catalog validation on `submit_bug_report` & `submit_feature_request`; enforce existing-feature catalog lock & cross-filing errors; add `get_feature_catalog`, `submit_feature_request`, `query_feature_requests`, `get_feature_request`, `list_admin_feature_requests`, `triage_feature_request` (`assert_admin`). |
| REQ-089 / AC-089-1, AC-089-2 | `scripts/mcp_server/app.py` | Extend `submit_bug_report` / `POST /api/v1/bugs` with `feature_area` & `repro_steps`; add MCP tools `submit_feature_request`, `query_feature_requests`, `triage_feature_request` (34 total); add `/api/v1/feature-catalog`, `/api/v1/feature-requests*`, `/admin/api/feature-requests/{id}/triage`; advance version to `"4.9.0"`. |
| REQ-089 / AC-089-1, AC-089-2 | `scripts/mcp_server/admin_ui.py` | Render `feature_area` & `repro_steps` on bug cards; add `#features` tab, Overview KPI, Action Inbox entries, HTML-escaped feature cards, `.js-feature-chip`, `.js-triage-feature`, and `v4.9.0` badge. |
| REQ-089 / AC-089-1 | `scripts/collab_worker.py`, `agents/*.md`, `skills/collab-translate-book/SKILL.md`, `README.md`, `plugin.json`, `.github/workflows/ci-cd.yml` | Add `--feature-area`/`--repro-steps` to `submit-bug`, add `submit-feature`/`query-features`/`triage-feature`, document `tech_admin` bug-only lock & `4.9.0` / `v0.10.0`. |

## Interfaces and flow

- **Bug Intake (`submit_bug_report` / `POST /api/v1/bugs`)**:
  1. `_assert_write_identity` & `_check_write_rate`, title (`1..200`), `body_md` (`1..65536` bytes), `severity in VALID_BUG_SEVERITIES`, `error_code >= 0`.
  2. `detect_prompt_injection(title, body_md, repro_steps)` -> if non-empty, persist `status="flagged_security"` (`202`, `quarantined: true`, no auto-key).
  3. `validate_bug_report_intake(title, body_md, feature_area, tool_name, repro_steps, error_code)` -> resolves `feature_area` from `tool_name` when omitted, locks to `EXISTING_FEATURE_AREAS` / `TOOL_TO_FEATURE_AREA`, verifies reproduction detail (`repro_steps`, `error_code > 0`, or `len(body_md) >= 20`), and rejects pure feature-proposal payloads lacking bug evidence (`422`, `redirect_endpoint="submit_feature_request"`).
  4. Persist via `store.create_bug_report(..., feature_area=..., repro_steps=...)`.
- **Feature Intake & Admin Triage (`submit_feature_request` / `triage_feature_request`)**:
  1. `_assert_write_identity` & `_check_write_rate`, title (`1..200`), `use_case` (`1..32768` bytes), `proposed_behavior` (`1..32768` bytes), `acceptance_criteria` (`0..32768` bytes).
  2. `detect_prompt_injection(title, use_case, proposed_behavior, acceptance_criteria)` -> if non-empty, persist `status="flagged_security"` (`202`, `quarantined: true`).
  3. `validate_feature_request_intake(...)` -> verifies `target_area` (`"new"` or in `EXISTING_FEATURE_AREAS`), `priority in {"P1", "P2", "P3"}`, `len(use_case) >= 15`, `len(proposed_behavior) >= 15`, and rejects pure crash/regression payloads lacking a capability proposal (`422`, `redirect_endpoint="submit_bug_report"`).
  4. `triage_feature_request` enforces `assert_admin(ctx)` strictly (`403` for `contributor`, `agent_admin`, `tech_admin`), validates `status in VALID_FEATURE_STATUSES`, non-empty `resolution_note` for `shipped`/`declined`, safe relative `spec_path`, and `http(s)://` `pr_url`/`issue_url`.

## Boundaries and recovery

- **False-positive prevention**: Bug reports mentioning `"add"` alongside concrete bug evidence (`error_code >= 400`, traceback, regression, 500, crash) pass bug validation; feature requests mentioning a pain point (e.g. `"timeout"`) alongside a clear new-capability proposal pass feature validation.
- **Role isolation & security**: `list_tasks(role="tech_admin")` reads only `bug_reports`; `/admin/api/feature-requests/{id}/triage` inherits `/admin*` CSRF (`Origin` / `Sec-Fetch-Site` + `Content-Type: application/json`) checks; all feature fields are HTML-escaped and URLs filtered via `_safe_http_url`.

## Dependencies and unresolved design work

None.
