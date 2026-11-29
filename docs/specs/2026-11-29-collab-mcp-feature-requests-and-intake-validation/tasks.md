# Tasks: Feature Request Intake & Bidirectional Bug/Feature Validation

Sources: [spec.md](./spec.md), [design.md](./design.md)

## Stage 1: Leaf Intake Validator & Store Migrations

- [x] Implement `intake_validation.py`, SQLite/PG migrations on `bug_reports` & `feature_requests`, and passing unit tests (`REQ-087`, `REQ-088`).
- Covers: REQ-087 / AC-087-1, AC-087-2, REQ-088 / AC-088-1
- Files: `scripts/mcp_server/intake_validation.py`, `scripts/mcp_server/db.py`, `tests/test_mcp_feature_requests_and_validation.py`
- Dependencies: None
- Blocked by: None
- Work: Write failing RED tests for `validate_bug_report_intake`, `validate_feature_request_intake`, `CollabStore` feature CRUD, `bug_reports` `feature_area`/`repro_steps` migrations, and `revoke_or_delete_agent` guard; implement `intake_validation.py` (stdlib-only leaf) and `db.py` store methods until green.
- Completion evidence: Verified in [Run 1](./verification.md#run-1--2026-11-29); `intake_validation.py` `10/10` (`100%`) and `db.py` `17/20` (`85%`) mutation kill rates.

## Stage 2: Service Layer Validation, Quarantine Order, & `ADMIN`-Only Feature Triage

- [x] Implement `CollabMcpService` feature methods and existing-feature bug lock (`REQ-087`, `REQ-088`).
- Covers: REQ-087 / AC-087-1, AC-087-2, REQ-088 / AC-088-1, AC-088-2
- Files: `scripts/mcp_server/service.py`, `tests/test_mcp_feature_requests_and_validation.py`
- Dependencies: Stage 1
- Blocked by: None
- Work: Write failing RED service tests covering quarantine-first order, catalog lock, cross-filing errors, `ADMIN`-only `triage_feature_request` (`403` for `tech_admin`/`agent_admin`/`contributor`), `spec_path` traversal rejection, and `list_tasks(role="tech_admin")` isolation; implement `service.py` until green.
- Completion evidence: Verified in [Run 1](./verification.md#run-1--2026-11-29); targeted `service.py` hunks `7/7` (`100%`) killed.

## Stage 3: MCP/REST/CLI Surface, Admin UI `#features`, Docs, `v4.9.0`, & Quality Gates

- [x] Expose MCP/REST/CLI endpoints, Admin UI `#features`, agent docs, `v4.9.0` (`v0.10.0`), and verify full regression, `node --check`, `mutation-guard`, and `code-review` (`REQ-089`).
- Covers: REQ-089 / AC-089-1, AC-089-2
- Files: `scripts/mcp_server/app.py`, `scripts/mcp_server/admin_ui.py`, `scripts/collab_worker.py`, `agents/collab_tech_admin.md`, `agents/collab_admin.md`, `agents/collab_translator.md`, `skills/collab-translate-book/SKILL.md`, `README.md`, `plugin.json`, `.github/workflows/ci-cd.yml`, `tests/test_mcp_feature_requests_and_validation.py`, `tests/test_collab_config.py`, `tests/test_collab_worker_mcp.py`, `tests/test_mcp_admin_console_rework.py`, `tests/test_mcp_agent_live_presence.py`, `tests/test_mcp_bug_triage_and_hardening.py`, `tests/test_mcp_public_corpus_gate.py`, `tests/test_mcp_reader_threads_and_invite_lockdown.py`, `tests/test_mcp_reviewer_queue_and_matter.py`, `tests/test_mcp_tech_admin_bug_workflow.py`, `tests/test_mcp_trusted_intake_and_import.py`, `tests/test_mcp_v480_hardening.py`, `tests/test_mcp_workflow_v2.py`
- Dependencies: Stage 2
- Blocked by: None
- Work: Write failing RED end-to-end tests for REST, MCP, Admin UI (`node --check`), CLI, and `v4.9.0`; implement `app.py`, `admin_ui.py`, `collab_worker.py`, docs, and fixture updates; run full `pytest`, `node --check`, `mutation-guard`, and `code-review`.
- Completion evidence: Verified in [Run 1](./verification.md#run-1--2026-11-29) (`390 passed`, `node --check` exit `0`, `code-review` `Approved` with `0` P0/P1).

## Gate 2: traceability and readiness

| Requirement | AC | ADR or rationale | Design | Stage | Planned verification | Status / reason |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-087 | AC-087-1 | [ADR-046](./decisions.md#adr-046-dedicated-feature_requests-table--deterministic-leaf-intake-validator) | [Interfaces](./design.md#interfaces-and-flow) | [Stage 1](#stage-1-leaf-intake-validator--store-migrations), [Stage 2](#stage-2-service-layer-validation-quarantine-order--admin-only-feature-triage) | [AC-087-1](./verification.md#ac-087-1-req-087) | PASS |
| REQ-087 | AC-087-2 | [ADR-046](./decisions.md#adr-046-dedicated-feature_requests-table--deterministic-leaf-intake-validator) | [Boundaries](./design.md#boundaries-and-recovery) | [Stage 1](#stage-1-leaf-intake-validator--store-migrations), [Stage 2](#stage-2-service-layer-validation-quarantine-order--admin-only-feature-triage) | [AC-087-2](./verification.md#ac-087-2-req-087) | PASS |
| REQ-088 | AC-088-1 | [ADR-046](./decisions.md#adr-046-dedicated-feature_requests-table--deterministic-leaf-intake-validator) | [Interfaces](./design.md#interfaces-and-flow) | [Stage 1](#stage-1-leaf-intake-validator--store-migrations), [Stage 2](#stage-2-service-layer-validation-quarantine-order--admin-only-feature-triage) | [AC-088-1](./verification.md#ac-088-1-req-088) | PASS |
| REQ-088 | AC-088-2 | [ADR-046](./decisions.md#adr-046-dedicated-feature_requests-table--deterministic-leaf-intake-validator) | [Boundaries](./design.md#boundaries-and-recovery) | [Stage 2](#stage-2-service-layer-validation-quarantine-order--admin-only-feature-triage) | [AC-088-2](./verification.md#ac-088-2-req-088) | PASS |
| REQ-089 | AC-089-1 | [ADR-046](./decisions.md#adr-046-dedicated-feature_requests-table--deterministic-leaf-intake-validator) | [Components](./design.md#components) | [Stage 3](#stage-3-mcprestcli-surface-admin-ui-features-docs-v490--quality-gates) | [AC-089-1](./verification.md#ac-089-1-req-089) | PASS |
| REQ-089 | AC-089-2 | [ADR-046](./decisions.md#adr-046-dedicated-feature_requests-table--deterministic-leaf-intake-validator) | [Boundaries](./design.md#boundaries-and-recovery) | [Stage 3](#stage-3-mcprestcli-surface-admin-ui-features-docs-v490--quality-gates) | [AC-089-2](./verification.md#ac-089-2-req-089) | PASS |

- Backward scope check: PASS — Every task and component maps directly to `REQ-087..REQ-089`.
- Reference and catalog consistency: PASS — `INDEX.md`, `spec.md`, `decisions.md`, `design.md`, `tasks.md`, and `verification.md` agree on IDs and anchors.
