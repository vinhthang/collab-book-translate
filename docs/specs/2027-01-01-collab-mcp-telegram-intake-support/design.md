# Design: Collab Books MCP Telegram Intake Support (`submitter_ref`, Persisted `rejection_reason`, & Proposer Export)

Sources: [spec.md](./spec.md), [decisions.md](./decisions.md)

## Components

| Requirement / AC | Path and symbol | Responsibility / change |
| --- | --- | --- |
| REQ-101 / AC-101-1, AC-101-2; REQ-102 / AC-102-1, AC-102-2 | `scripts/mcp_server/db.py` | Add `submitter_ref TEXT NOT NULL DEFAULT ''` and `rejection_reason TEXT NOT NULL DEFAULT ''` in `CREATE TABLE books` and idempotent SQLite/PostgreSQL startup migrations; wire `upsert_book`, `set_book_status`, and `list_books_summary`. |
| REQ-101 / AC-101-1, AC-101-2; REQ-102 / AC-102-1, AC-102-2; REQ-109 / AC-109-1, AC-109-2 | `scripts/mcp_server/service.py` | Update `submit_book_proposal`, `reject_book_proposal`, `approve_book_proposal`, `list_books`, `get_book`, and `export_book_deliverable`: validate `submitter_ref` regex (`<= 128`), include in `detect_prompt_injection`, persist on insert, persist `reason.strip()[:2000]` on reject, gate both fields strictly to `ctx.tier == "ADMIN"` or `ctx.handle == book["proposed_by"]`, and add `allow_proposer: bool = False` on `export_book_deliverable` (default `False` keeps admin route strictly `ADMIN`-only). |
| REQ-101 / AC-101-1, AC-101-2; REQ-109 / AC-109-1, AC-109-2 | `scripts/mcp_server/app.py` | Pass optional `submitter_ref: str = ""` through MCP `submit_book_proposal` and REST `api_propose_book` to `eff_service.submit_book_proposal`; add `GET /api/v1/books/{slug}/export` calling `export_book_deliverable(..., allow_proposer=True)` while leaving `/api/v1/admin/books/{slug}/export` and `/admin/api/books/{slug}/export` strictly `ADMIN`-only. |
| REQ-101 / AC-101-1 | `scripts/mcp_server/admin_ui.py` | Render HTML-escaped `submitter_ref` badge/label in `_render_admin_proposal_card` and `_render_admin_book_card` when non-empty. |
| REQ-101, REQ-102, REQ-109 | `tests/test_mcp_telegram_intake_support.py` (new) | RED-first unit & API tests for validation, migrations, persistence, scoping, truncation, HTML escaping, unchanged `409` guards, and proposer-scoped export (`200`/`400`/`403`/`404`/`409`). |

## Interfaces and flow

- **Validation regex (`REQ-101`)**: `_SUBMITTER_REF_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}:[A-Za-z0-9_.@-]{1,95}$")` plus `len(val) <= 128`. Applied only when `submitter_ref` is non-empty after `.strip()`.
- **Visibility rules**:
  - `submit_book_proposal` response: always includes `submitter_ref` (string, `""` if omitted) since caller is the proposer.
  - `list_books`: include `submitter_ref` only when `ctx.tier == "ADMIN"`.
  - `get_book`: include `submitter_ref` when `ctx.tier == "ADMIN"` or `ctx.handle == book["proposed_by"]`; pop/omit the key for `ANONYMOUS` and all other agents.
  - `reject_book_proposal`: persist `rejection_reason = reason.strip()[:2000]` atomically with `status="rejected"` and return it; pop `submitter_ref` from the returned row unless `ctx.tier == "ADMIN"` or `ctx.handle == book["proposed_by"]` (today it returns the raw `set_book_status` row).
  - `approve_book_proposal`: reset `rejection_reason` to `''` in the same `set_book_status` call that leaves `rejected`, so re-approved books carry no stale reason.
  - `get_book`: include `rejection_reason` when `ctx.tier == "ADMIN"` or `ctx.handle == book["proposed_by"]` (and omit on non-rejected books unless `ADMIN` requests an empty string — prefer omitting when empty on non-rejected books); pop/omit the key for `ANONYMOUS` and all other agents.
- **Proposer export route (`REQ-109`)**: `GET /api/v1/books/{slug}/export?format=epub|pdf|docx` resolves `ctx = _req_ctx(request)` and calls `export_book_deliverable(ctx, book_slug=slug, fmt=fmt, allow_proposer=True)`. Authorization fetches `book` first and permits `ctx.tier == "ADMIN"` OR (`ctx.tier == "AGENT_KEY"` and `ctx.handle == book["proposed_by"]`); otherwise raises `AuthError(..., status_code=403)`. Compiles via `compile_private_export` (zero Git commits/pushes to `vinhthang/collab-books`) and returns `FileResponse(path, media_type, filename=f"{slug}_vietnamese.{fmt}")`.
- **Planned release bump (not executed in this task)**: `v4.12.0` (`>= collab-mcp:v0.15.0`).

## Boundaries and recovery

- Invalid or oversize `submitter_ref` raises `ServiceError(..., status_code=400)` before DB insertion.
- `submitter_ref` values that trigger `detect_prompt_injection` follow the existing `flagged_security` path rather than `400`.
- `admin_ui.py` passes `submitter_ref` through `html.escape(..., quote=True)` to prevent XSS.
- Startup migrations use `ADD COLUMN IF NOT EXISTS` (Postgres) and `PRAGMA table_info` check (SQLite), keeping upgrades idempotent and zero-downtime with existing `books` rows defaulting to `''`.
- Empty/omitted `submitter_ref` and `reason` preserve byte-identical behavior for existing callers. Existing `409` guards on `reject_book_proposal` remain untouched.
- `REQ-109` error codes: `403` for `ANONYMOUS` or non-proposer `AGENT_KEY` (and always for non-`ADMIN` on `/api/v1/admin/books/{slug}/export`), `400` for unsupported `format`, `404` for missing or `rejected` slug, and `409` if any chapter is not `accepted`. Note: check `book` existence (`404`) only after rejecting `ANONYMOUS` (`403`) or keep `403` for unauthenticated callers so non-public slug existence is not leaked.

## Dependencies and unresolved design work

- Downstream consumer: `vinhthang/collab-telegram-bot` spec (`https://github.com/vinhthang/collab-telegram-bot`, local `/Users/thanghoang/github/collab-telegram-bot/docs/specs/2027-01-01-collab-telegram-bot/spec.md`).
- None unresolved.
