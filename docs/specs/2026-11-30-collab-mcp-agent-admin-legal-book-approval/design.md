# Design: Scoped `agent_admin` Legal Verification & Open-License Book Intake Approval (`v4.10.0`)

Sources: [spec.md](./spec.md), [decisions.md](./decisions.md)

## Components

| Requirement / AC | Path and symbol | Responsibility / change |
| --- | --- | --- |
| REQ-090 / AC-090-1, AC-090-2 | `scripts/mcp_server/db.py` (`CollabStore`) | Add `legal_verified_by`, `legal_verified_at`, `legal_verification_note` to `books` (`CREATE TABLE`, PG `ALTER TABLE IF NOT EXISTS`, SQLite `PRAGMA table_info`, `list_books_summary`); add `set_book_legal_verification`. |
| REQ-091 / AC-091-1, AC-091-2 | `scripts/mcp_server/service.py` (`CollabMcpService`) | Add `_validate_legal_verification_note` (`20..2000` chars + prompt-injection scan); expose `books_pending_approval` in `list_tasks` and `license_id`/`license_url`/`proposed_by` in `get_book_source`; extend `approve_book_intake` & `reject_book_proposal` for scoped `agent_admin` open-license verification. |
| REQ-092 / AC-092-1, AC-092-2 | `scripts/mcp_server/app.py` | Accept `agent_key` & `legal_verification_note` on MCP `approve_book_intake` / `reject_book_proposal` and REST `/api/v1/admin/books/{slug}/approve|reject` + `/admin/books/{slug}/approve|reject`; update instructions, `/llms.txt`, `/api/health`, and `MCPServer` to `"4.10.0"`. |
| REQ-092 / AC-092-1, AC-092-2 | `scripts/mcp_server/admin_ui.py` | Render HTML-escaped `legal_verified_by` and `legal_verification_note` on proposal and book cards in `/admin#books`; bump badge to `v4.10.0`. |
| REQ-092 / AC-092-1 | `scripts/collab_worker.py`, `agents/collab_admin.md`, `skills/collab-translate-book/SKILL.md`, `README.md`, `plugin.json`, `.github/workflows/ci-cd.yml` | Add `approve-book` and `reject-book` CLI subcommands (`--legal-verification-note`), document `books_pending_approval` legal checklist, and bump version to `"4.10.0"` / `"v0.11.0"`. |

## Interfaces and flow

- **Discovery (`list_tasks(role="agent_admin")`)**:
  - Returns `books_pending_approval` alongside `books_pending_parse` and `books_pending_seed`.
  - For `agent_admin` (`ctx.tier != "ADMIN"`), filters `pending_approval` books strictly to `license_id in PUBLIC_CORPUS_LICENSES` and `access_mode == "public"`; `ADMIN` sees all `pending_approval` books.
  - `agent_admin` calls `get_book_source(book_slug)` (returning `license_id`, `license_url`, `proposed_by`, `source_text`, `manifest`) to verify legal/copyright provenance before deciding.
- **Scoped Approval / Rejection (`approve_book_intake` / `reject_book_proposal`)**:
  1. `assert_agent_admin_or_admin(ctx)` rejects `ANONYMOUS`, `contributor`, and `tech_admin` with `403`.
  2. If `ctx.tier != "ADMIN"` (i.e., `agent_admin`):
     - Require `book["status"] == "pending_approval"`, `str(book.get("license_id") or "") in PUBLIC_CORPUS_LICENSES`, and `str(book.get("access_mode") or "public") == "public"`, else raise `AuthError(..., status_code=403)`.
     - Require `legal_verification_note` (`20..2000` chars, `400` if invalid, `422` if `detect_prompt_injection` matches).
  3. If `ctx.tier == "ADMIN"`: `legal_verification_note` is optional (if non-empty, still bounded to `<= 2000` chars and scanned for prompt injection).
  4. When a note is present (or `agent_admin` verified), persist `store.set_book_legal_verification(slug=book_slug, verified_by=ctx.actor_id, verification_note=clean_note)` alongside the status transition.

## Boundaries and recovery

- `flagged_security`, `owner-permission`, `restricted`, and `seed_failed` proposals remain strictly `403` for `agent_admin`.
- `legal_verified_by`, `legal_verified_at`, and `legal_verification_note` are HTML-escaped via `_esc(...)` in `admin_ui.py` to prevent stored XSS.

## Dependencies and unresolved design work

None.
