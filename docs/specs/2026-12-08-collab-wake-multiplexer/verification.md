# Verification: Zero-LLM 15-Minute Wake Multiplexer

Governing specification: [spec.md](./spec.md)

## Planned checks

### AC-096-1 (REQ-096)

- Method: Run `uv run pytest tests/test_collab_worker_mcp.py tests/test_collab_wake.py -k "claim_chapter or selector_filters"` against mocked `list_tasks` and `/api/v1/books` responses covering all 4 roles, `peer` vs. `manual`/`auto` `pending_admin_approval`, `ch01` `revisions_needed` shadowing `books_pending_seed`, `revisions_needed` shadowing `open_chapters`, `round_number >= max_rounds`, `claim-bug` baseline refresh, and re-opened chapter pruning.
- Expected outcome: `claim-chapter` succeeds on `200`; `accepted` reviews, `claimed=True` chapters, `manual`/`auto` `pending_admin_approval` rows, round-exhausted revisions, and matching `state.handled` entries spawn `0` runs; `agent_admin` prioritizes `revisions_needed` ahead of `books_pending_seed` and reviews `pending_admin_approval` only on `approval_mode="peer"`; `tech_admin` pre-claims only `status="accepted"` bugs and updates baseline `fingerprint` from the response; `translator` excludes shadowed `open_chapters`; re-opened chapters prune stale `state.handled` keys and wake cleanly.
- Execution: Not run.

### AC-096-2 (REQ-096)

- Method: Run `uv run pytest tests/test_collab_worker_mcp.py tests/test_collab_wake.py -k "claim_fallthrough or non_json_error"` simulating `409` on `claim-bug`, `409`/`400`/`404` on `claim-chapter`, HTML `502` error bodies, and transient poll `5xx` failures.
- Expected outcome: Dispatcher skips contended/stale items without recording LLM failures, `run_mcp_command` returns structured `{success: False, status_code, error}` on HTML `502`, and transient poll failures preserve `state.handled`.
- Execution: Not run.

### AC-097-1 (REQ-097)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "per_role_lock_and_parallel_slots"` holding `wake.translator.lock` while invoking a tick with actionable `reviewer` and `tech_admin` tasks (plus `K=2` and budget-cap checks).
- Expected outcome: Busy `wake.translator.lock` does not block polling all remaining idle roles (`list_tasks` called for every idle role before spawning) or concurrent `ThreadPoolExecutor` dispatch on `slot.0.lock` + `slot.1.lock`; exhausting `K` slots or `runs_today >= max_runs_per_day` exits `0` immediately.
- Execution: Not run.

### AC-097-2 (REQ-097)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "stalled_fingerprint_and_state_hygiene"` simulating `rc == 0` with unchanged post-claim `fingerprint` (including `tech_admin` `bug` staying `in_progress` with `pr_url == ""`), new `fingerprint` quarantine reset, `rc != 0`, corrupt `state.json`, and secret-scan assertions.
- Expected outcome: Unchanged post-claim `fingerprint` records `no_state_transition` on strike `1` and quarantines on strike `2`; a newer server `fingerprint` resets prior quarantine; `rc != 0` increments failure count; corrupt `state.json` rotates to `state.corrupt.json`; zero `AGENT_KEY` or `COLLAB_ADMIN_TOKEN` strings appear on disk.
- Execution: Not run.

### AC-098-1 (REQ-098)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "no_idle_heartbeat_and_env_isolation"` inspecting outbound HTTP calls on empty polls, `--dry-run`, and active runs, plus child `env` and `shell=False` argv construction across `claude`/`codex`/`command`.
- Expected outcome: Empty polls issue `0` `heartbeat` calls; `--dry-run` issues `0` `claim-chapter`, `claim-bug`, `heartbeat`, or `state.json` writes while printing JSON; active runs send start/end heartbeats `<= 140` chars, strip `COLLAB_ADMIN_TOKEN` and all `COLLAB_KEY_*` variables, and invoke `Popen(..., shell=False)` with untrusted IDs never interpolated through a shell.
- Execution: Not run.

### AC-098-2 (REQ-098)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "timeout_killpg or missing_runner"` spawning a sleeping process group with `run_timeout_seconds=1` and a missing runner executable.
- Expected outcome: Timeout kills the entire child process group via `os.killpg`, missing binary records `runner_spawn_error`, failure heartbeat is sent, failure state is persisted, and locks release cleanly.
- Execution: Not run.

### AC-099-1 (REQ-099)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "default_900s_and_chain_units"` and inspect `docs/deploy/` timer templates.
- Expected outcome: `--watch` defaults to `900s`, `launchd` uses `StartInterval = 900`, `systemd` timer sets `OnBootSec=1m` and `OnUnitActiveSec=15m`, and `--max-units-per-tick 2` releases wave-1 locks and wakes an idle `reviewer` in wave 2 after `translator` produces `pending_review`.
- Execution: Not run.

### AC-099-2 (REQ-099)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "cli_arg_bounds"` with `--interval 10`, `--max-units-per-tick 9`, `--max-parallel-roles 5`, `--max-runs-per-day 0`, `--run-timeout-seconds 0`, and `--runner command` without `--runner-cmd`.
- Expected outcome: Every invalid invocation exits with status code `2` and prints an explicit validation error.
- Execution: Not run.

## Execution evidence

No checks have been executed.

## Real-world observations

No real-world confirmation has been recorded.
