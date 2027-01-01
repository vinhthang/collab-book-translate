# Decisions: Collab Books MCP Telegram Intake Support (`submitter_ref` & Persisted `rejection_reason`)

Governing specification: [spec.md](./spec.md)

## Architectural rationale

- Governs: REQ-101, REQ-102

Existing `collab-mcp` schema conventions already store optional book-intake audit fields directly on the `books` table via `CREATE TABLE` plus idempotent startup migrations (`legal_verified_by`, `legal_verified_at`, `legal_verification_note` in `scripts/mcp_server/db.py:66-68,371,412`), projecting admin-scoped metadata in `list_books_summary` and gating visibility in `service.py` by `ctx.tier == "ADMIN"` or `ctx.handle == book["proposed_by"]`. Adding `submitter_ref` and `rejection_reason` as `TEXT NOT NULL DEFAULT ''` columns on `books` follows the exact established pattern with zero new tables, zero new endpoints, and zero dependencies—leaving no viable multi-option tradeoff warranting a separate `ADR`.

## Gate 1: normative review

| Check | Status | Evidence / required correction |
| --- | --- | --- |
| Codebase grounding | PASS | Verified on `sync/arm10` (`ce1deac`): `db.py:43-70,371,412,769,961-976`, `service.py:242-271,961,1031,1665,3592-3636`, `app.py:72,1247,1957`, and `admin_ui.py:1252,1264,1597`. |
| Attributable intent and explicit scope | PASS | Records verbatim prompt quote (`2027-01-01`) and owner selections **A** and **B**; `Non-goals` exclude `release_assets` (option **C**), bot code, and execution/version bumps. |
| Observable requirements and meaningful acceptance criteria | PASS | `REQ-101` specifies exact regex, `<= 128` cap, `400` failure, injection scan, scoping, and HTML-escaped UI rendering; `REQ-102` specifies trim/`<= 2000` persistence, scoping, empty-reason, and `409` invariance. |
| Assumptions and owner-deferred questions are explicit | PASS | Injection-flag behavior and planned `v4.12.0`/`v0.13.0` target recorded; zero `[PROVISIONAL]` or `TBD` items. |
| Architectural rationale respects requirements | PASS | Constrained rationale reuses the `legal_verified_*` column/migration pattern in `db.py` and governs `REQ-101..REQ-102`. |
| IDs, references, and revision route are consistent | PASS | Linked delta against `In-Testing` parents `REQ-047` and `REQ-091` (verified no existing `- Current contract:` lines); mints `REQ-101..REQ-102` above repo max `REQ-100`; ADR IDs `None`; synced in `docs/specs/INDEX.md`. |
