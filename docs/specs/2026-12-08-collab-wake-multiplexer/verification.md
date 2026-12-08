# Verification: Zero-LLM 15-Minute Wake Multiplexer (`v4.12.0`)

Governing specification: [spec.md](./spec.md)

## Planned checks

### AC-096-1 (REQ-096)

- Method: Run `uv run pytest tests/test_collab_worker_mcp.py tests/test_collab_wake.py -k "claim_chapter or selector_filters"` against mocked `list_tasks` responses covering all 4 roles.
- Expected outcome: `accepted` reviews, `claimed=True` chapters, and already-handled fingerprints spawn `0` runs; `agent_admin` polls `role="all"` and catches `books_pending_approval` and `ch01` `revisions_needed`; `translator` orders `revisions_needed` ahead of `open_chapters` and pre-claims via `claim-chapter`.
- Execution: Not run.

### AC-096-2 (REQ-096)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "claim_409_fallthrough"` simulating HTTP `409` responses on `claim-chapter` and `claim-bug`.
- Expected outcome: Dispatcher skips contended items and dispatches the next eligible candidate without recording an LLM failure.
- Execution: Not run.

### AC-097-1 (REQ-097)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "per_role_lock_and_parallel_slots"` holding `wake.translator.lock` in a parent descriptor while invoking a tick with an actionable `reviewer` task.
- Expected outcome: Busy `wake.translator.lock` does not block idle `reviewer` from acquiring `wake.reviewer.lock` and `slot.1.lock`; exhausting `K` slots or `max_runs_per_day` exits `0` immediately.
- Execution: Not run.

### AC-097-2 (REQ-097)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "stalled_fingerprint_and_state_hygiene"` simulating a `rc == 0` runner exit with unchanged server `fingerprint`, corrupt `state.json`, and secret-scan assertions.
- Expected outcome: Unchanged post-run fingerprint records `no_state_transition` and quarantines on strike `2`; corrupt `state.json` rotates to `state.corrupt.json`; zero `AGENT_KEY` strings appear on disk.
- Execution: Not run.

### AC-098-1 (REQ-098)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "no_idle_heartbeat_and_env_isolation"` inspecting outbound HTTP calls on empty vs. active polls and inspecting child `env`.
- Expected outcome: Empty polls issue `0` `heartbeat` calls; active runs send start/end heartbeats `<= 140` chars and strip all `COLLAB_KEY_*` variables from child `env`; `--dry-run` prints JSON without spawning.
- Execution: Not run.

### AC-098-2 (REQ-098)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "timeout_killpg"` spawning a sleeping subprocess group with `run_timeout_seconds=1`.
- Expected outcome: Entire child process group is killed via `os.killpg`, failure heartbeat is sent, timeout failure is persisted, and locks release cleanly.
- Execution: Not run.

### AC-099-1 (REQ-099)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "default_900s_and_chain_units"` and inspect `docs/deploy/` timer intervals.
- Expected outcome: `--watch` defaults to `900s`, deploy templates use `900` / `15m`, and `--max-units-per-tick 2` chains `translator` completion into an idle `reviewer` in the same pass.
- Execution: Not run.

### AC-099-2 (REQ-099)

- Method: Run `uv run pytest tests/test_collab_wake.py -k "cli_arg_bounds"` with `--interval 10` and `--max-units-per-tick 9`.
- Expected outcome: Both invocations exit with status code `2` and print validation errors.
- Execution: Not run.

## Execution evidence

No checks have been executed.

## Real-world observations

No real-world confirmation has been recorded.
