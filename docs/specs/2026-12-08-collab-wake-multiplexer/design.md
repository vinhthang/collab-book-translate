# Design: Zero-LLM 15-Minute Wake Multiplexer

Sources: [spec.md](./spec.md), [decisions.md](./decisions.md)

## Components

| Requirement / AC | Path and symbol | Responsibility / change |
| --- | --- | --- |
| REQ-096 / AC-096-1, AC-096-2 | `scripts/collab_worker.py::run_mcp_command`, `main` | Add `claim-chapter` (`--mcp-url`, `--agent-key`, `--book-slug`, `--chapter`) to `main()`'s subparser and MCP-only tuple calling `POST /api/v1/books/{book_slug}/chapters/{chapter}/claim`, plus safe handling of non-JSON HTTP error bodies. |
| REQ-096 / AC-096-1, AC-096-2 | `scripts/collab_wake.py::ROLE_SLOTS`, `extract_candidates`, `fetch_book_approval_modes` | Drain-first role table (`tech_admin`, `agent_admin`, `reviewer`, `translator`), `GET /api/v1/books` `approval_mode` lookup when `pending_admin_approval` exists (`peer` only), pagination when `peer_review_has_more` is `True`, `revisions_needed` precedence/exclusion, `round_number < max_rounds` filter, and distinct `item_key`/`fingerprint` strings. |
| REQ-097 / AC-097-1, AC-097-2 | `scripts/collab_wake.py::RoleLockManager`, `WakeStateStore` | Non-blocking per-role `wake.<role>.lock` + `slot.{0..K-1}.lock` concurrency pool (`ThreadPoolExecutor` up to `K`) and `state.lock`-guarded `0600` `state.json` store (UTC `day`, `runs_today`, `handled`, `failures`, handled-entry pruning, and fingerprint-aware quarantine reset). |
| REQ-098 / AC-098-1, AC-098-2 | `scripts/collab_wake.py::build_isolated_env`, `build_runner_argv`, `execute_candidate` | Pure read-only `--dry-run`; strip `COLLAB_ADMIN_TOKEN`, `COLLAB_KEY_*`, and `COLLAB_AGENT_KEY`; `shell=False` `Popen(..., start_new_session=True)` (`claude -p`, `codex exec`, or `shlex.split(runner_cmd)` + stdin JSON); `os.killpg` on timeout; `FileNotFoundError` & non-zero `rc` handling; active-only start/end heartbeats (`<= 140` chars); post-run `fingerprint` verification. |
| REQ-099 / AC-099-1, AC-099-2 | `scripts/collab_wake.py::main`, `docs/deploy/*` | Support `--once`, `--watch --interval 900`, `--max-units-per-tick 2`, `--max-parallel-roles`, `--max-runs-per-day`, `--run-timeout-seconds`, wave-2 chaining after lock release, and single-instance `launchd` / `systemd` templates (`StartInterval = 900`; `OnBootSec=1m` + `OnUnitActiveSec=15m`). |

## Interfaces and flow

1. **Budget Check & Poll-All Idle Roles (`REQ-096`, `REQ-097`)**: Roll over `state.json` on UTC `day`; if `runs_today >= max_runs_per_day`, exit `0`. Probe `wake.<role>.lock` (`LOCK_EX | LOCK_NB`) for each configured `(role, key)`; skip any already-locked role. Poll `list-tasks` (`role="all"` for `agent_admin`, `role=role` otherwise; zero `heartbeat` on poll) across **all** idle roles before spawning so every idle role's presence stays warm, fetching `GET /api/v1/books` if `agent_admin` sees `pending_admin_approval` rows.
2. **Candidate Extraction, Pruning, & `--dry-run` Exit (`REQ-096`, `REQ-098`)**: Prune `state.handled` entries for `<role>` absent from `<role>`'s current actionable queue and clear `failures[item_key]` whenever `candidate.fingerprint != failures[item_key].fingerprint`. Filter out `handled` matches and active quarantines. If `--dry-run`, emit selected candidates JSON to stdout and return `0` without calling `claim-chapter`, `claim-bug`, `heartbeat`, or writing `state.json`.
3. **Concurrent `K`-Slot Dispatch, Pre-Claim, & Progress Verification (`REQ-096`..`REQ-099`)**: Acquire `wake.<role>.lock` and one free `slot.{i}.lock` for up to `min(K, remaining_budget)` idle roles with candidates, then dispatch workers concurrently via `ThreadPoolExecutor`. Before spawning, pre-claim `open_chapters` (`claim-chapter`, skipping `409`/`400`/`404`) or strictly `status == "accepted"` bugs (`claim-bug`, skipping `409`, refreshing baseline `fingerprint` from `claim-bug`'s response `bug_report`). Strip `COLLAB_ADMIN_TOKEN`, `COLLAB_KEY_*`, and `COLLAB_AGENT_KEY`, send `"Working ..."` `heartbeat`, and run `shell=False` `Popen` with `start_new_session=True`. On `rc == 0`, re-fetch `list-tasks` (leaving state untouched on transient poll error): if `item_key` disappeared or its `fingerprint` changed vs. baseline, set `state.handled[item_key] = baseline_fingerprint` and clear failures; else increment `failures[item_key]` (`no_state_transition`). On `rc != 0`, timeout (`os.killpg`), or `FileNotFoundError`, increment `failures[item_key]`. Release locks in `finally:` after end `heartbeat`. If `units_dispatched < max_units_per_tick` and `>= 1` unit succeeded, run wave 2 (enabling `translator -> reviewer` chaining in one tick).

## Boundaries and recovery

- **Presence alignment (`REQ-098`)**: Polling all idle roles at `900s` intervals updates `last_seen_at` via `resolve_auth` (`scripts/mcp_server/auth.py`), keeping sleeping workers in `Idle` (`5m..15m`) for two-thirds of every cycle and marking dead hosts `Offline` after `30m`.
- **Crash, transient error, and lock safety (`REQ-096`..`REQ-098`)**: OS kernel releases `flock` descriptors if `collab_wake.py` crashes; `os.killpg` prevents orphan child processes on timeout; `shell=False` prevents shell injection; transient `5xx`/network poll errors skip state mutation; corrupt `state.json` rotates to `state.corrupt.json` and reinitializes cleanly.

## Dependencies and unresolved design work

None.
