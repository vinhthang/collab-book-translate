# Decisions: Feature Request Intake & Bidirectional Bug/Feature Validation (`v4.9.0`)

Governing specification: [spec.md](./spec.md)

## ADR-046: Dedicated `feature_requests` Table & Deterministic Leaf Intake Validator

- Governs: REQ-087, REQ-088, REQ-089
- State: Accepted
- Context and constraints: `bug_reports` is claimed and resolved by `tech_admin` agents via `list_tasks(role="tech_admin")` (`REQ-076`). Allowing feature requests in `bug_reports` or skipping catalog validation causes `tech_admin` to pick up unspec'd feature work, while invoking an external LLM on every intake call adds latency and external failure modes, and importing service modules inside validation helpers risks breaking the AST zero-cycle check (`tests/test_mcp_v480_hardening.py`).
- Viable options:
  1. Create a dedicated `feature_requests` table (`ADMIN`-only triage, completely isolated from `tech_admin`) and a zero-dependency stdlib leaf module `scripts/mcp_server/intake_validation.py` containing the canonical `EXISTING_FEATURE_AREAS` + `TOOL_TO_FEATURE_AREA` catalog and deterministic bidirectional validation heuristics.
  2. Reuse `bug_reports` with a `kind="bug"|"feature"` column and filter `tech_admin` queues by `kind`.
  3. Call the remote `ReviewServerClient` LLM synchronously on every `submit_bug_report` / `submit_feature_request` request to classify intent.
- Decision: Choose Option 1 (dedicated `feature_requests` table + deterministic stdlib leaf `intake_validation.py`).
- Costs and risks: Requires idempotent SQLite + PostgreSQL `feature_area`/`repro_steps` column migrations on `bug_reports`, a new `feature_requests` table, and keeping `TOOL_TO_FEATURE_AREA` in sync with `@mcp.tool()` registrations (enforced automatically by a conformance test asserting `set(TOOL_TO_FEATURE_AREA) == tools/list`). Heuristic rules must pair positive feature/bug intent phrases with counter-evidence checks to avoid false-positive rejections on valid reports.
- Rejected alternatives: Option 2 mixes `ADMIN`-only feature governance with `tech_admin` bug columns/routes and weakens separation (`A2`); Option 3 couples intake availability and latency to an external LLM (`A1` deterministic validation).
- Affected components: `scripts/mcp_server/{intake_validation,db,service,app,admin_ui}.py`, `scripts/collab_worker.py`, `agents/{collab_tech_admin,collab_admin,collab_translator}.md`, `skills/collab-translate-book/SKILL.md`, `README.md`, `plugin.json`, `.github/workflows/ci-cd.yml`.

## Gate 1: normative review

| Check | Status | Evidence / required correction |
| --- | --- | --- |
| Codebase grounding | PASS | Inspected `scripts/mcp_server/{db,service,app,admin_ui,auth}.py`, `scripts/collab_worker.py`, `plugin.json`, `.github/workflows/ci-cd.yml`, and `tests/test_mcp_*` (`35e3bda`). |
| Attributable intent and explicit scope | PASS | Directly grounded in user prompt and choices `A1`–`A3` (`2026-11-29`); `Non-goals` exclude `tech_admin` feature execution and external LLM calls. |
| Observable requirements and meaningful acceptance criteria | PASS | `REQ-087..REQ-089` specify exact HTTP status codes (`200`/`201`/`202`/`400`/`403`/`422`), catalog/tool parity, schema migrations, UI checks (`node --check`), and `"4.9.0"` (`v0.10.0`) versions. |
| Assumptions and owner-deferred questions are explicit | PASS | Fixture alignment assumption recorded; zero `[PROVISIONAL]` items remain. |
| Architectural rationale respects requirements | PASS | `ADR-046` governs `REQ-087..REQ-089` and preserves AST cycle-freedom and `tech_admin` isolation. |
| IDs, references, and revision route are consistent | PASS | Allocates `REQ-087..REQ-089` and `ADR-046` above `REQ-086`/`ADR-045` in `docs/specs/INDEX.md`, linking to `REQ-059`, `REQ-060`, `REQ-076`, and `REQ-078`. |
