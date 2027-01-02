# Verification: Collab Books MCP Telegram Intake Support (`submitter_ref`, Persisted `rejection_reason`, & Proposer Export)

Governing specification: [spec.md](./spec.md)

## Planned checks

### AC-101-1 (REQ-101)

- Method: Pytest `tests/test_mcp_telegram_intake_support.py` calling `POST /api/v1/books/propose` and MCP `submit_book_proposal` with `submitter_ref="telegram:123456789"`, then querying `list_books` (as `ADMIN`), `get_book` (as `ADMIN` and proposer), and rendering `_render_admin_proposal_card` and `_render_admin_book_card` (including an HTML-injection payload safe-check).
- Expected outcome: `books.submitter_ref` persists, HTTP `201` response includes `"telegram:123456789"`, `ADMIN` and proposer views expose it, and `/admin` cards render HTML-escaped text.
- Execution: Not run.

### AC-101-2 (REQ-101)

- Method: Parametrized pytest `tests/test_mcp_telegram_intake_support.py` passing invalid `submitter_ref` (`"BAD:1"`, `"telegram:a b"`, `"a" * 33 + ":1"`, `"telegram:" + "1" * 120`), omitted/empty `submitter_ref`, reading `list_books`/`get_book` as `ANONYMOUS` and as a different `AGENT_KEY`, and rejecting the proposal as a scoped non-proposer `agent_admin`.
- Expected outcome: Invalid/oversize inputs return HTTP `400` with zero new `books` rows; omitted/empty persists `''` with prior behavior; `ANONYMOUS` and non-proposer agents, including the rejecting `agent_admin`, never receive `submitter_ref`.
- Execution: Not run.

### AC-102-1 (REQ-102)

- Method: Pytest `tests/test_mcp_telegram_intake_support.py` rejecting a `pending_approval` book as `ADMIN` and as scoped `agent_admin` with `reason="Missing license link"` and with a `2500`-char reason, then polling `GET /api/v1/books/{slug}` and MCP `get_book` as `ADMIN` and proposer.
- Expected outcome: Short reason persists verbatim; `2500`-char reason persists trimmed to `2000` chars; `ADMIN` and proposer receive `rejection_reason`.
- Execution: Not run.

### AC-102-2 (REQ-102)

- Method: Pytest `tests/test_mcp_telegram_intake_support.py` rejecting with `reason=""` / `"   "`, reading as `ANONYMOUS` and non-proposer agent, reading a non-rejected book, approving a previously rejected book and reading it as `ADMIN` and proposer, and attempting to reject `active`, `published`, and `completed` books.
- Expected outcome: Blank reason stores `''`; `ANONYMOUS`/other agents receive no `rejection_reason` key; non-rejected books omit `rejection_reason`; a re-approved book has `books.rejection_reason == ''`; `active`/`published`/`completed` still return HTTP `409`.
- Execution: Not run.

### AC-109-1 (REQ-109)

- Method: Pytest `tests/test_mcp_telegram_intake_support.py` calling `GET /api/v1/books/{slug}/export?format=epub|pdf|docx` as the proposer `AGENT_KEY` and as `ADMIN` against a `completed` `owner-permission` book.
- Expected outcome: Each format returns HTTP `200`, matching `Content-Type`, `{slug}_vietnamese.{fmt}` `Content-Disposition` filename, non-empty deliverable bytes, and zero Git commits or pushes to `vinhthang/collab-books`.
- Execution: Not run.

### AC-109-2 (REQ-109)

- Method: Parametrized pytest `tests/test_mcp_telegram_intake_support.py` calling `GET /api/v1/books/{slug}/export` as `ANONYMOUS` and non-proposer `AGENT_KEY`, with `format=mobi`, missing slug, `rejected` slug, and book with an unaccepted chapter; plus calling `GET /api/v1/admin/books/{slug}/export` as the proposer `AGENT_KEY`.
- Expected outcome: `ANONYMOUS` and non-proposer return `403`; invalid `format` returns `400`; missing/`rejected` returns `404`; unaccepted chapter returns `409`; `/api/v1/admin/books/{slug}/export` returns `403` for the proposer.
- Execution: Not run.

## Execution evidence

No checks have been executed.

## Real-world observations

No real-world confirmation has been recorded.
