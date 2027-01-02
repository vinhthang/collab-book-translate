# Decisions: Collab Books Autopilot Flow

Governing specification: [spec.md](./spec.md)

## Architectural rationale

- Governs: REQ-103, REQ-107, REQ-108

REQ-103 keeps the existing intake pipeline: `submit_book_proposal` → `prepare_book_files` → `upsert_chapter` with `ch01` open first. It only removes the wait between proposal and approval. The license check that `agent_admin` performed by hand becomes `is_public_corpus_book` (`git_sync.py`), which already decides public vs private storage. Non-open books go to private storage, so no legal sign-off is needed before work starts.

REQ-107 is a one-time, idempotent data migration in the style of the existing startup sweeps (`supersede_all_accepted_chapter_drafts`, `_sweep_stale_evaluating`).

REQ-108 extends `compute_flow_health` with item age. The owner fixed the thresholds (`1800 s` / `14400 s`), so no alternative design was needed.

## ADR-051: Autopilot Loop Inside the Hub Process

- Governs: REQ-104, REQ-106
- State: Proposed
- Context and constraints:
  - Translation and review already work server-side: `ReviewServerClient.translate_chapter` plus `submit_translation`, proven by `gift-of-the-magi/ch02` on 2027-01-02.
  - Today the only trigger is an `ADMIN` HTTP call.
  - The hub runs as a single replica (`collab-mcp` Deployment in `apps`). It already owns background threads (`seed-{slug}` workers, background review workers) and the in-process `_active_seeds` registry needed to tell a live worker from an orphaned one.
- Viable options:
  1. **Daemon thread in the hub.** Started in the app lifespan, it calls a service method each interval and tracks in-flight chapters in memory.
  2. **Kubernetes CronJob.** Calls `POST /api/v1/admin/fallback/run` with the admin token every minute.
  3. **The arm10 wake runner.** `collab_wake.py` would call the fallback endpoint on its timer.
- Decision: Option 1.
  - It has no extra credentials or moving parts.
  - It can see in-process worker liveness, which REQ-106 needs in order to never fail a slow `evaluating` submission.
  - It runs wherever the hub runs.
- Costs and risks:
  - It couples translation throughput to the hub pod.
  - A pod restart drops in-flight work; REQ-106 requeues it without counting a round.
  - Running more than one replica would double-drive chapters. Mitigated by the per-chapter in-flight set and a DB claim (`claim_chapter` by `autopilot`) taken before translating.
- Rejected alternatives:
  - Option 2 adds a token-bearing CronJob, and cannot see worker liveness or backoff state.
  - Option 3 ties the core flow to a personal machine and a 4–15 minute timer.
- Inversion bound: Option 2 wins once the hub runs more than one replica and a DB-backed claim is not enough to prevent double translation, or once a single autopilot iteration routinely exceeds `AUTOPILOT_INTERVAL_SECONDS × 10`.
- Affected components:
  - `scripts/mcp_server/autopilot.py` (new);
  - `scripts/mcp_server/service.py`, `scripts/mcp_server/app.py`, `scripts/mcp_server/config.py`.

## ADR-052: Uncapped Revision With Operational Retries Instead of Escalation

- Governs: REQ-105, REQ-106
- State: Proposed
- Context and constraints:
  - The owner asked for no human gates and *"no limit or count down"*.
  - Rounds today escalate to a human at `max_revise_rounds = 3`, and operational failures were counted as rounds before the `op_failure_only` guard.
  - review-server has no cost ceiling per chapter.
- Viable options:
  1. **Uncapped.** `BLOCK` keeps the chapter `open` and feeds findings into the next translation. Operational failures back off exponentially up to `1800 s` and never count as rounds.
  2. **Capped with automatic accept-with-notes.** After `N` rounds, accept the best-scoring round and record its open findings. This has no human gate, but it is a limit.
  3. **Keep escalation to a human** after `N` rounds.
- Decision: Option 1, per the owner's instruction.
- Costs and risks:
  - A chapter whose source defeats the reviewers loops forever and spends model calls.
  - Mitigated by exponential backoff on operational errors only (a `BLOCK` retries on the next interval), and by attempt counts and stall alerts (REQ-108) that make a looping chapter visible.
- Rejected alternatives:
  - Option 2 reintroduces a limit the owner rejected.
  - Option 3 is the gate that stalled `ch02` for six weeks.
- Inversion bound: Option 2 wins if any single chapter exceeds `20` review rounds, or if monthly review-server spend exceeds the owner's budget. Both are observable via the REQ-108 attempt counts.
- Affected components: `scripts/mcp_server/service.py::_persist_round_outcome`, `scripts/mcp_server/autopilot.py` (new), `scripts/mcp_server/review_client.py`.

## Gate 1: normative review

| Check | Status | Evidence / required correction |
| --- | --- | --- |
| Codebase grounding | PASS | Verified on `main` `31bec41`: `service.py` `submit_book_proposal`, `approve_book_intake`, `_persist_round_outcome`, `_finalize_accepted_chapter`, `trigger_starved_fallback`, `_sweep_stale_evaluating` (`EVALUATING_STALE_SECONDS`); `review_client.py` (`480.0`); `config.py` (`fallback_hours`, `max_revise_rounds`); `git_sync.py::is_public_corpus_book`; `flow_health.py::compute_flow_health`. Live evidence from 2027-01-02: `ch02` escalated since 2026-11-21; the manual fallback published `gift-of-the-magi`. |
| Attributable intent and explicit scope | PASS | Four verbatim owner quotes and the owner's threshold choice, all dated 2027-01-02. `Non-goals` exclude review-server changes, wake runner changes, removal of `flagged_security`, and spend caps. |
| Observable requirements and meaningful acceptance criteria | PASS | Each of REQ-103..REQ-108 has a success AC and a boundary AC with concrete inputs, statuses, counts and times (`12000` characters, `60`/`120`/`1800 s` backoff, `1800`/`14400 s` alerts). |
| Assumptions and owner-deferred questions are explicit | PASS | Non-open-license handling is flagged as a reversible assumption needing confirmation; uncapped spend is recorded as an accepted risk; zero `[PROVISIONAL]` items. |
| Architectural rationale respects requirements | PASS | ADR-051 (driver placement) and ADR-052 (revision policy) compare three options each and give inversion bounds; the rationale covers REQ-103, REQ-107 and REQ-108. |
| IDs, references, and revision route are consistent | PASS | Linked delta (Case 3) against the In-Testing parents REQ-041, REQ-042, REQ-047, REQ-048, REQ-053, REQ-055, REQ-058, REQ-091 and REQ-093. Mints REQ-103..REQ-108 above the repo maximum REQ-102, and ADR-051..ADR-052 above ADR-050. Parent `- Current contract:` lines are deferred until this package reaches In-Testing. |
