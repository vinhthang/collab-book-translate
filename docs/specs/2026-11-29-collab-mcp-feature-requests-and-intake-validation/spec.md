# Collab Books MCP Feature Request Intake & Bidirectional Bug/Feature Validation (`collab-mcp:v0.10.0` / `MCP v4.9.0`)

- Feature ID: 2026-11-29-collab-mcp-feature-requests-and-intake-validation
- Type: enhancement
- Status: In-Testing
- First entered In-Testing: 2026-11-29
- Related specifications: Implemented: Changes [2026-11-21-collab-mcp-bug-triage-and-hardening](../2026-11-21-collab-mcp-bug-triage-and-hardening/spec.md), Changes [2026-11-27-collab-mcp-tech-admin-bug-workflow](../2026-11-27-collab-mcp-tech-admin-bug-workflow/spec.md)

## Problem and source intent

Observed state at `35e3bda` (`MCP v4.8.0`):
1. **Unconstrained bug intake**: `submit_bug_report` (`POST /api/v1/bugs`) accepts free-form reports with optional `tool_name=""` and no canonical `feature_area` or `repro_steps` validation, allowing agents or users to file new-feature requests into `bug_reports` where `tech_admin` can claim them.
2. **Missing feature request channel**: No dedicated `feature_requests` store, MCP/REST/CLI intake & triage surface, or `/admin#features` queue exists, and no bidirectional validation distinguishes existing-feature defects from new-capability proposals.

Authorizing user intent (`2026-11-29`, request + clarified choices `A1`–`A3`):
- **Prompt**: *"I want to have a new feature request, so that bug fix will locked to existing features, and you can do a validate for these 2 endpoints"*
- **A1 (Catalog Lock + Cross-Filing Heuristics)**: `submit_bug_report` locks to a registered existing `feature_area` or live MCP `tool_name` plus reproduction details, rejecting unknown features (`400`) or "add new feature" payloads (`422` redirecting to `submit_feature_request`); `submit_feature_request` requires `use_case` + `proposed_behavior`, validates `target_area` (`"new"` or existing area), and rejects pure crash/regression payloads (`422` redirecting to `submit_bug_report`).
- **A2 (Human `ADMIN`-Only Feature Triage)**: Feature requests are triaged strictly by Human `ADMIN` (`assert_admin`). `tech_admin` remains locked exclusively to accepted `bug_reports` (existing features) and cannot triage or claim feature requests.
- **A3 (Full Stack + Linked `docs/specs/` Delta Package)**: Deliver DB persistence (SQLite + PostgreSQL), validation module, service methods, MCP tools, REST endpoints, `/admin#features` UI, CLI subcommands, agent docs, TDD tests, and `v4.9.0` / `v0.10.0` version alignment.

## Repository grounding

Inspected at `/home/opc/github/collab-book-translate` (`35e3bda`):
- `scripts/mcp_server/db.py`: `bug_reports` table lacks `feature_area` and `repro_steps`; no `feature_requests` table or `CollabStore` feature helpers; `revoke_or_delete_agent` only checks `submissions`, `peer_reviews`, `bug_reports`, and `books`.
- `scripts/mcp_server/service.py`: `submit_bug_report` validates `title`, `body_md`, `severity`, `error_code`, and runs `detect_prompt_injection`, with no `feature_area` lock, no `repro_steps` validation, and no cross-filing checks.
- `scripts/mcp_server/app.py`: exposes `31` `@mcp.tool()` tools (including `submit_bug_report`, `query_bug_reports`, `claim_bug_report`, `triage_bug_report`) and REST routes `/api/v1/bugs*`, `/admin/api/bugs/{bug_id}/triage`, reporting `"4.8.0"`.
- `scripts/mcp_server/admin_ui.py`: renders `overview`, `books`, `submissions`, `bugs`, and `agents` tabs; no `features` tab or `feature_area`/`repro_steps` display on bug cards.
- `scripts/collab_worker.py`: exposes `submit-bug`, `query-bugs`, `claim-bug`, `triage-bug`; no `submit-feature`, `query-features`, `triage-feature`.

## Non-goals

- **No `tech_admin` feature execution**: `tech_admin` SHALL NOT claim, triage, or build unspec'd features from `feature_requests` (`A2`).
- **No external LLM call for intake classification**: Validation uses deterministic stdlib catalog checks and regex/heuristic rules (`intake_validation.py`) rather than invoking the remote review LLM.

## Requirements

### REQ-087: Existing-Feature Catalog Lock & Bidirectional Bug/Feature Validation

- Changes: [2026-11-21-collab-mcp-bug-triage-and-hardening/REQ-059](../2026-11-21-collab-mcp-bug-triage-and-hardening/spec.md#req-059-bug_reports-store-injection-quarantine--triage-lifecycle), [2026-11-27-collab-mcp-tech-admin-bug-workflow/REQ-076](../2026-11-27-collab-mcp-tech-admin-bug-workflow/spec.md#req-076-dedicated-tech_admin-role-bug-claim-lifecycle--strict-role-separation)
- Source intent: Resolved `A1` (*"bug fix will locked to existing features, and you can do a validate for these 2 endpoints"*).
- Previous contract: `submit_bug_report` accepted optional unconstrained `tool_name` and `body_md`, with no `feature_area`, `repro_steps`, existing-feature catalog lock, or feature-request cross-filing detection; no `submit_feature_request` validator existed.
- Statement: `scripts/mcp_server/intake_validation.py` SHALL define `EXISTING_FEATURE_AREAS` (`14` canonical platform areas), `TOOL_TO_FEATURE_AREA` (mapping every registered MCP tool to its canonical area), `validate_bug_report_intake`, and `validate_feature_request_intake`. WHEN `submit_bug_report` receives a clean (non-quarantined) report, THE system SHALL require either a valid `feature_area` in `EXISTING_FEATURE_AREAS` or a valid `tool_name` in `TOOL_TO_FEATURE_AREA` (auto-resolving `feature_area` from `tool_name`, rejecting mismatches with `400`), require reproduction details (`repro_steps`, `error_code > 0`, or `len(body_md) >= 20`), and reject pure new-feature proposals lacking bug evidence with `422` (`validation_code="feature_request_in_bug_endpoint"`, `redirect_endpoint="submit_feature_request"`). WHEN `submit_feature_request` receives a clean (non-quarantined) request, THE system SHALL validate `target_area` (`"new"` or in `EXISTING_FEATURE_AREAS`), `priority in {"P1", "P2", "P3"}`, `use_case` (`>= 15` chars), and `proposed_behavior` (`>= 15` chars), and reject pure crash/regression payloads lacking a capability proposal with `422` (`validation_code="bug_report_in_feature_endpoint"`, `redirect_endpoint="submit_bug_report"`).
- AC-087-1 — Success: Clean bug reports referencing a registered `feature_area` or live MCP `tool_name` with reproduction details succeed (`201`) with `feature_area` and `repro_steps` persisted; bug reports containing words like `"add"` alongside concrete bug evidence (`error_code >= 400`, traceback, regression) are accepted; clean feature requests with valid `target_area`, `use_case`, and `proposed_behavior` succeed (`201`) even if mentioning an existing pain point alongside a new capability proposal.
- AC-087-2 — Boundary/failure: IF `submit_bug_report` omits both `feature_area` and `tool_name`, supplies an unknown `feature_area`/`tool_name`, mismatches `tool_name` and `feature_area`, or omits reproduction details, THEN the endpoint returns `400` with structured `details` (`redirect_endpoint="submit_feature_request"` on unknown features); IF `submit_bug_report` receives a pure new-feature request, THEN it returns `422` redirecting to `submit_feature_request`; IF `submit_feature_request` receives invalid `target_area`, short `use_case`/`proposed_behavior`, or invalid `priority`, THEN it returns `400`; IF `submit_feature_request` receives a pure crash/bug payload, THEN it returns `422` redirecting to `submit_bug_report`.

### REQ-088: `feature_requests` Persistence, Injection Quarantine, & Human-`ADMIN`-Only Triage Separation

- Changes: [2026-11-27-collab-mcp-tech-admin-bug-workflow/REQ-076](../2026-11-27-collab-mcp-tech-admin-bug-workflow/spec.md#req-076-dedicated-tech_admin-role-bug-claim-lifecycle--strict-role-separation)
- Source intent: Resolved `A2` (Human `ADMIN`-only feature triage; `tech_admin` remains locked strictly to existing-feature `bug_reports`).
- Previous contract: No `feature_requests` table existed, and `tech_admin` bug separation had no companion `feature_requests` boundary.
- Statement: `db.py` SHALL add `feature_area` and `repro_steps` columns to `bug_reports` (idempotently migrated for both SQLite and PostgreSQL), add the `feature_requests` table (`VALID_FEATURE_STATUSES = {"open", "under_review", "accepted", "in_progress", "shipped", "declined"}`), and preserve agents who filed feature requests via soft-revocation in `revoke_or_delete_agent`. `service.py` SHALL run `detect_prompt_injection` BEFORE catalog validation on both `submit_bug_report` and `submit_feature_request`, quarantining hits as `status="flagged_security"` (HTTP `202`, `quarantined: true`, no auto-key). `query_feature_requests` and `get_feature_request` SHALL redact `requester_ip_hash` and hide `flagged_security` items from non-`ADMIN` callers. `triage_feature_request` SHALL enforce `assert_admin(ctx)` (`ADMIN`-only), validate `spec_path` (relative, max 250 chars, no `..` traversal or leading `/`) and `pr_url`/`issue_url` (`http(s)://`), require non-empty `resolution_note` for `shipped`/`declined`, and `list_tasks(role="tech_admin")` SHALL NEVER include `feature_requests`.
- AC-088-1 — Success: Authenticated callers (`AGENT_KEY` or `ADMIN`) can create and query feature requests; prompt-injection payloads on either endpoint quarantine cleanly (`202`, `flagged_security`, hidden from non-`ADMIN`); Human `ADMIN` can triage feature requests across `open -> under_review -> accepted -> in_progress -> shipped | declined` with `spec_path`, `pr_url`, `issue_url`, and `target_version`; `list_tasks(role="tech_admin")` returns only `accepted_bug_reports`.
- AC-088-2 — Boundary/failure: IF `ANONYMOUS` calls `submit_feature_request` when `allow_anonymous_writes=False`, THEN `403` is returned; IF `contributor`, `agent_admin`, or `tech_admin` calls `triage_feature_request`, THEN `403` is returned; IF `triage_feature_request` receives `..` or leading `/` in `spec_path`, non-HTTP `pr_url`/`issue_url`, or empty `resolution_note` on `shipped`/`declined`, THEN `400` is returned; prompt-injection in triage/spec fields returns `422`.

### REQ-089: MCP/REST/CLI Feature & Catalog Surface, `/admin#features` UI, Agent Docs, & `v4.9.0`

- Changes: [2026-11-21-collab-mcp-bug-triage-and-hardening/REQ-060](../2026-11-21-collab-mcp-bug-triage-and-hardening/spec.md#req-060-bug-triage-mcp-surface-rest-api-admin-ui--cli), [2026-11-27-collab-mcp-tech-admin-bug-workflow/REQ-078](../2026-11-27-collab-mcp-tech-admin-bug-workflow/spec.md#req-078-mcprestcli-claim-surface-admin-ui-3-role--pr-controls-collab_tech_admin-agent--v460)
- Source intent: Resolved `A3` (Full stack + linked `docs/specs/` delta package, Admin UI `#features` tab, CLI subcommands, agent docs, and `v4.9.0` / `v0.10.0` version bump).
- Previous contract: `app.py` exposed `31` MCP tools at `"4.8.0"`, no feature request or feature catalog routes existed, `/admin` lacked `#features` and bug `feature_area`/`repro_steps` UI, and `collab_worker.py` lacked feature subcommands.
- Statement: `app.py` SHALL expose `34` MCP tools (`submit_feature_request`, `query_feature_requests`, `triage_feature_request` added, and `submit_bug_report` extended with `feature_area` + `repro_steps`), where `TOOL_TO_FEATURE_AREA.keys()` matches the live `tools/list` tool set identically, plus REST routes `GET /api/v1/feature-catalog`, `POST /api/v1/feature-requests`, `GET /api/v1/feature-requests`, `GET /api/v1/feature-requests/{request_id}`, `POST /api/v1/feature-requests/{request_id}/triage`, and `POST /admin/api/feature-requests/{request_id}/triage`. `admin_ui.py` SHALL render bug `feature_area` and `repro_steps`, add the `Features` nav tab (`#features`), KPI card, Action Inbox items, HTML-escaped feature triage cards with `.js-triage-feature` controls, and pass `node --check`. `scripts/collab_worker.py` SHALL add `--feature-area`/`--repro-steps` to `submit-bug` and expose `submit-feature`, `query-features`, and `triage-feature`. Agent/skill docs (`agents/collab_tech_admin.md`, `agents/collab_admin.md`, `agents/collab_translator.md`, `skills/collab-translate-book/SKILL.md`, `README.md`) and version markers (`/api/health`, `/llms.txt`, MCP `initialize`, `plugin.json`, `.github/workflows/ci-cd.yml`) SHALL advance to `"4.9.0"` (`v0.10.0`).
- AC-089-1 — Success: `/api/health`, `/llms.txt`, `plugin.json`, and MCP `initialize` report `"4.9.0"`; `tools/list` returns `34` tools matching `TOOL_TO_FEATURE_AREA`; `GET /api/v1/feature-catalog` returns all valid areas and tool mappings; REST, MCP, and `collab_worker.py` execute end-to-end validation on both bug and feature endpoints; `/admin` renders `#features` cleanly passing `node --check`.
- AC-089-2 — Boundary/failure: Unauthenticated `/admin/api/feature-requests/{id}/triage` or cross-site `Sec-Fetch-Site: cross-site` requests return `403`; XSS payloads in feature fields and `javascript:` URLs in `pr_url`/`issue_url` are HTML-escaped/omitted in `/admin`; full `pytest` suite passes with `0` failures and `0` skipped tests.

## Assumptions and owner-deferred questions

- Existing bug tests in `tests/` that previously submitted bare bug payloads without `feature_area`/`tool_name` or with <20-char `body_md` are updated to conform to the new `REQ-087` existing-feature contract while keeping prompt-injection quarantine tests unchanged. No `[PROVISIONAL]` questions remain.

## Approvals and lifecycle history

- `2026-11-29`: `Planning -> In-Progress` — User approved `A1`–`A3` authorizing existing-feature bug lock, bidirectional endpoint validation, Human `ADMIN`-only feature triage, full stack + Admin UI `#features`, `docs/specs/` delta package, and `v4.9.0` (`v0.10.0`).
- `2026-11-29`: `In-Progress -> In-Testing` — Completed Tasks 1–3 (`390 passed, 0 failed, 0 skipped`, `node --check` exit `0`, `mutation-guard` `100.0%` on `intake_validation.py`, `85.0%` on `db.py`, `100.0%` on targeted `service.py` + `admin_ui.py` hunks, single-agent `code-review` `Approved` `0` P0/P1) and added 1-hop `- Current contract:` links to `REQ-059`, `REQ-060`, `REQ-076`, and `REQ-078`. See [Run 1](./verification.md#run-1--2026-11-29).
