# Tasks: Collab Books Autopilot Flow

Sources: [spec.md](./spec.md), [design.md](./design.md)

**Specification only. Implementation needs the owner's authorization.**

## Task 1: Autopilot driver and no-countdown retries

- [x] Complete the work and its applicable checks.
- Covers: REQ-104 / AC-104-1, AC-104-2; REQ-106 / AC-106-1, AC-106-2; INV-2, INV-3, INV-4
- Files: `scripts/mcp_server/autopilot.py` (new), `scripts/mcp_server/config.py`, `scripts/mcp_server/service.py`, `scripts/mcp_server/app.py`, `tests/test_autopilot_flow.py` (new)
- Dependencies: None
- Blocked by: None
- Work:
  - Write failing tests first:
    - three-chapter book driven to `published` by iterations alone;
    - claim and `evaluating` skips;
    - concurrent-loop duplicate guard;
    - disabled flag;
    - `ReadTimeout` ×2 backoff of `60`/`120 s` with the round unchanged;
    - finalize retry after a git sync failure;
    - alive `evaluating` kept past `3600 s`;
    - orphan requeue after restart;
    - backoff cap `1800 s`.
  - Then add the config fields, `autopilot.py`, `autopilot_translate_chapter`, `retry_pending_finalize`, the orphan-only `_sweep_stale_evaluating`, and lifespan startup.
- Completion evidence: RED observed 2027-01-02: 12 new tests in `tests/test_autopilot_flow.py` failed (10 on the `NotImplementedError` skeleton; `test_ac_106_1_live_evaluating_is_never_timed_out` failed with `'remediation_required' == 'evaluating'` from the 480 s sweep). GREEN: `uv run pytest tests/test_autopilot_flow.py` gives `12 passed`. Legacy tests updated for REQ-106: `test_ac_096_3_server_literal_conformance` (the retired `"Evaluation timed out ("` literal must now be absent) and `test_ac_058_2_and_3_stale_evaluating_recovery_and_distinct_409_wording` (a slow `evaluating` row persists; only a restart requeues it). Full-suite run: see the verification run recorded at package completion.

## Task 2: Automatic intake and chunking

- [x] Complete the work and its applicable checks.
- Covers: REQ-103 / AC-103-1, AC-103-2; INV-1
- Files: `scripts/mcp_server/service.py`, `tests/test_autopilot_flow.py` (new)
- Dependencies: Task 1
- Blocked by: None
- Work:
  - Write failing tests first:
    - `CC0-1.0` three-heading proposal is `active` immediately;
    - non-open license goes to private storage;
    - injection is held as `flagged_security`;
    - 30,000-character headingless source becomes three `Part N` chunks;
    - empty source returns `422`.
  - Then run intake inside `submit_book_proposal` and add `_paragraph_chunks`.
  - Update existing tests that assert `pending_approval` after a proposal.
- Completion evidence: RED observed 2027-01-02: `test_ac_103_1_open_license_proposal_is_active_immediately` failed with `'pending_approval' == 'active'`; `test_ac_103_1_non_open_license_is_active_and_private` failed with `Disallowed license 'all-rights-reserved'`; `test_ac_103_2_empty_source_is_rejected_without_a_book` failed with `400 == 422`; `test_ac_103_2_headingless_source_is_chunked_at_paragraphs` failed with a single chapter. `test_ac_103_2_injection_is_quarantined_with_no_chapters` passed before the change, because quarantine is unchanged. GREEN: `uv run pytest tests/test_autopilot_flow.py` gives `17 passed`. The extractor returns one large chapter for headingless text, so chunking triggers when the source has no Markdown heading line. Legacy tests encoding the retired intake are removed or adapted in the test-review pass (Task 3).

## Task 3: Automatic acceptance and uncapped revision

- [x] Complete the work and its applicable checks.
- Covers: REQ-105 / AC-105-1, AC-105-2; INV-1, INV-5
- Files: `scripts/mcp_server/service.py`, `scripts/mcp_server/autopilot.py` (new), `tests/test_autopilot_flow.py` (new)
- Dependencies: Task 2
- Blocked by: None
- Work:
  - Write failing tests first:
    - `peer` and `manual` `PASS` rounds accepted directly;
    - `BLOCK` ×4 then `PASS` ends `accepted` at round 5;
    - the round-2 brief contains the round-1 findings;
    - 10 `BLOCK` rounds never produce `escalated_to_admin`;
    - an agent `PASS` is accepted;
    - an unreviewed import is reviewed by the autopilot rather than blocking its chapter (INV-1).
  - Then change `_persist_round_outcome`, the workstream round cap, the resubmission exhaustion check, `autopilot._select_chapters`, and `autopilot_translate_chapter`.
  - Update existing tests that assert `escalated_to_admin`, `pending_review`, or manual `pending_admin_approval` after `PASS`.
- Completion evidence: RED observed 2027-01-02 in `tests/test_autopilot_flow.py`: `test_ac_105_1_accept_any_mode[peer]` gave `'pending_review' == 'accepted'` and `[manual]` gave `'pending_admin_approval' == 'accepted'`; `test_ac_105_1_revise_until_pass` accepted at `round_number=1` instead of 5 (round 3 escalated and a new submission started); `test_ac_105_2_no_escalation_after_ten_blocks` found 3 `escalated_to_admin` rows; `test_ac_105_2_unreviewed_import_is_reviewed_not_stuck` stayed `pending_review`. `test_ac_105_2_agent_pass_is_accepted_like_autopilot` passed before the change (auto mode already accepted an agent PASS). GREEN: `uv run pytest tests/test_autopilot_flow.py` gives `23 passed`; full suite `460 passed` (Run 2).

## Task 4: Remedy migration

- [x] Complete the work and its applicable checks.
- Covers: REQ-107 / AC-107-1, AC-107-2; INV-6
- Files: `scripts/mcp_server/service.py`, `scripts/mcp_server/app.py`, `tests/test_autopilot_flow.py` (new)
- Dependencies: Task 3
- Blocked by: None
- Work:
  - Write failing tests first:
    - a mixed store (pending book, `peer` book with a `PASS` `pending_review`, an escalated submission) is migrated in one run, with each change logged;
    - a second run changes zero rows;
    - `flagged_security` and `rejected` books are untouched;
    - the disabled flag skips the migration.
  - Then implement `migrate_to_autopilot` and call it at startup.
- Completion evidence: RED observed 2027-01-02 against a `migrate_to_autopilot` stub returning 0 (first run failed on the missing method, then a stub was added so RED was on behavior): `test_ac_107_1_migrate_mixed_store` gave `'pending_approval' == 'active'`; `test_ac_107_2_migrate_idempotent` gave `0 > 0`; `test_ac_107_2_migrate_disabled[True]` gave `'pending_approval' == 'active'`. `migrate_exclusions` and `migrate_disabled[False]` passed against the stub, as boundary checks do. GREEN: `uv run pytest tests/test_autopilot_flow.py -k 107` gives `5 passed`; full suite `465 passed` (Run 3).

## Task 5: Flow visibility with stall warnings

- [x] Complete the work and its applicable checks.
- Covers: REQ-108 / AC-108-1, AC-108-2
- Files: `scripts/mcp_server/flow_health.py`, `scripts/mcp_server/service.py`, `scripts/mcp_server/admin_ui.py`, `tests/test_autopilot_flow.py` (new)
- Dependencies: Task 4
- Blocked by: None
- Work:
  - Write failing tests first:
    - `1800 s` gives no alert;
    - `1801 s` gives a `warning`;
    - `14401 s` gives a `critical`;
    - all-accepted books give no alert;
    - attempt counts are present;
    - public scope stays redacted.
  - Then extend `compute_flow_health` and the `/admin` overview rendering.
- Completion evidence: RED observed 2027-01-02 after adding the new `compute_flow_health` keyword parameters as an inert skeleton (the first run failed on the unknown keyword): `test_ac_108_1_stall_alerts[1801-warning]` and `[14401-critical]` gave `[] == [severity]`; `test_ac_108_1_stall_alerts_read_only_through_service` gave `[] == ['warning']`; `test_ac_108_2_public_scope_omits_private_books_and_handles` gave `[] == ['river-book']`; `test_ac_108_1_stall_alerts_rendered_on_admin_overview` found no `STALLED` badge (the alert was labelled `PAUSED · OFFLINE` with a role-count line). The 1800 s, all-accepted and in-book-progress boundaries passed against the skeleton. GREEN: `uv run pytest tests/test_autopilot_flow.py` gives `36 passed`; full suite `473 passed` (Run 4).

## Task 6: Docs, release, and live remedy run

- [x] Complete the work and its applicable checks.
- Covers: REQ-103 / AC-103-1; REQ-104 / AC-104-1; REQ-107 / AC-107-1
- Files: `README.md`, `skills/collab-translate-book/SKILL.md`, `scripts/mcp_server/app.py`, `.github/workflows/ci-cd.yml`, `Dockerfile`, `tests/test_mcp_agent_admin_legal_book_approval.py`, `tests/test_mcp_feature_requests_and_validation.py`, `tests/test_mcp_flow_health_and_alerts.py`, `tests/test_mcp_v480_hardening.py`, `docs/specs/INDEX.md`
- Dependencies: Task 5
- Blocked by: None
- Work:
  - Document the autopilot flow in `README.md`, `SKILL.md` and `MCP_SERVER_INSTRUCTIONS`.
  - Bump the image tag to `v0.15.0`.
  - After merge and rollout, record:
    - the live migration log (`little-red-riding-hood` moved to `auto`, its chapter accepted by the autopilot);
    - one new public-domain book going from submission to `published` with no admin call.
- Completion evidence: The docs and the `v0.15.0` bump passed CI on PR #37 (2/2 checks, head `0f8f8f3`). The image was published by run `53243070495` (`test` and `build-arm64` both success) and rolled out via oci#367. Live results are in `verification.md` Real-world observations: `little-red-riding-hood` was remedied and published, and `aesop-two-fables` went from submission to `published` in 2.5 min with no admin call. Defect: the migration's log lines were missing live. RED/GREEN for the fix is in Run 6; it ships as `v0.15.1`.

## Gate 2: traceability and readiness

| Requirement | AC | ADR or rationale | Design | Task | Planned verification | Status / reason |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-103 | AC-103-1 | [Rationale](./decisions.md#architectural-rationale) | [Interfaces](./design.md#interfaces-and-flow) | [Task 2](#task-2-automatic-intake-and-chunking), [Task 6](#task-6-docs-release-and-live-remedy-run) | [AC-103-1](./verification.md#ac-103-1-req-103) | PASS — inline intake and public or private storage mapped |
| REQ-103 | AC-103-2 | [Rationale](./decisions.md#architectural-rationale) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-automatic-intake-and-chunking) | [AC-103-2](./verification.md#ac-103-2-req-103) | PASS — quarantine, chunking, and `422` mapped |
| REQ-104 | AC-104-1 | [ADR-051](./decisions.md#adr-051-autopilot-loop-inside-the-hub-process) | [Interfaces](./design.md#interfaces-and-flow) | [Task 1](#task-1-autopilot-driver-and-no-countdown-retries), [Task 6](#task-6-docs-release-and-live-remedy-run) | [AC-104-1](./verification.md#ac-104-1-req-104) | PASS — iteration-driven publish mapped |
| REQ-104 | AC-104-2 | [ADR-051](./decisions.md#adr-051-autopilot-loop-inside-the-hub-process) | [State table](./design.md#state--event--nextstate-effect-chapter) | [Task 1](#task-1-autopilot-driver-and-no-countdown-retries) | [AC-104-2](./verification.md#ac-104-2-req-104) | PASS — claim, duplicate, and disabled guards mapped |
| REQ-105 | AC-105-1 | [ADR-052](./decisions.md#adr-052-uncapped-revision-with-operational-retries-instead-of-escalation) | [Interfaces](./design.md#interfaces-and-flow) | [Task 3](#task-3-automatic-acceptance-and-uncapped-revision) | [AC-105-1](./verification.md#ac-105-1-req-105) | PASS — direct accept and findings-fed revision mapped |
| REQ-105 | AC-105-2 | [ADR-052](./decisions.md#adr-052-uncapped-revision-with-operational-retries-instead-of-escalation) | [State table](./design.md#state--event--nextstate-effect-chapter) | [Task 3](#task-3-automatic-acceptance-and-uncapped-revision) | [AC-105-2](./verification.md#ac-105-2-req-105) | PASS — no escalation after 10 rounds mapped |
| REQ-106 | AC-106-1 | [ADR-051](./decisions.md#adr-051-autopilot-loop-inside-the-hub-process), [ADR-052](./decisions.md#adr-052-uncapped-revision-with-operational-retries-instead-of-escalation) | [Interfaces](./design.md#interfaces-and-flow) | [Task 1](#task-1-autopilot-driver-and-no-countdown-retries) | [AC-106-1](./verification.md#ac-106-1-req-106) | PASS — backoff, finalize retry, and alive evaluating mapped |
| REQ-106 | AC-106-2 | [ADR-052](./decisions.md#adr-052-uncapped-revision-with-operational-retries-instead-of-escalation) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 1](#task-1-autopilot-driver-and-no-countdown-retries) | [AC-106-2](./verification.md#ac-106-2-req-106) | PASS — cap, orphan requeue, and git-first acceptance mapped |
| REQ-107 | AC-107-1 | [Rationale](./decisions.md#architectural-rationale) | [Interfaces](./design.md#interfaces-and-flow) | [Task 4](#task-4-remedy-migration), [Task 6](#task-6-docs-release-and-live-remedy-run) | [AC-107-1](./verification.md#ac-107-1-req-107) | PASS — mixed-store migration mapped |
| REQ-107 | AC-107-2 | [Rationale](./decisions.md#architectural-rationale) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 4](#task-4-remedy-migration) | [AC-107-2](./verification.md#ac-107-2-req-107) | PASS — idempotence and exclusions mapped |
| REQ-108 | AC-108-1 | [Rationale](./decisions.md#architectural-rationale) | [Components](./design.md#components) | [Task 5](#task-5-flow-visibility-with-stall-warnings) | [AC-108-1](./verification.md#ac-108-1-req-108) | PASS — age alerts and attempt counts mapped |
| REQ-108 | AC-108-2 | [Rationale](./decisions.md#architectural-rationale) | [Components](./design.md#components) | [Task 5](#task-5-flow-visibility-with-stall-warnings) | [AC-108-2](./verification.md#ac-108-2-req-108) | PASS — exact-boundary and redaction mapped |

- Backward scope check: PASS — Tasks 1–6 touch only the hub (`scripts/mcp_server/*`), its tests, docs, and release files, and each serves REQ-103..REQ-108. review-server and `collab_wake.py` are untouched.
- Reference and catalog consistency: PASS — REQ, ADR, INV, task, and verification links resolve, and `docs/specs/INDEX.md` lists REQ-103..REQ-108 and ADR-051..ADR-052.
