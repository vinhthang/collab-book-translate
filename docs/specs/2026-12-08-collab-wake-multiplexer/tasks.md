# Tasks: Zero-LLM 15-Minute Wake Multiplexer

Sources: [spec.md](./spec.md), [design.md](./design.md)

## Task 1: Claim CLI

- [ ] Complete the work and its applicable checks.
- Covers: REQ-096 / AC-096-1, AC-096-2
- Files: `scripts/collab_worker.py`, `tests/test_collab_worker_mcp.py`
- Dependencies: None
- Blocked by: None
- Work: Wire `claim-chapter` (`--mcp-url`, `--agent-key`, `--book-slug`, `--chapter`) into `run_mcp_command()` (`POST /api/v1/books/{book_slug}/chapters/{chapter}/claim`) and `main()`'s subparser + MCP-only dispatch tuple, guard `resp.json()` on non-JSON error responses (`502`/`504`), and test `200`, `409`, `400`, `404`, and non-JSON `502` responses.
- Completion evidence: Not executed.

## Task 2: Wake runner

- [ ] Complete the work and its applicable checks.
- Covers: REQ-096 / AC-096-1, AC-096-2; REQ-097 / AC-097-1, AC-097-2; REQ-098 / AC-098-1, AC-098-2; REQ-099 / AC-099-1, AC-099-2
- Files: `scripts/collab_wake.py`, `tests/test_collab_wake.py`
- Dependencies: Task 1
- Blocked by: None
- Work: Implement poll-all + concurrent `K`-slot `ThreadPoolExecutor` dispatch (`RoleLockManager`, `WakeStateStore`), `extract_candidates` (`role="all"` and `books_pending_approval` for `agent_admin`, `approval_mode == "peer"` lookup via `GET /api/v1/books`, `revisions_needed` precedence/exclusion over `books_pending_seed` and `open_chapters`, `round_number < max_rounds`, `peer_review_has_more` pagination, `claim-bug` only on `accepted` with post-claim baseline `fingerprint` refresh, handled-entry pruning, and fingerprint-aware quarantine reset), `COLLAB_ADMIN_TOKEN`/`COLLAB_KEY_*`/`COLLAB_AGENT_KEY` env stripping, `shell=False` runner adapter (`claude`/`codex`/`command` + `FileNotFoundError`/`rc != 0`/`killpg`), pure read-only `--dry-run`, active-only heartbeats, wave-2 chaining, and CLI bounds validation (`--interval`, `--max-units-per-tick`, `--max-parallel-roles`, `--max-runs-per-day`, `--run-timeout-seconds`).
- Completion evidence: Not executed.

## Task 3: OS timers

- [ ] Complete the work and its applicable checks.
- Covers: REQ-099 / AC-099-1
- Files: `docs/deploy/com.vinhthang.collab-wake.plist`, `docs/deploy/collab-wake.service`, `docs/deploy/collab-wake.timer`, `docs/specs/INDEX.md`
- Dependencies: Task 2
- Blocked by: None
- Work: Add single-instance `900s` (`15m`) scheduler templates under `docs/deploy/` (`StartInterval = 900` for `launchd`; `OnBootSec=1m` and `OnUnitActiveSec=15m` for `systemd`) and keep `2026-12-08-collab-wake-multiplexer` (`REQ-096..REQ-099`, `ADR-049`) synchronized in `docs/specs/INDEX.md` while keeping server/`plugin.json` at `v4.11.0`.
- Completion evidence: Not executed.

## Gate 2: traceability and readiness

| Requirement | AC | ADR or rationale | Design | Task | Planned verification | Status / reason |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-096 | AC-096-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Components](./design.md#components) | [Task 1](#task-1-claim-cli), [Task 2](#task-2-wake-runner) | [AC-096-1](./verification.md#ac-096-1-req-096) | PASS — Selector filters, peer gating, baseline refresh, and pruning mapped. |
| REQ-096 | AC-096-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Interfaces](./design.md#interfaces-and-flow) | [Task 1](#task-1-claim-cli), [Task 2](#task-2-wake-runner) | [AC-096-2](./verification.md#ac-096-2-req-096) | PASS — 409/400/404 fallthrough and non-JSON error handling covered. |
| REQ-097 | AC-097-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Interfaces](./design.md#interfaces-and-flow) | [Task 2](#task-2-wake-runner) | [AC-097-1](./verification.md#ac-097-1-req-097) | PASS — Poll-all presence warming and concurrent K-slot dispatch covered. |
| REQ-097 | AC-097-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-wake-runner) | [AC-097-2](./verification.md#ac-097-2-req-097) | PASS — Post-claim no_state_transition, quarantine reset, and hygiene covered. |
| REQ-098 | AC-098-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-wake-runner) | [AC-098-1](./verification.md#ac-098-1-req-098) | PASS — Read-only dry-run, env stripping, shell=False, and heartbeats covered. |
| REQ-098 | AC-098-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-wake-runner) | [AC-098-2](./verification.md#ac-098-2-req-098) | PASS — Process-group killpg and missing-binary spawn failure covered. |
| REQ-099 | AC-099-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Interfaces](./design.md#interfaces-and-flow) | [Task 2](#task-2-wake-runner), [Task 3](#task-3-os-timers) | [AC-099-1](./verification.md#ac-099-1-req-099) | PASS — 900s cadence, wave-2 chaining, and single-timer templates covered. |
| REQ-099 | AC-099-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-and-in-process-k-slot-dispatch) | [Components](./design.md#components) | [Task 2](#task-2-wake-runner) | [AC-099-2](./verification.md#ac-099-2-req-099) | PASS — All CLI argument bounds covered. |

- Backward scope check: PASS — Every component in design.md and Task 1..Task 3 in tasks.md serves REQ-096..REQ-099 with zero gold-plating and zero v4.11.0 version drift.
- Reference and catalog consistency: PASS — All relative links, anchors, and docs/specs/INDEX.md IDs (REQ-096..REQ-099, ADR-049) match.
