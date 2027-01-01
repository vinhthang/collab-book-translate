# Tasks: Zero-LLM 15-Minute Wake Multiplexer

Sources: [spec.md](./spec.md), [design.md](./design.md)

## Task 1: Claim CLI

- [x] Complete the work and its applicable checks.
- Covers: REQ-096 / AC-096-1, AC-096-2; REQ-100 / AC-100-1
- Files: `scripts/collab_worker.py`, `tests/test_collab_worker_mcp.py`
- Dependencies: None
- Blocked by: None
- Work: Wire `claim-chapter` (`--mcp-url`, `--agent-key`, `--book-slug`, `--chapter` calling `POST /api/v1/books/{book_slug}/chapters/{chapter}/claim`) and `--background` on `submit-translation` (`background: bool = False` in `run_mcp_command()`, `"background": True` in `POST /api/v1/submissions`, `status_code` returned on `2xx`) into `main()`'s subparsers and MCP-only dispatch tuple, guard `resp.json()` on non-JSON error responses (`502`/`504`), and test `200`, `202`, `409`, `400`, `404`, and non-JSON `502` responses.
- Completion evidence: `uv run pytest tests/test_collab_worker_mcp.py` (`7 passed`) on 2026-12-17.

## Task 2: Wake runner

- [x] Complete the work and its applicable checks.
- Covers: REQ-096 / AC-096-1, AC-096-2, AC-096-3; REQ-097 / AC-097-1, AC-097-2; REQ-098 / AC-098-1, AC-098-2; REQ-099 / AC-099-1, AC-099-2; REQ-100 / AC-100-1, AC-100-2
- Files: `scripts/collab_wake.py`, `tests/test_collab_wake.py`
- Dependencies: Task 1
- Blocked by: None
- Work: Implement poll-all + concurrent `K`-slot `ThreadPoolExecutor` dispatch (`RoleLockManager`, `WakeStateStore` with `remaining_llm_budget` allowing idle polling and `operational_retry` at daily LLM cap), `extract_candidates` (`role="all"` and `books_pending_approval` for `agent_admin`, `ACTIONABLE_STATUS_BY_BUCKET` allowlist + `ignored_statuses`, `--once`/`--watch` `role_mismatch` handling, `in_flight_ch01_slugs` suppression, `approval_mode == "peer"` lookup via `GET /api/v1/books`, `revisions_needed` precedence/exclusion over `books_pending_seed` and `open_chapters`, `round_number < max_rounds`, `peer_review_has_more` pagination, `claim-bug` only on `accepted` with post-claim baseline `fingerprint` refresh, handled-entry pruning, and fingerprint-aware quarantine reset), `workstream_id`-aware `operational_retry` (`OPERATIONAL_PREFIXES`, `300s` stale-eval cooldown + `round_number + 1 < max_rounds` + cap `1` when `workstream_id != ""`, `submit-translation --background` `202`, `ops_retries` with `1800s` post-absence pruning, excluded from `runs_today`), AST conformance test on `scripts/mcp_server/service.py`, `COLLAB_ADMIN_TOKEN`/`COLLAB_KEY_*`/`COLLAB_AGENT_KEY` env stripping, `shell=False` runner adapter (`claude`/`codex`/`command` + `FileNotFoundError`/`rc != 0`/`killpg`), pure read-only `--dry-run`, active-only heartbeats, synchronous-only wave-2 chaining, and CLI bounds validation (`--interval`, `--max-units-per-tick`, `--max-parallel-roles`, `--max-runs-per-day`, `--run-timeout-seconds`, `--max-ops-retries`, `--stale-eval-cooldown-seconds`).
- Completion evidence: `uv run pytest tests/test_collab_wake.py` (`28 passed`), `ruff check` (`0` findings), and `mutation-guard` (`90.0%`, `18/20` killed) on 2026-12-17.

## Task 3: OS timers

- [x] Complete the work and its applicable checks.
- Covers: REQ-099 / AC-099-1
- Files: `docs/deploy/com.vinhthang.collab-wake.plist`, `docs/deploy/collab-wake.service`, `docs/deploy/collab-wake.timer`, `docs/specs/INDEX.md`
- Dependencies: Task 2
- Blocked by: None
- Work: Add single-instance `900s` (`15m`) scheduler templates under `docs/deploy/` (`StartInterval = 900` for `launchd`; `OnBootSec=1m` and `OnUnitActiveSec=15m` for `systemd`) and keep `2026-12-08-collab-wake-multiplexer` (`REQ-096..REQ-100`, `ADR-049..ADR-050`) synchronized in `docs/specs/INDEX.md` while keeping server/`plugin.json` at `v4.11.0`.
- Completion evidence: Verified by `test_ac_099_1_default_900s_and_chain_units` (`1 passed`) and `git diff --check` (`0` findings) on 2026-12-17.

## Task 4: Case 1 fix — installed unit timeout and runner failure output

- [x] Complete the work and its applicable checks.
- Covers: REQ-098 / AC-098-2; REQ-099 / AC-099-1
- Files: `scripts/collab_wake.py`, `tests/test_collab_wake.py`
- Dependencies: Task 2, Task 3
- Blocked by: None
- Work: Two defects found in the 2027-01-01 review.
  - `_render_linux_units` (the `--install-schedule` generator used on arm10) set `TimeoutStartSec` to `run_timeout_seconds + 120` (`1020` by default), while a `--once` tick runs up to `max_units_per_tick` sequential waves. systemd could kill the tick during wave 2, breaking AC-099-1 chaining. It now uses `max_units_per_tick * run_timeout_seconds + 120`, in line with the `docs/deploy/collab-wake.service` template (`1860`).
  - `execute_candidate` dropped the runner's stdout and stderr, so a non-zero or timed-out run (AC-098-2) left only `rc_N` in `state.json`. It now logs the last 2,000 characters of each at `WARNING`. Output is not written to `state.json`.
- Completion evidence: RED observed 2027-01-02 — `test_ac_099_1_installed_unit_timeout_covers_every_wave_of_a_tick` failed with `assert 1020 > (2 * 900)`; `test_ac_098_2_failed_runner_output_is_logged` failed with `'quota exhausted marker' in ''`. GREEN: see [Run 1](./verification.md#run-1--2027-01-02).

## Gate 2: traceability and readiness

| Requirement | AC | ADR or rationale | Design | Task | Planned verification | Status / reason |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-096 | AC-096-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Components](./design.md#components) | [Task 1](#task-1-claim-cli), [Task 2](#task-2-wake-runner) | [AC-096-1](./verification.md#ac-096-1-req-096) | PASS — CLI parity (`claim-chapter` + `--background`), filters, peer gating, and pruning mapped. |
| REQ-096 | AC-096-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Interfaces](./design.md#interfaces-and-flow) | [Task 1](#task-1-claim-cli), [Task 2](#task-2-wake-runner) | [AC-096-2](./verification.md#ac-096-2-req-096) | PASS — 409/400/404 fallthrough and non-JSON error handling covered. |
| REQ-096 | AC-096-3 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Role matrix](./design.md#role-slot--candidate-extraction-matrix) | [Task 2](#task-2-wake-runner) | [AC-096-3](./verification.md#ac-096-3-req-096) | PASS — Allowlist, ignored_statuses, --once/--watch role_mismatch, and AST conformance mapped. |
| REQ-097 | AC-097-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Interfaces](./design.md#interfaces-and-flow) | [Task 2](#task-2-wake-runner) | [AC-097-1](./verification.md#ac-097-1-req-097) | PASS — Poll-all presence warming, LLM-only cap, and K-slot dispatch covered. |
| REQ-097 | AC-097-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-wake-runner) | [AC-097-2](./verification.md#ac-097-2-req-097) | PASS — Post-claim no_state_transition, quarantine reset, and hygiene covered. |
| REQ-098 | AC-098-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-wake-runner) | [AC-098-1](./verification.md#ac-098-1-req-098) | PASS — Read-only dry-run, env stripping, shell=False, and heartbeats covered. |
| REQ-098 | AC-098-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-wake-runner), [Task 4](#task-4-case-1-fix--installed-unit-timeout-and-runner-failure-output) | [AC-098-2](./verification.md#ac-098-2-req-098) | PASS — Process-group killpg and missing-binary spawn failure covered. |
| REQ-099 | AC-099-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Interfaces](./design.md#interfaces-and-flow) | [Task 2](#task-2-wake-runner), [Task 3](#task-3-os-timers), [Task 4](#task-4-case-1-fix--installed-unit-timeout-and-runner-failure-output) | [AC-099-1](./verification.md#ac-099-1-req-099) | PASS — 900s cadence, sync-only wave-2 chaining, and single-timer templates covered. |
| REQ-099 | AC-099-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Components](./design.md#components) | [Task 2](#task-2-wake-runner) | [AC-099-2](./verification.md#ac-099-2-req-099) | PASS — All CLI argument bounds covered. |
| REQ-100 | AC-100-1 | [ADR-050](./decisions.md#adr-050-workstream-aware-zero-llm-background-resubmit-for-operational-remediation) | [Components](./design.md#components) | [Task 1](#task-1-claim-cli), [Task 2](#task-2-wake-runner) | [AC-100-1](./verification.md#ac-100-1-req-100) | PASS — Workstream-aware classification, --background 202 resubmit, and ch01 wave-2 suppression mapped. |
| REQ-100 | AC-100-2 | [ADR-050](./decisions.md#adr-050-workstream-aware-zero-llm-background-resubmit-for-operational-remediation) | [Interfaces](./design.md#interfaces-and-flow) | [Task 2](#task-2-wake-runner) | [AC-100-2](./verification.md#ac-100-2-req-100) | PASS — Cooldown/round-cap guards, 1800s pruning, error handling, and CLI bounds mapped. |

- Backward scope check: PASS — Every component in design.md and Task 1..Task 4 in tasks.md serves REQ-096..REQ-100 with zero gold-plating and zero v4.11.0 version drift.
- Reference and catalog consistency: PASS — All relative links, anchors, and docs/specs/INDEX.md IDs (REQ-096..REQ-100, ADR-049..ADR-050) match.
