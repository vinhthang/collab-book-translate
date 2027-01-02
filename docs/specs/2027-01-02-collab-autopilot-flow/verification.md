# Verification: Collab Books Autopilot Flow

Governing specification: [spec.md](./spec.md)

## Planned checks

### AC-103-1 (REQ-103)

- Method: `uv run pytest tests/test_autopilot_flow.py -k intake`:
  - propose a `CC0-1.0` book with three `#` headings;
  - propose an `all-rights-reserved` book;
  - spy on `approve_book_intake`.
- Expected outcome:
  - `201`, with both books `active` and `auto`;
  - `ch01` is `open` and the rest are `locked_seed`;
  - the non-open book has `public_corpus=False` and its files under private storage only;
  - zero approval calls (INV-1).
- Execution: [Run 1](#run-1--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-103-2 (REQ-103)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "intake and (injection or chunk or empty)"`:
  - submit an injection payload;
  - submit a 30,000-character source with no headings;
  - submit an empty source.
- Expected outcome:
  - the injection payload is stored `flagged_security` with zero chapters;
  - the headingless source yields three `Part N` chapters, each `<= 12000` characters, with no paragraph split;
  - the empty source returns `422` with no book row.
- Execution: [Run 1](#run-1--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-104-1 (REQ-104)

- Method: `uv run pytest tests/test_autopilot_flow.py -k drive_to_published`: call `autopilot.run_iteration` three times on a three-chapter `active` book, with a `FakeReviewServerClient` returning `PASS` and a git repo fixture.
- Expected outcome:
  - chapters are accepted in order `ch01`, `ch02`, `ch03`;
  - the book is `published`, and a private book is `completed`;
  - zero `ADMIN` calls (INV-5).
- Execution: [Run 1](#run-1--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-104-2 (REQ-104)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "skip or duplicate or disabled"`:
  - a claimed chapter and an `evaluating` chapter;
  - two `run_iteration` threads racing;
  - `AUTOPILOT_ENABLED=false`.
- Expected outcome:
  - skipped chapters get zero `translate_chapter` calls;
  - exactly one submission per chapter (INV-3);
  - the disabled flag makes zero calls.
- Execution: [Run 1](#run-1--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-105-1 (REQ-105)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "accept_any_mode or revise_until_pass"`:
  - `PASS` on a `peer` book and on a `manual` book;
  - a round script `BLOCK`×4 then `PASS`;
  - capture the `translate_chapter` briefs.
- Expected outcome:
  - both books accept directly, with zero `pending_review` or `pending_admin_approval` rows;
  - the chapter ends `accepted` at `round_number=5`;
  - the round-2 brief contains the round-1 finding text.
- Execution: [Run 2](#run-2--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-105-2 (REQ-105)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "no_escalation or agent_pass"`:
  - 10 `BLOCK` rounds;
  - an agent `PASS` submission.
- Expected outcome:
  - after 10 rounds the chapter is still `open` with zero `escalated_to_admin` rows, and the 11th attempt is scheduled (INV-1);
  - the agent `PASS` is accepted.
- Execution: [Run 2](#run-2--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-106-1 (REQ-106)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "timeout_backoff or finalize_retry or alive_evaluating"`:
  - `translate_chapter` raises `httpx.ReadTimeout` twice and then succeeds, with an injected clock;
  - `sync_accepted_chapter` fails once;
  - an `evaluating` row with a live worker, with the clock at `+3600 s`.
- Expected outcome:
  - backoffs of `60` and `120 s`; final `accepted` with `round_number=1` (INV-2);
  - the finalize retry accepts with zero `ADMIN` calls, and the DB is never `accepted` before the push (INV-4);
  - the live `evaluating` row stays `evaluating`.
- Execution: [Run 1](#run-1--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-106-2 (REQ-106)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "backoff_cap or orphan_requeue or block_counts"`:
  - 8 consecutive operational failures;
  - a new service instance over a store holding an orphaned `evaluating` row;
  - a `BLOCK` round.
- Expected outcome:
  - backoff `<= 1800 s` from the 6th failure onward;
  - the orphan is requeued with `round_number` unchanged;
  - `BLOCK` increments the round.
- Execution: [Run 1](#run-1--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-107-1 (REQ-107)

- Method: `uv run pytest tests/test_autopilot_flow.py -k migrate_mixed_store`: seed a `pending_approval` book, a `peer` book with a `PASS` `pending_review` submission, and an `escalated_to_admin` submission; run `migrate_to_autopilot` once, capturing logs.
- Expected outcome:
  - the first book is `active` with chapters;
  - the `PASS` chapter is `accepted`;
  - the escalated submission is `superseded` and its chapter `open`;
  - one log line per change.
- Execution: [Run 3](#run-3--2027-01-02), [Run 6](#run-6--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-107-2 (REQ-107)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "migrate_idempotent or migrate_exclusions or migrate_disabled"`.
- Expected outcome:
  - the second run changes zero rows (INV-6);
  - `flagged_security` and `rejected` books are unchanged;
  - the disabled flag skips the migration.
- Execution: [Run 3](#run-3--2027-01-02), [Run 6](#run-6--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-108-1 (REQ-108)

- Method: `uv run pytest tests/test_autopilot_flow.py -k stall_alerts`, with last activity at `now-1801` and `now-14401`.
- Expected outcome:
  - exactly one `warning` at `1801 s` and one `critical` at `14401 s`, each naming the book and chapter;
  - attempt counts are present;
  - the state rows are byte-identical before and after.
- Execution: [Run 4](#run-4--2027-01-02), [Run 7](#run-7--2027-01-02)

### AC-108-2 (REQ-108)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "stall_boundary or all_accepted or public_scope"`.
- Expected outcome:
  - no alert at exactly `1800 s`;
  - none for an all-accepted book;
  - public scope omits private books and handles.
- Execution: [Run 4](#run-4--2027-01-02), [Run 7](#run-7--2027-01-02)

## Execution evidence

### Run 1 — 2027-01-02

- Scope: Tasks 1–2 (REQ-104 loop, REQ-106 no countdown failures, REQ-103 auto intake) plus the legacy-test review.
- Command: `uv run pytest tests/test_autopilot_flow.py` — exit 0, `17 passed`.
- Command: `uv run pytest -q tests/test_*.py` in 4 shards — exit 0 for each, `125 + 63 + 105 + 161 = 454 passed`, 0 failed.
- Legacy tests encoding the retired gated intake:
  - Deleted, because they only exercised a retired gate: `test_mcp_seed_review_and_presplit.py::test_ac_050_seed_to_review_queue_peer_review_and_admin_merge` (held seed + peer/admin merge); `test_mcp_workflow_v2.py::test_ac_053_approved_pending_parse_to_agent_admin_parse_and_ch01_seed` (`approved_pending_parse` queue); `test_mcp_agent_admin_legal_book_approval.py::test_service_agent_admin_legal_verification_boundaries` and `::test_e2e_agent_admin_legal_approval_mcp_rest_ui_cli_and_v4100` (agent_admin legal approval of `pending_approval` books).
  - Rewritten to REQ-103/REQ-105 semantics (proposal `active` at once, PASS `accepted`): `test_ac_047_*`, `test_req_075_*`, the three `test_mcp_bug_a902a139_*` tests (a third chapter keeps the book unfinished), `test_req_064_*`, both `test_ac_051_presplit_*` tests (empty source is `422`), `test_req_061_*`, `test_req_063_*`, `test_ac_052_*`, `test_ac_054_full_queries_neighbor_context_and_submission_visibility` (was `test_ac_054_and_055_*`; peer CHANGES_REQUESTED/APPROVE steps removed), and `test_review_client_engine_overrides_and_background_submission`.
  - `test_ac_042_intake_seed_starved_fallback_git_sync_and_release_compile` now drives the whole flow through `autopilot.run_iteration`: proposal `active`, a failed translation retries, then `ch01` and `ch02` pass review and the book is `published` with EPUB/PDF/DOCX compiled, with no admin call.
- Exit code: `0` for every command above.
- Result: AC-103-1 `PASS`, AC-103-2 `PASS`, AC-104-1 `PASS`, AC-104-2 `PASS`, AC-106-1 `PASS`, AC-106-2 `PASS` — autopilot loop, auto intake and no-countdown retries, with the legacy tests rewritten.

### Run 2 — 2027-01-02

- Scope: Task 3 (REQ-105 automatic acceptance and uncapped revision; INV-1 unreviewed imports).
- Command: `uv run pytest tests/test_autopilot_flow.py` — exit 0, `23 passed` (covers AC-105-1 `accept_any_mode`, `revise_until_pass`; AC-105-2 `no_escalation`, `agent_pass`, `unreviewed_import`).
- Command: `uv run pytest -q tests/test_*.py` in 4 shards — exit 0 for each, `125 + 69 + 105 + 161 = 460 passed`, 0 failed.
- Existing tests changed to REQ-105 semantics: `test_ac_041_2_exhausted_workstream_is_replaced_and_revision_continues` (was `..._escalates_and_blocks_further_rounds`); `test_ac_048_manual_mode_no_longer_holds_pass_and_override_semantics` (manual hold, reject and re-approve steps removed; escalated override kept); the mixed-finding case in `test_operational_specialist_timeout_preserves_round_and_resets_workstream`; `test_ac_058_2_and_3_*` (PASS accepted; orphan check moved to a second book); three `test_mcp_v480_hardening.py` acceptance tests, which now install their failing sync/release stubs before `submit_translation`, because PASS accepts there. Before this change those three would have reached the real GitHub release API (401) once PASS was accepted; no run log now mentions `api.github.com`.
- Exit code: `0` for every command above.
- Result: AC-105-1 `PASS`, AC-105-2 `PASS` — PASS is accepted in every mode; 10 BLOCKs never escalate; imports are reviewed.

### Run 3 — 2027-01-02

- Scope: Task 4 (REQ-107 remedy migration; INV-6).
- Command: `uv run pytest tests/test_autopilot_flow.py -k 107` — exit 0, `5 passed` (`migrate_mixed_store`, `migrate_idempotent`, `migrate_exclusions`, `migrate_disabled[False]`, `migrate_disabled[True]`).
- Command: `uv run pytest -q tests/test_*.py` in 4 shards — exit 0 for each, `125 + 74 + 105 + 161 = 465 passed`, 0 failed.
- Exit code: `0` for every command above.
- Result: AC-107-1 `PASS`, AC-107-2 `PASS` — mixed-store migration, idempotence, exclusions, disabled flag.

### Run 4 — 2027-01-02

- Scope: Task 5 (REQ-108 stall warnings and `/admin` rendering).
- Command: `uv run pytest tests/test_autopilot_flow.py -k 108` — exit 0, `8 passed` (`stall_alerts[1801-warning]`, `stall_alerts[14401-critical]`, `stall_alerts_read_only_through_service`, `stall_alerts_rendered_on_admin_overview`, `stall_boundary_at_exactly_1800_seconds`, `recent_progress_on_the_book_keeps_queued_chapters_quiet`, `all_accepted_book_has_no_alert`, `public_scope_omits_private_books_and_handles`).
- Command: `uv run pytest -q tests/test_*.py` in 4 shards — exit 0 for each, `125 + 82 + 105 + 161 = 473 passed`, 0 failed.
- Exit code: `0` for every command above.
- Result: AC-108-1 `PASS`, AC-108-2 `PASS` — stall warning/critical thresholds, boundaries, public redaction, /admin rendering.

### Run 5 — 2027-01-02

- Scope: Task 6 pre-release (autopilot docs in `README.md`, `skills/collab-translate-book/SKILL.md`, `MCP_SERVER_INSTRUCTIONS`; image tag `v0.15.0` in `.github/workflows/ci-cd.yml` ×4, `Dockerfile`, and three test assertions).
- Command: `uv run pytest -q tests/test_*.py` in 4 shards — exit 0 for each, `125 + 82 + 105 + 161 = 473 passed`, 0 failed.
- Command: `node --check` on `admin_ui._ADMIN_JS` (the CI step) — exit 0.
- Not yet run: CI on the pull request, the `v0.15.0` image publish, and live verification on `arm10` (Task 6 remains open).
- Exit code: `0` for every command above.
- Result: `PASS` — full suite and admin JS syntax after the docs and the v0.15.0 bump; live checks recorded under Real-world observations.

### Run 6 — 2027-01-02

- Scope: defect found in the live `v0.15.0` rollout (AC-107-1 "each change is logged"). The migration ran (`little-red-riding-hood` went from `peer` to `auto`, and the autopilot logged `accepted: ['little-red-riding-hood/ch01']`), but no `autopilot migration:` lines appeared. Cause: `main()` called `create_app`, which runs the migration, before `uvicorn.run` installed logging, so INFO records were dropped.
- RED: `test_ac_107_1_main_configures_logging_before_startup_migration` failed with `{'info_enabled': False, 'has_handler': False}`.
- Fix: `scripts/mcp_server/app.py::main` calls `logging.basicConfig(level=INFO)` before `create_app`.
- Command: `uv run pytest -q tests/test_*.py` in 4 shards — exit 0 for each, `125 + 83 + 105 + 161 = 474 passed`, 0 failed.
- Exit code: `0` for every command above.
- Result: AC-107-1 `PASS` — startup logging is configured before the migration runs (defect found live on v0.15.0).

### Run 7 — 2027-01-02

- Checked: REQ-103..REQ-108 / every AC, on the final tree including the `v0.15.1` bump (branch `fix/startup-migration-logging`).
- Command: `uv run pytest -q tests/test_autopilot_flow.py` (exit code: `0`) — `37 passed`.
- Command: `uv run pytest -q tests/test_*.py` in 4 shards (exit code: `0` each) — `125 + 83 + 105 + 161 = 474 passed`, 0 failed.
- Result: AC-103-1 `PASS`, AC-103-2 `PASS`, AC-104-1 `PASS`, AC-104-2 `PASS`, AC-105-1 `PASS`, AC-105-2 `PASS`, AC-106-1 `PASS`, AC-106-2 `PASS`, AC-107-1 `PASS`, AC-107-2 `PASS`, AC-108-1 `PASS`, AC-108-2 `PASS` — supersedes the per-task runs for staleness.

## Real-world observations

### 2027-01-02 — `arm10`, `collab-mcp:v0.15.0` (PR #37, oci#367)

- Rollout: deployment `apps/collab-mcp` image `ghcr.io/vinhthang/collab-mcp:v0.15.0`, pod `Running`.
- Remedy (REQ-107): after startup every book reports `approval_mode="auto"`. `little-red-riding-hood`, previously `peer` with `ch01` open and no reviewer, was accepted by the autopilot (`Autopilot iteration: {'accepted': ['little-red-riding-hood/ch01'], ...}`). Its release `little-red-riding-hood-v1.0` was published at 03:41:20Z. The per-row `autopilot migration:` lines were missing from the log: this is the defect fixed in Run 6 and shipped as `v0.15.1`. Because the migration is idempotent, those rows will not log again.
- New book (REQ-103, REQ-104): `aesop-two-fables` (two public-domain Aesop fables, Townsend translation) was submitted once at 03:44:05Z through `POST /api/v1/books/propose`. It returned `active`/`auto` with `ch01` `open` and `ch02` `locked_seed`. The autopilot then did the rest: `ch01` was accepted by 03:45:42Z, `ch02` by 03:46:42Z, and the book was `published`, with release `aesop-two-fables-v1.0` created at 03:46:39Z. There was no admin call after the submission.
- Owner confirmation for `Verified`: not yet given.
