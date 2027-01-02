# Decisions: Collab Books MCP Telegram Intake Support (`submitter_ref`, Persisted `rejection_reason`, & Proposer Export)

Governing specification: [spec.md](./spec.md)

## Architectural rationale

- Governs: REQ-101, REQ-102, REQ-109

Existing `collab-mcp` schema conventions already store optional book-intake audit fields directly on the `books` table via `CREATE TABLE` plus idempotent startup migrations (`legal_verified_by`, `legal_verified_at`, `legal_verification_note` in `scripts/mcp_server/db.py:66-68,371,412`), projecting admin-scoped metadata in `list_books_summary` and gating visibility in `service.py` by `ctx.tier == "ADMIN"` or `ctx.handle == book["proposed_by"]`. Adding `submitter_ref` and `rejection_reason` as `TEXT NOT NULL DEFAULT ''` columns on `books` follows the exact established pattern with zero new tables and zero new dependencies. For `REQ-109`, `CollabMcpService.export_book_deliverable` (`service.py:4009-4051`) already compiles EPUB/PDF/DOCX via `compile_private_export` with zero GitHub writes; adding a route `GET /api/v1/books/{slug}/export` parameterized with `allow_proposer=True` (keeping `/api/v1/admin/books/{slug}/export` strictly `ADMIN`-only) reuses the existing compiler and auth model with zero new libraries or admin tokens handed to the bot.

## Gate 1: normative review

| Check | Status | Evidence / required correction |
| --- | --- | --- |
| Codebase grounding | PASS | Verified on `origin/main` `31bec41` (`v0.14.0`) and `docs/autopilot-flow-spec` `41c9c68`: `db.py:43-70,371,412,769,961-976`, `service.py:242-271,961,1031,1665,3592-3636,4009-4051`, `app.py:72,1247,1957,2513-2526`, and `admin_ui.py:1252,1264,1597`. |
| Attributable intent and explicit scope | PASS | Records verbatim prompt quotes (`2027-01-01`), owner options **A**/**B**, and Q3 (`2027-01-02`); `Non-goals` exclude `release_assets` (option **C**), bot code, and execution/version bumps. |
| Observable requirements and meaningful acceptance criteria | PASS | `REQ-101` specifies exact regex, `<= 128` cap, `400` failure, injection scan, scoping, and HTML-escaped UI rendering; `REQ-102` specifies trim/`<= 2000` persistence, scoping, empty-reason, re-approval reset, and `409` invariance; `REQ-109` specifies HTTP `200`/`400`/`403`/`404`/`409` behavior and zero GitHub writes. |
| Assumptions and owner-deferred questions are explicit | PASS | Injection-flag behavior and planned `v4.12.0`/`>= v0.15.0` target recorded; zero `[PROVISIONAL]` or `TBD` items. |
| Architectural rationale respects requirements | PASS | Constrained rationale reuses `legal_verified_*` column/migration pattern and `export_book_deliverable`/`compile_private_export`, governing `REQ-101`, `REQ-102`, and `REQ-109`. |
| IDs, references, and revision route are consistent | PASS | Linked delta against `In-Testing` parents `REQ-047` and `REQ-091` plus new route `REQ-109` above repo max `REQ-108` (`docs/autopilot-flow-spec` `41c9c68`); ADR IDs `None`; synced in `docs/specs/INDEX.md`. |
