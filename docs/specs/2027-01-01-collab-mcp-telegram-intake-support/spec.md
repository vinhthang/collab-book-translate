# Collab Books MCP Telegram Intake Support (`submitter_ref` & Persisted `rejection_reason`)

- Feature ID: 2027-01-01-collab-mcp-telegram-intake-support
- Type: enhancement
- Status: Planning
- First entered In-Testing: Never
- Related specifications: Proposed: Changes [2026-11-19-collab-mcp-admin-approvals](../2026-11-19-collab-mcp-admin-approvals/spec.md), Proposed: Changes [2026-11-30-collab-mcp-agent-admin-legal-book-approval](../2026-11-30-collab-mcp-agent-admin-legal-book-approval/spec.md)

## Problem and source intent

Downstream consumer [`vinhthang/collab-telegram-bot`](https://github.com/vinhthang/collab-telegram-bot) (local spec: `/Users/thanghoang/github/collab-telegram-bot/docs/specs/2027-01-01-collab-telegram-bot/spec.md`) submits books on behalf of Telegram users through one shared `contributor`-role service `AGENT_KEY` and notifies submitters when their proposals are rejected. Two API gaps block reliable attribution and rejection feedback:

1. **`_normalize_brief` silently strips custom attribution keys**: `scripts/mcp_server/service.py:242-271` keeps only `genre`, `register`, `audience`, `style_rules`, `strategy`, and `notes`. Arbitrary keys like `brief.submitted_via` or `brief.tg_user_id` are dropped on intake.
2. **`rejection_reason` is ephemeral**: `scripts/mcp_server/service.py:3592-3636` attaches `out["rejection_reason"] = reason.strip()` only to the immediate response dict; `set_book_status` does not persist it to `books`, so subsequent `GET /api/v1/books/{slug}` / `get_book` polls cannot display why a proposal was rejected.

Attributable intent (`2027-01-01`):
- Verbatim user request: *"revise the plan again, maybe there something needed to change at this collab book api, you need to pull the repository first"*
- Owner selection (`2027-01-01`): Selected options **A** (`submitter_ref` on proposals) and **B** (persisted `rejection_reason`); rejected option **C** (`release_assets` API field).

## Repository grounding

Grounded on local branch `sync/arm10` (`origin/main` `46a541b` + merged `arm10/main` `8044417` + local WIP commit `ce1deac`; not yet pushed to `origin`):

- `scripts/mcp_server/db.py`:
  - `CREATE TABLE IF NOT EXISTS books` (lines `43-70`) includes `legal_verified_by`, `legal_verified_at`, `legal_verification_note` (`TEXT NOT NULL DEFAULT ''`, line `68`) added via idempotent startup migrations (`ALTER TABLE books ADD COLUMN IF NOT EXISTS ...` for Postgres at line `371`, SQLite loop at line `412`). No `submitter_ref` or `rejection_reason` column exists.
  - `set_book_status` (line `769`) updates status only; `list_books_summary` (lines `961-976`) projects metadata columns including `legal_verification_note`.
- `scripts/mcp_server/service.py`:
  - `_normalize_brief` (lines `242-271`) whitelists six brief fields and runs `detect_prompt_injection`.
  - `submit_book_proposal` (line `1665`), `list_books` (line `961`), `get_book` (line `1031`), `reject_book_proposal` (lines `3592-3636`; returns `out["rejection_reason"] = reason.strip()` at line `3635` without storing it).
- `scripts/mcp_server/app.py`:
  - `MAX_HTTP_BODY_BYTES = 10 * 1024 * 1024` (line `72`); MCP `submit_book_proposal` (line `1247`) and REST `api_propose_book` (`POST /api/v1/books/propose`, line `1957`).
- `scripts/mcp_server/admin_ui.py`:
  - `_render_admin_proposal_card` (line `1264`) and `_render_admin_book_card` (line `1597`) render intake and `#books` cards using `_render_legal_verification_html` (line `1252`).
- Existing `collab-mcp` package version is `4.11.0` (image `ghcr.io/vinhthang/collab-mcp:v0.12.0`).

## Non-goals

- Adding a `release_assets` API field (owner explicitly rejected option **C**; downstream bot derives `{slug}_vietnamese.{epub,pdf,docx}` URLs from `release_tag`).
- Any Telegram bot code or changes to `vinhthang/collab-telegram-bot` inside this package.
- Any behavior change when `submitter_ref` is absent or `reason` is empty.
- Executing implementation code, migrations, or the `v4.12.0` / `v0.14.0` version bump in this spec-only task.

## Requirements

### REQ-101: Optional `submitter_ref` Attribution on Book Proposals

- Changes: [2026-11-19-collab-mcp-admin-approvals/REQ-047](../2026-11-19-collab-mcp-admin-approvals/spec.md#req-047-book-proposal-intake-auto_seedfalse-open-for-agents-and-book-rejection-lifecycle)
- Source intent: Verbatim request (*"maybe there something needed to change at this collab book api"*) and owner option **A** (`2027-01-01`).
- Previous contract: `submit_book_proposal` (MCP + `POST /api/v1/books/propose`) accepted no `submitter_ref` field; `_normalize_brief` stripped arbitrary attribution keys, leaving admins unable to trace/ban individual end-users behind a shared service `AGENT_KEY`.
- Statement: WHEN `submit_book_proposal` (MCP tool or `POST /api/v1/books/propose`) receives an optional non-empty `submitter_ref`, THE service SHALL validate it against `^[a-z][a-z0-9_-]{0,31}:[A-Za-z0-9_.@-]{1,95}$` (total length `<= 128`), include it in the prompt-injection scan input, persist it in `books.submitter_ref TEXT NOT NULL DEFAULT ''` (via `CREATE TABLE` and idempotent SQLite/PostgreSQL startup migrations), return it in the `propose` response, expose it to `ADMIN` callers (`list_books` admin fields and `get_book`) and to the proposing agent (`ctx.handle == book.proposed_by`), apply the same scoping to every other response that returns the book row (including `reject_book_proposal`), and render it HTML-escaped on `/admin` proposal and `#books` cards.
- AC-101-1 — Success: Proposing a book with `submitter_ref="telegram:123456789"` persists `books.submitter_ref`, returns it in the HTTP `201` response, includes it in `ADMIN` `list_books`/`get_book` and proposer `get_book`, and displays it HTML-escaped inside `_render_admin_proposal_card` and `_render_admin_book_card`.
- AC-101-2 — Boundary/failure: IF `submitter_ref` fails the regex or exceeds `128` characters, THEN `submit_book_proposal` SHALL return HTTP `400` without creating a book row; IF `submitter_ref` is omitted or empty, THEN it SHALL persist `''` with behavior identical to before; `ANONYMOUS` callers and non-proposer `AGENT_KEY` callers SHALL NOT receive `submitter_ref` in `list_books` or `get_book`; a scoped `agent_admin` that is not the proposer SHALL NOT receive `submitter_ref` in the `reject_book_proposal` response.

### REQ-102: Persisted `rejection_reason` Scoped to `ADMIN` and Proposer

- Changes: [2026-11-30-collab-mcp-agent-admin-legal-book-approval/REQ-091](../2026-11-30-collab-mcp-agent-admin-legal-book-approval/spec.md#req-091-scoped-agent_admin-open-license-book-intake-approvalrejection--books_pending_approval-queue)
- Source intent: Verbatim request (*"maybe there something needed to change at this collab book api"*) and owner option **B** (`2027-01-01`).
- Previous contract: `reject_book_proposal` (by `ADMIN` or scoped `agent_admin`) returned `rejection_reason` only in the immediate response dict without persisting it in `books`; subsequent `get_book` / `GET /api/v1/books/{slug}` calls did not expose why the book was rejected.
- Statement: WHEN `reject_book_proposal` succeeds (`ADMIN` or scoped `agent_admin`), THE service SHALL persist `reason.strip()[:2000]` in `books.rejection_reason TEXT NOT NULL DEFAULT ''` (via `CREATE TABLE` and idempotent SQLite/PostgreSQL startup migrations), and `GET /api/v1/books/{slug}` / MCP `get_book` SHALL include `rejection_reason` only for `ADMIN` callers or the proposing handle (`ctx.handle == book.proposed_by`). WHEN a rejected book is later approved through `approve_book_proposal`, THE service SHALL reset `books.rejection_reason` to `''`.
- AC-102-1 — Success: Rejecting a `pending_approval` book with `reason="Missing license link"` persists `books.rejection_reason`, returns it in the reject response, and subsequent `get_book` / `GET /api/v1/books/{slug}` calls by `ADMIN` or the proposer handle include `rejection_reason="Missing license link"`. Values longer than `2000` characters are truncated to `2000` characters after trimming whitespace.
- AC-102-2 — Boundary/failure: IF `reason` is omitted or whitespace-only, THEN `books.rejection_reason` SHALL store `''`; `ANONYMOUS` callers and non-proposer `AGENT_KEY` callers SHALL NOT receive a `rejection_reason` key in `get_book`; non-rejected books SHALL omit `rejection_reason` (or return `''` to `ADMIN` only if empty); existing `409` guards against rejecting `active`, `published`, or `completed` books remain unchanged; approving a previously rejected book resets `books.rejection_reason` to `''`, so a later `get_book` by `ADMIN` or the proposer returns no stale reason.

## Assumptions and owner-deferred questions

- **Reversible assumption**: When `submitter_ref` triggers `detect_prompt_injection`, the proposal follows the existing `flagged_security` path rather than rejecting with `400`, matching how `title`/`author`/`brief` behave today.
- **Planned release target**: `v4.12.0` (`collab-mcp:v0.14.0`; `v0.13.0` was used on 2027-01-02 for an unrelated sync release), updated only when implementation is authorized.
- No `[PROVISIONAL]` requirements or owner-deferred questions remain.

## Approvals and lifecycle history

- 2027-01-01 (`Planning`): Owner requested reviewing `collab-mcp` API changes after pulling/syncing the repo and selected options **A** (`submitter_ref`) and **B** (`rejection_reason`) as a **spec-only** delta package (`docs/telegram-intake-support-spec` branched from `sync/arm10` `ce1deac`).
- 2027-01-02 (`Planning`): In-place amendment from the 2027-01-01 review, under the owner's request to fix review findings (package never tested). `REQ-101`/`AC-101-2`: `reject_book_proposal` returns the raw book row (`service.py` `reject_book_proposal`), so once `submitter_ref` is a column a non-proposer `agent_admin` would receive it; the scoping now covers that response. `REQ-102`/`AC-102-2`: `approve_book_proposal` accepts `rejected` books (it guards only `published`/`completed`), so a stale `rejection_reason` would survive re-approval; approval now resets it. Planned image tag moved to `v0.14.0`. Implementation remains unauthorized.
