# Tasks: Zero-LLM 15-Minute Wake Multiplexer (`v4.12.0`)

Sources: [spec.md](./spec.md), [design.md](./design.md)

## Task 1: Claim CLI

- [ ] Complete the work and its applicable checks.
- Covers: REQ-096 / AC-096-1, AC-096-2
- Files: `scripts/collab_worker.py`, `tests/test_collab_worker_mcp.py`
- Dependencies: None
- Blocked by: None
- Work: Wire `claim-chapter` into `run_mcp_command` (`POST /api/v1/books/{book_slug}/chapters/{chapter}/claim`) and `build_parser()`; test `200` claim success and `409` contention response.
- Completion evidence: Not executed.

## Task 2: Wake runner

- [ ] Complete the work and its applicable checks.
- Covers: REQ-096 / AC-096-1, AC-096-2; REQ-097 / AC-097-1, AC-097-2; REQ-098 / AC-098-1, AC-098-2; REQ-099 / AC-099-1, AC-099-2
- Files: `scripts/collab_wake.py`, `tests/test_collab_wake.py`
- Dependencies: Task 1
- Blocked by: None
- Work: Implement `extract_candidates` (including `role="all"` and `books_pending_approval` for `agent_admin`), `RoleLockManager` (`wake.<role>.lock` and `slot.{0..K-1}.lock`), `WakeStateStore` (`handled` fingerprints, `no_state_transition` detection, and `2`-strike quarantine), `COLLAB_KEY_*` env stripping, active-only heartbeats, `killpg` timeout handling, and `--once` / `--watch --interval 900` / `--max-units-per-tick 2`.
- Completion evidence: Not executed.

## Task 3: OS timers

- [ ] Complete the work and its applicable checks.
- Covers: REQ-099 / AC-099-1
- Files: `docs/deploy/com.vinhthang.collab-wake.plist`, `docs/deploy/collab-wake.service`, `docs/deploy/collab-wake.timer`, `docs/specs/INDEX.md`
- Dependencies: Task 2
- Blocked by: None
- Work: Add `900s` (`15m`) scheduler templates under `docs/deploy/` and keep `2026-12-08-collab-wake-multiplexer` (`REQ-096..REQ-099`, `ADR-049`) synchronized in `docs/specs/INDEX.md`.
- Completion evidence: Not executed.

## Gate 2: traceability and readiness

| Requirement | AC | ADR or rationale | Design | Task | Planned verification | Status / reason |
| --- | --- | --- | --- | --- | --- | --- |
| REQ-096 | AC-096-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-over-per-agent-llm-crons) | [Components](./design.md#components) | [Task 1](#task-1-claim-cli), [Task 2](#task-2-wake-runner) | [AC-096-1](./verification.md#ac-096-1-req-096) | PASS — Selector filters and REST pre-claim mapped. |
| REQ-096 | AC-096-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-over-per-agent-llm-crons) | [Interfaces](./design.md#interfaces-and-flow) | [Task 1](#task-1-claim-cli), [Task 2](#task-2-wake-runner) | [AC-096-2](./verification.md#ac-096-2-req-096) | PASS — HTTP 409 fallthrough covered. |
| REQ-097 | AC-097-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-over-per-agent-llm-crons) | [Interfaces](./design.md#interfaces-and-flow) | [Task 2](#task-2-wake-runner) | [AC-097-1](./verification.md#ac-097-1-req-097) | PASS — Per-role and K-slot non-blocking locks covered. |
| REQ-097 | AC-097-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-over-per-agent-llm-crons) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-wake-runner) | [AC-097-2](./verification.md#ac-097-2-req-097) | PASS — Stalled fingerprint quarantine and state hygiene covered. |
| REQ-098 | AC-098-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-over-per-agent-llm-crons) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-wake-runner) | [AC-098-1](./verification.md#ac-098-1-req-098) | PASS — Active-only heartbeats and env stripping covered. |
| REQ-098 | AC-098-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-over-per-agent-llm-crons) | [Boundaries](./design.md#boundaries-and-recovery) | [Task 2](#task-2-wake-runner) | [AC-098-2](./verification.md#ac-098-2-req-098) | PASS — Process-group timeout killpg covered. |
| REQ-099 | AC-099-1 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-over-per-agent-llm-crons) | [Interfaces](./design.md#interfaces-and-flow) | [Task 2](#task-2-wake-runner), [Task 3](#task-3-os-timers) | [AC-099-1](./verification.md#ac-099-1-req-099) | PASS — 900s cadence, unit chaining, and OS templates covered. |
| REQ-099 | AC-099-2 | [ADR-049](./decisions.md#adr-049-single-zero-llm-15-minute-http-multiplexer-with-per-role-locks-over-per-agent-llm-crons) | [Components](./design.md#components) | [Task 2](#task-2-wake-runner) | [AC-099-2](./verification.md#ac-099-2-req-099) | PASS — CLI argument bounds covered. |

- Backward scope check: PASS — Every component in design.md and Task 1..Task 3 in tasks.md serves REQ-096..REQ-099 with zero gold-plating.
- Reference and catalog consistency: PASS — All relative links, anchors, and docs/specs/INDEX.md IDs (REQ-096..REQ-099, ADR-049) match.
