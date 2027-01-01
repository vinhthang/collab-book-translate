# Implementation Tasks: Collab Books MCP Bug Triage & Hardening

- Feature ID: `2026-11-21-collab-mcp-bug-triage-and-hardening`
- Governed Requirements: `REQ-057`, `REQ-058`, `REQ-059`, `REQ-060`
- Governing ADRs: `ADR-036`

## Gate 2 — Readiness & Traceability

| Requirement | AC | ADR or rationale | Design | Task | Planned verification | Status / reason |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-057 | AC-057-1 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [ToolError passthrough](./design.md#1-mcp-toolerror-passthrough-req-057) | [Task 1](#task-1-tdd-suite), [Task 3](#task-3-mcp-ui--cli) | [AC-057-1](./verification.md#ac-057-1) | PASS — MCP `/mcp` `ToolError` passthrough specified and covered by `test_mcp_bug_triage_and_hardening.py`. |
| REQ-057 | AC-057-2 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [ToolError passthrough](./design.md#1-mcp-toolerror-passthrough-req-057) | [Task 1](#task-1-tdd-suite), [Task 3](#task-3-mcp-ui--cli) | [AC-057-2](./verification.md#ac-057-2) | PASS — `@mcp.tool()` outer / `@_mcp_safe` inner schema preservation defined in `design.md`. |
| REQ-058 | AC-058-1 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [Service hardening](./design.md#3-domain-service-hardening--bug-triage-req-058-req-059-req-060) | [Task 1](#task-1-tdd-suite), [Task 2](#task-2-store--service) | [AC-058-1](./verification.md#ac-058-1) | PASS — `seeding` guard on `claim_chapter` and Round-1 `submit_translation` scoped in `service.py`. |
| REQ-058 | AC-058-2 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [Service hardening](./design.md#3-domain-service-hardening--bug-triage-req-058-req-059-req-060) | [Task 1](#task-1-tdd-suite), [Task 2](#task-2-store--service) | [AC-058-2](./verification.md#ac-058-2) | PASS — `0.0s` startup sweep and `480.0s` lazy TTL sweep specified in `db.py` and `service.py`. |
| REQ-058 | AC-058-3 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [Service hardening](./design.md#3-domain-service-hardening--bug-triage-req-058-req-059-req-060) | [Task 1](#task-1-tdd-suite), [Task 2](#task-2-store--service) | [AC-058-3](./verification.md#ac-058-3) | PASS — Separate `evaluating` vs `pending_review`/`pending_admin_approval` `409` messages specified. |
| REQ-058 | AC-058-4 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [Service hardening](./design.md#3-domain-service-hardening--bug-triage-req-058-req-059-req-060) | [Task 1](#task-1-tdd-suite), [Task 2](#task-2-store--service) | [AC-058-4](./verification.md#ac-058-4) | PASS — `_finalize_accepted_chapter` superseding, startup draft cleanup, and `list_tasks` `open` filter scoped. |
| REQ-059 | AC-059-1 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [Persistence](./design.md#2-persistence-schema--recovery-primitives-req-058-req-059) | [Task 1](#task-1-tdd-suite), [Task 2](#task-2-store--service) | [AC-059-1](./verification.md#ac-059-1) | PASS — `bug_reports` DDL, field bounds, rate limit, auto-key, and 4-class injection quarantine scoped. |
| REQ-059 | AC-059-2 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [Persistence](./design.md#2-persistence-schema--recovery-primitives-req-058-req-059) | [Task 1](#task-1-tdd-suite), [Task 2](#task-2-store--service) | [AC-059-2](./verification.md#ac-059-2) | PASS — `query_bug_reports`/`get_bug_report` redaction and `flagged_security` visibility rules scoped. |
| REQ-059 | AC-059-3 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [Persistence](./design.md#2-persistence-schema--recovery-primitives-req-058-req-059) | [Task 1](#task-1-tdd-suite), [Task 2](#task-2-store--service) | [AC-059-3](./verification.md#ac-059-3) | PASS — `triage_bug_report` RBAC, valid transitions, and `resolution_note` requirements scoped. |
| REQ-060 | AC-060-1 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [MCP, REST, UI, CLI](./design.md#4-mcp-tools-rest-endpoints-admin-ui--cli-req-060) | [Task 1](#task-1-tdd-suite), [Task 3](#task-3-mcp-ui--cli), [Task 4](#task-4-docs--version) | [AC-060-1](./verification.md#ac-060-1) | PASS — `28` MCP tools, `4` prompts, `open_bug_reports`, and `4.1.0` version bump scoped. |
| REQ-060 | AC-060-2 | [ADR-036](./decisions.md#adr-036-self-contained-bug_reports-triage-toolerror-passthrough--seeding--stale-evaluating-guards) | [MCP, REST, UI, CLI](./design.md#4-mcp-tools-rest-endpoints-admin-ui--cli-req-060) | [Task 1](#task-1-tdd-suite), [Task 3](#task-3-mcp-ui--cli), [Task 4](#task-4-docs--version) | [AC-060-2](./verification.md#ac-060-2) | PASS — REST `/api/v1/bugs*`, `/admin` UI + JS check, and `collab_worker.py` subcommands scoped. |

- Backward scope check: PASS — Changes remain strictly additive to `db.py`, `service.py`, `app.py`, `collab_worker.py`, docs, and tests with idempotent startup migration of existing `evaluating` / accepted-chapter drafts.
- Reference and catalog consistency: PASS — `INDEX.md`, `spec.md`, `decisions.md`, `design.md`, and `verification.md` agree on `REQ-057..REQ-060` and `ADR-036`.

## Task 1: TDD suite

- [x] Complete the work and its applicable checks.
- Covers: REQ-057 / AC-057-1, AC-057-2; REQ-058 / AC-058-1, AC-058-2, AC-058-3, AC-058-4; REQ-059 / AC-059-1, AC-059-2, AC-059-3; REQ-060 / AC-060-1, AC-060-2
- Files: `tests/test_mcp_bug_triage_and_hardening.py`
- Dependencies: None
- Blocked by: None
- Work: Write failing TDD test suite verifying `AC-057-1..AC-060-2` (`ToolError` `/mcp` diagnostics, `tools/list` schema preservation, `seeding` 409 gating, startup & `480s` stale-`evaluating` recovery, distinct `409` messages, `superseded` draft cleanup, `submit_bug_report`/`query_bug_reports`/`triage_bug_report`, `open_bug_reports`, `/admin` HTML XSS + JS, and `collab_worker.py` CLI).
- Completion evidence: See [Run 1](./verification.md#run-1) (2026-11-21).

## Task 2: Store & service

- [x] Complete the work and its applicable checks.
- Covers: REQ-058 / AC-058-1, AC-058-2, AC-058-3, AC-058-4; REQ-059 / AC-059-1, AC-059-2, AC-059-3
- Files: `scripts/mcp_server/db.py`, `scripts/mcp_server/service.py`
- Dependencies: Task 1
- Blocked by: None
- Work: Add `bug_reports` table + store CRUD, `recover_stale_evaluating_submissions`, `supersede_other_chapter_submissions`, `supersede_all_accepted_chapter_drafts`, startup + `480s` sweeps, `seeding` reservation, distinct `409` conflict checks, `open`-chapter `list_tasks` filtering, and bug service lifecycle + `open_bug_reports`.
- Completion evidence: See [Run 1](./verification.md#run-1) (2026-11-21).

## Task 3: MCP UI & CLI

- [x] Complete the work and its applicable checks.
- Covers: REQ-057 / AC-057-1, AC-057-2; REQ-060 / AC-060-1, AC-060-2
- Files: `scripts/mcp_server/app.py`, `scripts/collab_worker.py`
- Dependencies: Task 2
- Blocked by: None
- Work: Add `_mcp_safe` `ToolError` passthrough across all `@mcp.tool()` handlers, `triage_open_bugs` prompt, 3 bug MCP tools (`28` total), REST `/api/v1/bugs*` & `/admin/api/bugs/{bug_id}/triage` routes, `/admin` Bug Reports Queue HTML/JS (`_esc`), `4.1.0` version strings, and `collab_worker.py` `submit-bug`/`query-bugs`/`triage-bug`.
- Completion evidence: See [Run 1](./verification.md#run-1) (2026-11-21).

## Task 4: Docs & version

- [x] Complete the work and its applicable checks.
- Covers: REQ-060 / AC-060-1, AC-060-2
- Files: `agents/collab_admin.md`, `agents/collab_translator.md`, `skills/collab-translate-book/SKILL.md`, `plugin.json`, `tests/test_collab_config.py`, `tests/test_collab_worker_mcp.py`, `tests/test_mcp_workflow_v2.py`
- Dependencies: Task 3
- Blocked by: None
- Work: Update contributor/admin guidance with bug reporting & triage workflows, bump `plugin.json` to `"4.1.0"`, and update version/tool/prompt assertions in existing tests.
- Completion evidence: See [Run 1](./verification.md#run-1) (2026-11-21).

## Task 5: Gates & rollout

- [x] Complete the work and its applicable checks.
- Covers: REQ-057 / AC-057-1, AC-057-2; REQ-058 / AC-058-1, AC-058-2, AC-058-3, AC-058-4; REQ-059 / AC-059-1, AC-059-2, AC-059-3; REQ-060 / AC-060-1, AC-060-2
- Files: `docs/specs/2026-11-21-collab-mcp-bug-triage-and-hardening/spec.md`, `docs/specs/2026-11-21-collab-mcp-bug-triage-and-hardening/tasks.md`, `docs/specs/2026-11-21-collab-mcp-bug-triage-and-hardening/verification.md`, `docs/specs/INDEX.md`
- Dependencies: Task 4
- Blocked by: None
- Work: Run full `pytest`, `node --check`, `mutation-guard`, `code-review`, transition specs to `In-Testing`, deploy `collab-mcp:v0.3.0`, verify live state & triage Muse's report, and record real-world observations.
- Completion evidence: See [Run 1](./verification.md#run-1) (2026-11-21).
