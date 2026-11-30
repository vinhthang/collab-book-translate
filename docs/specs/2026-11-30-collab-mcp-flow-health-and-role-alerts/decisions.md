# Decisions: Pipeline Flow Visibility & Two-Tier Role-Shortage Alerts (`v4.11.0`)

Governing specification: [spec.md](./spec.md)

## ADR-048: Stdlib-Only `flow_health.py` Evaluator, Dual-Scope Flow Health API, & Delegated Overview Polling

- Governs: REQ-093, REQ-094, REQ-095
- State: Accepted
- Context and constraints: Operators struggled to trace where books, chapters, or bugs were stalled across `agent_admin`, `contributor`, `tech_admin`, and Human `/admin` gates. In particular, `approval_mode="peer"` requires `>= 2` distinct literary agents per book due to `assert_not_self_review`, `restricted` books require allowlisted agents, and `tech_admin` workers only handle bugs rather than literary translation. At the same time, `tests/test_mcp_v480_hardening.py` enforces zero AST import cycles across `scripts/*.py`, and `/admin` relies on single-file zero-build vanilla ES2020 JS (`node --check` verified).
- Viable options:
  1. Place all pipeline stage aggregation and two-tier (`critical` / `warning` / `info`) alert evaluation inside a stdlib-only leaf module `scripts/mcp_server/flow_health.py`; back it with a lightweight `list_active_submissions_summary()` SQL projection and dual-scope `get_flow_health(admin_view=True|False)` in `service.py` exposing `GET /admin/api/flow-health` (full) + `GET /api/v1/flow-health` (redacted public); render SSR + 10s live-polled alerts/stepper in `admin_ui.py` using delegated click listeners for `[data-tab]`.
  2. Embed flow-health computation directly inside `admin_ui.py` HTML templates with no JSON API or public health view.
  3. Re-query full `list_submissions()` blobs on every 10-second Overview poll.
- Decision: Choose Option 1 (`flow_health.py` pure leaf + lightweight `list_active_submissions_summary()` + dual-scope REST endpoints + delegated Overview live polling).
- Costs and risks: Requires keeping stage/alert constants synchronized between SSR HTML and client JS renderers and maintaining strict public-corpus redaction tests so `GET /api/v1/flow-health` cannot leak restricted book metadata, quarantined items, or agent handles. Separating the literary pool (`contributor | agent_admin`) from `tech_admin` cleanly prevents false-green translation readiness when only a bug-fix engineer is connected.
- Rejected alternatives: Option 2 lacks machine-readable REST inspection (`A1`) and duplicates business logic; Option 3 loads unnecessary `translation_xml`/`final_txt` payloads on every 10s Admin poll.
- Affected components: `scripts/mcp_server/flow_health.py`, `scripts/mcp_server/{db,service,app,admin_ui}.py`, `README.md`, `plugin.json`, `.github/workflows/ci-cd.yml`.

## Gate 1: normative review

| Check | Status | Evidence / required correction |
| --- | --- | --- |
| Codebase grounding | PASS | Inspected `scripts/mcp_server/{presence,db,service,app,admin_ui}.py` and `docs/specs/INDEX.md` at `21e103b`. |
| Attributable intent and explicit scope | PASS | Directly reflects user prompt and resolved `A1`–`A3` (`2026-11-30`); `Non-goals` explicitly exclude webhooks and private-book leaks. |
| Observable requirements and meaningful acceptance criteria | PASS | `REQ-093..REQ-095` define all 8 stage IDs, two-tier alert codes (`critical`/`warning`/`info`), auth status codes (`403`/`200`), redaction guarantees, DOM IDs, and `"4.11.0"` (`"v0.12.0"`) markers. |
| Assumptions and owner-deferred questions are explicit | PASS | Presence assumptions and test version alignments recorded cleanly; zero `[PROVISIONAL]` items remain. |
| Architectural rationale respects requirements | PASS | `ADR-048` governs `REQ-093..REQ-095` with explicit stdlib leaf and security boundaries. |
| IDs, references, and revision route are consistent | PASS | Allocates `REQ-093..REQ-095` and `ADR-048` above `REQ-092`/`ADR-047` in `docs/specs/INDEX.md`, linking to `REQ-075` and `REQ-081`. |
