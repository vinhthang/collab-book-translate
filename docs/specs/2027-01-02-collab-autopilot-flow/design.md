# Design: Collab Books Autopilot Flow

Sources: [spec.md](./spec.md), [decisions.md](./decisions.md)

## Components

| Requirement / AC | Path and symbol | Responsibility / change |
| --- | --- | --- |
| REQ-104 / AC-104-1, AC-104-2; REQ-106 / AC-106-1, AC-106-2 | `scripts/mcp_server/autopilot.py` (new) | `AutopilotState` (in-flight chapter set, per-chapter consecutive-failure count and `next_attempt_at`), `select_chapters(service, state, now)`, `run_iteration(service, state)`, `start_autopilot_thread(service, cfg)`. |
| REQ-104 / AC-104-2; REQ-106 / AC-106-1 | `scripts/mcp_server/config.py` | `autopilot_enabled` (`AUTOPILOT_ENABLED`, default `true`), `autopilot_interval_seconds` (`60`, min `5`), `autopilot_max_parallel` (`1`, range `1..4`), `autopilot_chunk_chars` (`12000`). |
| REQ-103 / AC-103-1, AC-103-2 | `scripts/mcp_server/service.py::submit_book_proposal`, `scripts/mcp_server/service.py::_paragraph_chunks` (new) | Run intake inline: prepare files, upsert chapters, set `active` and `auto`, choose public or private storage; fall back to paragraph chunking when extraction yields zero chapters. |
| REQ-105 / AC-105-1, AC-105-2 | `scripts/mcp_server/service.py::submit_translation` (`_persist_round_outcome`) | On `PASS`, accept whatever the `approval_mode`; on `BLOCK`, record `remediation_required`, keep the chapter `open`, and never produce `escalated_to_admin`. |
| REQ-106 / AC-106-1, AC-106-2 | `scripts/mcp_server/service.py::_sweep_stale_evaluating`, `scripts/mcp_server/service.py::autopilot_translate_chapter` (new), `scripts/mcp_server/service.py::retry_pending_finalize` (new) | Remove the age-based failure; requeue only orphaned `evaluating` rows (no live worker id) at startup; retry finalize on `PASS` rows whose git sync failed. |
| REQ-107 / AC-107-1, AC-107-2 | `scripts/mcp_server/service.py::migrate_to_autopilot` (new), `scripts/mcp_server/app.py::create_app` | Idempotent startup migration, called before the autopilot thread starts. |
| REQ-108 / AC-108-1, AC-108-2 | `scripts/mcp_server/flow_health.py::compute_flow_health`, `scripts/mcp_server/service.py::get_flow_health` | Add per-chapter stage, attempts and last activity; age-based `warning`/`critical` alerts. |
| REQ-103..REQ-108 | `tests/test_autopilot_flow.py` (new) | Tests written RED first, using `FakeReviewServerClient` and the git repo fixture from `tests/test_mcp_service_and_app.py`. |

## Interfaces and flow

1. **Intake (REQ-103).** `submit_book_proposal` runs the injection check. If the proposal is flagged, it is stored as `flagged_security` and intake stops. Otherwise the service:
   - calls `prepare_book_files(public_corpus=is_public_corpus_book(...))`;
   - splits into `Part N` chunks via `_paragraph_chunks` if extraction returned nothing;
   - upserts the chapters (`ch01` `open`, the rest `locked_seed`);
   - calls `set_book_status("active")` and sets `approval_mode="auto"`;
   - returns `201`.
2. **Autopilot iteration (REQ-104).**
   - `select_chapters` returns `open` chapters of `active` books with no unexpired claim, no `evaluating` submission, no entry in `state.in_flight`, and `now >= next_attempt_at`, ordered by book `created_at`, then `ch01`, then `chapter_num`, up to `max_parallel - len(in_flight)`.
   - For each chapter, the service claims it as handle `autopilot`, then calls `translate_chapter` with a brief that includes the latest `remediation_required` submission's `open_findings`.
   - An unreviewed import (`pending_review` with no `workstream_id`, written by `import_chapter_translations`) does not block selection. Instead of translating, the autopilot sends that import's own `translation_xml` to review under its original author; `PASS` accepts it and `BLOCK` turns it into `remediation_required`, after which the autopilot translates the chapter itself.
   - It then calls `submit_translation` under an `ADMIN`-tier `AuthContext` with `handle="autopilot"`, in the foreground within the worker thread.
3. **Outcome (REQ-105, REQ-106).**
   - `PASS` → `_finalize_accepted_chapter`, which unlocks `locked_seed` chapters when `ch01` is accepted and publishes or completes the book when every chapter is accepted.
   - `BLOCK` → `remediation_required`, the chapter stays `open`, and the failure count resets. `round_number` counts every review round of the submission (previous + 1), whatever the review-server workstream reports. When the workstream reports `ESCALATED_TO_HUMAN` (its own round cap), `workstream_id` is cleared so the next attempt opens a fresh workstream; new workstreams use `maxRounds=10`, the review-server maximum.
   - The resubmission `max_rounds` exhaustion check (`409`) is removed, so an agent can keep revising its own submission.
   - Operational exception → the failure count rises, `next_attempt_at = now + min(1800, 60 × 2^(n-1))`, and no DB status changes.
4. **Finalize retry (REQ-106).** Each iteration also calls `retry_pending_finalize`, which finds `pending_admin_approval` rows whose last `rounds_history` verdict is `PASS`, then re-runs `_finalize_accepted_chapter`, subject to the same backoff.
5. **Startup (REQ-106, REQ-107).** `migrate_to_autopilot` leaves an unreviewed import alone (it has no review verdict yet, and the autopilot reviews it, INV-1) and skips rows already marked for the finalize retry. A `PASS` row whose finalize fails is handed to that retry (`pending_admin_approval` with the sync-failure marker), so a second run still changes zero rows.
   Order: the `CollabMcpService` constructor requeues orphaned `evaluating` submissions (status set back to `remediation_required`, labelled operational, round unchanged); `create_app` then runs `migrate_to_autopilot` and `start_autopilot_thread`, both only when `autopilot_enabled`.

### Invariants

- INV-1: With autopilot enabled, no book, chapter or submission enters `pending_approval`, `approved_pending_parse`, `pending_review`, `escalated_to_admin`, or `pending_admin_approval` with a non-`PASS` verdict. `flagged_security` is the only hold state. The one transient exception is an unreviewed import, which the next autopilot iteration sends to review.
- INV-2: An operational failure never increments `round_number` and never changes a chapter's status.
- INV-3: At most one autopilot attempt is in flight per chapter, and the autopilot never translates a chapter holding an unexpired agent claim.
- INV-4: A chapter is `accepted` in the DB only after `sync_accepted_chapter` succeeds (REQ-084).
- INV-5: A book becomes `published` (public) or `completed` (private) exactly when its last chapter is accepted.
- INV-6: `migrate_to_autopilot` is idempotent: a second run changes zero rows.

### State × Event → NextState, Effect (chapter)

| State | Event | NextState | Effect |
| --- | --- | --- | --- |
| `locked_seed` | `ch01` accepted | `open` | `opened_at = now` |
| `open` | autopilot selects it | `open` (in flight) | claim `autopilot`; add to `in_flight` |
| `open` (in flight) | review `PASS`, sync ok | `accepted` | submission `accepted`; drafts superseded; book may publish |
| `open` (in flight) | review `PASS`, sync fails | `open` | submission `pending_admin_approval` (PASS); finalize retry after backoff |
| `open` (in flight) | review `BLOCK` | `open` | submission `remediation_required`, round +1; findings kept for the next brief |
| `open` (in flight) | operational error or timeout | `open` | failures +1; `next_attempt_at` set; round unchanged |
| `open` | agent claims it | `open` (claimed) | autopilot skips it until the claim expires |
| `open` (in flight) | duplicate selection (second loop) | `open` | skipped: already in `in_flight` / claimed |
| `open` (in flight) | process crash | `open` | after restart, the orphaned `evaluating` row is requeued; round unchanged |
| `accepted` | any autopilot event | `accepted` | none (not selectable) |

## Boundaries and recovery

- `translate_chapter` and the review call keep a transport timeout (`480 s`) only to detect a hung connection. Its expiry is an operational failure (retry), never a verdict.
- Backoff state lives in memory. After a restart every chapter is immediately eligible, which is safe because INV-3 holds through the DB claim.
- An `ADMIN` may still call `approve_override`, `reject` or `trigger_starved_fallback`. These paths stay, and the autopilot treats their results as ordinary state.
- The public flow-health scope keeps REQ-093 redaction.
- Stall activity (REQ-108) is measured per book: an open chapter's last activity is the latest of any `opened_at`, chapter `updated_at` or submission `updated_at` in its book. Chapters queued behind a chapter that is moving therefore raise no alert; a book that waits behind another book does. `compute_flow_health` takes `chapters_by_slug`, `autopilot` (in-memory `attempts`, `in_flight`, `next_attempt`, plus `evaluating`/pending submission summaries) and `now`, and returns `autopilot.books` with per-chapter `stage`, `attempts` and `last_activity`; attempt counts reset on restart. `scripts/mcp_server/admin_ui.py` labels `autopilot_stalled` alerts `STALLED` (server and client renderers) and renders the per-chapter table.

## Dependencies and unresolved design work

- review-server `/api/v1/translate` and `TRANSLATION_REVIEW` (deployed `v1.0.2`).
- Owner confirmation of the non-open-license assumption (spec `Assumptions`); with the current design such books are translated privately.
