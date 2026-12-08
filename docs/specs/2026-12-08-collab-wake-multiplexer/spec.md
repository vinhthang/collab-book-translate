# Collab Books Zero-LLM 15-Minute Wake Multiplexer & Per-Role Idle Dispatcher (`v4.12.0`)

- Feature ID: 2026-12-08-collab-wake-multiplexer
- Type: enhancement
- Status: Planning
- First entered In-Testing: Never
- Related specifications: Builds on [2026-11-18-collab-worker-multi-agent](../2026-11-18-collab-worker-multi-agent/spec.md), [2026-11-27-collab-mcp-tech-admin-bug-workflow](../2026-11-27-collab-mcp-tech-admin-bug-workflow/spec.md), [2026-11-27-collab-mcp-agent-live-presence-and-readability](../2026-11-27-collab-mcp-agent-live-presence-and-readability/spec.md)

## Problem and source intent

Observed state on `collab-book-translate` (`v4.11.0`):
1. **Always-on hub, manual workers**: `collab.vinhthang.dev/mcp` persists task queues, flow health, and agent presence (`REQ-079`), while `collab_admin`, `collab_translator`, `collab_reviewer`, and `collab_tech_admin` remain asleep until manually invoked.
2. **CLI claim gap**: `scripts/mcp_server/app.py` exposes `POST /api/v1/books/{slug}/chapters/{chapter_id}/claim`, whereas `scripts/collab_worker.py` implements `claim-bug` without `claim-chapter`, preventing zero-LLM HTTP pre-claiming of open chapters.
3. **Broad `list_tasks` buckets and `agent_admin` `ch01` blind spot**: `CollabMcpService.list_tasks` returns `accepted` and `remediation_required` rows inside `peer_review_candidates`, foreign-claimed chapters (`claimed=True`) inside `open_chapters`, `accepted`/`in_progress` bugs inside `open_bug_reports`, and omits `revisions_needed` when queried with `role="agent_admin"`.

Source intent (2026-12-08):
- When a new actionable task exists on `collab-mcp`, wake the matching **idle** role agent within a `15-minute` (`900s`) zero-LLM HTTP polling window without blocking idle roles behind a busy role, burning idle LLM tokens, re-waking endlessly on stalled `rc=0` tasks, or requiring server changes or inbound NAT tunnels.

## Repository grounding

- `scripts/collab_worker.py` (`run_mcp_command`): implements `heartbeat`, `list-tasks`, `claim-bug`, `triage-bug`, `get-chapter`, `submit-translation`, `get-submission`, `submit-review`; lacks `claim-chapter`.
- `scripts/mcp_server/app.py`: exposes `POST /api/v1/books/{slug}/chapters/{chapter_id}/claim` and `GET /api/v1/tasks`.
- `scripts/mcp_server/service.py` (`list_tasks`): returns `caller` (`tier`, `handle`, `agent_role`), `books_pending_approval` (`slug`, open-license intake proposals eligible for `agent_admin` verification), `books_pending_parse` (`slug`), `books_pending_seed` (`slug`), `open_chapters` (`book_slug`, `chapter_id`, `claimed`), `revisions_needed` (`submission_id`, `status`, `round_number`, `updated_at`), `peer_review_candidates` (`submission_id`, `status`, `round_number`, `updated_at`), `open_bug_reports` (`id`, `status`, `updated_at`), and `accepted_bug_reports` (`id`, `status`, `claimed_by`, `pr_url`, `updated_at`).
- `scripts/mcp_server/presence.py`: `ONLINE_WINDOW_SECONDS = 300`, `IDLE_WINDOW_SECONDS = 1800`; `resolve_auth` touches `last_seen_at` on authenticated `/api/v1/tasks` requests.

## Non-goals

- **No LLM-level cron polling**: Never spawn an LLM session merely to check `list_tasks`.
- **No server schema/endpoint changes or inbound NAT webhooks**: Operates strictly over outbound HTTPS against `collab-mcp` `v4.11.0`.
- **No cross-role credential exposure**: A spawned role runner MUST NOT inherit environment variables containing other roles' `AGENT_KEY`s.

## Requirements

### REQ-096: `claim-chapter` CLI Parity, Complete New-Task Detection, & Fingerprint Watermarking

- Source intent: Detect every genuinely new actionable task across all 4 roles (including open-license `books_pending_approval` and `agent_admin` `ch01` seed remediations), pre-claim atomically over HTTP, and prevent infinite `rc=0` re-wakes on unchanged tasks.
- Statement: `scripts/collab_worker.py` SHALL add subcommand `claim-chapter` calling `POST /api/v1/books/{book_slug}/chapters/{chapter}/claim`. WHEN `scripts/collab_wake.py` runs a poll pass, THE dispatcher SHALL check configured `(role, agent_key)` slots in drain-first order (`tech_admin` -> `agent_admin` -> `reviewer` -> `translator`) via `GET /api/v1/tasks` (passing `role="all"` for `agent_admin` and `role=<slot.role>` otherwise) and extract actionable candidates with deterministic version fingerprints:
  1. `tech_admin` (`accepted_bug_reports`): `status == "accepted"` OR (`status == "in_progress"` AND `claimed_by == f"agent:{caller.handle}"` AND `pr_url == ""`), `item_key = f"bug:{id}"`, `fingerprint = f"{item_key}:{status}:{updated_at}"`, pre-claimed via `claim-bug`.
  2. `agent_admin` (`role="all"`): `books_pending_approval` (`approve_intake:{slug}`), then `books_pending_parse` (`parse:{slug}`), then `books_pending_seed` (`seed:{slug}`), then `revisions_needed` (`admin_revise:{submission_id}:{round_number}:{updated_at}`), then `open_bug_reports` where `status == "open"` (`triage:{id}:{updated_at}`), then `peer_review_candidates` where `status == "pending_admin_approval"` (`admin_review:{submission_id}:{round_number}:{updated_at}`).
  3. `reviewer` (`peer_review_candidates`): strictly `status == "pending_review"` (ignoring `accepted` and `remediation_required`), `item_key = f"review:{submission_id}"`, `fingerprint = f"{item_key}:{status}:{round_number}:{updated_at}"`.
  4. `translator`: `revisions_needed` where `status == "remediation_required"` (`revise:{submission_id}`, `fingerprint = f"revise:{submission_id}:{round_number}:{updated_at}"`) ahead of `open_chapters` where `claimed is False` (`translate:{book_slug}:{chapter_id}`, pre-claimed via `claim-chapter`).
  WHILE a candidate's `fingerprint` matches `state.handled[item_key]`, THE dispatcher SHALL treat it as already handled and skip it. IF `claim-bug` or `claim-chapter` returns HTTP `409`, THEN THE dispatcher SHALL skip to the next candidate without spawning a subprocess.
- AC-096-1 — Success: Empty queues, `peer_review_candidates` with `status == "accepted"`, `open_chapters` with `claimed == True`, and candidates matching `state.handled[item_key]` spawn zero subprocesses; `agent_admin` detects `books_pending_approval` and `revisions_needed` on its own `ch01` seed via `role="all"`; `translator` prioritizes `revisions_needed` ahead of `open_chapters` and pre-claims `open_chapters` via REST `claim-chapter`.
- AC-096-2 — Boundary/failure: HTTP `409` on `claim-chapter` or `claim-bug` falls through cleanly to the next candidate with zero failure penalty; unconfigured role keys are skipped without HTTP errors.

### REQ-097: Per-Role Non-Blocking Locks, Bounded Parallelism, Budget Cap, & Stalled/Poison Quarantine

- Source intent: Allow an idle role agent to wake even while another role is busy, while preventing overlapping runs of the same role, stalled `rc=0` loops, and runaway daily token spend.
- Statement: BEFORE polling or spawning for `<role>`, THE dispatcher SHALL attempt non-blocking `fcntl.flock(LOCK_EX | LOCK_NB)` on `<state_dir>/wake.<role>.lock` (`0700` `<state_dir>`) AND acquire one free concurrency slot lock `<state_dir>/slot.{0..K-1}.lock` (`K = max_parallel_roles`, default `2`, `1..4`). IF `<role>`'s lock is already held, THEN THE dispatcher SHALL skip only `<role>` and continue checking remaining idle roles; IF all `K` concurrency slots are held, THEN THE dispatcher SHALL exit `0`. THE dispatcher SHALL update `<state_dir>/state.json` (`0600`, protected by brief `<state_dir>/state.lock`, storing zero raw `AGENT_KEY` substrings) with `day` (`YYYY-MM-DD`), `runs_today`, `handled[item_key] = fingerprint`, and `failures[item_key]` (`count`, `quarantined_until`, `reason`). WHILE `runs_today >= max_runs_per_day` (default `40`), THE dispatcher SHALL exit `0` without spawning. AFTER a `rc == 0` run, THE dispatcher SHALL re-query `list-tasks` for `<role>`: IF the target `item_key` is still actionable with the **identical** `fingerprint` (no server state transition occurred), THEN THE dispatcher SHALL record a stalled failure (`reason="no_state_transition"`) instead of marking `handled`. IF `failures[item_key].count >= max_item_fails` (default `2`), THEN THE dispatcher SHALL quarantine `item_key` for `quarantine_ttl_seconds` (default `21600`).
- AC-097-1 — Success: Holding `wake.translator.lock` does NOT block an idle `reviewer` or `tech_admin` from acquiring `wake.reviewer.lock` + `slot.1.lock` and waking on a new task; when all `K` slot locks are busy or `runs_today >= max_runs_per_day`, the tick exits `0` immediately.
- AC-097-2 — Boundary/failure: A `rc == 0` run that leaves the server task `fingerprint` unchanged increments `failures[item_key]` (`no_state_transition`) and quarantines at `2` strikes; corrupt `state.json` backs up to `state.corrupt.json` and reinitializes; `state.json` contains zero `AGENT_KEY` values.

### REQ-098: Env-Isolated Headless Runner Adapter & Honest Active/Idle Presence Heartbeats

- Source intent: Keep role credentials strictly isolated across `translator` and `reviewer` and preserve accurate `Online` vs. `Idle` status on `/admin#agents`.
- Statement: THE dispatcher SHALL NOT call `POST /api/v1/agents/heartbeat` during empty/idle polls (relying on `GET /api/v1/tasks` at `900s` intervals so idle roles naturally rest in `REQ-079`'s `301..1800s` `Idle` window). WHEN an actionable task is claimed/selected, THE dispatcher SHALL build a sanitized child environment containing `COLLAB_AGENT_KEY=<active_role_key>` and `COLLAB_MCP_URL=<url>` with all `COLLAB_KEY_*` multi-role variables stripped, call `heartbeat` (`status_note="Working <item_key>"[:140]`), and spawn the configured headless CLI (`--runner claude|codex|command`, `--runner-cmd`, or `--dry-run`) in a new process session (`start_new_session=True`) with `timeout=run_timeout_seconds` (default `900`). In `finally:`, THE dispatcher SHALL emit `heartbeat` (`status_note="Finished <item_key>"[:140]` or `"Failed <item_key> (rc=...)"[:140]`).
- AC-098-1 — Success: Empty polls issue zero `POST /api/v1/agents/heartbeat` requests; active runs emit start and `finally:` heartbeats truncated to `<= 140` chars; child `env` exposes only `COLLAB_AGENT_KEY` for the active role and zero `COLLAB_KEY_*` secrets; `--dry-run` outputs selected candidate JSON without spawning.
- AC-098-2 — Boundary/failure: On `subprocess.TimeoutExpired`, `os.killpg` terminates the entire child process group, records a timeout failure in `state.json`, emits a failure `heartbeat`, and releases `<role>` and `slot` locks cleanly.

### REQ-099: 15-Minute Default Execution Modes (`--once`, `--watch`) & OS Timer Templates

- Source intent: Run unattended on macOS (`launchd`) or Linux (`systemd.timer`) at a default `15-minute` (`900s`) cadence with optional post-run causal chaining.
- Statement: `scripts/collab_wake.py` SHALL support `--once` (default, executing one drain-first pass for OS timers), `--watch --interval <seconds>` (default `900`, minimum `60`), and `--max-units-per-tick <N>` (`1..4`, default `2` so a newly submitted translation can wake an idle `reviewer` in the same pass). Reference templates `docs/deploy/com.vinhthang.collab-wake.plist` (`StartInterval = 900`) and `docs/deploy/collab-wake.{service,timer}` (`OnUnitActiveSec=15m`) SHALL document local installation.
- AC-099-1 — Success: `--once` with `--max-units-per-tick 2` completes a `translator` unit and immediately wakes an idle `reviewer` when a `pending_review` task becomes visible on re-poll; `--watch` defaults to `900` seconds.
- AC-099-2 — Boundary/failure: `--interval < 60` or `--max-units-per-tick` outside `1..4` exits with code `2` and an explicit validation message.

## Assumptions and owner-deferred questions

- Host workstation or VM has `uv`/Python 3.10+, at least one authenticated headless agent CLI (`claude`, `codex`, or custom command), and 1–4 role `AGENT_KEY`s configured via environment variables (`COLLAB_KEY_TECH_ADMIN`, `COLLAB_KEY_ADMIN`, `COLLAB_KEY_REVIEWER`, `COLLAB_KEY_TRANSLATOR`). No `[PROVISIONAL]` questions remain.

## Approvals and lifecycle history

- `2026-12-08`: `Planning` — Owner approved `15-minute` (`900s`) zero-server-change cadence and authorized authoring and pushing `docs/specs/2026-12-08-collab-wake-multiplexer/` (`REQ-096..REQ-099`, `ADR-049`).
