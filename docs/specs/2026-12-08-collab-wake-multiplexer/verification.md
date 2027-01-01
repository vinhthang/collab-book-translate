# Verification: Zero-LLM 15-Minute Wake Multiplexer

Governing specification: [spec.md](./spec.md)

## Planned checks

### AC-096-1 (REQ-096)

- Method: Run `uv run pytest tests/test_collab_worker_mcp.py tests/test_collab_wake.py -k "claim_chapter or background_submit or selector_filters"` against mocked `list_tasks` and `/api/v1/books` responses covering all 4 roles, `peer` vs. `manual`/`auto` `pending_admin_approval`, `ch01` `revisions_needed` and `in_flight_ch01_slugs` shadowing `books_pending_seed`, `revisions_needed` shadowing `open_chapters`, `round_number >= max_rounds`, `claim-bug` baseline refresh, and re-opened chapter pruning.
- Expected outcome: `claim-chapter` succeeds on `200` and `submit-translation --background` sends `"background": True` returning `202` + `status_code`; `accepted` reviews, `claimed=True` chapters, `manual`/`auto` `pending_admin_approval` rows, round-exhausted revisions, and matching `state.handled` entries spawn `0` runs; `agent_admin` detects `books_pending_approval`, prioritizes `revisions_needed` ahead of `books_pending_seed`, skips `in_flight_ch01_slugs`, and reviews `pending_admin_approval` only on `approval_mode="peer"`; `tech_admin` pre-claims only `status="accepted"` bugs and updates baseline `fingerprint` from the response; `translator` excludes shadowed `open_chapters`; re-opened chapters prune stale `state.handled` keys and wake cleanly.
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_worker_mcp.py tests/test_collab_wake.py -k "claim_chapter or background_submit or selector_filters"` -> `5 passed`.

### AC-096-2 (REQ-096)

- Method: Run `uv run pytest tests/test_collab_worker_mcp.py tests/test_collab_wake.py -k "claim_fallthrough or non_json_error"` simulating `409` on `claim-bug`, `409`/`400`/`404` on `claim-chapter`, HTML `502` error bodies, and transient poll `5xx` failures.
- Expected outcome: Dispatcher skips contended/stale items without recording LLM failures, `run_mcp_command` returns structured `{success: False, status_code, error}` on HTML `502`, and transient poll failures preserve `state.handled`.
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_worker_mcp.py tests/test_collab_wake.py -k "claim_fallthrough or non_json_error"` -> `3 passed`.

### AC-096-3 (REQ-096)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "status_allowlist or role_mismatch or server_literal_conformance"` with injected `escalated_to_admin`, `evaluating`, `flagged_security`, `superseded`, `rejected`, and unknown-status rows, an `agent_admin` slot poll returning `caller.agent_role="contributor"` under both `--once` and `--watch`, and an `ast` conformance check inspecting `CollabMcpService.list_tasks`, `CollabMcpService.submit_translation`, and `CollabMcpService._sweep_stale_evaluating` in `scripts/mcp_server/service.py`.
- Expected outcome: All non-allowlisted rows yield `0` candidates and increment `ignored_statuses`; AST conformance verifies every expected bucket key, allowlisted status literal inside `list_tasks`, and all 4 operational `judge_summary` prefixes inside `submit_translation`/`_sweep_stale_evaluating`; `role_mismatch` logs the slot name (never the key), skips the slot, exits `1` under `--once` when `0` units succeed (`0` if another unit succeeded), and keeps `--watch` alive across intervals.
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_wake.py -k "status_allowlist or role_mismatch or server_literal_conformance"` -> `3 passed`.

### AC-097-1 (REQ-097)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "per_role_lock_and_parallel_slots"` holding `wake.translator.lock` while invoking a tick with actionable `reviewer` and `tech_admin` tasks (plus `K=2` and `runs_today >= max_runs_per_day` checks with and without `operational_retry` candidates).
- Expected outcome: Busy `wake.translator.lock` does not block polling all remaining idle roles (`list_tasks` called for every idle role before spawning) or concurrent `ThreadPoolExecutor` dispatch on `slot.0.lock` + `slot.1.lock`; exhausting `K` slots exits `0` immediately; when `runs_today >= max_runs_per_day`, `0` LLM subprocesses spawn while idle-role polling and eligible zero-LLM `operational_retry` units still execute (exiting `0` if none are eligible).
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_wake.py -k "per_role_lock_and_parallel_slots"` -> `1 passed`.

### AC-097-2 (REQ-097)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "stalled_fingerprint_and_state_hygiene"` simulating `rc == 0` with unchanged post-claim `fingerprint` (including `tech_admin` `bug` staying `in_progress` with `pr_url == ""`), new `fingerprint` quarantine reset, `rc != 0`, corrupt `state.json`, and secret-scan assertions.
- Expected outcome: Unchanged post-claim `fingerprint` records `no_state_transition` on strike `1` and quarantines on strike `2`; a newer server `fingerprint` resets prior quarantine; `rc != 0` increments failure count; corrupt `state.json` rotates to `state.corrupt.json`; zero `AGENT_KEY` or `COLLAB_ADMIN_TOKEN` strings appear on disk.
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_wake.py -k "stalled_fingerprint_and_state_hygiene"` -> `2 passed`.

### AC-098-1 (REQ-098)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "no_idle_heartbeat_and_env_isolation"` inspecting outbound HTTP calls on empty polls, `--dry-run`, and active runs, plus child `env` and `shell=False` argv construction across `claude`/`codex`/`command`.
- Expected outcome: Empty polls issue `0` `heartbeat` calls; `--dry-run` issues `0` `claim-chapter`, `claim-bug`, `heartbeat`, or `state.json` writes while printing JSON; active runs send start/end heartbeats `<= 140` chars, strip `COLLAB_ADMIN_TOKEN` and all `COLLAB_KEY_*` variables, and invoke `Popen(..., shell=False)` with untrusted IDs never interpolated through a shell.
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_wake.py -k "no_idle_heartbeat_and_env_isolation"` -> `1 passed`.

### AC-098-2 (REQ-098)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "timeout_killpg or missing_runner"` spawning a sleeping process group with `run_timeout_seconds=1` and a missing runner executable.
- Expected outcome: Timeout kills the entire child process group via `os.killpg`, missing binary records `runner_spawn_error`, failure heartbeat is sent, failure state is persisted, and locks release cleanly.
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_wake.py -k "timeout_killpg or missing_runner"` -> `1 passed`. [Run 1](#run-1--2027-01-02) — PASS (Task 4 Case 1 fix).

### AC-099-1 (REQ-099)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "default_900s_and_chain_units"` and inspect `docs/deploy/` timer templates.
- Expected outcome: `--watch` defaults to `900s`, `launchd` uses `StartInterval = 900`, `systemd` timer sets `OnBootSec=1m` and `OnUnitActiveSec=15m`, and `--max-units-per-tick 2` releases wave-1 locks and wakes an idle `reviewer` in wave 2 after `translator` produces `pending_review`.
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_wake.py -k "default_900s_and_chain_units"` -> `1 passed` (and `docs/deploy/` templates verified). [Run 1](#run-1--2027-01-02) — PASS (Task 4 Case 1 fix).

### AC-099-2 (REQ-099)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "cli_arg_bounds"` with `--interval 10`, `--max-units-per-tick 9`, `--max-parallel-roles 5`, `--max-runs-per-day 0`, `--run-timeout-seconds 0`, `--max-ops-retries 6`, `--stale-eval-cooldown-seconds -1`, and `--runner command` without `--runner-cmd`.
- Expected outcome: Every invalid invocation exits with status code `2` and prints an explicit validation error.
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_wake.py -k "cli_arg_bounds"` -> `12 passed`.

### AC-100-1 (REQ-100)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "operational_retry"` against mocked `revisions_needed` rows covering `workstream_id == ""` operational prefixes, a retained-workstream (`workstream_id != ""`) `"Evaluation timed out ("` row past `stale_eval_cooldown_seconds` with `round_number + 1 < max_rounds`, a `ch01` `202` retry alongside `books_pending_seed` under `--max-units-per-tick 2`, a non-operational revision row, and `--dry-run`.
- Expected outcome: Operational rows spawn `0` runner `Popen` processes, execute `get-submission` + `submit-translation --background` once with byte-identical `translation_xml` and original `submission_id` returning `202`, leave `runs_today` unchanged, remove the `<state_dir>` temp file, suppress `seed:{slug}` on `ch01` `202`, and do not trigger wave 2 on a `202`-only wave; non-operational rows invoke the runner; `--dry-run` emits `"action": "operational_retry"` with `0` mutating calls.
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_wake.py -k "operational_retry"` -> `3 passed`.

### AC-100-2 (REQ-100)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "operational_retry_exhausted or ops_retry_bounds"` covering `workstream_id != ""` stale evaluations before cooldown and with `round_number + 1 >= max_rounds`, exhausting `max_ops_retries` (and `1` for `workstream_id != ""`) across changing `updated_at` timestamps, `ops_retries` retention `< 1800s` vs. pruning `>= 1800s` after leaving `revisions_needed`, `submit-translation` HTTP `409`/`502`/timeout failures, and `--max-ops-retries -1` / `6` + `--stale-eval-cooldown-seconds -1`.
- Expected outcome: Premature stale evaluations skip with `stale_eval_cooldown_pending`, round-capped ones skip permanently with `stale_eval_round_cap`, and exhausted ones skip with `operational_retry_exhausted` (`0` resubmits, `0` `Popen`); `ops_retries` entries stay intact while `< 1800s` and prune once absent `>= 1800s`; HTTP/timeout failures increment `ops_retries` cleanly; invalid bounds exit `2`; `state.json` stores zero `translation_xml` and zero key material.
- Execution: PASS (2026-12-17) — `uv run pytest tests/test_collab_wake.py -k "operational_retry_exhausted or ops_retry_bounds"` -> `1 passed`.

## Execution evidence

- `2026-12-17`: `uv run pytest tests/test_collab_worker_mcp.py tests/test_collab_wake.py` -> `35 passed` (all 11 AC checks green).
- `2026-12-17`: `uv run pytest --ignore=tests/test_collab_tech_admin_watcher.py` (excluding unrelated untracked workspace file) -> `432 passed`, `0 failed`.
- `2026-12-17`: `ruff check scripts/collab_wake.py` + `prepare_code_review.py` -> `0` in-diff findings, `0` P0/P1 defects.
- `2026-12-17`: `mutation-guard` on `scripts/collab_wake.py` -> `90.0%` kill rate (`18/20` mutants killed).

### Run 1 — 2027-01-02

- Checked: AC-096-1, AC-096-2, AC-096-3 (REQ-096); AC-097-1, AC-097-2 (REQ-097); AC-098-1, AC-098-2 (REQ-098); AC-099-1, AC-099-2 (REQ-099); AC-100-1, AC-100-2 (REQ-100) — every planned check's tests live in the two files below. AC-098-2 and AC-099-1 also cover the Case 1 fix in [Task 4](./tasks.md#task-4-case-1-fix--installed-unit-timeout-and-runner-failure-output). This is the package's first run in run-record format; the 2026-12-17 bullets above predate it.
- Command: `uv run pytest tests/test_collab_wake.py tests/test_collab_worker_mcp.py -q` (exit code: `0`)
- Output excerpt:
  ```text
  40 passed, 5 warnings in 3.61s
  ```
- Command: `PYTHONDONTWRITEBYTECODE=1 uv run --frozen pytest -q -p no:cacheprovider <tests/test_*.py, split into 4 parallel shards>` (exit code: `0` for every shard)
- Output excerpt:
  ```text
  49 passed, 5 warnings in 13.43s
  105 passed, 5 warnings in 10.90s
  161 passed, 5 warnings in 8.37s
  126 passed, 5 warnings in 11.95s
  ```
- Result: AC-096-1 `PASS`, AC-096-2 `PASS`, AC-096-3 `PASS`, AC-097-1 `PASS`, AC-097-2 `PASS`, AC-098-1 `PASS`, AC-098-2 `PASS`, AC-099-1 `PASS`, AC-099-2 `PASS`, AC-100-1 `PASS`, AC-100-2 `PASS` — 441 passed, 0 failed, 0 skipped. Both new regression tests failed before the fix (RED recorded in Task 4).

## Real-world observations

No real-world confirmation has been recorded.
