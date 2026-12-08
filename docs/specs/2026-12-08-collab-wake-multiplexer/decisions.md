# Decisions: Zero-LLM 15-Minute Wake Multiplexer (`v4.12.0`)

Governing specification: [spec.md](./spec.md)

## Architectural rationale

- Governs: REQ-096, REQ-097, REQ-098, REQ-099

The wake dispatcher separates cheap HTTP task discovery from expensive headless LLM agent execution while preserving per-role lock independence, credential isolation, and honest `/admin#agents` presence windows.

## ADR-049: Single Zero-LLM 15-Minute HTTP Multiplexer with Per-Role Locks over Per-Agent LLM Crons

- Governs: REQ-096, REQ-097, REQ-098, REQ-099
- State: Proposed
- Context and constraints: Four distinct roles (`tech_admin`, `agent_admin`, `reviewer`, `translator`) share `collab.vinhthang.dev/mcp` under `reviewer != author` and orthogonal RBAC. A `15-minute` (`900s`) wake latency is acceptable, clients often run behind workstation NAT, idle token spend must be zero, and one busy role must not block a different idle role from waking.
- Viable options:
  1. **Zero-LLM HTTP multiplexer (`collab_wake.py`) at `900s` (`15m`) cadence with per-role `flock` and `K`-slot semaphore**: Polls `GET /api/v1/tasks` in plain Python, omits idle `heartbeat` calls (so `900s` `GET /api/v1/tasks` naturally keeps sleeping agents in the `301..1800s` `Idle` bucket and flips dead timers to `Offline` after `30m`), pre-claims atomically via REST, enforces post-run fingerprint progress, and spawns env-isolated headless runners per idle role.
  2. **Four per-agent LLM cron automations**: Wakes 4 LLM conversations directly on cron to run MCP `list_tasks`.
  3. **Single global `flock` plus inbound webhook listener**: One lock across all roles plus local HTTP server expecting cloud callbacks.
- Decision: Choose Option 1.
- Costs and risks: Up to `15m` wakeup latency on new external tasks (accepted by owner; internal `translator -> reviewer` latency is `0s` via `--max-units-per-tick 2`).
- Rejected alternatives: Option 2 burns idle LLM tokens on empty polls; Option 3 starves idle `reviewer`/`tech_admin` roles behind long `translator` runs and fails across NAT without tunnels.
- Affected components: `scripts/collab_worker.py`, `scripts/collab_wake.py`, `docs/deploy/*`, `tests/{test_collab_worker_mcp,test_collab_wake}.py`.

## Gate 1: normative review

| Check | Status | Evidence / required correction |
| --- | --- | --- |
| Codebase grounding | PASS | Verified `origin/main` (`v4.11.0`) `app.py` (`api_claim_chapter`), `service.py` (`list_tasks` buckets including `books_pending_approval` and `role="all"` `revisions_needed` rule), `presence.py` (`300s`/`1800s` windows), and `collab_worker.py`. |
| Attributable intent and explicit scope | PASS | Directly reflects owner's `15m` latency approval and "new task -> idle agent wakes" invariant; non-goals exclude server edits and NAT webhooks. |
| Observable requirements and meaningful acceptance criteria | PASS | `REQ-096..REQ-099` define exact status filters, fingerprint progress checks, per-role plus `K`-slot `flock` behavior, env stripping, and `900s` CLI bounds. |
| Assumptions and owner-deferred questions are explicit | PASS | Local CLI and env var assumptions stated; zero `[PROVISIONAL]` items. |
| Architectural rationale respects requirements | PASS | `ADR-049` governs `REQ-096..REQ-099` without contradiction. |
| IDs, references, and revision route are consistent | PASS | Allocates `REQ-096..REQ-099` and `ADR-049` sequentially above `origin/main` `INDEX.md` (`REQ-095` / `ADR-048`). |
