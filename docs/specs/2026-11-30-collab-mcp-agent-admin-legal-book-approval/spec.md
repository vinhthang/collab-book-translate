# Collab Books MCP Scoped `agent_admin` Legal Verification & Open-License Book Intake Approval (`collab-mcp:v0.11.0` / `MCP v4.10.0`)

- Feature ID: 2026-11-30-collab-mcp-agent-admin-legal-book-approval
- Type: enhancement
- Status: In-Testing
- First entered In-Testing: 2026-11-30
- Related specifications: Implemented: Changes [2026-11-21-collab-mcp-workflow-v2](../2026-11-21-collab-mcp-workflow-v2/spec.md)

## Problem and source intent

Observed state at `6f649b1` (`MCP v4.9.0`):
1. **Human bottleneck on open-license intake**: When a `contributor` proposes a book via `submit_book_proposal`, it enters `status="pending_approval"`. Even when the proposal uses an open license (`public-domain`, `CC0-1.0`, `CC-BY-4.0`, `CC-BY-SA-4.0`), `approve_book_intake` and `reject_book_proposal` enforce `assert_admin(ctx)` (`403` for `agent_admin`), and `list_tasks(role="agent_admin")` does not surface `pending_approval` books.
2. **Missing legal verification audit trail**: `books` has no `legal_verified_by`, `legal_verified_at`, or `legal_verification_note` fields to record license/copyright verification before opening a book for parsing or translation.

Authorizing user intent (`2026-11-30`, prompt + clarified choices `A1`–`A3`):
- **Prompt**: *"I think there is new book, what is the process now ... I do not think we need human in this case, agent admin can verify the book legal status for it first"*
- **A1 (Open-License Only + Mandatory `legal_verification_note`)**: `agent_admin` sees clean open-license `pending_approval` books (`public-domain`, `CC0-1.0`, `CC-BY-4.0`, `CC-BY-SA-4.0`, `access_mode="public"`) in `list_tasks(role="agent_admin")` (`books_pending_approval`) and can approve/reject them after supplying a mandatory `legal_verification_note` (`20..2000` chars). `flagged_security`, `owner-permission`, `restricted`, and non-`pending_approval` books remain strictly Human `ADMIN`-only (`403`).
- **A2 (DB Audit Columns + `/admin#books` Display)**: Persist `legal_verified_by`, `legal_verified_at`, and `legal_verification_note` on `books` (SQLite + PostgreSQL) and render HTML-escaped audit badges/notes on `/admin#books` cards.
- **A3 (Full Stack + Linked `docs/specs/` Delta + PR)**: Deliver DB migrations, service logic, MCP/REST/CLI surfaces, Admin UI display, `agents/collab_admin.md` legal checklist, TDD tests, `v4.10.0` (`v0.11.0`) version alignment, and a GitHub PR.

## Repository grounding

Inspected at `/home/opc/github/collab-book-translate` (`6f649b1`):
- `scripts/mcp_server/db.py`: `books` table (`lines 43-67`), `list_books_summary` (`lines 930-961`), and `migrations` (`lines 334-398`) lack `legal_verified_by`, `legal_verified_at`, and `legal_verification_note`.
- `scripts/mcp_server/service.py`: `list_tasks` (`lines 1128-1154`) surfaces `books_pending_parse` and `books_pending_seed` only; `approve_book_intake` (`line 3346`) and `reject_book_proposal` (`line 3430`) call `assert_admin(ctx)`.
- `scripts/mcp_server/app.py`: `@mcp.tool() approve_book_intake` (`line 1447`), `reject_book_proposal` (`line 1469`), and REST routes (`/api/v1/admin/books/{slug}/approve|reject`, `/admin/books/{slug}/approve|reject`) accept `admin_token` only without `agent_key` or `legal_verification_note`.
- `scripts/mcp_server/admin_ui.py`: `_render_admin_proposal_card` and `_render_admin_book_card` do not display legal verification metadata.
- `scripts/collab_worker.py`: lacks `approve-book` and `reject-book` MCP CLI subcommands.

## Non-goals

- **No `agent_admin` bypass on `owner-permission`, `restricted`, or `flagged_security` books**: Private copyright-owner permission grants, restricted allowlists, and prompt-injection quarantines remain exclusively Human `ADMIN`.
- **No `agent_admin` elevation to `tech_admin` or identity controls**: `agent_admin` still cannot set roles, mint/revoke keys, override `approve_override`, or publish releases.

## Requirements

### REQ-090: Book Legal Verification Audit Columns & Store Helpers

- Source intent: Resolved `A2` (persist `legal_verified_by`, `legal_verified_at`, and `legal_verification_note` on `books` in SQLite + PostgreSQL).
- Statement: `scripts/mcp_server/db.py` SHALL add `legal_verified_by`, `legal_verified_at`, and `legal_verification_note` (`TEXT NOT NULL DEFAULT ''`) to the `books` table (via both `CREATE TABLE` and idempotent SQLite/PostgreSQL startup migrations) and project them in `list_books_summary`. `CollabStore` SHALL expose `set_book_legal_verification(*, slug, verified_by, verification_note)` persisting the actor ID, UTC timestamp, and note atomically.
- AC-090-1 — Success: Migrating a legacy SQLite `books` database adds the 3 columns idempotently; calling `set_book_legal_verification` persists `legal_verified_by`, `legal_verified_at`, and `legal_verification_note` and surfaces them in `get_book` and `list_books_summary`.
- AC-090-2 — Boundary/failure: IF `set_book_legal_verification` targets an unknown `slug`, THEN `KeyError` is raised without modifying other rows.

### REQ-091: Scoped `agent_admin` Open-License Book Intake Approval/Rejection & `books_pending_approval` Queue

- Changes: [2026-11-21-collab-mcp-workflow-v2/REQ-052](../2026-11-21-collab-mcp-workflow-v2/spec.md#req-052-scoped-agent_admin-role-on-3-word-agent_keys--authority-boundaries)
- Source intent: Resolved `A1` (*"agent admin can verify the book legal status for it first"* — open-license proposals only with mandatory `legal_verification_note`).
- Previous contract: `approve_book_intake` and `reject_book_proposal` enforced `assert_admin(ctx)` (`403` for `agent_admin`); `list_tasks(role="agent_admin")` omitted `pending_approval` books.
- Statement: `CollabMcpService.list_tasks` (`role in {"all", "agent_admin"}`) SHALL return `books_pending_approval` containing `pending_approval` books (scoped for `agent_admin` strictly to `license_id in PUBLIC_CORPUS_LICENSES` and `access_mode == "public"`, while `ADMIN` sees all `pending_approval` books), and `get_book_source` SHALL include `license_id`, `license_url`, and `proposed_by`. `approve_book_intake` and `reject_book_proposal` SHALL authorize `ADMIN` or `agent_admin` (`assert_agent_admin_or_admin`): WHEN the caller is `agent_admin`, THE server SHALL permit execution ONLY when `book["status"] == "pending_approval"`, `book["license_id"] in PUBLIC_CORPUS_LICENSES`, `book["access_mode"] == "public"` (`403` otherwise, including `flagged_security`, `owner-permission`, `restricted`, and `seed_failed`), AND a clean `legal_verification_note` of `20..2000` characters (`400` if missing/out-of-bounds, `422` if prompt-injection detected) is provided, persisting `legal_verified_by`, `legal_verified_at`, and `legal_verification_note` on `books`. Human `ADMIN` callers retain unrestricted approval/rejection (with optional `legal_verification_note` persisted when supplied).
- AC-091-1 — Success: `agent_admin` discovers clean open-license `pending_approval` proposals in `list_tasks(role="agent_admin").books_pending_approval`, inspects `get_book_source` (`license_id`, `license_url`, `proposed_by`), and calls `approve_book_intake` (with `20..2000`-char `legal_verification_note`) or `reject_book_proposal` (`20..2000`-char `legal_verification_note` + `reason`), transitioning status and persisting `legal_verified_by`, `legal_verified_at`, and `legal_verification_note`.
- AC-091-2 — Boundary/failure: IF `agent_admin` omits `legal_verification_note` or supplies `< 20` or `> 2000` chars, THEN return `400`; IF prompt injection is detected in `legal_verification_note`, THEN return `422`; IF `agent_admin` targets `flagged_security`, `owner-permission`, `restricted`, or non-`pending_approval` (`seed_failed`) books, OR IF `contributor` / `tech_admin` / `ANONYMOUS` calls `approve_book_intake` / `reject_book_proposal`, THEN return `403`.

### REQ-092: MCP/REST/CLI Book Approval Surface, `/admin#books` Audit UI, Docs, & `v4.10.0`

- Changes: [2026-11-21-collab-mcp-workflow-v2/REQ-056](../2026-11-21-collab-mcp-workflow-v2/spec.md#req-056-mcp-v400-onboarding-instructions-admin-ui-controls-collab_admin-agent--worker-cli-parity)
- Source intent: Resolved `A3` (Full stack + `/admin#books` audit UI + CLI + `collab_admin.md` legal checklist + `v4.10.0` / `v0.11.0`).
- Previous contract: MCP/REST `approve_book_intake`/`reject_book_proposal` accepted `admin_token` only without `agent_key` or `legal_verification_note`; `admin_ui.py` did not show legal verification metadata; `collab_worker.py` lacked `approve-book`/`reject-book`; server/plugin reported `"4.9.0"` (`v0.10.0`).
- Statement: `app.py` SHALL accept `agent_key` and `legal_verification_note` on MCP tools `approve_book_intake` & `reject_book_proposal` and REST routes `/api/v1/admin/books/{slug}/approve|reject` & `/admin/books/{slug}/approve|reject`, and advance version strings (`/api/health`, `/llms.txt`, `MCPServer`, `MCP_SERVER_INSTRUCTIONS`) to `"4.10.0"`. `admin_ui.py` SHALL display `v4.10.0` and HTML-escaped `legal_verified_by` / `legal_verification_note` on `_render_admin_proposal_card` and `_render_admin_book_card` passing `node --check`. `scripts/collab_worker.py` SHALL expose `approve-book` and `reject-book` subcommands (`--legal-verification-note`). `agents/collab_admin.md` SHALL document the `books_pending_approval` legal verification checklist, and `skills/collab-translate-book/SKILL.md`, `README.md`, `plugin.json`, and `.github/workflows/ci-cd.yml` SHALL advance to `"4.10.0"` (`"v0.11.0"`).
- AC-092-1 — Success: `/api/health`, `/llms.txt`, `plugin.json`, and MCP `initialize` report `"4.10.0"`; `agent_admin` approves/rejects open-license books end-to-end via MCP, REST, and `collab_worker.py`; `/admin` renders escaped legal verification metadata and passes `node --check`.
- AC-092-2 — Boundary/failure: `<script>` payloads in `legal_verified_by` or `legal_verification_note` are HTML-escaped in `/admin`; full `pytest` suite passes with `0` failed and `0` skipped tests.

## Assumptions and owner-deferred questions

- Existing test `tests/test_mcp_workflow_v2.py` (`line 96`) asserted `403` when `agent_admin` called `/approve` on an open-license book; updated under `REQ-091` to verify `400` without `legal_verification_note` and `403` on `owner-permission` / `flagged_security` books. No `[PROVISIONAL]` items remain.

## Approvals and lifecycle history

- `2026-11-30`: `Planning -> In-Progress` — User approved `A1`–`A3` authorizing `agent_admin` open-license legal verification & intake approval with mandatory `legal_verification_note`, DB audit columns, `/admin#books` display, `v4.10.0` (`v0.11.0`), and GitHub PR.
- `2026-11-30`: `In-Progress -> In-Testing` — Completed Stages 1–2 (`393 passed, 0 failed, 0 skipped`, `node --check` exit `0`, targeted mutation audit `8/8` (`100.0%`), `code-review` `Approved` `0` P0/P1) and linked 1-hop `- Current contract:` lines on `REQ-052` and `REQ-056`. See [Run 1](./verification.md#run-1--2026-11-30).
