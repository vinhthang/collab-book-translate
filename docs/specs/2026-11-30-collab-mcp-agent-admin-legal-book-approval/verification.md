# Verification: Scoped `agent_admin` Legal Verification & Open-License Book Intake Approval (`v4.10.0`)

Governing specification: [spec.md](./spec.md)

## Planned checks

### AC-090-1 (REQ-090)

- Method: Store migration & CRUD test in `tests/test_mcp_agent_admin_legal_book_approval.py` pre-seeding a legacy SQLite `books` table, running `store.init_db()`, calling `set_book_legal_verification`, and inspecting `get_book` + `list_books_summary`.
- Expected outcome: All 3 audit columns exist idempotently and return persisted `legal_verified_by`, `legal_verified_at`, and `legal_verification_note`.
- Execution: [Run 1](#run-1--2026-11-30)

### AC-090-2 (REQ-090)

- Method: Boundary unit test calling `set_book_legal_verification` with an unknown `slug`.
- Expected outcome: Raises `KeyError` without modifying existing book rows.
- Execution: [Run 1](#run-1--2026-11-30)

### AC-091-1 (REQ-091)

- Method: Service tests verifying `list_tasks(role="agent_admin").books_pending_approval`, `get_book_source` license metadata, and `agent_admin` `approve_book_intake` / `reject_book_proposal` with `20..2000`-char `legal_verification_note`.
- Expected outcome: Clean open-license `pending_approval` books surface to `agent_admin`, transition cleanly, and persist audit fields.
- Execution: [Run 1](#run-1--2026-11-30)

### AC-091-2 (REQ-091)

- Method: Boundary/failure tests for missing/short (`19` chars)/oversized (`2001` chars) notes (`400`), prompt-injection notes (`422`), `owner-permission`/`restricted`/`flagged_security`/`seed_failed` targets by `agent_admin` (`403`), and `contributor`/`tech_admin`/`ANONYMOUS` callers (`403`).
- Expected outcome: Exact `400`/`422`/`403` errors returned with zero unauthorized state transitions.
- Execution: [Run 1](#run-1--2026-11-30)

### AC-092-1 (REQ-092)

- Method: End-to-end tests covering MCP `initialize` (`"4.10.0"`), `tools/list`, MCP `tools/call` + REST `/api/v1/admin/books/{slug}/approve|reject` with `agent_admin` `agent_key`, CLI `approve-book` / `reject-book`, `agents/collab_admin.md` checklist, and `/admin#books` audit rendering + `node --check`.
- Expected outcome: All endpoints, CLI commands, docs, and `"4.10.0"` / `"v0.11.0"` markers pass, and `node --check` exits `0`.
- Execution: [Run 1](#run-1--2026-11-30)

### AC-092-2 (REQ-092)

- Method: XSS escaping check for `<script>` payloads in `legal_verified_by`/`legal_verification_note` on `/admin`, targeted mutation checks (`>= 80%`), `code-review`, and full `pytest -q` run.
- Expected outcome: XSS payloads are escaped cleanly and full `pytest` passes (`0` failed, `0` skipped).
- Execution: [Run 1](#run-1--2026-11-30)

## Execution evidence

### Run 1 — 2026-11-30

- Checked: REQ-090 / AC-090-1, AC-090-2; REQ-091 / AC-091-1, AC-091-2; REQ-092 / AC-092-1, AC-092-2 (local workspace on `6f649b1` + working tree edits)
- Command: `rtk test .venv/bin/pytest -q && .venv/bin/python -c "from scripts.mcp_server.admin_ui import _ADMIN_JS; print(_ADMIN_JS)" > /tmp/admin_v4100.js && node --check /tmp/admin_v4100.js` (exit code: `0`)
- Output excerpt:
  ```text
  393 passed in 34.65s
  node --check /tmp/admin_v4100.js -> exit 0
  targeted mutation audit (db.py, service.py, admin_ui.py modified hunks): 8/8 killed (100.0%)
  code-review: Approved (0 P0/P1)
  ```
- Result: AC-090-1 `PASS`, AC-090-2 `PASS`, AC-091-1 `PASS`, AC-091-2 `PASS`, AC-092-1 `PASS`, AC-092-2 `PASS` — Full regression suite (`393 passed`, `0` failed, `0` skipped), JS syntax check, targeted mutation audit, and peer review all passed locally; live deployment awaits PR merge.

## Real-world observations

No real-world confirmation has been recorded.
