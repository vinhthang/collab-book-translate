# Decisions: Zero-LLM 15-Minute Wake Multiplexer

Governing specification: [spec.md](./spec.md)

## Architectural rationale

- Governs: REQ-096, REQ-097, REQ-098, REQ-099, REQ-100

The wake dispatcher separates cheap HTTP task discovery from expensive headless LLM agent execution while preserving per-role lock independence, credential isolation, and honest `/admin#agents` presence windows on `v4.11.0`.

## ADR-049: Single Zero-LLM 15-Minute HTTP Multiplexer with Per-Role Locks and In-Process K-Slot Dispatch

- Governs: REQ-096, REQ-097, REQ-098, REQ-099, REQ-100
- State: Proposed
- Context and constraints: Four distinct roles (`tech_admin`, `agent_admin`, `reviewer`, `translator`) share `collab.vinhthang.dev/mcp` under `reviewer != author` and orthogonal RBAC. A `15-minute` (`900s`) wake latency is acceptable, clients often run behind workstation NAT, idle token spend must be zero, one busy role must not block a different idle role from waking, and a single OS timer (`launchd`/`systemd`) will not launch overlapping invocations while an earlier run is active.
- Viable options:
  1. **In-process poll-all + concurrent `K`-slot dispatch (`collab_wake.py`) with single OS timer (`900s`)**: Probes `wake.<role>.lock`, polls `GET /api/v1/tasks` across all idle roles first (keeping every idle role's presence warm), cross-checks `GET /api/v1/books` when `pending_admin_approval` rows exist, pre-claims safely with post-claim baseline `fingerprint` refresh, and dispatches up to `K` distinct idle roles concurrently in an in-process worker pool under per-role + `K`-slot `flock` locks with a single `launchd` plist and single `systemd` timer (`OnBootSec=1m`, `OnUnitActiveSec=15m`).
  2. **Synchronous single-role `--once` with `K` parallel OS timer instances (`collab-wake@{0..K-1}` / multiple plists)**: Relies on OS schedulers to overlap `K` separate invocations; higher installation complexity and uneven role polling when `K` slots are saturated.
  3. **Four per-agent LLM cron automations or single global `flock` + inbound NAT webhook**: Either burns idle LLM tokens on empty polls or starves idle roles behind long runs and fails behind workstation NAT.
- Decision: Choose Option 1 (confirmed by owner `A1`).
- Costs and risks: Up to `15m` wakeup latency on new external tasks (accepted by owner; internal `translator -> reviewer` latency is `0s` via wave-2 chaining under `--max-units-per-tick 2`); a single `collab_wake.py` process remains alive for up to `run_timeout_seconds` (`900s`) per wave.
- Rejected alternatives: Option 2 multiplies scheduler units and skews idle-poll presence; Option 3 wastes idle tokens or breaks concurrency/NAT traversal.
- Affected components: `scripts/collab_worker.py`, `scripts/collab_wake.py`, `docs/deploy/*`, `tests/{test_collab_worker_mcp,test_collab_wake}.py`.

## ADR-050: Workstream-Aware Zero-LLM Background Resubmit for Operational Remediation

- Governs: REQ-100
- State: Proposed
- Context and constraints: `collab-mcp` `v4.11.0` sets `status = "remediation_required"` on infrastructure failures: `F1` background Git-sync errors (`service.py#L2664`), foreground review errors (`L2690`), operational specialist failures (`L2555`), and `_sweep_stale_evaluating` (`db.py#L1542`, `service.py#L850-L854`). Under `A3`, server behavior stays frozen, yet `list_tasks` exposes these rows in `revisions_needed`. Two critical constraints apply: (1) synchronous `submit-translation` uses `httpx.Client(timeout=180.0)` (`collab_worker.py#L35`) whereas a review round can run up to `EVALUATING_STALE_SECONDS = 480.0` (`service.py#L61`), while `POST /api/v1/submissions` already supports `"background": True` (`app.py#L2199`); (2) `_sweep_stale_evaluating` leaves `workstream_id` non-empty, so resubmitting reuses the workstream (`service.py#L2506-L2512`), consuming a counted round and risking `escalated_to_admin` or racing an active remote round.
- Viable options:
  1. **Workstream-aware zero-LLM `--background` resubmit (`REQ-100`)**: Classify by `workstream_id` and operational `judge_summary` prefixes; for `workstream_id == ""` (round uncounted), allow up to `max_ops_retries` (default `2`) `submit-translation --background` (`202`) calls; for `workstream_id != ""` stale evaluations, allow at most `1` background resubmit only after `stale_eval_cooldown_seconds` (`300s`) and when `round_number + 1 < max_rounds`. Track `ops_retries` with `1800s` post-absence pruning and exclude operational retries from `runs_today`.
  2. **Dispatch an LLM translator runner or run synchronous `submit-translation`**: Burns LLM tokens, risks rewriting a passing translation (`F1`), and hits `180s` client timeouts on long chapters.
  3. **Skip all operational `remediation_required` rows**: Leaves chapters permanently stuck because the server has no auto-retry worker.
- Decision: Choose Option 1.
- Costs and risks: Prefix matching couples to server `v4.11.0` message strings (mitigated by the `AC-096-3` AST conformance test); a `202` background retry completes asynchronously so `ch01` retries must suppress wave-2 `seed:{slug}` within the same tick.
- Rejected alternatives: Option 2 wastes tokens, corrupts passing chapters, and times out; Option 3 strands chapters indefinitely.
- Affected components: `scripts/collab_worker.py`, `scripts/collab_wake.py`, `tests/{test_collab_worker_mcp,test_collab_wake}.py`.

## Gate 1: normative review

| Check | Status | Evidence / required correction |
| --- | --- | --- |
| Codebase grounding | PASS | Verified `main` (`v4.11.0`, `fadeefa`): `collab_worker.py` (`main`, `run_mcp_command`, `L35` timeout `180.0`, `get-submission`, `submit-translation`); `app.py` (`api_claim_chapter`, `GET /api/v1/books`, `L2178-L2200` `background` param); `auth.py::resolve_auth` (`L209`); `db.py` (`claim_bug_report`, `add_peer_review`, `L1471` `pending_seed`, `L1542` stale sweep preserves `workstream_id`); `git_sync.py#L400-L415`; `service.py` (`L61`, `L76-L95`, `L675-L680`, `L850-L854`, `L948-L949`, `L1119-L1314`, `L2339-L2342`, `L2506-L2512`, `L2554-L2561`, `L2586`, `L2641-L2696`, `L2942-L3019`, `L3133-L3137`); `presence.py` (`300s`/`1800s`); `README.md` (`L95`); `SKILL.md` (`L17`). |
| Attributable intent and explicit scope | PASS | Directly reflects `2026-12-08` `15m` cadence approval, `2026-12-10` owner decisions `A1`–`A3`, and `2026-12-10` code-review + `spec-review` P1/P2 fixes scoped to client safeguards plus follow-up spec list. |
| Observable requirements and meaningful acceptance criteria | PASS | `REQ-096..REQ-100` specify `claim-chapter` & `--background`, allowlists & `ignored_statuses`, `--once`/`--watch` `role_mismatch`, AST conformance (`AC-096-3`), LLM-only `runs_today` (`REQ-097`), `workstream_id`-aware `operational_retry` with cooldown/round-margin/`1800s` pruning (`REQ-100`), env stripping, `shell=False`, and full CLI bounds. |
| Assumptions and owner-deferred questions are explicit | PASS | Host CLI, env var, foreign expired `in_progress` bug TTL, and `v4.11.0` operational prefix assumptions stated; zero `[PROVISIONAL]` items. |
| Architectural rationale respects requirements | PASS | `ADR-049` (`REQ-096..REQ-099`) and `ADR-050` (`REQ-100`) govern their requirements without contradiction under `A1`–`A3`. |
| IDs, references, and revision route are consistent | PASS | Allocates `REQ-096..REQ-100` and `ADR-049..ADR-050` sequentially above `INDEX.md` (`REQ-095` / `ADR-048`); in-place `Planning` amendment preserves `First entered In-Testing: Never`. |
