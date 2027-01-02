# Tasks: Collab Books MCP Telegram Intake Support (`submitter_ref`, Persisted `rejection_reason`, & Proposer Export)

Sources: [spec.md](./spec.md), [design.md](./design.md)

**Specification only — no implementation is authorized by this deliverable.**

## Task 1: Schema

- [ ] Complete the work and its applicable checks.
- Covers: REQ-101 / AC-101-1, AC-101-2; REQ-102 / AC-102-1, AC-102-2
- Files: `scripts/mcp_server/db.py`, `tests/test_mcp_telegram_intake_support.py` (new)
- Dependencies: None
- Blocked by: None
- Work: Write failing tests first for SQLite/Postgres `books.submitter_ref` and `books.rejection_reason` idempotent migrations and default `''` values, then update `CREATE TABLE books`, startup migrations, `upsert_book`, `set_book_status` (optional `rejection_reason`), and `list_books_summary`.
- Completion evidence: Not executed.

## Task 2: Service

- [ ] Complete the work and its applicable checks.
- Covers: REQ-101 / AC-101-1, AC-101-2; REQ-102 / AC-102-1, AC-102-2; REQ-109 / AC-109-1, AC-109-2
- Files: `scripts/mcp_server/service.py`, `tests/test_mcp_telegram_intake_support.py` (new)
- Dependencies: Task 1
- Blocked by: None
- Work: Write failing tests first for regex/length `400` rejection, prompt-injection scan input, persistence, `reason.strip()[:2000]` truncation, proposer/`ADMIN` scoping vs `ANONYMOUS`/other-agent redaction (including the `reject_book_proposal` response to a non-proposer `agent_admin`), `rejection_reason` reset on re-approval, unchanged `409` reject guards, and `export_book_deliverable(..., allow_proposer=True)` (`200` for proposer/`ADMIN`, `403` for `ANONYMOUS`/other agent, `400` bad format, `404` missing/`rejected`, `409` unaccepted chapter), then update `submit_book_proposal`, `reject_book_proposal`, `approve_book_proposal`, `list_books`, `get_book`, and `export_book_deliverable`.
- Completion evidence: Not executed.

## Task 3: Surface

- [ ] Complete the work and its applicable checks.
- Covers: REQ-101 / AC-101-1, AC-101-2; REQ-109 / AC-109-1, AC-109-2
- Files: `scripts/mcp_server/app.py`, `scripts/mcp_server/admin_ui.py`, `tests/test_mcp_telegram_intake_support.py` (new)
- Dependencies: Task 2
- Blocked by: None
- Work: Write failing tests first for MCP/REST `submit_book_proposal` passing `submitter_ref`, HTML-escaped rendering in `_render_admin_proposal_card` and `_render_admin_book_card`, `GET /api/v1/books/{slug}/export` returning `FileResponse` for proposer/`ADMIN` (zero GitHub writes), and `/api/v1/admin/books/{slug}/export` staying `403` for non-`ADMIN` callers including the proposer, then wire `app.py` and `admin_ui.py`.
- Completion evidence: Not executed.

## Gate 2: traceability and readiness

| Requirement | AC | ADR or rationale | Design | Task | Planned verification | Status / reason |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-101 | AC-101-1 | [Rationale](./decisions.md#architectural-rationale) | [Interfaces](./design.md#interfaces-and-flow) | [Task 1](#task-1-schema), [Task 2](#task-2-service), [Task 3](#task-3-surface) | [AC-101-1](./verification.md#ac-101-1-req-101) | PASS — persistence, scoping, and escaped UI mapped |
| REQ-101 | AC-101-2 | [Rationale](./decisions.md#architectural-rationale) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 1](#task-1-schema), [Task 2](#task-2-service), [Task 3](#task-3-surface) | [AC-101-2](./verification.md#ac-101-2-req-101) | PASS — `400`, default `''`, and redaction mapped |
| REQ-102 | AC-102-1 | [Rationale](./decisions.md#architectural-rationale) | [Interfaces](./design.md#interfaces-and-flow) | [Task 1](#task-1-schema), [Task 2](#task-2-service) | [AC-102-1](./verification.md#ac-102-1-req-102) | PASS — persistence, scoping, and `2000`-char cap mapped |
| REQ-102 | AC-102-2 | [Rationale](./decisions.md#architectural-rationale) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 1](#task-1-schema), [Task 2](#task-2-service) | [AC-102-2](./verification.md#ac-102-2-req-102) | PASS — empty reason, redaction, and `409` guard mapped |
| REQ-109 | AC-109-1 | [Rationale](./decisions.md#architectural-rationale) | [Interfaces](./design.md#interfaces-and-flow) | [Task 2](#task-2-service), [Task 3](#task-3-surface) | [AC-109-1](./verification.md#ac-109-1-req-109) | PASS — proposer/`ADMIN` export & zero Git sync mapped |
| REQ-109 | AC-109-2 | [Rationale](./decisions.md#architectural-rationale) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-service), [Task 3](#task-3-surface) | [AC-109-2](./verification.md#ac-109-2-req-109) | PASS — `403`/`400`/`404`/`409` & admin-route lock mapped |

- Backward scope check: PASS — Tasks 1–3 touch only `db.py`, `service.py`, `app.py`, `admin_ui.py`, and the new test file, serving `REQ-101`, `REQ-102`, and `REQ-109` exclusively.
- Reference and catalog consistency: PASS — all `REQ`, Design, Task, Verification, and `INDEX.md` links match cleanly.
