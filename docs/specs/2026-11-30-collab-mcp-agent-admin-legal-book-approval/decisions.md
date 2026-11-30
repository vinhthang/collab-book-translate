# Decisions: Scoped `agent_admin` Legal Verification & Open-License Book Intake Approval (`v4.10.0`)

Governing specification: [spec.md](./spec.md)

## ADR-047: Scoped Open-License `agent_admin` Legal Gate with Dedicated `books` Audit Columns

- Governs: REQ-090, REQ-091, REQ-092
- State: Accepted
- Context and constraints: Previously `approve_book_intake` and `reject_book_proposal` required Human `ADMIN` (`assert_admin`), creating a manual bottleneck for public-domain and Creative Commons books even though `agent_admin` already handles parsing and glossary curation. At the same time, allowing `agent_admin` to approve `owner-permission` grants, `restricted` allowlists, or `flagged_security` prompt-injection quarantines without an auditable legal rationale would weaken security and copyright governance.
- Viable options:
  1. Allow `agent_admin` to verify and approve/reject clean, public, open-license `pending_approval` books (`license_id in PUBLIC_CORPUS_LICENSES`, `access_mode == "public"`) with a mandatory `20..2000`-char `legal_verification_note`, persisted in dedicated `legal_verified_by`, `legal_verified_at`, and `legal_verification_note` columns on `books` and rendered on `/admin#books`; keep `owner-permission`, `restricted`, `flagged_security`, and non-`pending_approval` books `ADMIN`-only.
  2. Allow `agent_admin` on all `pending_approval` books including `owner-permission` without license restrictions.
  3. Store verification notes only inside `manifest_json` without dedicated DB columns or `/admin` UI visibility.
- Decision: Choose Option 1 (scoped open-license `agent_admin` gate + mandatory `legal_verification_note` + dedicated SQLite/PostgreSQL audit columns + `/admin#books` rendering).
- Costs and risks: Requires idempotent SQLite + PostgreSQL `ALTER TABLE books` migrations (`legal_verified_by`, `legal_verified_at`, `legal_verification_note`) and updating `tests/test_mcp_workflow_v2.py` where `agent_admin` previously received `403` on open-license `/approve`. Automated agents verify public license provenance (`license_url`, author death date / public-domain status) deterministically via `legal_verification_note`, while Human `ADMIN` retains final authority over `owner-permission` and quarantined proposals.
- Rejected alternatives: Option 2 weakens copyright/security boundaries (`A1`); Option 3 hides audit provenance from SQL projections and `/admin#books` (`A2`).
- Affected components: `scripts/mcp_server/{db,service,app,admin_ui}.py`, `scripts/collab_worker.py`, `agents/collab_admin.md`, `skills/collab-translate-book/SKILL.md`, `README.md`, `plugin.json`, `.github/workflows/ci-cd.yml`.

## Gate 1: normative review

| Check | Status | Evidence / required correction |
| --- | --- | --- |
| Codebase grounding | PASS | Inspected `scripts/mcp_server/{db,service,app,admin_ui}.py`, `scripts/collab_worker.py`, `agents/collab_admin.md`, and `tests/test_mcp_workflow_v2.py` (`6f649b1`). |
| Attributable intent and explicit scope | PASS | Directly grounded in user prompt and choices `A1`–`A3` (`2026-11-30`); `Non-goals` keep `owner-permission`, `restricted`, and `flagged_security` strictly Human `ADMIN`-only. |
| Observable requirements and meaningful acceptance criteria | PASS | `REQ-090..REQ-092` specify DB columns, exact length bounds (`20..2000`), HTTP status codes (`200`/`400`/`403`/`422`), `/admin#books` HTML escaping (`node --check`), and `"4.10.0"` (`"v0.11.0"`) markers. |
| Assumptions and owner-deferred questions are explicit | PASS | Alignment of `tests/test_mcp_workflow_v2.py` documented; zero `[PROVISIONAL]` items remain. |
| Architectural rationale respects requirements | PASS | `ADR-047` governs `REQ-090..REQ-092` cleanly. |
| IDs, references, and revision route are consistent | PASS | Allocates `REQ-090..REQ-092` and `ADR-047` above `REQ-089`/`ADR-046` in `docs/specs/INDEX.md`, linking to `REQ-052` and `REQ-056`. |
