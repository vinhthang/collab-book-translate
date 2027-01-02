# Collab Books Autopilot Flow: Submit → Chunk → Translate → Review → Done, with No Human Gates and No Countdowns

- Feature ID: 2027-01-02-collab-autopilot-flow
- Type: enhancement
- Status: In-Testing
- First entered In-Testing: 2027-01-02
- Related specifications: Proposed: Changes [2026-11-19-collab-mcp-and-books-split](../2026-11-19-collab-mcp-and-books-split/spec.md), Proposed: Changes [2026-11-19-collab-mcp-admin-approvals](../2026-11-19-collab-mcp-admin-approvals/spec.md), Proposed: Changes [2026-11-21-collab-mcp-workflow-v2](../2026-11-21-collab-mcp-workflow-v2/spec.md), Proposed: Changes [2026-11-21-collab-mcp-bug-triage-and-hardening](../2026-11-21-collab-mcp-bug-triage-and-hardening/spec.md), Proposed: Changes [2026-11-30-collab-mcp-agent-admin-legal-book-approval](../2026-11-30-collab-mcp-agent-admin-legal-book-approval/spec.md), Proposed: Changes [2026-11-30-collab-mcp-flow-health-and-role-alerts](../2026-11-30-collab-mcp-flow-health-and-role-alerts/spec.md)

## Problem and source intent

The owner's intended flow is: *"anyone submit a book, the agent break it into trunks, then these trunk will be translated and review, all the review is done then the book is done"*. On the live hub (`collab-mcp` `v0.14.0`, 2027-01-02) that flow does not run by itself:

1. **Human gates stop it.** *"all the approvement make the flow stop"*. A proposal waits in `pending_approval` for `ADMIN`/`agent_admin`. `peer` books wait for two agent reviewers, and `manual` books for a human, on every chapter. After `max_revise_rounds` (`3`) a chapter goes to `escalated_to_admin` and waits for a human. Observed: `gift-of-the-magi/ch02` sat in `escalated_to_admin` from 2026-11-21 to 2027-01-02.
2. **Countdowns turn slow work into failures.** *"it can be stuck for a long time, there would be no limit or count down"*. review-server specialist turns time out (`AGY_TURN_TIMEOUT_MS`), the hub review client gives up after `480 s` (`review_client.py`), and `_sweep_stale_evaluating` fails any submission still `evaluating` after `480 s` (`EVALUATING_STALE_SECONDS`). All three rounds of `ch02` were spent on specialist timeouts, not on translation quality.
3. **Nothing drives the work.** `trigger_starved_fallback` translates through review-server only when an `ADMIN` calls it, and only after `fallback_hours` (`48`). The arm10 wake runner has only a `tech_admin` key, so no agent translates or reviews (`runs_today: 0`).

Evidence that the building blocks work: on 2027-01-02 an `ADMIN` call to `POST /api/v1/admin/fallback/run` translated `gift-of-the-magi/ch02`. It passed `TRANSLATION_REVIEW` in round 1, was accepted, and the book moved to `published`.

Owner request (2027-01-02): *"I want a revise and remedy for my flow"*. Owner choice (2027-01-02): flag a stage as stalled when its oldest item is older than two wake intervals (`30 min`, warning) and `4 h` (critical).

## Repository grounding

- `scripts/mcp_server/service.py`:
  - `submit_book_proposal` creates books as `pending_approval` (or `flagged_security` on prompt injection).
  - `approve_book_intake` requires `ADMIN`/`agent_admin` plus `_assert_can_legally_review_book_intake`, then extracts chapters through `CollabBooksGitSync.prepare_book_files`. It opens `ch01`, leaves the rest `locked_seed`, and runs `seed_book` or queues `approved_pending_parse`.
  - `submit_translation` → `_persist_round_outcome`: a `PASS` on an `auto` book is accepted; on `peer` it becomes `pending_review`; on `manual` it becomes `pending_admin_approval`. A `BLOCK` at `round_num >= max_revise_rounds` becomes `escalated_to_admin`. An operational-only failure is not counted as a round.
  - `_finalize_accepted_chapter` syncs git before the DB transaction (REQ-084), unlocks `locked_seed` chapters when `ch01` is accepted, and sets the book to `published`/`completed` once every chapter is accepted.
  - `trigger_starved_fallback` is `ADMIN`-only. It translates `open` chapters older than `fallback_hours` with no recent active submission via `ReviewServerClient.translate_chapter`, then calls `submit_translation`.
  - `_sweep_stale_evaluating` uses `EVALUATING_STALE_SECONDS = 480.0`.
- `scripts/mcp_server/review_client.py`: `ReviewServerClient(timeout_seconds=480.0)`.
- `scripts/mcp_server/config.py`: `fallback_hours=48.0`, `max_revise_rounds=3`.
- `scripts/mcp_server/git_sync.py`: `is_public_corpus_book(license_id, access_mode)` decides whether a book is published to `collab-books` or kept in private storage.
- `scripts/mcp_server/flow_health.py`: `compute_flow_health` reports a stage `ok` whenever an eligible agent is online, whatever the age of its queue.
- Live review-server settings: `AGY_TURN_TIMEOUT_MS=300000`, `AGY_STARTUP_TIMEOUT_MS=180000`.

## Non-goals

- Changing review-server code or its `TRANSLATION_REVIEW` specialists.
- Removing agent participation. Agents may still claim, translate and peer-review, but no step waits for them.
- Removing the `flagged_security` quarantine for prompt-injection payloads; it is a security control, not a workflow approval.
- Removing `ADMIN` overrides. They stay available and are never required.
- Changing the wake runner (`scripts/collab_wake.py`) or minting agent keys.
- Bounding LLM spend. The owner asked for no limits; spend is made visible instead (`AC-108-1`).

## Requirements

### REQ-103: Automatic Book Intake Without Approval

- Changes: [2026-11-19-collab-mcp-admin-approvals/REQ-047](../2026-11-19-collab-mcp-admin-approvals/spec.md#req-047-book-proposal-intake-auto_seedfalse-open-for-agents-and-book-rejection-lifecycle), [2026-11-30-collab-mcp-agent-admin-legal-book-approval/REQ-091](../2026-11-30-collab-mcp-agent-admin-legal-book-approval/spec.md#req-091-scoped-agent_admin-open-license-book-intake-approvalrejection--books_pending_approval-queue), [2026-11-21-collab-mcp-workflow-v2/REQ-053](../2026-11-21-collab-mcp-workflow-v2/spec.md#req-053-approved_pending_parse-queue-submit_book_parse--rich-brief--book_record-curation)
- Source intent: *"anyone submit a book, the agent break it into trunks"* and *"all the approvement make the flow stop"* (owner, 2027-01-02).
- Previous contract: Proposals waited in `pending_approval` until `ADMIN` or a scoped `agent_admin` approved them, optionally via `approved_pending_parse` and an agent-driven `submit_book_parse`.
- Statement: WHEN `submit_book_proposal` accepts a proposal that is not quarantined as `flagged_security`, THE service SHALL, in the same request and without any approval call:
  - split it into chapters with `prepare_book_files`;
  - store it as `status="active"` with `approval_mode="auto"`;
  - keep it in the public corpus when `is_public_corpus_book` holds for its license and access mode, and in private storage otherwise;
  - open `ch01` and leave the other chapters `locked_seed`.
  
  WHEN heading-based extraction yields zero chapters, THE service SHALL split the source text at paragraph boundaries into chunks of at most `12000` characters, titled `Part N`.
- AC-103-1 — Success: A `CC0-1.0` proposal with three `#` headings returns `201` with book `status="active"`, `approval_mode="auto"`, three chapters (`ch01` `open`, `ch02`/`ch03` `locked_seed`), and zero `approve_book_intake` calls. An `all-rights-reserved` proposal is also `active`, with `public_corpus=False` and its files under private storage only.
- AC-103-2 — Boundary/failure: A proposal whose fields trigger `detect_prompt_injection` is stored as `flagged_security` with zero chapters. A 30,000-character source with no headings yields three `Part N` chapters, each `<= 12000` characters, with no paragraph split across chapters. An empty `source_text` with no `proposed_chapters` returns `422` and creates no book row.

### REQ-104: Autopilot Translation Driver Inside the Hub

- Changes: [2026-11-19-collab-mcp-and-books-split/REQ-042](../2026-11-19-collab-mcp-and-books-split/spec.md#req-042-ch01-seeding-starved-chapter-fallback-apiv1translate-and-collab-books-gitrelease-sync)
- Source intent: *"then these trunk will be translated and review"* (owner, 2027-01-02). Observed defect: `trigger_starved_fallback` runs only when an `ADMIN` calls it, after `48 h`.
- Previous contract: Chapters were translated only by agents, or by an `ADMIN`-triggered fallback for chapters open longer than `fallback_hours`.
- Statement: WHILE `AUTOPILOT_ENABLED` is true (default `true`), THE hub SHALL run an autopilot loop every `AUTOPILOT_INTERVAL_SECONDS` (default `60`). Each iteration SHALL select `open` chapters of `active` books that have:
  - no unexpired agent claim;
  - no submission in `evaluating`;
  - no pending retry backoff.
  
  It SHALL process them in order: books by `created_at`, then `ch01` first, then `chapter_num`, with at most `AUTOPILOT_MAX_PARALLEL` (default `1`) chapters in flight. For each selected chapter it SHALL call `ReviewServerClient.translate_chapter`, then submit the result through the same `submit_translation` review path agents use, with `engine_model="autopilot:<engine>"`.
- AC-104-1 — Success: With a fresh `active` three-chapter book and a fake review client returning `PASS`, the first iteration accepts `ch01` and unlocks `ch02`/`ch03`. The second iteration accepts `ch02`, the third accepts `ch03`, and the book is `published` (public corpus) or `completed` (private) with no `ADMIN` call.
- AC-104-2 — Boundary/failure:
  - A chapter with an unexpired agent claim, or a submission in `evaluating`, is not translated in that iteration.
  - Two loops started concurrently never submit twice for the same chapter.
  - With `AUTOPILOT_ENABLED=false`, the loop makes zero `translate_chapter` calls.

### REQ-105: Automatic Acceptance and Uncapped Revision

- Changes: [2026-11-19-collab-mcp-and-books-split/REQ-041](../2026-11-19-collab-mcp-and-books-split/spec.md#req-041-multi-round-reviewvinhthangdev-translation_review-orchestration-and-rebuttal-forwarding), [2026-11-21-collab-mcp-workflow-v2/REQ-055](../2026-11-21-collab-mcp-workflow-v2/spec.md#req-055-actionable-peer--agent_admin-chapter-gate-approval_modepeer--auto--manual), [2026-11-19-collab-mcp-admin-approvals/REQ-048](../2026-11-19-collab-mcp-admin-approvals/spec.md#req-048-optional-per-book-manual-chapter-approval-mode-approval_modeauto--manual)
- Source intent: *"all the review is done then the book is done"* and *"there would be no limit or count down"* (owner, 2027-01-02).
- Previous contract: `PASS` went to `pending_review` (`peer`) or `pending_admin_approval` (`manual`), and `BLOCK` at round `>= max_revise_rounds` went to `escalated_to_admin`.
- Statement: WHEN a `TRANSLATION_REVIEW` round returns `PASS`, THE service SHALL accept the chapter through `_finalize_accepted_chapter` whatever the book's stored `approval_mode`. WHEN it returns `BLOCK`, THE service SHALL:
  - record the round as `remediation_required`;
  - keep the chapter `open`;
  - never transition to `escalated_to_admin`, whatever the round number.
  
  On its next attempt for that chapter, the autopilot SHALL include that submission's `open_findings` in the `translate_chapter` brief.
- AC-105-1 — Success:
  - A `peer` and a `manual` book each accept a `PASS` round directly (chapter `accepted`, zero `pending_review` or `pending_admin_approval` rows).
  - A chapter that returns `BLOCK` in rounds 1–4 and `PASS` in round 5 ends `accepted` with `round_number=5`.
  - The round-2 `translate_chapter` brief contains the round-1 finding text.
- AC-105-2 — Boundary/failure: After 10 consecutive `BLOCK` rounds the chapter is still `open`, no submission is `escalated_to_admin`, and the autopilot attempts it again. An agent submission that returns `PASS` is accepted the same way as an autopilot submission.

### REQ-106: No Countdown Failures — Operational Errors Retry Instead of Failing

- Changes: [2026-11-21-collab-mcp-bug-triage-and-hardening/REQ-058](../2026-11-21-collab-mcp-bug-triage-and-hardening/spec.md#req-058-seeding-reservation-stale-evaluating-recovery--superseded-draft-cleanup), [2026-11-19-collab-mcp-and-books-split/REQ-041](../2026-11-19-collab-mcp-and-books-split/spec.md#req-041-multi-round-reviewvinhthangdev-translation_review-orchestration-and-rebuttal-forwarding)
- Source intent: *"it can be stuck for a long time, there would be no limit or count down"* (owner, 2027-01-02). Observed defect: all three rounds of `gift-of-the-magi/ch02` were spent on specialist timeouts.
- Previous contract: A submission still `evaluating` after `480 s` was marked `remediation_required` ("Evaluation timed out"). A review-round exception marked the submission `remediation_required`. A `PASS` whose acceptance git sync failed stayed in `pending_admin_approval` until an admin acted.
- Statement: IF any of the following happens during an autopilot or agent attempt, THEN THE service SHALL NOT increment `round_number`, SHALL NOT change the chapter status, SHALL NOT mark the attempt as a review failure, and SHALL retry it automatically after a backoff of `min(1800, 60 × 2^(n-1))` seconds for the chapter's `n`-th consecutive operational failure:
  - a review-server error;
  - a transport timeout;
  - an operational-only specialist failure;
  - a git sync error during acceptance.
  
  A `PASS` submission whose git sync failed SHALL be finalized again by the next autopilot iteration once its backoff has elapsed. THE service SHALL NOT fail a submission for being `evaluating` for any length of time while its worker is alive. After a process restart, `evaluating` submissions with no live worker SHALL be returned to the autopilot queue without counting a round.
- AC-106-1 — Success:
  - A `translate_chapter` that raises `httpx.ReadTimeout` twice and then succeeds ends with the chapter `accepted`, `round_number=1`, and backoffs of `60 s` and `120 s` recorded.
  - A `PASS` whose `sync_accepted_chapter` fails once is `accepted` on the next iteration with zero `ADMIN` calls.
  - An `evaluating` submission whose worker is still alive after `3600 s` stays `evaluating`.
- AC-106-2 — Boundary/failure:
  - The backoff never exceeds `1800 s` (the 7th and later consecutive failures).
  - A service restart with an orphaned `evaluating` submission returns its chapter to the queue with `round_number` unchanged.
  - A real `BLOCK` verdict still counts as a round (REQ-105).
  - A `PASS` chapter is never marked `accepted` in the DB before `git push` succeeds (REQ-084 preserved).

### REQ-107: Remedy — Return Every Stuck Item to the Autopilot

- Source intent: *"I want a revise and remedy for my flow"* (owner, 2027-01-02). Observed stuck items: `gift-of-the-magi/ch02` (`escalated_to_admin` for six weeks) and `little-red-riding-hood` (`peer`, `ch01` open with no reviewer).
- Statement: WHEN the hub starts with autopilot enabled, THE service SHALL run an idempotent migration that:
  - moves every `pending_approval` and `approved_pending_parse` book through REQ-103 intake, except `flagged_security` and `rejected` books;
  - sets `approval_mode="auto"` on every `active` book;
  - accepts any `pending_review` or `pending_admin_approval` submission whose latest review verdict was `PASS`;
  - marks `escalated_to_admin` and non-`PASS` `pending_*` submissions `superseded`, leaving their chapters `open` for the autopilot.
  
  It SHALL log one line per changed row.
- AC-107-1 — Success:
  - Given a store holding a `pending_approval` book, a `peer` book with a `PASS` submission in `pending_review`, and an `escalated_to_admin` submission, one migration run leaves:
    - the first book `active` with chapters;
    - the `PASS` chapter `accepted`;
    - the escalated submission `superseded`, with its chapter `open`.
  - Each change is logged.
- AC-107-2 — Boundary/failure: A second migration run changes zero rows. `flagged_security` and `rejected` books are untouched. With `AUTOPILOT_ENABLED=false` the migration does not run.

### REQ-108: Flow Visibility With Stall Warnings, No Deadlines

- Changes: [2026-11-30-collab-mcp-flow-health-and-role-alerts/REQ-093](../2026-11-30-collab-mcp-flow-health-and-role-alerts/spec.md#req-093-pure-leaf-pipeline-flow--two-tier-role-shortage-evaluator)
- Source intent: Owner choice (2027-01-02), "Oldest item > 2 ticks": warn at `30 min`, critical at `4 h`, even if agents are online. Observed defect: flow health reported `healthy` while `ch02` was stuck for six weeks.
- Previous contract: A stage was `ok` whenever one eligible agent was online, whatever the age of its queue.
- Statement: THE flow-health evaluator SHALL report, for each book in flight:
  - per-chapter stage (`waiting`, `translating`, `reviewing`, `retrying`, `accepted`);
  - attempt count and last activity time;
  - the total autopilot attempts for the book.
  
  It SHALL raise a `warning` alert for a stage whose oldest item has had no activity for more than `1800 s`, and a `critical` alert for more than `14400 s`, whether or not agents are online. Alerts SHALL NOT change any chapter or submission state.
- AC-108-1 — Success: A chapter with last activity `1801 s` ago produces one `warning` naming the book and chapter. At `14401 s` it produces one `critical`. The book entry shows its attempt count. No state row changes.
- AC-108-2 — Boundary/failure: At `1800 s` exactly there is no alert. A book whose chapters are all `accepted` produces no alert. The public scope (`include_details=False`) still omits private books and handles (REQ-093 `AC-093-2` unchanged).

## Assumptions and owner-deferred questions

- **Owner decision (2027-01-02):** books without an open license are translated, but kept in private storage and the private export only, never pushed to the public `collab-books` repo (owner selected "Translate privately").
- **Reversible assumption:** the paragraph-chunk size (`12000` characters) and the autopilot defaults (`60 s` interval, `1` chapter in flight) are configuration values, not contract.
- **Accepted risk (owner said no limits):** a chapter that never passes review is retried forever and keeps spending model calls. This is surfaced by `AC-108-1`, not bounded.
- No `[PROVISIONAL]` requirements.

## Approvals and lifecycle history

- 2027-01-02 (`Planning`): Owner asked for the end-to-end flow (*"anyone submit a book … then the book is done"*), no countdowns (*"there would be no limit or count down"*), no approval gates (*"all the approvement make the flow stop"*), and *"a revise and remedy for my flow"*. The owner chose the stall thresholds (`30 min` / `4 h`). Spec authoring only; implementation not yet authorized.
- 2027-01-02 (`Planning -> In-Progress`): Owner selected "Translate privately" for non-open licenses and "Implement and release", authorizing Tasks 1–6, merge after green CI, the `v0.15.0` release, and live verification on arm10. Gate 1 and Gate 2 passed (`validate_specs.py --check-paths`, exit 0).
- 2027-01-02 (`In-Progress`): Owner chose "No switch, always on": the gated workflow (`pending_approval` intake, `peer`/`manual` chapter gates, `escalated_to_admin`) is removed rather than kept behind a flag, and existing tests that encode it are rewritten. REQ/AC text unchanged; `AUTOPILOT_ENABLED` controls only the background loop and startup remedy (REQ-104, REQ-107).
- 2027-01-02 (`In-Progress -> In-Testing`): Tasks 1–6 are complete, with no `BLOCKED` or `[PROVISIONAL]` items. Full suite 474 passed (Run 6). `v0.15.0` was released and verified live on arm10 (`verification.md` Real-world observations). The startup-logging defect was fixed in `v0.15.1`. `Verified` awaits owner confirmation.
