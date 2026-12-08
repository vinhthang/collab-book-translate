# Design: Zero-LLM 15-Minute Wake Multiplexer (`v4.12.0`)

Sources: [spec.md](./spec.md), [decisions.md](./decisions.md)

## Components

| Requirement / AC | Path and symbol | Responsibility / change |
| --- | --- | --- |
| REQ-096 / AC-096-1, AC-096-2 | `scripts/collab_worker.py::run_mcp_command`, `build_parser` | Add `claim-chapter` subcommand calling `POST /api/v1/books/{book_slug}/chapters/{chapter}/claim`. |
| REQ-096 / AC-096-1, AC-096-2 | `scripts/collab_wake.py::ROLE_SLOTS`, `extract_candidates` | Drain-first role table (`tech_admin`, `agent_admin`, `reviewer`, `translator`) and pure candidate extractor with deterministic `fingerprint` strings. |
| REQ-097 / AC-097-1, AC-097-2 | `scripts/collab_wake.py::RoleLockManager`, `WakeStateStore` | Non-blocking per-role `wake.<role>.lock` plus `slot.{0..K-1}.lock` concurrency pool and `state.lock`-guarded `0600` `state.json` store (`day`, `runs_today`, `handled`, `failures`). |
| REQ-098 / AC-098-1, AC-098-2 | `scripts/collab_wake.py::build_isolated_env`, `execute_candidate` | Strip `COLLAB_KEY_*` from child `env`, send active-only start/end heartbeats (`<= 140` chars), run child in `start_new_session=True`, reap via `os.killpg` on timeout, and verify post-run `fingerprint` change. |
| REQ-099 / AC-099-1, AC-099-2 | `scripts/collab_wake.py::main`, `docs/deploy/*` | Support `--once`, `--watch --interval 900`, `--max-units-per-tick 2`, and `15-minute` `launchd` / `systemd` templates. |

## Interfaces and flow

1. **Per-Role Idle Check (`REQ-097`)**: Check `runs_today < max_runs_per_day`. Acquire one free `slot.{i}.lock`; if none free, exit `0`. For each configured `(role, key)`, try `wake.<role>.lock` (`LOCK_NB`); if busy, leave that running role alone and inspect the next idle role.
2. **Zero-LLM Poll and Pre-Claim (`REQ-096`, `REQ-098`)**: Call `list-tasks` (`role="all"` for `agent_admin`, `role=role` otherwise; zero `heartbeat` call on poll). Filter out items where `fingerprint == state.handled.get(item_key)` or `quarantined_until > now`. Pre-claim `open_chapters` (`claim-chapter`) or `accepted` bugs (`claim-bug`), falling through on `409`.
3. **Spawn and Progress Verification (`REQ-097`, `REQ-098`, `REQ-099`)**: Emit `"Working ..."` `heartbeat`, run child CLI with stripped `COLLAB_KEY_*` env. If `rc == 0`, re-fetch `list-tasks`: if `item_key` disappeared or its `fingerprint` changed, set `state.handled[item_key] = fingerprint`; else increment `failures[item_key]` (`no_state_transition`). Repeat up to `--max-units-per-tick` (default `2`) so `translator -> reviewer` chains in one tick.

## Boundaries and recovery

- **Presence alignment (`REQ-098`)**: At `900s` intervals, `GET /api/v1/tasks` updates `last_seen_at` via `resolve_auth`, keeping sleeping workers in `Idle` (`5m..15m`) for two-thirds of every cycle and marking dead hosts `Offline` after `30m`.
- **Crash and lock safety (`REQ-097`, `REQ-098`)**: OS kernel releases `flock` descriptors automatically if `collab_wake.py` crashes; `os.killpg` prevents orphan LLM CLI children on timeout; corrupt `state.json` rotates to `state.corrupt.json` and reinitializes cleanly.

## Dependencies and unresolved design work

None.
