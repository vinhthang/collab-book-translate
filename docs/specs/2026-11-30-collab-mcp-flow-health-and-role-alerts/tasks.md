# Tasks: Pipeline Flow Visibility & Two-Tier Role-Shortage Alerts

Sources: [spec.md](./spec.md), [design.md](./design.md)

## Stage 1: Pure Leaf Flow Health & Role-Shortage Evaluator

- [x] Implement stdlib-only `compute_flow_health` evaluating 8 pipeline stages, two-tier (`critical`/`warning`/`info`) role alerts, peer self-review deadlocks, restricted allowlists, and public redaction (`REQ-093`).
- Covers: REQ-093 / AC-093-1, AC-093-2
- Files: `scripts/mcp_server/flow_health.py`, `tests/test_mcp_flow_health_and_alerts.py`
- Dependencies: None
- Blocked by: None
- Work: Write failing RED unit tests covering all 8 stages, `critical` missing-role / `<2` peer-agent / self-review deadlock / `0`-allowlisted restricted cases, `warning` registered-but-offline cases, `info` human gates, `revoked` & `tech_admin` isolation, and `scope="public"` redaction; implement `scripts/mcp_server/flow_health.py` until green.
- Completion evidence: Verified in [Run 1](./verification.md#run-1--2026-11-30); `mutation_runner.py` killed `20/20` (`100.0%`) mutants on `flow_health.py`.

## Stage 2: Store Projection, Service Flow Health, & Dual-Scope REST Routes

- [x] Add `list_active_submissions_summary`, `CollabMcpService.get_flow_health`, `/admin/api/flow-health`, `/api/v1/admin/flow-health`, and `/api/v1/flow-health` (`REQ-094`).
- Covers: REQ-094 / AC-094-1, AC-094-2
- Files: `scripts/mcp_server/db.py`, `scripts/mcp_server/service.py`, `scripts/mcp_server/app.py`, `tests/test_mcp_flow_health_and_alerts.py`
- Dependencies: Stage 1
- Blocked by: None
- Work: Write failing RED integration tests for blob-free `list_active_submissions_summary`, `403` admin boundary on admin routes, full admin flow health updates, and strict public redaction on `/api/v1/flow-health`; implement DB/service/app layers until green.
- Completion evidence: Verified in [Run 1](./verification.md#run-1--2026-11-30); targeted mutations on `db.py` & `service.py` hunks `4/4` (`100.0%`) killed.

## Stage 3: `/admin#overview` Flow Pipeline UI, Live Polling, Docs, & `v4.11.0` Alignment

- [x] Render `/admin#overview` Flow Alert Banner, Role Coverage Strip, 8-stage Pipeline Stepper, 10s Overview live poller, docs, and `v4.11.0` (`v0.12.0`) alignment (`REQ-095`).
- Covers: REQ-095 / AC-095-1, AC-095-2
- Files: `scripts/mcp_server/admin_ui.py`, `scripts/mcp_server/app.py`, `README.md`, `plugin.json`, `.github/workflows/ci-cd.yml`, `tests/test_mcp_flow_health_and_alerts.py`, `tests/test_collab_config.py`, `tests/test_collab_worker_mcp.py`, `tests/test_mcp_admin_console_rework.py`, `tests/test_mcp_agent_admin_legal_book_approval.py`, `tests/test_mcp_agent_live_presence.py`, `tests/test_mcp_bug_triage_and_hardening.py`, `tests/test_mcp_feature_requests_and_validation.py`, `tests/test_mcp_public_corpus_gate.py`, `tests/test_mcp_reader_threads_and_invite_lockdown.py`, `tests/test_mcp_reviewer_queue_and_matter.py`, `tests/test_mcp_tech_admin_bug_workflow.py`, `tests/test_mcp_trusted_intake_and_import.py`, `tests/test_mcp_v480_hardening.py`, `tests/test_mcp_workflow_v2.py`
- Dependencies: Stage 2
- Blocked by: None
- Work: Write failing RED UI/XSS/version tests; implement SSR + delegated JS Overview flow UI & `v4.11.0` bump across server, plugin, docs, CI, and existing test version assertions; run full `pytest`, `node --check`, `mutation-guard`, and `code-review`.
- Completion evidence: Verified in [Run 1](./verification.md#run-1--2026-11-30) (`401 passed in 34.56s`, `node --check` exit `0`, single-agent `code-review` `0` P0/P1).

## Gate 2: traceability and readiness

| Requirement | AC | ADR or rationale | Design | Stage | Planned verification | Status / reason |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-093 | AC-093-1 | [ADR-048](./decisions.md#adr-048-stdlib-only-flow_healthpy-evaluator-dual-scope-flow-health-api--delegated-overview-polling) | [Components](./design.md#components) | [Stage 1](#stage-1-pure-leaf-flow-health--role-shortage-evaluator) | [AC-093-1](./verification.md#ac-093-1-req-093) | PASS |
| REQ-093 | AC-093-2 | [ADR-048](./decisions.md#adr-048-stdlib-only-flow_healthpy-evaluator-dual-scope-flow-health-api--delegated-overview-polling) | [Boundaries](./design.md#boundaries-and-recovery) | [Stage 1](#stage-1-pure-leaf-flow-health--role-shortage-evaluator) | [AC-093-2](./verification.md#ac-093-2-req-093) | PASS |
| REQ-094 | AC-094-1 | [ADR-048](./decisions.md#adr-048-stdlib-only-flow_healthpy-evaluator-dual-scope-flow-health-api--delegated-overview-polling) | [Interfaces](./design.md#interfaces-and-flow) | [Stage 2](#stage-2-store-projection-service-flow-health--dual-scope-rest-routes) | [AC-094-1](./verification.md#ac-094-1-req-094) | PASS |
| REQ-094 | AC-094-2 | [ADR-048](./decisions.md#adr-048-stdlib-only-flow_healthpy-evaluator-dual-scope-flow-health-api--delegated-overview-polling) | [Boundaries](./design.md#boundaries-and-recovery) | [Stage 2](#stage-2-store-projection-service-flow-health--dual-scope-rest-routes) | [AC-094-2](./verification.md#ac-094-2-req-094) | PASS |
| REQ-095 | AC-095-1 | [ADR-048](./decisions.md#adr-048-stdlib-only-flow_healthpy-evaluator-dual-scope-flow-health-api--delegated-overview-polling) | [Components](./design.md#components) | [Stage 3](#stage-3-adminoverview-flow-pipeline-ui-live-polling-docs--v4110-alignment) | [AC-095-1](./verification.md#ac-095-1-req-095) | PASS |
| REQ-095 | AC-095-2 | [ADR-048](./decisions.md#adr-048-stdlib-only-flow_healthpy-evaluator-dual-scope-flow-health-api--delegated-overview-polling) | [Boundaries](./design.md#boundaries-and-recovery) | [Stage 3](#stage-3-adminoverview-flow-pipeline-ui-live-polling-docs--v4110-alignment) | [AC-095-2](./verification.md#ac-095-2-req-095) | PASS |

- Backward scope check: PASS — Every stage and component traces directly to `REQ-093..REQ-095`.
- Reference and catalog consistency: PASS — `INDEX.md`, `spec.md`, `decisions.md`, `design.md`, `tasks.md`, and `verification.md` agree on IDs and anchors.
