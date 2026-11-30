# Tasks: Scoped `agent_admin` Legal Verification & Open-License Book Intake Approval

Sources: [spec.md](./spec.md), [design.md](./design.md)

## Stage 1: DB Audit Columns & Scoped Service Logic

- [x] Implement `books` legal audit migrations/store helpers and scoped `agent_admin` intake approval/rejection (`REQ-090`, `REQ-091`).
- Covers: REQ-090 / AC-090-1, AC-090-2, REQ-091 / AC-091-1, AC-091-2
- Files: `scripts/mcp_server/db.py`, `scripts/mcp_server/service.py`, `tests/test_mcp_agent_admin_legal_book_approval.py`
- Dependencies: None
- Blocked by: None
- Work: Write failing RED tests for SQLite migrations, `set_book_legal_verification`, `books_pending_approval`, `get_book_source` license fields, `agent_admin` `20..2000`-char `legal_verification_note` boundaries (`400`/`422`), and `403` isolation on `owner-permission`/`flagged_security`/`seed_failed`/`contributor`/`tech_admin`; implement `db.py` and `service.py` until green.
- Completion evidence: Verified in [Run 1](./verification.md#run-1--2026-11-30); targeted mutations on `db.py` and `service.py` hunks `7/7` (`100%`) killed.

## Stage 2: MCP/REST Surface, Admin UI Audit Display, CLI, & Docs

- [x] Expose `agent_key` + `legal_verification_note` on MCP/REST, render `/admin#books` audit badges, add `collab_worker.py` subcommands, update `collab_admin.md` & `v4.10.0` (`v0.11.0`) (`REQ-092`).
- Covers: REQ-092 / AC-092-1, AC-092-2
- Files: `scripts/mcp_server/app.py`, `scripts/mcp_server/admin_ui.py`, `scripts/collab_worker.py`, `agents/collab_admin.md`, `skills/collab-translate-book/SKILL.md`, `README.md`, `plugin.json`, `.github/workflows/ci-cd.yml`, `tests/test_mcp_agent_admin_legal_book_approval.py`, `tests/test_mcp_workflow_v2.py`, `tests/test_collab_config.py`, `tests/test_collab_worker_mcp.py`, `tests/test_mcp_admin_console_rework.py`, `tests/test_mcp_agent_live_presence.py`, `tests/test_mcp_bug_triage_and_hardening.py`, `tests/test_mcp_feature_requests_and_validation.py`, `tests/test_mcp_public_corpus_gate.py`, `tests/test_mcp_reader_threads_and_invite_lockdown.py`, `tests/test_mcp_reviewer_queue_and_matter.py`, `tests/test_mcp_tech_admin_bug_workflow.py`, `tests/test_mcp_trusted_intake_and_import.py`, `tests/test_mcp_v480_hardening.py`
- Dependencies: Stage 1
- Blocked by: None
- Work: Write failing RED end-to-end tests covering MCP, REST, Admin UI XSS escaping + `node --check`, CLI `approve-book`/`reject-book`, docs, and `"4.10.0"`; implement `app.py`, `admin_ui.py`, `collab_worker.py`, docs, and test alignments; run full `pytest`, `node --check`, targeted mutation audit, and `code-review`.
- Completion evidence: Verified in [Run 1](./verification.md#run-1--2026-11-30) (`393 passed`, `node --check` exit `0`, `admin_ui.py` mutant killed, `code-review` `Approved` with `0` P0/P1).

## Gate 2: traceability and readiness

| Requirement | AC | ADR or rationale | Design | Stage | Planned verification | Status / reason |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-090 | AC-090-1 | [ADR-047](./decisions.md#adr-047-scoped-open-license-agent_admin-legal-gate-with-dedicated-books-audit-columns) | [Components](./design.md#components) | [Stage 1](#stage-1-db-audit-columns--scoped-service-logic) | [AC-090-1](./verification.md#ac-090-1-req-090) | PASS |
| REQ-090 | AC-090-2 | [ADR-047](./decisions.md#adr-047-scoped-open-license-agent_admin-legal-gate-with-dedicated-books-audit-columns) | [Components](./design.md#components) | [Stage 1](#stage-1-db-audit-columns--scoped-service-logic) | [AC-090-2](./verification.md#ac-090-2-req-090) | PASS |
| REQ-091 | AC-091-1 | [ADR-047](./decisions.md#adr-047-scoped-open-license-agent_admin-legal-gate-with-dedicated-books-audit-columns) | [Interfaces](./design.md#interfaces-and-flow) | [Stage 1](#stage-1-db-audit-columns--scoped-service-logic) | [AC-091-1](./verification.md#ac-091-1-req-091) | PASS |
| REQ-091 | AC-091-2 | [ADR-047](./decisions.md#adr-047-scoped-open-license-agent_admin-legal-gate-with-dedicated-books-audit-columns) | [Boundaries](./design.md#boundaries-and-recovery) | [Stage 1](#stage-1-db-audit-columns--scoped-service-logic) | [AC-091-2](./verification.md#ac-091-2-req-091) | PASS |
| REQ-092 | AC-092-1 | [ADR-047](./decisions.md#adr-047-scoped-open-license-agent_admin-legal-gate-with-dedicated-books-audit-columns) | [Interfaces](./design.md#interfaces-and-flow) | [Stage 2](#stage-2-mcprest-surface-admin-ui-audit-display-cli--docs) | [AC-092-1](./verification.md#ac-092-1-req-092) | PASS |
| REQ-092 | AC-092-2 | [ADR-047](./decisions.md#adr-047-scoped-open-license-agent_admin-legal-gate-with-dedicated-books-audit-columns) | [Boundaries](./design.md#boundaries-and-recovery) | [Stage 2](#stage-2-mcprest-surface-admin-ui-audit-display-cli--docs) | [AC-092-2](./verification.md#ac-092-2-req-092) | PASS |

- Backward scope check: PASS — Every stage and component traces directly to `REQ-090..REQ-092`.
- Reference and catalog consistency: PASS — `INDEX.md`, `spec.md`, `decisions.md`, `design.md`, `tasks.md`, and `verification.md` agree on IDs and anchors.
