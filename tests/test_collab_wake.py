"""TDD tests for 2026-12-08-collab-wake-multiplexer (REQ-096..REQ-100, ADR-049..ADR-050)."""

from __future__ import annotations

import ast
import fcntl
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

import scripts.collab_wake as wake_mod


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _empty_tasks(role: str = "contributor", handle: str = "bot", tier: str = "AGENT_KEY") -> Dict[str, Any]:
    return {
        "success": True,
        "status_code": 200,
        "caller": {"tier": tier, "handle": handle, "agent_role": role},
        "books_pending_approval": [],
        "books_pending_parse": [],
        "books_pending_seed": [],
        "open_chapters": [],
        "revisions_needed": [],
        "peer_review_candidates": [],
        "peer_review_total": 0,
        "peer_review_limit": 200,
        "peer_review_offset": 0,
        "peer_review_has_more": False,
        "open_bug_reports": [],
        "accepted_bug_reports": [],
    }


def _configure_role_env(monkeypatch, roles: Dict[str, str]) -> None:
    for env_name in (
        "COLLAB_KEY_TECH_ADMIN",
        "COLLAB_KEY_ADMIN",
        "COLLAB_KEY_REVIEWER",
        "COLLAB_KEY_TRANSLATOR",
        "COLLAB_ADMIN_TOKEN",
        "COLLAB_AGENT_KEY",
    ):
        monkeypatch.delenv(env_name, raising=False)
    mapping = {
        "tech_admin": "COLLAB_KEY_TECH_ADMIN",
        "agent_admin": "COLLAB_KEY_ADMIN",
        "reviewer": "COLLAB_KEY_REVIEWER",
        "translator": "COLLAB_KEY_TRANSLATOR",
    }
    for role, key in roles.items():
        monkeypatch.setenv(mapping[role], key)


# ---------------------------------------------------------------------------
# AC-096-1: selector_filters (queue detection, priority, peer gating, pruning)
# ---------------------------------------------------------------------------

def test_ac_096_1_selector_filters_all_roles_and_peer_gating(tmp_path: Path, monkeypatch):
    """Verify all 4 roles extraction, priority, peer gating, shadowing, and pruning."""
    _configure_role_env(
        monkeypatch,
        {
            "tech_admin": "k-tech",
            "agent_admin": "k-admin",
            "reviewer": "k-rev",
            "translator": "k-trans",
        },
    )

    tech_tasks = _empty_tasks(role="tech_admin", handle="tech-bot")
    tech_tasks["accepted_bug_reports"] = [
        {"id": "b1", "status": "accepted", "pr_url": "", "claimed_by": "", "updated_at": "2026-12-10T01:00:00Z"},
        {"id": "b2", "status": "in_progress", "pr_url": "", "claimed_by": "agent:tech-bot", "updated_at": "2026-12-10T01:00:00Z"},
        {"id": "b3", "status": "in_progress", "pr_url": "", "claimed_by": "agent:other-bot", "updated_at": "2026-12-10T01:00:00Z"},
        {"id": "b4", "status": "in_progress", "pr_url": "https://github.com/org/repo/pull/9", "claimed_by": "agent:tech-bot", "updated_at": "2026-12-10T01:00:00Z"},
    ]
    ignored: Dict[str, int] = {}
    tech_cands = wake_mod.extract_candidates(
        role="tech_admin",
        tasks_payload=tech_tasks,
        book_approval_modes={},
        in_flight_ch01_slugs=set(),
        ignored_statuses=ignored,
    )
    assert [c["item_key"] for c in tech_cands] == ["bug:b1", "bug:b2"]
    assert tech_cands[0]["needs_preclaim"] is True
    assert tech_cands[1]["needs_preclaim"] is False
    assert tech_cands[0]["fingerprint"] == "bug:b1:accepted::2026-12-10T01:00:00Z"

    # agent_admin priority: approve_intake -> parse -> revisions_needed (ahead of seed!) -> seed (skip ch01 rev & in_flight) -> triage -> peer admin_review
    admin_tasks = _empty_tasks(role="agent_admin", handle="admin-bot")
    admin_tasks["books_pending_approval"] = [{"slug": "book-a", "source_bytes": 100, "proposed_chapter_count": 3}]
    admin_tasks["books_pending_parse"] = [{"slug": "book-b", "source_bytes": 200, "proposed_chapter_count": 0}]
    admin_tasks["revisions_needed"] = [
        {"id": "sub-ch01", "book_slug": "book-seed-rev", "chapter_id": "ch01", "status": "remediation_required", "round_number": 1, "max_rounds": 3, "updated_at": "2026-12-10T02:00:00Z", "judge_summary": "Fix tone", "workstream_id": "ws-1"},
        {"id": "sub-capped", "book_slug": "book-capped", "chapter_id": "ch01", "status": "remediation_required", "round_number": 3, "max_rounds": 3, "updated_at": "2026-12-10T02:00:00Z", "judge_summary": "Fix tone", "workstream_id": "ws-2"},
    ]
    admin_tasks["books_pending_seed"] = [
        {"slug": "book-seed-rev", "total_chapters": 5},
        {"slug": "book-in-flight", "total_chapters": 5},
        {"slug": "book-seed-ok", "total_chapters": 5},
    ]
    admin_tasks["open_bug_reports"] = [
        {"id": "bug-open", "status": "open", "updated_at": "2026-12-10T03:00:00Z"},
        {"id": "bug-acc", "status": "accepted", "updated_at": "2026-12-10T03:00:00Z"},
    ]
    admin_tasks["peer_review_candidates"] = [
        {"id": "sub-peer", "book_slug": "peer-book", "chapter_id": "ch02", "status": "pending_admin_approval", "round_number": 1, "updated_at": "2026-12-10T04:00:00Z"},
        {"id": "sub-manual", "book_slug": "manual-book", "chapter_id": "ch02", "status": "pending_admin_approval", "round_number": 1, "updated_at": "2026-12-10T04:00:00Z"},
        {"id": "sub-auto", "book_slug": "auto-book", "chapter_id": "ch02", "status": "pending_admin_approval", "round_number": 1, "updated_at": "2026-12-10T04:00:00Z"},
    ]
    admin_cands = wake_mod.extract_candidates(
        role="agent_admin",
        tasks_payload=admin_tasks,
        book_approval_modes={"peer-book": "peer", "manual-book": "manual", "auto-book": "auto"},
        in_flight_ch01_slugs={"book-in-flight"},
        ignored_statuses=ignored,
    )
    assert [c["item_key"] for c in admin_cands] == [
        "approve_intake:book-a",
        "parse:book-b",
        "admin_revise:sub-ch01",
        "seed:book-seed-ok",
        "triage:bug-open",
        "admin_review:sub-peer",
    ]

    # reviewer: strictly pending_review (accepted/remediation_required/pending_admin_approval yield 0)
    rev_tasks = _empty_tasks(role="contributor", handle="rev-bot")
    rev_tasks["peer_review_candidates"] = [
        {"id": "r-acc", "book_slug": "b", "chapter_id": "ch01", "status": "accepted", "round_number": 1, "updated_at": "t1"},
        {"id": "r-rem", "book_slug": "b", "chapter_id": "ch02", "status": "remediation_required", "round_number": 1, "updated_at": "t1"},
        {"id": "r-adm", "book_slug": "b", "chapter_id": "ch03", "status": "pending_admin_approval", "round_number": 1, "updated_at": "t1"},
        {"id": "r-ok", "book_slug": "b", "chapter_id": "ch04", "status": "pending_review", "round_number": 2, "updated_at": "t2"},
    ]
    rev_cands = wake_mod.extract_candidates(
        role="reviewer",
        tasks_payload=rev_tasks,
        book_approval_modes={},
        in_flight_ch01_slugs=set(),
        ignored_statuses=ignored,
    )
    assert [c["item_key"] for c in rev_cands] == ["review:r-ok"]
    assert rev_cands[0]["fingerprint"] == "review:r-ok:pending_review:2:t2"

    # translator: revisions_needed ahead of open_chapters; exclude claimed=True and revisions_needed pairs
    tr_tasks = _empty_tasks(role="contributor", handle="tr-bot")
    tr_tasks["revisions_needed"] = [
        {"id": "tr-rev", "book_slug": "b1", "chapter_id": "ch02", "status": "remediation_required", "round_number": 1, "max_rounds": 3, "updated_at": "t1", "judge_summary": "Fix idiom", "workstream_id": "ws-1"},
        {"id": "tr-maxed", "book_slug": "b1", "chapter_id": "ch03", "status": "remediation_required", "round_number": 3, "max_rounds": 3, "updated_at": "t1", "judge_summary": "Maxed", "workstream_id": "ws-2"},
    ]
    tr_tasks["open_chapters"] = [
        {"book_slug": "b1", "chapter_id": "ch02", "claimed": False},
        {"book_slug": "b1", "chapter_id": "ch03", "claimed": False},
        {"book_slug": "b1", "chapter_id": "ch04", "claimed": True},
        {"book_slug": "b1", "chapter_id": "ch05", "claimed": False},
    ]
    tr_cands = wake_mod.extract_candidates(
        role="translator",
        tasks_payload=tr_tasks,
        book_approval_modes={},
        in_flight_ch01_slugs=set(),
        ignored_statuses=ignored,
    )
    assert [c["item_key"] for c in tr_cands] == ["revise:tr-rev", "translate:b1:ch05"]
    assert tr_cands[1]["needs_preclaim"] is True


def test_ac_096_1_selector_filters_claim_bug_baseline_refresh_and_reopen_pruning(tmp_path: Path, monkeypatch):
    """claim-bug refreshes baseline fingerprint before spawn; re-opened chapter prunes stale handled entry."""
    _configure_role_env(monkeypatch, {"tech_admin": "k-tech", "translator": "k-trans"})
    state_dir = tmp_path / "state"
    store = wake_mod.WakeStateStore(state_dir)
    # Seed stale handled entry for translator ch05
    store.update(lambda s: s["handled"].update({"translate:b1:ch05": "translate:b1:ch05"}))

    calls: List[tuple[str, dict]] = []
    phase = {"step": 1}

    def fake_mcp(**kwargs):
        sub = kwargs["subcommand"]
        calls.append((sub, dict(kwargs)))
        if sub == "list-tasks":
            if kwargs["role"] == "tech_admin":
                t = _empty_tasks(role="tech_admin", handle="tech-bot")
                if phase["step"] == 1:
                    t["accepted_bug_reports"] = [
                        {"id": "b1", "status": "accepted", "pr_url": "", "claimed_by": "", "updated_at": "t0"}
                    ]
                else:
                    # After run, pr_url is set -> progressed!
                    t["accepted_bug_reports"] = [
                        {"id": "b1", "status": "in_progress", "pr_url": "https://github.com/org/r/pull/1", "claimed_by": "agent:tech-bot", "updated_at": "t2"}
                    ]
                return t
            if kwargs["role"] == "translator":
                t = _empty_tasks(role="contributor", handle="tr-bot")
                if phase["step"] == 1:
                    # ch05 temporarily absent -> prunes handled["translate:b1:ch05"]
                    t["open_chapters"] = []
                else:
                    # ch05 re-opens -> should wake!
                    t["open_chapters"] = [{"book_slug": "b1", "chapter_id": "ch05", "claimed": False}]
                return t
        if sub == "claim-bug":
            return {
                "success": True,
                "status_code": 200,
                "bug_report": {"id": "b1", "status": "in_progress", "pr_url": "", "claimed_by": "agent:tech-bot", "updated_at": "t1"},
            }
        if sub == "claim-chapter":
            return {"success": True, "status_code": 200, "book_slug": "b1", "chapter_id": "ch05"}
        if sub == "heartbeat":
            return {"success": True, "status_code": 200}
        return {"success": True, "status_code": 200}

    spawned_envs: List[Dict[str, str]] = []

    def fake_run_runner(argv, env, **kwargs):
        spawned_envs.append(dict(env))
        if env["COLLAB_WAKE_ROLE"] == "tech_admin":
            phase["step"] = 2
        return 0, "", ""

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", fake_run_runner)

    # Tick 1: tech_admin claims b1 (baseline fingerprint refreshed to t1/in_progress) and finishes; translator prunes ch05
    rc1, _ = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc1 == 0
    assert spawned_envs[0]["COLLAB_WAKE_FINGERPRINT"] == "bug:b1:in_progress::t1"
    state_after_1 = store.load()
    assert "translate:b1:ch05" not in state_after_1["handled"]
    assert state_after_1["handled"]["bug:b1"] == "bug:b1:in_progress::t1"

    # Tick 2: ch05 re-opened -> translator wakes!
    rc2, _ = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc2 == 0
    assert any(e["COLLAB_WAKE_ITEM_KEY"] == "translate:b1:ch05" for e in spawned_envs)


# ---------------------------------------------------------------------------
# AC-096-2: claim_fallthrough & transient poll errors
# ---------------------------------------------------------------------------

def test_ac_096_2_claim_fallthrough_and_transient_poll_error(tmp_path: Path, monkeypatch):
    """409 on claim-bug and 409/400/404 on claim-chapter fall through with 0 failure penalty; 5xx poll keeps state.handled."""
    _configure_role_env(monkeypatch, {"tech_admin": "k-tech", "translator": "k-trans", "reviewer": "k-rev"})
    state_dir = tmp_path / "state"
    store = wake_mod.WakeStateStore(state_dir)
    store.update(lambda s: s["handled"].update({"review:keep-me": "review:keep-me:pending_review:1:t0"}))

    chapter_codes = iter([409, 400, 404])
    chapter_codes_seen: List[int] = []

    def fake_mcp(**kwargs):
        sub = kwargs["subcommand"]
        if sub == "list-tasks":
            if kwargs["role"] == "tech_admin":
                t = _empty_tasks(role="tech_admin", handle="tech-bot")
                t["accepted_bug_reports"] = [{"id": "b-race", "status": "accepted", "pr_url": "", "claimed_by": "", "updated_at": "t0"}]
                return t
            if kwargs["role"] == "translator":
                t = _empty_tasks(role="contributor", handle="tr-bot")
                t["open_chapters"] = [
                    {"book_slug": "bk", "chapter_id": "ch01", "claimed": False},
                    {"book_slug": "bk", "chapter_id": "ch02", "claimed": False},
                    {"book_slug": "bk", "chapter_id": "ch03", "claimed": False},
                ]
                return t
            if kwargs["role"] == "reviewer":
                return {"success": False, "status_code": 502, "error": "502 Bad Gateway"}
        if sub == "claim-bug":
            return {"success": False, "status_code": 409, "error": "Already claimed"}
        if sub == "claim-chapter":
            code = next(chapter_codes, 404)
            chapter_codes_seen.append(code)
            return {"success": False, "status_code": code, "error": f"HTTP {code}"}
        return {"success": True, "status_code": 200}

    spawn_count = {"n": 0}

    def fake_run_runner(*args, **kwargs):
        spawn_count["n"] += 1
        return 0, "", ""

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", fake_run_runner)

    rc, _ = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=2,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc == 0
    assert chapter_codes_seen == [409, 400, 404]
    assert spawn_count["n"] == 0
    st = store.load()
    assert st["failures"] == {}
    # Transient 502 on reviewer must NOT prune reviewer's handled entries!
    assert st["handled"]["review:keep-me"] == "review:keep-me:pending_review:1:t0"


# ---------------------------------------------------------------------------
# AC-096-3: status_allowlist, role_mismatch, server_literal_conformance
# ---------------------------------------------------------------------------

def test_ac_096_3_status_allowlist_blocks_human_only_and_unknown_statuses():
    """All non-allowlisted statuses yield 0 candidates and increment ignored_statuses."""
    bad_statuses = [
        "escalated_to_admin",
        "evaluating",
        "flagged_security",
        "superseded",
        "rejected",
        "mystery_future_status",
    ]
    tasks = _empty_tasks(role="contributor", handle="rev-bot")
    tasks["peer_review_candidates"] = [
        {"id": f"s-{i}", "book_slug": "b", "chapter_id": f"ch0{i}", "status": st, "round_number": 1, "updated_at": "t1"}
        for i, st in enumerate(bad_statuses, start=1)
    ]
    ignored: Dict[str, int] = {}
    cands = wake_mod.extract_candidates(
        role="reviewer",
        tasks_payload=tasks,
        book_approval_modes={},
        in_flight_ch01_slugs=set(),
        ignored_statuses=ignored,
    )
    assert cands == []
    for st in bad_statuses:
        assert ignored.get(st, 0) == 1


def test_ac_096_3_role_mismatch_once_and_watch(tmp_path: Path, monkeypatch, caplog):
    """agent_admin receiving contributor role logs role_mismatch (no secret), exits 1 under --once if 0 units succeed (0 if another succeeds), and keeps --watch alive."""
    _configure_role_env(monkeypatch, {"agent_admin": "secret-admin-key-xyz"})
    state_dir = tmp_path / "state"

    def fake_mcp_only_admin(**kwargs):
        if kwargs["subcommand"] == "list-tasks":
            return _empty_tasks(role="contributor", handle="unpromoted-bot")
        return {"success": True, "status_code": 200}

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp_only_admin)
    caplog.clear()
    rc_fail, summary_fail = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=2,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc_fail == 1
    assert "agent_admin" in summary_fail["role_mismatches"]
    assert "secret-admin-key-xyz" not in caplog.text
    assert "secret-admin-key-xyz" not in json.dumps(summary_fail)

    # When another slot succeeds in the same tick, --once exits 0 while preserving role_mismatch in summary
    _configure_role_env(monkeypatch, {"agent_admin": "secret-admin-key-xyz", "reviewer": "k-rev"})
    rev_done = {"done": False}

    def fake_mcp_mixed(**kwargs):
        sub = kwargs["subcommand"]
        if sub == "list-tasks":
            if kwargs["role"] == "all":
                return _empty_tasks(role="contributor", handle="unpromoted-bot")
            t = _empty_tasks(role="contributor", handle="rev-bot")
            if not rev_done["done"]:
                t["peer_review_candidates"] = [
                    {"id": "r1", "book_slug": "b", "chapter_id": "ch01", "status": "pending_review", "round_number": 1, "updated_at": "t1"}
                ]
            return t
        return {"success": True, "status_code": 200}

    def fake_runner(*args, **kwargs):
        rev_done["done"] = True
        return 0, "", ""

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp_mixed)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", fake_runner)
    rc_ok, summary_ok = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=2,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc_ok == 0
    assert "agent_admin" in summary_ok["role_mismatches"]

    # --watch stays alive across ticks despite role_mismatch
    _configure_role_env(monkeypatch, {"agent_admin": "secret-admin-key-xyz"})
    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp_only_admin)
    sleeps: List[int] = []
    ticks_seen = wake_mod.run_watch_loop(
        mcp_url="http://testserver",
        state_dir=state_dir,
        interval=900,
        max_units_per_tick=2,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
        max_ticks=2,
        sleep_fn=lambda s: sleeps.append(s),
    )
    assert ticks_seen == 2
    assert sleeps == [900]


def test_ac_096_3_server_literal_conformance():
    """AST conformance check on scripts/mcp_server/service.py for list_tasks buckets/statuses and REQ-100 prefixes."""
    service_path = Path(__file__).resolve().parent.parent / "scripts" / "mcp_server" / "service.py"
    tree = ast.parse(service_path.read_text(encoding="utf-8"), filename=str(service_path))

    class_node = next(
        n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "CollabMcpService"
    )
    methods = {n.name: n for n in class_node.body if isinstance(n, ast.FunctionDef)}
    assert "list_tasks" in methods
    assert "submit_translation" in methods
    assert "_sweep_stale_evaluating" in methods

    def _string_constants(node: ast.AST) -> List[str]:
        return [
            n.value
            for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ]

    list_tasks_strings = set(_string_constants(methods["list_tasks"]))
    expected_buckets = {
        "caller",
        "books_pending_approval",
        "books_pending_parse",
        "books_pending_seed",
        "open_chapters",
        "revisions_needed",
        "peer_review_candidates",
        "peer_review_has_more",
        "open_bug_reports",
        "accepted_bug_reports",
    }
    assert expected_buckets.issubset(list_tasks_strings)

    expected_statuses = {
        "open",
        "accepted",
        "in_progress",
        "pending_approval",
        "approved_pending_parse",
        "seeding",
        "remediation_required",
        "pending_review",
        "pending_admin_approval",
    }
    assert expected_statuses.issubset(list_tasks_strings)

    submit_and_sweep_strings = _string_constants(methods["submit_translation"]) + _string_constants(
        methods["_sweep_stale_evaluating"]
    )
    assert len(wake_mod.OPERATIONAL_PREFIXES) == 4
    # REQ-106 retired the age-based "Evaluation timed out (" sweep; the dispatcher keeps the prefix only to
    # recognise legacy rows, so the server must no longer emit it.
    retired = "Evaluation timed out ("
    for prefix in wake_mod.OPERATIONAL_PREFIXES:
        found = any(s.startswith(prefix) or prefix in s for s in submit_and_sweep_strings)
        assert found is (prefix != retired), (
            f"Operational prefix {prefix!r} presence mismatch in CollabMcpService AST literals"
        )


# ---------------------------------------------------------------------------
# AC-097-1: per_role_lock_and_parallel_slots
# ---------------------------------------------------------------------------

def test_ac_097_1_per_role_lock_and_parallel_slots(tmp_path: Path, monkeypatch):
    """Busy translator lock does not block polling & concurrent K=2 dispatch; daily cap still polls & runs operational_retry."""
    _configure_role_env(
        monkeypatch,
        {"tech_admin": "k-tech", "reviewer": "k-rev", "translator": "k-trans"},
    )
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True, exist_ok=True)

    # Hold wake.translator.lock externally
    tr_lock_fd = os.open(str(state_dir / "wake.translator.lock"), os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(tr_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        polled_roles: List[str] = []
        active_barrier = threading.Barrier(2, timeout=3.0)
        both_concurrent = {"ok": False}
        done_roles: set[str] = set()

        def fake_mcp(**kwargs):
            sub = kwargs["subcommand"]
            if sub == "list-tasks":
                r = kwargs["role"]
                polled_roles.append(r)
                if r == "tech_admin":
                    t = _empty_tasks(role="tech_admin", handle="tech-bot")
                    if "tech_admin" not in done_roles:
                        t["accepted_bug_reports"] = [
                            {"id": "b1", "status": "in_progress", "pr_url": "", "claimed_by": "agent:tech-bot", "updated_at": "t1"}
                        ]
                    return t
                if r == "reviewer":
                    t = _empty_tasks(role="contributor", handle="rev-bot")
                    if "reviewer" not in done_roles:
                        t["peer_review_candidates"] = [
                            {"id": "r1", "book_slug": "bk", "chapter_id": "ch01", "status": "pending_review", "round_number": 1, "updated_at": "t1"}
                        ]
                    return t
                return _empty_tasks()
            return {"success": True, "status_code": 200}

        def fake_runner(argv, env, **kwargs):
            active_barrier.wait()
            both_concurrent["ok"] = True
            done_roles.add(env["COLLAB_WAKE_ROLE"])
            return 0, "", ""

        monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
        monkeypatch.setattr(wake_mod, "_run_subprocess_runner", fake_runner)

        rc, summary = wake_mod.run_tick(
            mcp_url="http://testserver",
            state_dir=state_dir,
            max_units_per_tick=2,
            max_parallel_roles=2,
            max_runs_per_day=40,
            run_timeout_seconds=60,
            max_ops_retries=2,
            stale_eval_cooldown_seconds=300,
            runner="claude",
            runner_cmd="",
            dry_run=False,
        )
        assert rc == 0
        assert both_concurrent["ok"] is True
        assert "translator" not in polled_roles
        # Both idle roles polled BEFORE dispatching
        assert polled_roles[:2] == ["tech_admin", "reviewer"]
        assert summary["dispatched_count"] == 2
    finally:
        fcntl.flock(tr_lock_fd, fcntl.LOCK_UN)
        os.close(tr_lock_fd)

    # Exhausted K slots exits 0 immediately without spawning
    slot0 = os.open(str(state_dir / "slot.0.lock"), os.O_CREAT | os.O_RDWR, 0o600)
    slot1 = os.open(str(state_dir / "slot.1.lock"), os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(slot0, fcntl.LOCK_EX | fcntl.LOCK_NB)
    fcntl.flock(slot1, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        spawns = {"n": 0}
        monkeypatch.setattr(wake_mod, "_run_subprocess_runner", lambda *a, **k: (spawns.__setitem__("n", spawns["n"] + 1) or 0, "", ""))
        rc_sat, summary_sat = wake_mod.run_tick(
            mcp_url="http://testserver",
            state_dir=state_dir,
            max_units_per_tick=2,
            max_parallel_roles=2,
            max_runs_per_day=40,
            run_timeout_seconds=60,
            max_ops_retries=2,
            stale_eval_cooldown_seconds=300,
            runner="claude",
            runner_cmd="",
            dry_run=False,
        )
        assert rc_sat == 0
        assert spawns["n"] == 0
    finally:
        for fd in (slot0, slot1):
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    # Daily LLM cap exhausted: still polls idle roles AND executes eligible zero-LLM operational_retry, 0 LLM spawns
    store = wake_mod.WakeStateStore(state_dir)
    store.update(lambda s: s.update({"runs_today": 40, "handled": {}, "failures": {}, "ops_retries": {}}))
    polled_at_cap: List[str] = []
    llm_spawns = {"n": 0}
    ops_submits = {"n": 0}

    def fake_mcp_at_cap(**kwargs):
        sub = kwargs["subcommand"]
        if sub == "list-tasks":
            polled_at_cap.append(kwargs["role"])
            if kwargs["role"] == "translator":
                t = _empty_tasks(role="contributor", handle="tr-bot")
                if ops_submits["n"] == 0:
                    t["revisions_needed"] = [
                        {
                            "id": "sub-ops-1",
                            "book_slug": "bk",
                            "chapter_id": "ch02",
                            "status": "remediation_required",
                            "round_number": 1,
                            "max_rounds": 3,
                            "workstream_id": "",
                            "judge_summary": "Background review round error: git push failed",
                            "updated_at": "2026-12-10T01:00:00Z",
                        }
                    ]
                return t
            if kwargs["role"] == "reviewer":
                t = _empty_tasks(role="contributor", handle="rev-bot")
                t["peer_review_candidates"] = [
                    {"id": "r-llm", "book_slug": "bk", "chapter_id": "ch03", "status": "pending_review", "round_number": 1, "updated_at": "t1"}
                ]
                return t
            return _empty_tasks(role=kwargs["role"])
        if sub == "get-submission":
            return {"success": True, "status_code": 200, "submission": {"id": "sub-ops-1", "translation_xml": "<segment/>", "engine_model": "gemini"}}
        if sub == "submit-translation":
            ops_submits["n"] += 1
            return {"success": True, "status_code": 202, "evaluating_in_background": True}
        return {"success": True, "status_code": 200}

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp_at_cap)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", lambda *a, **k: (llm_spawns.__setitem__("n", llm_spawns["n"] + 1) or 0, "", ""))

    rc_cap, _ = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=2,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc_cap == 0
    assert {"tech_admin", "reviewer", "translator"}.issubset(set(polled_at_cap))
    assert llm_spawns["n"] == 0
    assert ops_submits["n"] == 1
    assert store.load()["runs_today"] == 40


# ---------------------------------------------------------------------------
# AC-097-2: stalled_fingerprint_and_state_hygiene
# ---------------------------------------------------------------------------

def test_ac_097_2_stalled_fingerprint_and_state_hygiene(tmp_path: Path, monkeypatch):
    """rc==0 with unchanged post-claim fingerprint records no_state_transition -> quarantines on strike 2; new fingerprint resets; corrupt state rotates; zero secrets on disk."""
    _configure_role_env(monkeypatch, {"tech_admin": "super-secret-tech-key"})
    monkeypatch.setenv("COLLAB_ADMIN_TOKEN", "super-secret-admin-tok")
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True, exist_ok=True)

    # Corrupt state.json rotates cleanly
    (state_dir / "state.json").write_text("{corrupt-json", encoding="utf-8")
    store = wake_mod.WakeStateStore(state_dir)
    loaded = store.load()
    assert loaded["runs_today"] == 0
    assert (state_dir / "state.corrupt.json").is_file()

    bug_state = {"status": "accepted", "updated_at": "t0", "pr_url": ""}

    def fake_mcp(**kwargs):
        sub = kwargs["subcommand"]
        if sub == "list-tasks":
            t = _empty_tasks(role="tech_admin", handle="tech-bot")
            t["accepted_bug_reports"] = [
                {
                    "id": "b-stall",
                    "status": bug_state["status"],
                    "pr_url": bug_state["pr_url"],
                    "claimed_by": "agent:tech-bot" if bug_state["status"] == "in_progress" else "",
                    "updated_at": bug_state["updated_at"],
                }
            ]
            return t
        if sub == "claim-bug":
            bug_state["status"] = "in_progress"
            bug_state["updated_at"] = "t1"
            return {
                "success": True,
                "status_code": 200,
                "bug_report": {"id": "b-stall", "status": "in_progress", "pr_url": "", "claimed_by": "agent:tech-bot", "updated_at": "t1"},
            }
        return {"success": True, "status_code": 200}

    spawns = {"n": 0}

    def fake_runner(*args, **kwargs):
        spawns["n"] += 1
        return 0, "", ""

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", fake_runner)

    # Strike 1: claims accepted -> in_progress (t1), runner exits 0 but leaves bug at in_progress/t1/pr_url=""
    wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    st1 = store.load()
    assert st1["failures"]["bug:b-stall"]["count"] == 1
    assert st1["failures"]["bug:b-stall"]["reason"] == "no_state_transition"
    assert "bug:b-stall" not in st1["handled"]

    # Strike 2: still in_progress/t1 -> quarantines
    wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    st2 = store.load()
    assert st2["failures"]["bug:b-stall"]["count"] == 2
    assert st2["failures"]["bug:b-stall"]["quarantined_until"] > time.time()

    # Tick 3 while quarantined: 0 spawns
    spawns_before = spawns["n"]
    wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert spawns["n"] == spawns_before

    # New server fingerprint resets quarantine and wakes again!
    bug_state["updated_at"] = "t2"
    wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert spawns["n"] == spawns_before + 1

    # Secret hygiene: zero keys/tokens anywhere on disk in state_dir
    raw_state = (state_dir / "state.json").read_text(encoding="utf-8")
    assert "super-secret-tech-key" not in raw_state
    assert "super-secret-admin-tok" not in raw_state


# ---------------------------------------------------------------------------
# AC-098-1 & AC-098-2: no_idle_heartbeat_and_env_isolation, timeout_killpg, missing_runner
# ---------------------------------------------------------------------------

def test_ac_098_1_no_idle_heartbeat_and_env_isolation(tmp_path: Path, monkeypatch, capsys):
    """Empty polls send 0 heartbeats; --dry-run does 0 mutations; active run strips secrets and uses shell=False."""
    _configure_role_env(
        monkeypatch,
        {"reviewer": "rev-secret-1", "translator": "trans-secret-2"},
    )
    monkeypatch.setenv("COLLAB_ADMIN_TOKEN", "admin-secret-3")
    state_dir = tmp_path / "state"

    http_calls: List[str] = []

    def fake_mcp_empty(**kwargs):
        http_calls.append(kwargs["subcommand"])
        return _empty_tasks()

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp_empty)
    wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=2,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert "heartbeat" not in http_calls

    # --dry-run with actionable task: 0 claims, 0 heartbeats, 0 state.json writes, prints JSON
    http_calls.clear()
    dry_state_dir = tmp_path / "dry_state"

    def fake_mcp_with_work(**kwargs):
        http_calls.append(kwargs["subcommand"])
        if kwargs["subcommand"] == "list-tasks" and kwargs["role"] == "translator":
            t = _empty_tasks(role="contributor", handle="tr-bot")
            t["open_chapters"] = [{"book_slug": "bk;rm -rf /", "chapter_id": "ch01", "claimed": False}]
            return t
        return _empty_tasks()

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp_with_work)
    rc_dry, dry_summary = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=dry_state_dir,
        max_units_per_tick=2,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=True,
    )
    assert rc_dry == 0
    assert set(http_calls) == {"list-tasks"}
    assert not (dry_state_dir / "state.json").exists()
    assert dry_summary["selected"][0]["item_key"] == "translate:bk;rm -rf /:ch01"

    # Active run env isolation, argv construction (claude/codex/command), and heartbeats <= 140 chars
    env = wake_mod.build_isolated_env(
        os.environ,
        active_role_key="trans-secret-2",
        mcp_url="http://testserver",
        candidate={"role": "translator", "item_key": "translate:bk:ch01", "fingerprint": "translate:bk:ch01"},
    )
    assert "COLLAB_ADMIN_TOKEN" not in env
    assert "COLLAB_KEY_REVIEWER" not in env
    assert "COLLAB_KEY_TRANSLATOR" not in env
    assert env["COLLAB_AGENT_KEY"] == "trans-secret-2"
    assert env["COLLAB_WAKE_ROLE"] == "translator"

    assert wake_mod.build_runner_argv("claude", "", "do work") == ["claude", "-p", "do work"]
    assert wake_mod.build_runner_argv("codex", "", "do work") == ["codex", "exec", "do work"]
    assert wake_mod.build_runner_argv("command", "python3 -u worker.py --flag", "do work") == [
        "python3",
        "-u",
        "worker.py",
        "--flag",
    ]

    # Reviewer prompt explicitly demands APPROVE or CHANGES_REQUESTED (not COMMENT)
    rev_prompt = wake_mod.build_prompt({"role": "reviewer", "item_key": "review:s1", "raw": {"id": "s1", "book_slug": "bk", "chapter_id": "ch01"}})
    assert "APPROVE" in rev_prompt and "CHANGES_REQUESTED" in rev_prompt and "COMMENT" in rev_prompt

    # Verify Popen called with shell=False, start_new_session=True, and start/end heartbeats <= 140 chars
    hb_notes: List[str] = []
    popen_calls: List[dict] = []
    done = {"v": False}

    def fake_mcp_active(**kwargs):
        if kwargs["subcommand"] == "heartbeat":
            hb_notes.append(kwargs.get("resolution_note", ""))
            return {"success": True, "status_code": 200}
        if kwargs["subcommand"] == "list-tasks" and kwargs["role"] == "translator":
            t = _empty_tasks(role="contributor", handle="tr-bot")
            if not done["v"]:
                t["open_chapters"] = [{"book_slug": "bk", "chapter_id": "ch01", "claimed": False}]
            return t
        return {"success": True, "status_code": 200}

    class _FakeProc:
        pid = 12345
        returncode = 0

        def communicate(self, input=None, timeout=None):
            done["v"] = True
            return ("ok", "")

    def fake_popen(argv, **kwargs):
        popen_calls.append({"argv": argv, "kwargs": kwargs})
        return _FakeProc()

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp_active)
    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="command",
        runner_cmd="echo ok",
        dry_run=False,
    )
    assert len(popen_calls) == 1
    assert popen_calls[0]["kwargs"]["shell"] is False
    assert popen_calls[0]["kwargs"]["start_new_session"] is True
    assert len(hb_notes) == 2
    assert hb_notes[0].startswith("Working ")
    assert hb_notes[1].startswith("Finished ")
    assert all(len(n) <= 140 for n in hb_notes)


def test_ac_098_2_timeout_killpg_and_missing_runner(tmp_path: Path, monkeypatch):
    """Timeout kills child process group via os.killpg; missing binary records runner_spawn_error; locks release cleanly."""
    _configure_role_env(monkeypatch, {"reviewer": "k-rev"})
    state_dir = tmp_path / "state"
    hb_notes: List[str] = []

    def fake_mcp(**kwargs):
        if kwargs["subcommand"] == "heartbeat":
            hb_notes.append(kwargs.get("resolution_note", ""))
            return {"success": True, "status_code": 200}
        if kwargs["subcommand"] == "list-tasks":
            t = _empty_tasks(role="contributor", handle="rev-bot")
            t["peer_review_candidates"] = [
                {"id": "r-to", "book_slug": "bk", "chapter_id": "ch01", "status": "pending_review", "round_number": 1, "updated_at": "t1"}
            ]
            return t
        return {"success": True, "status_code": 200}

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)

    # 1. Real subprocess group sleeping -> killed via os.killpg on 1s timeout
    killpg_calls: List[int] = []
    real_killpg = os.killpg

    def spy_killpg(pgid, sig):
        killpg_calls.append(pgid)
        return real_killpg(pgid, sig)

    monkeypatch.setattr(os, "killpg", spy_killpg)
    wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=1,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="command",
        runner_cmd=f"{sys.executable} -c 'import time; time.sleep(30)'",
        dry_run=False,
    )
    assert len(killpg_calls) >= 1
    st = wake_mod.WakeStateStore(state_dir).load()
    assert st["failures"]["review:r-to"]["reason"] == "timeout"
    assert any(n.startswith("Failed review:r-to") for n in hb_notes)
    # Lock released cleanly
    locks = wake_mod.RoleLockManager(state_dir)
    assert locks.is_role_busy("reviewer") is False

    # 2. Missing runner binary -> runner_spawn_error
    state_dir2 = tmp_path / "state2"
    hb_notes.clear()
    wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir2,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=10,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="command",
        runner_cmd="nonexistent-binary-xyz-99999",
        dry_run=False,
    )
    st2 = wake_mod.WakeStateStore(state_dir2).load()
    assert st2["failures"]["review:r-to"]["reason"] == "runner_spawn_error"
    assert any(n.startswith("Failed review:r-to") for n in hb_notes)
    assert wake_mod.RoleLockManager(state_dir2).is_role_busy("reviewer") is False


# ---------------------------------------------------------------------------
# AC-099-1 & AC-099-2: default_900s_and_chain_units, cli_arg_bounds
# ---------------------------------------------------------------------------

def test_ac_099_1_default_900s_and_chain_units(tmp_path: Path, monkeypatch):
    """--watch defaults to 900s, wave-2 chains translator -> reviewer in one tick, and deploy templates match 900s/15m."""
    parser = wake_mod.build_parser()
    defaults = parser.parse_args([])
    assert defaults.interval == 900
    assert defaults.max_units_per_tick == 2
    assert defaults.max_parallel_roles == 2
    assert defaults.max_runs_per_day == 40
    assert defaults.run_timeout_seconds == 900
    assert defaults.max_ops_retries == 2
    assert defaults.stale_eval_cooldown_seconds == 300

    # Wave 1 translator completes -> Wave 2 immediately wakes reviewer in the same tick
    _configure_role_env(monkeypatch, {"reviewer": "k-rev", "translator": "k-trans"})
    state_dir = tmp_path / "state"
    stage = {"translated": False, "reviewed": False}

    def fake_mcp(**kwargs):
        sub = kwargs["subcommand"]
        if sub == "list-tasks":
            if kwargs["role"] == "translator":
                t = _empty_tasks(role="contributor", handle="tr-bot")
                if not stage["translated"]:
                    t["open_chapters"] = [{"book_slug": "bk", "chapter_id": "ch02", "claimed": False}]
                return t
            if kwargs["role"] == "reviewer":
                t = _empty_tasks(role="contributor", handle="rev-bot")
                if stage["translated"] and not stage["reviewed"]:
                    t["peer_review_candidates"] = [
                        {"id": "sub-new", "book_slug": "bk", "chapter_id": "ch02", "status": "pending_review", "round_number": 1, "updated_at": "t2"}
                    ]
                return t
        return {"success": True, "status_code": 200}

    ran_roles: List[str] = []

    def fake_runner(argv, env, **kwargs):
        r = env["COLLAB_WAKE_ROLE"]
        ran_roles.append(r)
        if r == "translator":
            stage["translated"] = True
        elif r == "reviewer":
            stage["reviewed"] = True
        return 0, "", ""

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", fake_runner)

    rc, summary = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=2,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc == 0
    assert ran_roles == ["translator", "reviewer"]
    assert summary["waves"] == 2

    # Verify single-instance 900s / 15m OS timer templates under docs/deploy/
    repo_root = Path(__file__).resolve().parent.parent
    plist_path = repo_root / "docs" / "deploy" / "com.vinhthang.collab-wake.plist"
    service_path = repo_root / "docs" / "deploy" / "collab-wake.service"
    timer_path = repo_root / "docs" / "deploy" / "collab-wake.timer"
    assert plist_path.is_file(), "Missing launchd plist template"
    assert service_path.is_file(), "Missing systemd service template"
    assert timer_path.is_file(), "Missing systemd timer template"

    plist_text = plist_path.read_text(encoding="utf-8")
    assert "<key>StartInterval</key>" in plist_text
    assert "<integer>900</integer>" in plist_text
    assert "collab_wake.py" in plist_text

    service_text = service_path.read_text(encoding="utf-8")
    assert "Type=oneshot" in service_text
    assert "collab_wake.py" in service_text

    timer_text = timer_path.read_text(encoding="utf-8")
    assert "OnBootSec=1m" in timer_text
    assert "OnUnitActiveSec=15m" in timer_text



@pytest.mark.parametrize(
    "bad_argv",
    [
        ["--interval", "10"],
        ["--max-units-per-tick", "9"],
        ["--max-units-per-tick", "0"],
        ["--max-parallel-roles", "5"],
        ["--max-parallel-roles", "0"],
        ["--max-runs-per-day", "0"],
        ["--run-timeout-seconds", "0"],
        ["--max-ops-retries", "6"],
        ["--max-ops-retries", "-1"],
        ["--stale-eval-cooldown-seconds", "-1"],
        ["--runner", "command"],
        ["--runner", "command", "--runner-cmd", "   "],
    ],
)
def test_ac_099_2_cli_arg_bounds(bad_argv: List[str]):
    """Invalid CLI bounds exit with code 2 and explicit error."""
    with pytest.raises(SystemExit) as exc:
        wake_mod.main(bad_argv)
    assert exc.value.code == 2


# ---------------------------------------------------------------------------
# AC-100-1 & AC-100-2: operational_retry, operational_retry_exhausted, ops_retry_bounds
# ---------------------------------------------------------------------------

def test_ac_100_1_operational_retry_background_ch01_and_dry_run(tmp_path: Path, monkeypatch):
    """Operational retries use zero-LLM --background 202, keep runs_today unchanged, suppress ch01 seed, skip wave 2 on 202-only wave, and work in --dry-run."""
    _configure_role_env(monkeypatch, {"agent_admin": "k-admin", "translator": "k-trans"})
    state_dir = tmp_path / "state"
    xml_body = '<segment id="S-0001"><original>Hi</original><translate>Chào</translate></segment>'
    submitted_payloads: List[dict] = []
    submitted_xmls: List[str] = []
    submitted_paths: List[Path] = []
    popen_calls = {"n": 0}
    admin_retried = {"v": False}
    tr_retried = {"v": False}

    stale_old_ts = datetime.fromtimestamp(time.time() - 600, tz=timezone.utc).isoformat()

    def fake_mcp(**kwargs):
        sub = kwargs["subcommand"]
        if sub == "list-tasks":
            if kwargs["role"] == "all":
                t = _empty_tasks(role="agent_admin", handle="admin-bot")
                if not admin_retried["v"]:
                    t["revisions_needed"] = [
                        {
                            "id": "sub-ch01-ops",
                            "book_slug": "seed-bk",
                            "chapter_id": "ch01",
                            "status": "remediation_required",
                            "round_number": 1,
                            "max_rounds": 3,
                            "workstream_id": "",
                            "judge_summary": "Background review round error: git push failed",
                            "updated_at": stale_old_ts,
                        }
                    ]
                t["books_pending_seed"] = [{"slug": "seed-bk", "total_chapters": 4}]
                return t
            if kwargs["role"] == "translator":
                t = _empty_tasks(role="contributor", handle="tr-bot")
                if not tr_retried["v"]:
                    t["revisions_needed"] = [
                        {
                            "id": "sub-stale-ok",
                            "book_slug": "active-bk",
                            "chapter_id": "ch02",
                            "status": "remediation_required",
                            "round_number": 1,
                            "max_rounds": 3,
                            "workstream_id": "ws-retained",
                            "judge_summary": "Evaluation timed out (> 480s); please re-submit.",
                            "updated_at": stale_old_ts,
                        }
                    ]
                return t
        if sub == "get-submission":
            return {
                "success": True,
                "status_code": 200,
                "submission": {
                    "id": kwargs["submission_id"],
                    "translation_xml": xml_body,
                    "engine_model": "gemini-3-pro",
                },
            }
        if sub == "submit-translation":
            submitted_payloads.append(dict(kwargs))
            p = Path(kwargs["translation_file"])
            submitted_paths.append(p)
            submitted_xmls.append(p.read_text(encoding="utf-8"))
            if kwargs["submission_id"] == "sub-ch01-ops":
                admin_retried["v"] = True
            if kwargs["submission_id"] == "sub-stale-ok":
                tr_retried["v"] = True
            return {"success": True, "status_code": 202, "evaluating_in_background": True}
        return {"success": True, "status_code": 200}

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", lambda *a, **k: (popen_calls.__setitem__("n", popen_calls["n"] + 1) or 0, "", ""))

    # 1. --dry-run emits action="operational_retry" with 0 get-submission/submit-translation/state writes
    dry_dir = tmp_path / "dry_ops"
    rc_dry, dry_sum = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=dry_dir,
        max_units_per_tick=2,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=True,
    )
    assert rc_dry == 0
    assert all(c["action"] == "operational_retry" for c in dry_sum["selected"])
    assert len(submitted_payloads) == 0
    assert not (dry_dir / "state.json").exists()

    # 2. Live execution: both operational retries execute with background=True, byte-identical XML, 0 Popen, 0 runs_today increment, wave==1 (no wave 2 on 202-only), temp files cleaned
    rc, summary = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=3,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc == 0
    assert popen_calls["n"] == 0
    assert summary["waves"] == 1
    assert len(submitted_payloads) == 2
    assert all(p["background"] is True for p in submitted_payloads)
    assert all(p["engine_model"] == "gemini-3-pro" for p in submitted_payloads)
    assert all(x == xml_body for x in submitted_xmls)
    assert all(not p.exists() for p in submitted_paths)
    st = wake_mod.WakeStateStore(state_dir).load()
    assert st["runs_today"] == 0
    assert xml_body not in (state_dir / "state.json").read_text(encoding="utf-8")


def test_ac_100_2_operational_retry_exhausted_and_ops_retry_bounds(tmp_path: Path, monkeypatch):
    """Stale-eval cooldown, round cap, exhaustion across updated_at changes, 1800s pruning, and HTTP error accounting."""
    _configure_role_env(monkeypatch, {"translator": "k-trans"})
    state_dir = tmp_path / "state"
    now = time.time()
    fresh_ts = datetime.fromtimestamp(now - 60, tz=timezone.utc).isoformat()
    old_ts = datetime.fromtimestamp(now - 600, tz=timezone.utc).isoformat()

    # 1. Retained workstream before cooldown -> stale_eval_cooldown_pending (0 resubmits, 0 Popen)
    # 2. Retained workstream at round_number + 1 >= max_rounds -> stale_eval_round_cap
    # 3. Exhausted ops_retries across updated_at change -> operational_retry_exhausted
    store = wake_mod.WakeStateStore(state_dir)
    store.update(
        lambda s: s["ops_retries"].update(
            {
                "sub-exhausted": {"role": "translator", "count": 2, "updated_at": now - 100},
                "sub-keep-recent": {"role": "translator", "count": 1, "updated_at": now - 500},
                "sub-prune-old": {"role": "translator", "count": 1, "updated_at": now - 1900},
            }
        )
    )

    submits = {"n": 0}
    popens = {"n": 0}

    def fake_mcp(**kwargs):
        if kwargs["subcommand"] == "list-tasks":
            t = _empty_tasks(role="contributor", handle="tr-bot")
            t["revisions_needed"] = [
                {
                    "id": "sub-cool",
                    "book_slug": "bk",
                    "chapter_id": "ch02",
                    "status": "remediation_required",
                    "round_number": 1,
                    "max_rounds": 3,
                    "workstream_id": "ws-1",
                    "judge_summary": "Evaluation timed out (> 480s); please re-submit.",
                    "updated_at": fresh_ts,
                },
                {
                    "id": "sub-round-cap",
                    "book_slug": "bk",
                    "chapter_id": "ch03",
                    "status": "remediation_required",
                    "round_number": 2,
                    "max_rounds": 3,
                    "workstream_id": "ws-2",
                    "judge_summary": "Evaluation timed out (> 480s); please re-submit.",
                    "updated_at": old_ts,
                },
                {
                    "id": "sub-exhausted",
                    "book_slug": "bk",
                    "chapter_id": "ch04",
                    "status": "remediation_required",
                    "round_number": 1,
                    "max_rounds": 3,
                    "workstream_id": "",
                    "judge_summary": "Review round error: timeout",
                    "updated_at": datetime.fromtimestamp(now, tz=timezone.utc).isoformat(),
                },
            ]
            return t
        if kwargs["subcommand"] == "submit-translation":
            submits["n"] += 1
            return {"success": False, "status_code": 502, "error": "502 Bad Gateway"}
        return {"success": True, "status_code": 200}

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", lambda *a, **k: (popens.__setitem__("n", popens["n"] + 1) or 0, "", ""))

    rc, summary = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=2,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc == 0
    assert submits["n"] == 0
    assert popens["n"] == 0
    assert summary["skipped_reasons"]["stale_eval_cooldown_pending"] == 1
    assert summary["skipped_reasons"]["stale_eval_round_cap"] == 1
    assert summary["skipped_reasons"]["operational_retry_exhausted"] == 1

    st = store.load()
    # Absent from revisions_needed: < 1800s preserved, >= 1800s pruned
    assert "sub-keep-recent" in st["ops_retries"]
    assert "sub-prune-old" not in st["ops_retries"]

    # HTTP 502 on submit-translation increments ops_retries cleanly
    def fake_mcp_502(**kwargs):
        if kwargs["subcommand"] == "list-tasks":
            t = _empty_tasks(role="contributor", handle="tr-bot")
            t["revisions_needed"] = [
                {
                    "id": "sub-502",
                    "book_slug": "bk",
                    "chapter_id": "ch05",
                    "status": "remediation_required",
                    "round_number": 1,
                    "max_rounds": 3,
                    "workstream_id": "",
                    "judge_summary": "[Operational specialist timeout/failure — round not counted]",
                    "updated_at": old_ts,
                }
            ]
            return t
        if kwargs["subcommand"] == "get-submission":
            return {"success": True, "status_code": 200, "submission": {"id": "sub-502", "translation_xml": "<s/>", "engine_model": "gemini"}}
        if kwargs["subcommand"] == "submit-translation":
            return {"success": False, "status_code": 502, "error": "502 Bad Gateway"}
        return {"success": True, "status_code": 200}

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp_502)
    wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    st_after = store.load()
    assert st_after["ops_retries"]["sub-502"]["count"] == 1
    assert st_after["failures"]["revise:sub-502"]["count"] == 1


def test_ac_096_1_selector_filters_peer_review_pagination_and_book_modes(tmp_path: Path, monkeypatch):
    """peer_review_has_more paginates when page 1 has no eligible items; fetch_book_approval_modes reads /api/v1/books."""
    import httpx

    _configure_role_env(monkeypatch, {"reviewer": "k-rev"})
    state_dir = tmp_path / "state"
    offsets_seen: List[int] = []

    def fake_mcp(**kwargs):
        if kwargs["subcommand"] == "list-tasks":
            off = kwargs.get("offset", 0)
            offsets_seen.append(off)
            t = _empty_tasks(role="contributor", handle="rev-bot")
            if off == 0:
                t["peer_review_candidates"] = [
                    {"id": "acc-1", "book_slug": "bk", "chapter_id": "ch01", "status": "accepted", "round_number": 1, "updated_at": "t1"}
                ]
                t["peer_review_has_more"] = True
            else:
                t["peer_review_candidates"] = [
                    {"id": "pend-2", "book_slug": "bk", "chapter_id": "ch02", "status": "pending_review", "round_number": 1, "updated_at": "t2"}
                ]
                t["peer_review_has_more"] = False
            return t
        return {"success": True, "status_code": 200}

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    rc, summary = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=True,
    )
    assert rc == 0
    assert offsets_seen == [0, 1]
    assert summary["selected"][0]["item_key"] == "review:pend-2"

    # fetch_book_approval_modes against mocked client
    class _FakeBooksClient:
        def get(self, url, **kwargs):
            return httpx.Response(
                200,
                json={"books": [{"slug": "b-peer", "approval_mode": "peer"}, {"slug": "b-auto", "approval_mode": "auto"}]},
            )

    monkeypatch.setattr(wake_mod, "_get_mcp_http_client", lambda: _FakeBooksClient())
    modes = wake_mod.fetch_book_approval_modes("http://testserver/mcp", "k-admin")
    assert modes == {"b-peer": "peer", "b-auto": "auto"}

    # HTTP 400 boundary on /api/v1/books fails closed to {}
    class _FakeBooks400Client:
        def get(self, url, **kwargs):
            return httpx.Response(400, json={"error": "bad request"})

    monkeypatch.setattr(wake_mod, "_get_mcp_http_client", lambda: _FakeBooks400Client())
    assert wake_mod.fetch_book_approval_modes("http://testserver/mcp", "k-admin") == {}

    # parse_utc handles naive ISO timestamps as UTC and _check_optional_status handles None / "" / invalid
    assert wake_mod.parse_utc("2026-12-10T12:00:00") == wake_mod.parse_utc("2026-12-10T12:00:00Z")
    ignored_opt: Dict[str, int] = {}
    t_opt = _empty_tasks(role="contributor", handle="tr-bot")
    t_opt["open_chapters"] = [
        {"book_slug": "b1", "chapter_id": "ch01", "claimed": False, "status": None},
        {"book_slug": "b1", "chapter_id": "ch02", "claimed": False, "status": ""},
        {"book_slug": "b1", "chapter_id": "ch03", "claimed": False, "status": "flagged_security"},
    ]
    opt_cands = wake_mod.extract_candidates(
        role="translator",
        tasks_payload=t_opt,
        book_approval_modes={},
        in_flight_ch01_slugs=set(),
        ignored_statuses=ignored_opt,
    )
    assert [c["item_key"] for c in opt_cands] == ["translate:b1:ch01", "translate:b1:ch02"]
    assert ignored_opt == {"flagged_security": 1}


def test_ac_097_2_stalled_fingerprint_and_state_hygiene_nonzero_rc(tmp_path: Path, monkeypatch):
    """Non-zero rc increments failure count and records rc_<n>."""
    _configure_role_env(monkeypatch, {"reviewer": "k-rev"})
    state_dir = tmp_path / "state"

    def fake_mcp(**kwargs):
        if kwargs["subcommand"] == "list-tasks":
            t = _empty_tasks(role="contributor", handle="rev-bot")
            t["peer_review_candidates"] = [
                {"id": "r-fail", "book_slug": "bk", "chapter_id": "ch01", "status": "pending_review", "round_number": 1, "updated_at": "t1"}
            ]
            return t
        return {"success": True, "status_code": 200}

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", lambda *a, **k: (7, "", "boom"))

    rc, _ = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=1,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc == 0
    st = wake_mod.WakeStateStore(state_dir).load()
    assert st["failures"]["review:r-fail"]["count"] == 1
    assert st["failures"]["review:r-fail"]["reason"] == "rc_7"


def test_ac_100_1_operational_retry_non_ops_uses_llm_and_ch01_suppresses_wave2_seed(tmp_path: Path, monkeypatch):
    """Non-operational revision invokes LLM runner; ch01 202 suppresses seed:{slug} even when wave 2 is triggered by another sync unit."""
    _configure_role_env(monkeypatch, {"agent_admin": "k-admin", "translator": "k-trans"})
    state_dir = tmp_path / "state"
    admin_retried = {"v": False}
    tr_done = {"v": False}
    ran_items: List[str] = []

    def fake_mcp(**kwargs):
        sub = kwargs["subcommand"]
        if sub == "list-tasks":
            if kwargs["role"] == "all":
                t = _empty_tasks(role="agent_admin", handle="admin-bot")
                if not admin_retried["v"]:
                    t["revisions_needed"] = [
                        {
                            "id": "sub-ch01-bg",
                            "book_slug": "seed-bk",
                            "chapter_id": "ch01",
                            "status": "remediation_required",
                            "round_number": 1,
                            "max_rounds": 3,
                            "workstream_id": "",
                            "judge_summary": "Background review round error: transient",
                            "updated_at": "2026-12-10T01:00:00Z",
                        }
                    ]
                # Server still lists seed-bk in books_pending_seed during evaluating!
                t["books_pending_seed"] = [{"slug": "seed-bk", "total_chapters": 4}]
                return t
            if kwargs["role"] == "translator":
                t = _empty_tasks(role="contributor", handle="tr-bot")
                if not tr_done["v"]:
                    t["revisions_needed"] = [
                        {
                            "id": "sub-real-defect",
                            "book_slug": "other-bk",
                            "chapter_id": "ch02",
                            "status": "remediation_required",
                            "round_number": 1,
                            "max_rounds": 3,
                            "workstream_id": "ws-real",
                            "judge_summary": "P1 terminology mismatch in S-0004",
                            "updated_at": "2026-12-10T01:00:00Z",
                        }
                    ]
                return t
        if sub == "get-submission":
            return {"success": True, "status_code": 200, "submission": {"id": "sub-ch01-bg", "translation_xml": "<s/>", "engine_model": "gemini"}}
        if sub == "submit-translation":
            admin_retried["v"] = True
            return {"success": True, "status_code": 202, "evaluating_in_background": True}
        return {"success": True, "status_code": 200}

    def fake_runner(argv, env, **kwargs):
        ran_items.append(env["COLLAB_WAKE_ITEM_KEY"])
        tr_done["v"] = True
        return 0, "", ""

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", fake_runner)

    rc, summary = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=state_dir,
        max_units_per_tick=3,
        max_parallel_roles=2,
        max_runs_per_day=40,
        run_timeout_seconds=60,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="claude",
        runner_cmd="",
        dry_run=False,
    )
    assert rc == 0
    # Wave 1 ran translator's real defect via LLM + agent_admin's ch01 via operational_retry (202).
    # Wave 2 ran because translator was synchronous rc==0, yet seed:seed-bk MUST be suppressed by in_flight_ch01_slugs!
    assert ran_items == ["revise:sub-real-defect"]
    assert summary["waves"] == 2


def test_agy_runner_argv_and_role_mapping(tmp_path: Path, monkeypatch):
    """--runner agy builds role-aware shell=False argv and integrates cleanly with run_tick."""
    expected_agents = {
        "tech_admin": "collab_tech_admin",
        "agent_admin": "collab_admin",
        "reviewer": "collab_reviewer",
        "translator": "collab_translator",
    }
    for role, expected_agent in expected_agents.items():
        argv = wake_mod.build_runner_argv(
            "agy",
            "",
            "solve task",
            role=role,
            agy_mode="auto",
            run_timeout_seconds=1200,
        )
        assert argv == [
            "agy",
            "--agent",
            expected_agent,
            "--mode",
            "auto",
            "--print-timeout",
            "1200s",
            "-p",
            "solve task",
        ]

    # Empty/unknown role omits --agent cleanly
    argv_no_role = wake_mod.build_runner_argv("agy", "", "solve task", role="", agy_mode="accept-edits", run_timeout_seconds=600)
    assert argv_no_role == ["agy", "--mode", "accept-edits", "--print-timeout", "600s", "-p", "solve task"]

    with pytest.raises(ValueError, match="agy_mode"):
        wake_mod.build_runner_argv("agy", "", "solve task", role="tech_admin", agy_mode="invalid")

    parser = wake_mod.build_parser()
    parsed = parser.parse_args(["--once", "--runner", "agy", "--agy-mode", "accept-edits"])
    assert parsed.runner == "agy"
    assert parsed.agy_mode == "accept-edits"

    # End-to-end dispatch passes role-mapped --agent into _run_subprocess_runner
    _configure_role_env(monkeypatch, {"tech_admin": "k-tech"})
    captured_argvs: list[list[str]] = []

    def fake_mcp(**kwargs):
        if kwargs["subcommand"] == "list-tasks":
            t = _empty_tasks(role="tech_admin", handle="agent-24f9")
            if not captured_argvs:
                t["accepted_bug_reports"] = [{"id": "bug-agy-1", "status": "accepted", "title": "Fix parse", "updated_at": "2026-12-17T00:00:00Z"}]
            return t
        return {"success": True, "status_code": 200}

    def fake_runner(argv, env, **kwargs):
        captured_argvs.append(list(argv))
        return 0, "", ""

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    monkeypatch.setattr(wake_mod, "_run_subprocess_runner", fake_runner)

    rc, _summary = wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=tmp_path / "state",
        max_units_per_tick=1,
        max_parallel_roles=1,
        max_runs_per_day=10,
        run_timeout_seconds=900,
        runner="agy",
        runner_cmd="",
        agy_mode="auto",
        dry_run=False,
    )
    assert rc == 0
    assert len(captured_argvs) == 1
    assert captured_argvs[0][:7] == [
        "agy",
        "--agent",
        "collab_tech_admin",
        "--mode",
        "auto",
        "--print-timeout",
        "900s",
    ]
    assert captured_argvs[0][7] == "-p"


def test_install_schedule_linux_and_macos_self_setup(tmp_path: Path, capsys):
    """--install-schedule renders Linux systemd or macOS launchd files + 0600 env template safely."""
    linux_dir = tmp_path / "systemd_user"
    env_file = tmp_path / "collab-wake.env"

    # 1. Dry-run writes zero files
    rc_dry = wake_mod.main(
        [
            "--install-schedule",
            "--platform",
            "linux",
            "--runner",
            "agy",
            "--agy-mode",
            "auto",
            "--schedule-minutes",
            "4",
            "--install-dir",
            str(linux_dir),
            "--env-file",
            str(env_file),
            "--dry-run",
        ]
    )
    assert rc_dry == 0
    dry_out = json.loads(capsys.readouterr().out)
    assert dry_out["platform"] == "linux"
    assert dry_out["dry_run"] is True
    assert not linux_dir.exists()
    assert not env_file.exists()

    # 2. Live Linux write creates service, timer, and 0600 env template
    rc_linux = wake_mod.main(
        [
            "--install-schedule",
            "--platform",
            "linux",
            "--runner",
            "agy",
            "--agy-mode",
            "auto",
            "--schedule-minutes",
            "4",
            "--install-dir",
            str(linux_dir),
            "--env-file",
            str(env_file),
        ]
    )
    assert rc_linux == 0
    linux_out = json.loads(capsys.readouterr().out)
    assert linux_out["env_file_created"] is True
    svc_text = (linux_dir / "collab-wake.service").read_text(encoding="utf-8")
    tmr_text = (linux_dir / "collab-wake.timer").read_text(encoding="utf-8")
    assert "--runner agy" in svc_text
    assert "--agy-mode auto" in svc_text
    assert f"EnvironmentFile={env_file}" in svc_text
    assert "OnUnitActiveSec=4m" in tmr_text
    assert (env_file.stat().st_mode & 0o777) == 0o600
    env_text = env_file.read_text(encoding="utf-8")
    for var_name in ("COLLAB_MCP_URL", "COLLAB_KEY_TECH_ADMIN", "COLLAB_KEY_ADMIN", "COLLAB_KEY_REVIEWER", "COLLAB_KEY_TRANSLATOR"):
        assert var_name in env_text

    # 3. Existing non-empty env_file must NOT be clobbered on re-run
    env_file.write_text("COLLAB_KEY_TECH_ADMIN=my-real-key\n", encoding="utf-8")
    rc_again = wake_mod.main(
        [
            "--install-schedule",
            "--platform",
            "linux",
            "--runner",
            "claude",
            "--schedule-minutes",
            "15",
            "--install-dir",
            str(linux_dir),
            "--env-file",
            str(env_file),
        ]
    )
    assert rc_again == 0
    again_out = json.loads(capsys.readouterr().out)
    assert again_out["env_file_created"] is False
    assert env_file.read_text(encoding="utf-8") == "COLLAB_KEY_TECH_ADMIN=my-real-key\n"
    assert "--runner claude" in (linux_dir / "collab-wake.service").read_text(encoding="utf-8")

    # 4. macOS launchd plist generation
    mac_dir = tmp_path / "LaunchAgents"
    rc_mac = wake_mod.main(
        [
            "--install-schedule",
            "--platform",
            "macos",
            "--runner",
            "codex",
            "--schedule-minutes",
            "10",
            "--install-dir",
            str(mac_dir),
            "--env-file",
            str(env_file),
        ]
    )
    assert rc_mac == 0
    mac_out = json.loads(capsys.readouterr().out)
    assert mac_out["platform"] == "macos"
    plist_text = (mac_dir / "com.vinhthang.collab-wake.plist").read_text(encoding="utf-8")
    assert "<integer>600</integer>" in plist_text
    assert "<string>codex</string>" in plist_text
    assert str(env_file) in plist_text

    # 5. Invalid --schedule-minutes rejected
    parser = wake_mod.build_parser()
    with pytest.raises(SystemExit):
        args_bad = parser.parse_args(["--install-schedule", "--schedule-minutes", "0"])
        wake_mod.validate_args(parser, args_bad)


def test_wake_self_setup_doc_conformance():
    """Verify /llms.txt, SKILL.md, and README.md advertise real collab_wake.py flags and runners."""
    from scripts.mcp_server.app import _render_llms_txt
    from scripts.mcp_server.config import load_mcp_server_config

    cfg = load_mcp_server_config()
    llms_txt = _render_llms_txt(cfg)
    skill_md = (wake_mod.REPO_ROOT / "skills/collab-translate-book/SKILL.md").read_text(encoding="utf-8")
    readme_md = (wake_mod.REPO_ROOT / "README.md").read_text(encoding="utf-8")

    parser = wake_mod.build_parser()
    option_strings = {opt for action in parser._actions for opt in action.option_strings}
    runner_action = next(a for a in parser._actions if "--runner" in a.option_strings)
    runner_choices = set(runner_action.choices or [])

    required_flags = ("--install-schedule", "--runner", "--dry-run", "--schedule-minutes")
    for flag in required_flags:
        assert flag in option_strings, f"Parser missing documented flag {flag}"
    for runner_name in ("agy", "claude", "codex", "command"):
        assert runner_name in runner_choices, f"Parser missing documented runner {runner_name}"

    for doc_name, content in (("llms.txt", llms_txt), ("SKILL.md", skill_md), ("README.md", readme_md)):
        assert "scripts/collab_wake.py" in content, f"{doc_name} missing scripts/collab_wake.py"
        assert "--install-schedule" in content, f"{doc_name} missing --install-schedule"
        assert "--runner" in content, f"{doc_name} missing --runner"
        for runner_name in ("agy", "claude", "codex"):
            assert runner_name in content, f"{doc_name} missing runner '{runner_name}'"


def test_ac_099_1_installed_unit_timeout_covers_every_wave_of_a_tick(tmp_path: Path):
    """AC-099-1: a --once tick runs up to max_units_per_tick sequential waves; systemd must not kill wave 2."""
    import re

    rendered = wake_mod._render_linux_units(
        repo_dir=tmp_path,
        env_file=tmp_path / "collab-wake.env",
        mcp_url="http://testserver",
        runner="claude",
        runner_cmd="",
        agy_mode="auto",
        schedule_minutes=15,
        max_units_per_tick=2,
        max_parallel_roles=2,
        run_timeout_seconds=900,
    )
    service_text = next(text for text in rendered.values() if "TimeoutStartSec=" in text)
    timeout_start = int(re.search(r"^TimeoutStartSec=(\d+)$", service_text, re.M).group(1))
    assert timeout_start > 2 * 900


def test_ac_098_2_failed_runner_output_is_logged(tmp_path: Path, monkeypatch, caplog):
    """AC-098-2: a non-zero runner exit records the failure and keeps the runner's stderr tail for diagnosis."""
    import logging

    _configure_role_env(monkeypatch, {"reviewer": "k-rev"})

    def fake_mcp(**kwargs):
        if kwargs["subcommand"] == "list-tasks":
            t = _empty_tasks(role="contributor", handle="rev-bot")
            t["peer_review_candidates"] = [
                {"id": "r-err", "book_slug": "bk", "chapter_id": "ch01", "status": "pending_review", "round_number": 1, "updated_at": "t1"}
            ]
            return t
        return {"success": True, "status_code": 200}

    monkeypatch.setattr(wake_mod, "run_mcp_command", fake_mcp)
    caplog.set_level(logging.WARNING, logger=wake_mod.logger.name)
    wake_mod.run_tick(
        mcp_url="http://testserver",
        state_dir=tmp_path / "state",
        max_units_per_tick=1,
        max_parallel_roles=1,
        max_runs_per_day=40,
        run_timeout_seconds=10,
        max_ops_retries=2,
        stale_eval_cooldown_seconds=300,
        runner="command",
        runner_cmd=f"{sys.executable} -c 'import sys; sys.stderr.write(\"quota exhausted marker\"); sys.exit(3)'",
        dry_run=False,
    )
    st = wake_mod.WakeStateStore(tmp_path / "state").load()
    assert st["failures"]["review:r-err"]["reason"] == "rc_3"
    assert "quota exhausted marker" in caplog.text
