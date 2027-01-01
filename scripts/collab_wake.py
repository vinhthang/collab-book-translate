#!/usr/bin/env python3
"""
scripts/collab_wake.py — Zero-LLM 15-minute wake multiplexer & per-role idle dispatcher.

Implements 2026-12-08-collab-wake-multiplexer (REQ-096..REQ-100, ADR-049..ADR-050):
- Zero-LLM HTTP polling across all idle configured role slots in drain-first order
- Per-role non-blocking flock + K-slot concurrent in-process dispatch
- Env-isolated headless runner execution (claude / codex / command, shell=False, killpg)
- Workstream-aware zero-LLM background operational retry (REQ-100)
"""

from __future__ import annotations

import argparse
import concurrent.futures
import fcntl
import json
import logging
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import httpx

from scripts.collab_worker import (
    _get_mcp_http_client,
    _normalize_mcp_base_url,
    run_mcp_command,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants & Role Slot Matrix (REQ-096, REQ-100)
# ---------------------------------------------------------------------------

ROLE_SLOTS: tuple[dict[str, Any], ...] = (
    {
        "role": "tech_admin",
        "env_var": "COLLAB_KEY_TECH_ADMIN",
        "required_agent_role": "tech_admin",
        "list_tasks_role": "tech_admin",
        "agent_file": "agents/collab_tech_admin.md",
        "agy_agent": "collab_tech_admin",
    },
    {
        "role": "agent_admin",
        "env_var": "COLLAB_KEY_ADMIN",
        "required_agent_role": "agent_admin",
        "list_tasks_role": "all",
        "agent_file": "agents/collab_admin.md",
        "agy_agent": "collab_admin",
    },
    {
        "role": "reviewer",
        "env_var": "COLLAB_KEY_REVIEWER",
        "required_agent_role": None,
        "list_tasks_role": "reviewer",
        "agent_file": "agents/collab_reviewer.md",
        "agy_agent": "collab_reviewer",
    },
    {
        "role": "translator",
        "env_var": "COLLAB_KEY_TRANSLATOR",
        "required_agent_role": None,
        "list_tasks_role": "translator",
        "agent_file": "agents/collab_translator.md",
        "agy_agent": "collab_translator",
    },
)

VALID_AGY_MODES: frozenset[str] = frozenset({"accept-edits", "auto", "plan"})
DEFAULT_ENV_FILE: Path = Path.home() / ".config/collab-wake.env"

ROLE_SLOT_BY_NAME: dict[str, dict[str, Any]] = {slot["role"]: slot for slot in ROLE_SLOTS}

ACTIONABLE_STATUS_BY_BUCKET: dict[str, frozenset[str]] = {
    "accepted_bug_reports": frozenset({"accepted", "in_progress"}),
    "open_bug_reports": frozenset({"open"}),
    "revisions_needed": frozenset({"remediation_required"}),
    "peer_review_candidates_reviewer": frozenset({"pending_review"}),
    "peer_review_candidates_admin": frozenset({"pending_admin_approval"}),
    "books_pending_approval": frozenset({"", "pending_approval"}),
    "books_pending_parse": frozenset({"", "approved_pending_parse"}),
    "books_pending_seed": frozenset({"", "seeding"}),
    "open_chapters": frozenset({"", "open"}),
}

OPERATIONAL_PREFIXES: tuple[str, ...] = (
    "Background review round error: ",
    "Review round error: ",
    "[Operational specialist timeout/failure",
    "Evaluation timed out (",
)

ITEM_KEY_ROLE_PREFIXES: tuple[tuple[str, str], ...] = (
    ("bug:", "tech_admin"),
    ("approve_intake:", "agent_admin"),
    ("parse:", "agent_admin"),
    ("admin_revise:", "agent_admin"),
    ("seed:", "agent_admin"),
    ("triage:", "agent_admin"),
    ("admin_review:", "agent_admin"),
    ("review:", "reviewer"),
    ("revise:", "translator"),
    ("translate:", "translator"),
)

OPS_RETRY_PRUNE_SECONDS = 1800.0
DEFAULT_STATE_DIR = Path.home() / ".local" / "state" / "collab-wake"


def _owner_role_for_item_key(item_key: str) -> str | None:
    for prefix, role in ITEM_KEY_ROLE_PREFIXES:
        if item_key.startswith(prefix):
            return role
    return None


def _utc_today(now: float | None = None) -> str:
    ts = time.time() if now is None else now
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def parse_utc(value: Any) -> float | None:
    """Parse an epoch float/int or ISO-8601 UTC timestamp string into epoch seconds."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    try:
        iso = text[:-1] + "+00:00" if text.endswith("Z") else text
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def _record_ignored(ignored_statuses: dict[str, int], status: Any) -> None:
    key = str(status or "<missing>")
    ignored_statuses[key] = ignored_statuses.get(key, 0) + 1


# ---------------------------------------------------------------------------
# Role Verification & Book Approval Mode Lookup (REQ-096)
# ---------------------------------------------------------------------------

def assert_slot_role(role: str, caller: dict[str, Any]) -> bool:
    """Verify caller.agent_role satisfies the configured slot's role requirement."""
    slot = ROLE_SLOT_BY_NAME.get(role)
    if slot is None:
        return False
    req = slot["required_agent_role"]
    if req is None:
        return True
    actual = str((caller or {}).get("agent_role") or "").strip()
    if actual != req:
        logger.warning(
            "role_mismatch: slot=%s expected caller.agent_role=%s got=%s",
            role,
            req,
            actual or "<empty>",
        )
        return False
    return True


def fetch_book_approval_modes(mcp_url: str, agent_key: str) -> dict[str, str]:
    """Fetch {book_slug: approval_mode} via GET /api/v1/books?include_pending=true."""
    base = _normalize_mcp_base_url(mcp_url)
    headers: dict[str, str] = {}
    if agent_key:
        headers["Authorization"] = f"Bearer {agent_key}"
    client = _get_mcp_http_client()
    close_after = isinstance(client, httpx.Client)
    try:
        resp = client.get(
            f"{base}/api/v1/books",
            headers=headers,
            params={"include_pending": "true"},
        )
        if resp.status_code >= 400 or not resp.content:
            logger.warning("GET /api/v1/books failed with HTTP %s", resp.status_code)
            return {}
        try:
            payload = resp.json()
        except ValueError:
            logger.warning("GET /api/v1/books returned non-JSON body (HTTP %s)", resp.status_code)
            return {}
        books = payload.get("books") if isinstance(payload, dict) else []
        if not isinstance(books, list):
            return {}
        return {
            str(b["slug"]): str(b.get("approval_mode") or "")
            for b in books
            if isinstance(b, dict) and b.get("slug")
        }
    except (httpx.HTTPError, OSError) as exc:
        logger.warning("GET /api/v1/books error: %s", exc)
        return {}
    finally:
        if close_after:
            client.close()


# ---------------------------------------------------------------------------
# Candidate Extraction & Operational Classification (REQ-096, REQ-100)
# ---------------------------------------------------------------------------

def _check_optional_status(row: dict[str, Any], bucket: str, ignored_statuses: dict[str, int]) -> bool:
    if "status" not in row or row["status"] is None or row["status"] == "":
        return True
    st = str(row["status"])
    if st not in ACTIONABLE_STATUS_BY_BUCKET[bucket]:
        _record_ignored(ignored_statuses, st)
        return False
    return True


def extract_candidates(
    *,
    role: str,
    tasks_payload: dict[str, Any],
    book_approval_modes: dict[str, str],
    in_flight_ch01_slugs: set[str],
    ignored_statuses: dict[str, int],
) -> list[dict[str, Any]]:
    """Extract ordered, allowlist-filtered actionable candidates for a role slot."""
    caller = tasks_payload.get("caller") or {}
    caller_handle = str(caller.get("handle") or "").strip()
    candidates: list[dict[str, Any]] = []

    if role == "tech_admin":
        allow = ACTIONABLE_STATUS_BY_BUCKET["accepted_bug_reports"]
        for row in tasks_payload.get("accepted_bug_reports") or []:
            st = str(row.get("status") or "")
            if st not in allow:
                _record_ignored(ignored_statuses, st)
                continue
            bug_id = str(row.get("id") or "")
            pr_url = str(row.get("pr_url") or "")
            updated_at = str(row.get("updated_at") or "")
            claimed_by = str(row.get("claimed_by") or "")
            if st == "accepted":
                needs_preclaim = True
            elif st == "in_progress" and claimed_by == f"agent:{caller_handle}" and pr_url == "":
                needs_preclaim = False
            else:
                continue
            candidates.append(
                {
                    "role": role,
                    "kind": "bug",
                    "bucket": "accepted_bug_reports",
                    "item_key": f"bug:{bug_id}",
                    "fingerprint": f"bug:{bug_id}:{st}:{pr_url}:{updated_at}",
                    "bug_id": bug_id,
                    "needs_preclaim": needs_preclaim,
                    "claim_type": "bug" if needs_preclaim else None,
                    "raw": row,
                }
            )
        return candidates

    if role == "agent_admin":
        # (a) books_pending_approval
        for row in tasks_payload.get("books_pending_approval") or []:
            if not _check_optional_status(row, "books_pending_approval", ignored_statuses):
                continue
            slug = str(row.get("slug") or "")
            if not slug:
                continue
            fp = f"approve_intake:{slug}:{row.get('source_bytes', 0)}:{row.get('proposed_chapter_count', 0)}"
            candidates.append(
                {
                    "role": role,
                    "kind": "approve_intake",
                    "bucket": "books_pending_approval",
                    "item_key": f"approve_intake:{slug}",
                    "fingerprint": fp,
                    "book_slug": slug,
                    "needs_preclaim": False,
                    "claim_type": None,
                    "raw": row,
                }
            )

        # (b) books_pending_parse
        for row in tasks_payload.get("books_pending_parse") or []:
            if not _check_optional_status(row, "books_pending_parse", ignored_statuses):
                continue
            slug = str(row.get("slug") or "")
            if not slug:
                continue
            fp = f"parse:{slug}:{row.get('source_bytes', 0)}:{row.get('proposed_chapter_count', 0)}"
            candidates.append(
                {
                    "role": role,
                    "kind": "parse",
                    "bucket": "books_pending_parse",
                    "item_key": f"parse:{slug}",
                    "fingerprint": fp,
                    "book_slug": slug,
                    "needs_preclaim": False,
                    "claim_type": None,
                    "raw": row,
                }
            )

        # (c) revisions_needed (ahead of books_pending_seed; collect ch01 slugs before filtering)
        rev_rows = tasks_payload.get("revisions_needed") or []
        ch01_rev_slugs: set[str] = {
            str(r.get("book_slug") or "")
            for r in rev_rows
            if str(r.get("chapter_id") or "") == "ch01" and r.get("book_slug")
        }
        rev_allow = ACTIONABLE_STATUS_BY_BUCKET["revisions_needed"]
        for row in rev_rows:
            st = str(row.get("status") or "")
            if st not in rev_allow:
                _record_ignored(ignored_statuses, st)
                continue
            round_num = int(row.get("round_number") or 0)
            max_rounds = int(row.get("max_rounds") or 3)
            if round_num >= max_rounds:
                continue
            sub_id = str(row.get("id") or row.get("submission_id") or "")
            updated_at = str(row.get("updated_at") or "")
            candidates.append(
                {
                    "role": role,
                    "kind": "admin_revise",
                    "bucket": "revisions_needed",
                    "item_key": f"admin_revise:{sub_id}",
                    "fingerprint": f"admin_revise:{sub_id}:{round_num}:{updated_at}",
                    "submission_id": sub_id,
                    "book_slug": str(row.get("book_slug") or ""),
                    "chapter_id": str(row.get("chapter_id") or ""),
                    "needs_preclaim": False,
                    "claim_type": None,
                    "raw": row,
                }
            )

        # (d) books_pending_seed excluding ch01 revisions & in_flight_ch01_slugs
        blocked_seed_slugs = ch01_rev_slugs | set(in_flight_ch01_slugs)
        for row in tasks_payload.get("books_pending_seed") or []:
            if not _check_optional_status(row, "books_pending_seed", ignored_statuses):
                continue
            slug = str(row.get("slug") or "")
            if not slug or slug in blocked_seed_slugs:
                continue
            candidates.append(
                {
                    "role": role,
                    "kind": "seed",
                    "bucket": "books_pending_seed",
                    "item_key": f"seed:{slug}",
                    "fingerprint": f"seed:{slug}:{row.get('total_chapters', 0)}",
                    "book_slug": slug,
                    "needs_preclaim": False,
                    "claim_type": None,
                    "raw": row,
                }
            )

        # (e) open_bug_reports (strictly status == "open")
        open_bug_allow = ACTIONABLE_STATUS_BY_BUCKET["open_bug_reports"]
        for row in tasks_payload.get("open_bug_reports") or []:
            st = str(row.get("status") or "")
            if st not in open_bug_allow:
                _record_ignored(ignored_statuses, st)
                continue
            bug_id = str(row.get("id") or "")
            updated_at = str(row.get("updated_at") or "")
            candidates.append(
                {
                    "role": role,
                    "kind": "triage",
                    "bucket": "open_bug_reports",
                    "item_key": f"triage:{bug_id}",
                    "fingerprint": f"triage:{bug_id}:{updated_at}",
                    "bug_id": bug_id,
                    "needs_preclaim": False,
                    "claim_type": None,
                    "raw": row,
                }
            )

        # (f) peer_review_candidates (strictly pending_admin_approval AND approval_mode == "peer")
        admin_rev_allow = ACTIONABLE_STATUS_BY_BUCKET["peer_review_candidates_admin"]
        for row in tasks_payload.get("peer_review_candidates") or []:
            st = str(row.get("status") or "")
            if st not in admin_rev_allow:
                _record_ignored(ignored_statuses, st)
                continue
            slug = str(row.get("book_slug") or "")
            if book_approval_modes.get(slug) != "peer":
                continue
            sub_id = str(row.get("id") or row.get("submission_id") or "")
            round_num = int(row.get("round_number") or 0)
            updated_at = str(row.get("updated_at") or "")
            candidates.append(
                {
                    "role": role,
                    "kind": "admin_review",
                    "bucket": "peer_review_candidates",
                    "item_key": f"admin_review:{sub_id}",
                    "fingerprint": f"admin_review:{sub_id}:{round_num}:{updated_at}",
                    "submission_id": sub_id,
                    "book_slug": slug,
                    "chapter_id": str(row.get("chapter_id") or ""),
                    "needs_preclaim": False,
                    "claim_type": None,
                    "raw": row,
                }
            )
        return candidates

    if role == "reviewer":
        rev_allow = ACTIONABLE_STATUS_BY_BUCKET["peer_review_candidates_reviewer"]
        for row in tasks_payload.get("peer_review_candidates") or []:
            st = str(row.get("status") or "")
            if st not in rev_allow:
                _record_ignored(ignored_statuses, st)
                continue
            sub_id = str(row.get("id") or row.get("submission_id") or "")
            round_num = int(row.get("round_number") or 0)
            updated_at = str(row.get("updated_at") or "")
            candidates.append(
                {
                    "role": role,
                    "kind": "review",
                    "bucket": "peer_review_candidates",
                    "item_key": f"review:{sub_id}",
                    "fingerprint": f"review:{sub_id}:{st}:{round_num}:{updated_at}",
                    "submission_id": sub_id,
                    "book_slug": str(row.get("book_slug") or ""),
                    "chapter_id": str(row.get("chapter_id") or ""),
                    "needs_preclaim": False,
                    "claim_type": None,
                    "raw": row,
                }
            )
        return candidates

    if role == "translator":
        rev_rows = tasks_payload.get("revisions_needed") or []
        rev_pairs: set[tuple[str, str]] = {
            (str(r.get("book_slug") or ""), str(r.get("chapter_id") or ""))
            for r in rev_rows
            if r.get("book_slug") and r.get("chapter_id")
        }
        rev_allow = ACTIONABLE_STATUS_BY_BUCKET["revisions_needed"]
        for row in rev_rows:
            st = str(row.get("status") or "")
            if st not in rev_allow:
                _record_ignored(ignored_statuses, st)
                continue
            round_num = int(row.get("round_number") or 0)
            max_rounds = int(row.get("max_rounds") or 3)
            if round_num >= max_rounds:
                continue
            sub_id = str(row.get("id") or row.get("submission_id") or "")
            updated_at = str(row.get("updated_at") or "")
            candidates.append(
                {
                    "role": role,
                    "kind": "revise",
                    "bucket": "revisions_needed",
                    "item_key": f"revise:{sub_id}",
                    "fingerprint": f"revise:{sub_id}:{round_num}:{updated_at}",
                    "submission_id": sub_id,
                    "book_slug": str(row.get("book_slug") or ""),
                    "chapter_id": str(row.get("chapter_id") or ""),
                    "needs_preclaim": False,
                    "claim_type": None,
                    "raw": row,
                }
            )

        for row in tasks_payload.get("open_chapters") or []:
            if not _check_optional_status(row, "open_chapters", ignored_statuses):
                continue
            if bool(row.get("claimed")):
                continue
            slug = str(row.get("book_slug") or "")
            ch_id = str(row.get("chapter_id") or "")
            if not slug or not ch_id or (slug, ch_id) in rev_pairs:
                continue
            candidates.append(
                {
                    "role": role,
                    "kind": "translate",
                    "bucket": "open_chapters",
                    "item_key": f"translate:{slug}:{ch_id}",
                    "fingerprint": f"translate:{slug}:{ch_id}",
                    "book_slug": slug,
                    "chapter_id": ch_id,
                    "needs_preclaim": True,
                    "claim_type": "chapter",
                    "raw": row,
                }
            )
        return candidates

    return candidates


def classify_revision(
    row: dict[str, Any],
    *,
    ops_retries: dict[str, dict[str, Any]],
    max_ops_retries: int,
    stale_eval_cooldown_seconds: int,
    now: float | None = None,
) -> dict[str, Any]:
    """Classify a revisions_needed row as llm_runner, operational_retry, or skip (REQ-100)."""
    judge_summary = str(row.get("judge_summary") or "")
    if not any(judge_summary.startswith(prefix) for prefix in OPERATIONAL_PREFIXES):
        return {"action": "llm_runner", "skip_reason": None}

    ts_now = time.time() if now is None else now
    sub_id = str(row.get("id") or row.get("submission_id") or "")
    workstream_id = str(row.get("workstream_id") or "").strip()
    round_num = int(row.get("round_number") or 0)
    max_rounds = int(row.get("max_rounds") or 3)
    prior_count = int((ops_retries.get(sub_id) or {}).get("count", 0))

    if workstream_id == "":
        if prior_count >= max_ops_retries:
            return {"action": "skip", "skip_reason": "operational_retry_exhausted"}
        return {"action": "operational_retry", "skip_reason": None, "effective_cap": max_ops_retries}

    # Retained workstream_id: ONLY "Evaluation timed out (" may do a bounded single background retry
    if judge_summary.startswith("Evaluation timed out ("):
        if round_num + 1 >= max_rounds:
            return {"action": "skip", "skip_reason": "stale_eval_round_cap"}
        effective_cap = min(1, max_ops_retries)
        if prior_count >= effective_cap:
            return {"action": "skip", "skip_reason": "operational_retry_exhausted"}
        updated_epoch = parse_utc(row.get("updated_at"))
        if updated_epoch is None or (ts_now - updated_epoch) < float(stale_eval_cooldown_seconds):
            return {"action": "skip", "skip_reason": "stale_eval_cooldown_pending"}
        return {"action": "operational_retry", "skip_reason": None, "effective_cap": effective_cap}

    # Any other operational prefix with a retained workstream_id: never spawn an LLM runner
    return {"action": "skip", "skip_reason": "operational_retry_exhausted"}


# ---------------------------------------------------------------------------
# Locks & Persistent State Store (REQ-097)
# ---------------------------------------------------------------------------

def _ensure_state_dir(state_dir: Path) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(state_dir, 0o700)
    except OSError as exc:
        logger.debug("chmod 0700 skipped for %s: %s", state_dir, exc)


class RoleLockManager:
    """Non-blocking per-role (wake.<role>.lock) and K-slot (slot.{i}.lock) flock manager."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = Path(state_dir)

    def _try_lock_file(self, path: Path) -> int | None:
        _ensure_state_dir(self.state_dir)
        fd = os.open(str(path), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            os.close(fd)
            return None

    def release_fd(self, fd: int | None) -> None:
        if fd is None:
            return
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def is_role_busy(self, role: str) -> bool:
        lock_path = self.state_dir / f"wake.{role}.lock"
        if not lock_path.exists():
            return False
        fd = self._try_lock_file(lock_path)
        if fd is None:
            return True
        self.release_fd(fd)
        return False

    def acquire_role_and_slot(self, role: str, max_parallel_roles: int) -> tuple[int, int] | None:
        role_fd = self._try_lock_file(self.state_dir / f"wake.{role}.lock")
        if role_fd is None:
            return None
        for idx in range(max_parallel_roles):
            slot_fd = self._try_lock_file(self.state_dir / f"slot.{idx}.lock")
            if slot_fd is not None:
                return (role_fd, slot_fd)
        self.release_fd(role_fd)
        return None


def _default_state(now: float | None = None) -> dict[str, Any]:
    return {
        "day": _utc_today(now),
        "runs_today": 0,
        "handled": {},
        "failures": {},
        "ops_retries": {},
    }


class WakeStateStore:
    """Flock-guarded 0600 JSON state store with UTC rollover and corruption recovery."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = Path(state_dir)
        self.state_path = self.state_dir / "state.json"
        self.lock_path = self.state_dir / "state.lock"
        self._thread_lock = threading.Lock()

    def _read_unlocked(self, now: float | None = None, *, read_only: bool = False) -> dict[str, Any]:
        if not self.state_path.exists():
            return _default_state(now)
        try:
            raw = self.state_path.read_text(encoding="utf-8")
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise TypeError("state.json root is not an object")
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Corrupt state.json detected (%s); reinitializing", exc)
            if not read_only:
                try:
                    os.replace(self.state_path, self.state_dir / "state.corrupt.json")
                except OSError as rot_exc:
                    logger.warning("Failed to rotate state.corrupt.json: %s", rot_exc)
            return _default_state(now)

        st = _default_state(now)
        st["day"] = str(parsed.get("day") or st["day"])
        st["runs_today"] = int(parsed.get("runs_today") or 0)
        st["handled"] = dict(parsed.get("handled") or {})
        st["failures"] = dict(parsed.get("failures") or {})
        st["ops_retries"] = dict(parsed.get("ops_retries") or {})
        today = _utc_today(now)
        if st["day"] != today:
            st["day"] = today
            st["runs_today"] = 0
        return st

    def _write_unlocked(self, state: dict[str, Any]) -> None:
        _ensure_state_dir(self.state_dir)
        fd, tmp_name = tempfile.mkstemp(prefix=".state.", suffix=".tmp", dir=str(self.state_dir))
        try:
            os.chmod(tmp_name, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(state, fh, indent=2, ensure_ascii=False, sort_keys=True)
                fh.write("\n")
            os.replace(tmp_name, self.state_path)
            os.chmod(self.state_path, 0o600)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def load(self, now: float | None = None, *, read_only: bool = False) -> dict[str, Any]:
        if read_only:
            return self._read_unlocked(now, read_only=True)
        with self._thread_lock:
            _ensure_state_dir(self.state_dir)
            lock_fd = os.open(str(self.lock_path), os.O_CREAT | os.O_RDWR, 0o600)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                return self._read_unlocked(now, read_only=False)
            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                os.close(lock_fd)

    def update(self, mutator: Callable[[dict[str, Any]], Any], now: float | None = None) -> dict[str, Any]:
        with self._thread_lock:
            _ensure_state_dir(self.state_dir)
            lock_fd = os.open(str(self.lock_path), os.O_CREAT | os.O_RDWR, 0o600)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                state = self._read_unlocked(now, read_only=False)
                mutator(state)
                self._write_unlocked(state)
                return state
            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                os.close(lock_fd)


def _prune_role_state(
    state: dict[str, Any],
    *,
    role: str,
    scan_complete: bool,
    actionable_keys: set[str],
    raw_rev_ids: set[str],
    cand_fps: dict[str, str],
    now: float,
) -> None:
    """Prune stale handled/ops_retries entries for `role` and reset changed-fingerprint failures."""
    for k in list(state["handled"].keys()):
        if _owner_role_for_item_key(k) != role:
            continue
        if not scan_complete and k.startswith(("review:", "admin_review:")):
            continue
        if k not in actionable_keys:
            state["handled"].pop(k, None)

    for sid in list(state["ops_retries"].keys()):
        entry = state["ops_retries"][sid]
        if entry.get("role") != role:
            continue
        if sid not in raw_rev_ids and (now - float(entry.get("updated_at") or 0.0)) >= OPS_RETRY_PRUNE_SECONDS:
            state["ops_retries"].pop(sid, None)

    for k, fp in cand_fps.items():
        fail_entry = state["failures"].get(k)
        if fail_entry and fail_entry.get("fingerprint") != fp:
            state["failures"].pop(k, None)


# ---------------------------------------------------------------------------
# Env Isolation, Prompts, & Headless Runner Adapter (REQ-098)
# ---------------------------------------------------------------------------

def build_isolated_env(
    base_env: Any,
    *,
    active_role_key: str,
    mcp_url: str,
    candidate: dict[str, Any],
) -> dict[str, str]:
    """Strip COLLAB_ADMIN_TOKEN, COLLAB_KEY_*, and COLLAB_AGENT_KEY; inject only active role context."""
    clean: dict[str, str] = {}
    for k, v in dict(base_env).items():
        if k in ("COLLAB_ADMIN_TOKEN", "COLLAB_AGENT_KEY") or k.startswith("COLLAB_KEY_"):
            continue
        clean[k] = v
    safe_cand = {k: v for k, v in candidate.items() if k != "agent_key"}
    clean["COLLAB_AGENT_KEY"] = active_role_key
    clean["COLLAB_MCP_URL"] = mcp_url
    clean["COLLAB_WAKE_ROLE"] = str(candidate["role"])
    clean["COLLAB_WAKE_ITEM_KEY"] = str(candidate["item_key"])
    clean["COLLAB_WAKE_FINGERPRINT"] = str(candidate["fingerprint"])
    clean["COLLAB_WAKE_CANDIDATE_JSON"] = json.dumps(safe_cand, ensure_ascii=False)
    return clean


def build_runner_argv(
    runner: str,
    runner_cmd: str,
    prompt: str,
    *,
    role: str = "",
    agy_mode: str = "auto",
    run_timeout_seconds: int = 900,
) -> list[str]:
    """Construct shell=False argv for claude, codex, agy, or command runner."""
    if runner == "claude":
        return ["claude", "-p", prompt]
    if runner == "codex":
        return ["codex", "exec", prompt]
    if runner == "agy":
        if agy_mode not in VALID_AGY_MODES:
            raise ValueError(
                f"Unsupported agy_mode '{agy_mode}'; expected one of {sorted(VALID_AGY_MODES)}"
            )
        argv = ["agy"]
        agy_agent = str(ROLE_SLOT_BY_NAME.get(role, {}).get("agy_agent") or "").strip()
        if agy_agent:
            argv.extend(["--agent", agy_agent])
        argv.extend(
            [
                "--mode",
                agy_mode,
                "--print-timeout",
                f"{int(run_timeout_seconds)}s",
                "-p",
                prompt,
            ]
        )
        return argv
    if runner == "command":
        parts = shlex.split(runner_cmd)
        if not parts:
            raise ValueError("--runner-cmd must be non-empty when --runner command")
        return parts
    raise ValueError(f"Unsupported runner: {runner}")


def build_prompt(candidate: dict[str, Any]) -> str:
    """Build a focused role prompt for the headless agent CLI."""
    role = str(candidate["role"])
    item_key = str(candidate["item_key"])
    slot = ROLE_SLOT_BY_NAME.get(role, {})
    agent_file = slot.get("agent_file", "")
    safe_payload = {k: v for k, v in candidate.items() if k != "agent_key"}

    lines = [
        f"You are executing one wake-dispatched task for role `{role}` (`{item_key}`).",
        f"Follow `{agent_file}` and use `COLLAB_MCP_URL` + `COLLAB_AGENT_KEY` from your environment.",
        "Complete this single task cleanly and exit 0 once the server state has transitioned.",
    ]
    if role == "reviewer" or item_key.startswith("admin_review:"):
        lines.append(
            "IMPORTANT: You MUST emit verdict `APPROVE` or `CHANGES_REQUESTED` via `submit-review` "
            "(do NOT emit `COMMENT`, because `COMMENT` does not advance `submissions.updated_at`)."
        )
    lines.append(f"Task payload: {json.dumps(safe_payload, ensure_ascii=False)}")
    return "\n".join(lines)


def _run_subprocess_runner(
    argv: list[str],
    env: dict[str, str],
    *,
    stdin_data: str | None = None,
    timeout: int = 900,
) -> tuple[Any, str, str]:
    """Execute headless runner via Popen(shell=False, start_new_session=True) with killpg timeout."""
    try:
        proc = subprocess.Popen(
            argv,
            env=env,
            stdin=subprocess.PIPE if stdin_data is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            shell=False,
            start_new_session=True,
        )
    except (FileNotFoundError, OSError) as exc:
        logger.warning("Runner spawn error for %s: %s", argv[0] if argv else "<empty>", exc)
        return ("runner_spawn_error", "", str(exc))

    try:
        out, err = proc.communicate(input=stdin_data, timeout=timeout)
        return (proc.returncode, out or "", err or "")
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            out, err = proc.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            out, err = proc.communicate()
        return ("timeout", out or "", err or "")


# ---------------------------------------------------------------------------
# Polling, Operational Retry, & Execution Helpers
# ---------------------------------------------------------------------------

def _poll_role_tasks(
    *,
    mcp_url: str,
    slot: dict[str, Any],
    agent_key: str,
    book_approval_modes_ref: dict[str, str],
    in_flight_ch01_slugs: set[str],
    ignored_statuses: dict[str, int],
    max_pages: int = 20,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], bool]:
    """Poll list-tasks for one role slot, paginating peer_review_candidates when needed."""
    role = slot["role"]
    list_role = slot["list_tasks_role"]
    offset = 0
    limit = 200
    combined: dict[str, Any] | None = None
    all_peer_rows: list[dict[str, Any]] = []
    scan_complete = True
    book_modes_fetched = False

    for _ in range(max_pages):
        try:
            res = run_mcp_command(
                subcommand="list-tasks",
                mcp_url=mcp_url,
                agent_key=agent_key,
                role=list_role,
                limit=limit,
                offset=offset,
            )
        except (httpx.HTTPError, OSError) as exc:
            logger.warning("Transient list-tasks exception for slot=%s: %s", role, exc)
            return None, [], False

        if not res.get("success"):
            logger.warning(
                "Transient list-tasks failure for slot=%s (status=%s): %s",
                role,
                res.get("status_code"),
                res.get("error", ""),
            )
            return None, [], False

        if combined is None:
            combined = dict(res)
            all_peer_rows = list(res.get("peer_review_candidates") or [])
        else:
            page_rows = list(res.get("peer_review_candidates") or [])
            if not page_rows:
                break
            all_peer_rows.extend(page_rows)
        combined["peer_review_candidates"] = all_peer_rows

        if (
            role == "agent_admin"
            and not book_modes_fetched
            and any(str(r.get("status") or "") == "pending_admin_approval" for r in all_peer_rows)
        ):
            book_approval_modes_ref.update(fetch_book_approval_modes(mcp_url, agent_key))
            book_modes_fetched = True

        has_more = bool(res.get("peer_review_has_more"))
        if role not in ("reviewer", "agent_admin") or not has_more:
            scan_complete = True
            break

        probe_ignored: dict[str, int] = {}
        probe_cands = extract_candidates(
            role=role,
            tasks_payload=combined,
            book_approval_modes=book_approval_modes_ref,
            in_flight_ch01_slugs=in_flight_ch01_slugs,
            ignored_statuses=probe_ignored,
        )
        if any(c["bucket"] == "peer_review_candidates" for c in probe_cands):
            scan_complete = False
            break

        page_count = len(res.get("peer_review_candidates") or [])
        if page_count == 0:
            break
        offset += page_count

    if combined is None:
        return None, [], False

    cands = extract_candidates(
        role=role,
        tasks_payload=combined,
        book_approval_modes=book_approval_modes_ref,
        in_flight_ch01_slugs=in_flight_ch01_slugs,
        ignored_statuses=ignored_statuses,
    )
    return combined, cands, scan_complete


def run_operational_retry(
    *,
    mcp_url: str,
    agent_key: str,
    state_dir: Path,
    candidate: dict[str, Any],
) -> dict[str, Any]:
    """Execute REQ-100 zero-LLM background resubmit for an operational remediation_required row."""
    sub_id = str(candidate["submission_id"])
    book_slug = str(candidate["book_slug"])
    chapter_id = str(candidate["chapter_id"])

    try:
        sub_res = run_mcp_command(
            subcommand="get-submission",
            mcp_url=mcp_url,
            agent_key=agent_key,
            submission_id=sub_id,
            include_context=False,
            include_workstream=False,
        )
    except (httpx.HTTPError, OSError) as exc:
        return {"success": False, "status_code": 0, "error": str(exc)}

    if not sub_res.get("success"):
        return {
            "success": False,
            "status_code": sub_res.get("status_code"),
            "error": sub_res.get("error", "get-submission failed"),
        }

    submission = sub_res.get("submission") or sub_res
    translation_xml = str(submission.get("translation_xml") or "")
    engine_model = str(submission.get("engine_model") or "mcp-agent")
    if not translation_xml:
        return {"success": False, "status_code": 500, "error": "Missing translation_xml in get-submission response"}

    _ensure_state_dir(state_dir)
    fd, tmp_path_str = tempfile.mkstemp(prefix=f".ops_retry_{sub_id}_", suffix=".xml", dir=str(state_dir))
    tmp_path = Path(tmp_path_str)
    try:
        os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(translation_xml)
        return run_mcp_command(
            subcommand="submit-translation",
            mcp_url=mcp_url,
            agent_key=agent_key,
            book_slug=book_slug,
            chapter=chapter_id,
            translation_file=str(tmp_path),
            submission_id=sub_id,
            engine_model=engine_model,
            background=True,
        )
    except (httpx.HTTPError, OSError) as exc:
        return {"success": False, "status_code": 0, "error": str(exc)}
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _record_failure(
    store: WakeStateStore,
    *,
    role: str,
    item_key: str,
    fingerprint: str,
    reason: str,
    max_item_fails: int,
    quarantine_ttl_seconds: int,
    now: float | None = None,
) -> None:
    ts = time.time() if now is None else now

    def _mut(state: dict[str, Any]) -> None:
        prev = state["failures"].get(item_key)
        if prev and prev.get("fingerprint") == fingerprint:
            count = int(prev.get("count", 0)) + 1
        else:
            count = 1
        quarantined_until = ts + float(quarantine_ttl_seconds) if count >= max_item_fails else 0.0
        state["failures"][item_key] = {
            "role": role,
            "fingerprint": fingerprint,
            "count": count,
            "reason": reason,
            "updated_at": ts,
            "quarantined_until": quarantined_until,
        }

    store.update(_mut, now=ts)


def _verify_post_run_progress(
    *,
    mcp_url: str,
    slot: dict[str, Any],
    agent_key: str,
    store: WakeStateStore,
    item_key: str,
    baseline_fingerprint: str,
    in_flight_ch01_slugs: set[str],
    max_item_fails: int,
    quarantine_ttl_seconds: int,
) -> bool:
    """Re-query list-tasks after rc==0 / 200 / 202 and verify state transition (REQ-097)."""
    ignored_tmp: dict[str, int] = {}
    book_modes_tmp: dict[str, str] = {}
    payload, post_cands, _ = _poll_role_tasks(
        mcp_url=mcp_url,
        slot=slot,
        agent_key=agent_key,
        book_approval_modes_ref=book_modes_tmp,
        in_flight_ch01_slugs=in_flight_ch01_slugs,
        ignored_statuses=ignored_tmp,
    )
    if payload is None:
        return True

    still_unchanged = any(
        c["item_key"] == item_key and c["fingerprint"] == baseline_fingerprint
        for c in post_cands
    )
    if still_unchanged:
        _record_failure(
            store,
            role=slot["role"],
            item_key=item_key,
            fingerprint=baseline_fingerprint,
            reason="no_state_transition",
            max_item_fails=max_item_fails,
            quarantine_ttl_seconds=quarantine_ttl_seconds,
        )
        return False

    def _mark_handled(state: dict[str, Any]) -> None:
        state["handled"][item_key] = baseline_fingerprint
        state["failures"].pop(item_key, None)

    store.update(_mark_handled)
    return True


def execute_candidate(
    *,
    mcp_url: str,
    slot: dict[str, Any],
    agent_key: str,
    candidate: dict[str, Any],
    state_dir: Path,
    store: WakeStateStore,
    runner: str,
    runner_cmd: str,
    run_timeout_seconds: int,
    max_item_fails: int,
    quarantine_ttl_seconds: int,
    in_flight_ch01_slugs: set[str],
    in_flight_lock: threading.Lock,
    agy_mode: str = "auto",
) -> dict[str, Any]:
    """Execute one claimed/selected candidate (either operational_retry or headless LLM runner)."""
    role = slot["role"]
    item_key = str(candidate["item_key"])
    baseline_fp = str(candidate["fingerprint"])
    action = str(candidate.get("action") or "llm_runner")

    # 1. Zero-LLM operational_retry (REQ-100)
    if action == "operational_retry":
        sub_id = str(candidate["submission_id"])
        res = run_operational_retry(
            mcp_url=mcp_url,
            agent_key=agent_key,
            state_dir=state_dir,
            candidate=candidate,
        )

        def _inc_ops(state: dict[str, Any]) -> None:
            prev = state["ops_retries"].get(sub_id) or {}
            state["ops_retries"][sub_id] = {
                "role": role,
                "count": int(prev.get("count", 0)) + 1,
                "updated_at": time.time(),
            }

        store.update(_inc_ops)

        status_code = int(res.get("status_code") or (200 if res.get("success") else 0))
        if res.get("success") and status_code in (200, 202):
            if status_code == 202 and candidate.get("chapter_id") == "ch01" and candidate.get("book_slug"):
                with in_flight_lock:
                    in_flight_ch01_slugs.add(str(candidate["book_slug"]))
            progressed = _verify_post_run_progress(
                mcp_url=mcp_url,
                slot=slot,
                agent_key=agent_key,
                store=store,
                item_key=item_key,
                baseline_fingerprint=baseline_fp,
                in_flight_ch01_slugs=in_flight_ch01_slugs,
                max_item_fails=max_item_fails,
                quarantine_ttl_seconds=quarantine_ttl_seconds,
            )
            return {
                "role": role,
                "item_key": item_key,
                "action": "operational_retry",
                "status_code": status_code,
                "succeeded": progressed,
                "synchronous": (status_code == 200),
                "dispatched": True,
            }

        _record_failure(
            store,
            role=role,
            item_key=item_key,
            fingerprint=baseline_fp,
            reason=f"operational_retry_http_{status_code}",
            max_item_fails=max_item_fails,
            quarantine_ttl_seconds=quarantine_ttl_seconds,
        )
        return {
            "role": role,
            "item_key": item_key,
            "action": "operational_retry",
            "status_code": status_code,
            "succeeded": False,
            "synchronous": False,
            "dispatched": True,
        }

    # 2. Pre-claim over HTTP if required (REQ-096)
    if candidate.get("needs_preclaim"):
        if candidate.get("claim_type") == "chapter":
            cl = run_mcp_command(
                subcommand="claim-chapter",
                mcp_url=mcp_url,
                agent_key=agent_key,
                book_slug=candidate["book_slug"],
                chapter=candidate["chapter_id"],
            )
            if not cl.get("success"):
                code = int(cl.get("status_code") or 0)
                if code in (409, 400, 404):
                    return {
                        "role": role,
                        "item_key": item_key,
                        "action": "claim_fallthrough",
                        "status_code": code,
                        "succeeded": False,
                        "synchronous": False,
                        "dispatched": False,
                    }
                _record_failure(
                    store,
                    role=role,
                    item_key=item_key,
                    fingerprint=baseline_fp,
                    reason=f"claim_chapter_http_{code}",
                    max_item_fails=max_item_fails,
                    quarantine_ttl_seconds=quarantine_ttl_seconds,
                )
                return {
                    "role": role,
                    "item_key": item_key,
                    "action": "claim_error",
                    "status_code": code,
                    "succeeded": False,
                    "synchronous": False,
                    "dispatched": False,
                }
        elif candidate.get("claim_type") == "bug":
            cl = run_mcp_command(
                subcommand="claim-bug",
                mcp_url=mcp_url,
                agent_key=agent_key,
                bug_id=candidate["bug_id"],
            )
            if not cl.get("success"):
                code = int(cl.get("status_code") or 0)
                if code == 409:
                    return {
                        "role": role,
                        "item_key": item_key,
                        "action": "claim_fallthrough",
                        "status_code": code,
                        "succeeded": False,
                        "synchronous": False,
                        "dispatched": False,
                    }
                _record_failure(
                    store,
                    role=role,
                    item_key=item_key,
                    fingerprint=baseline_fp,
                    reason=f"claim_bug_http_{code}",
                    max_item_fails=max_item_fails,
                    quarantine_ttl_seconds=quarantine_ttl_seconds,
                )
                return {
                    "role": role,
                    "item_key": item_key,
                    "action": "claim_error",
                    "status_code": code,
                    "succeeded": False,
                    "synchronous": False,
                    "dispatched": False,
                }
            br = cl.get("bug_report") or cl
            if isinstance(br, dict) and br.get("status"):
                bug_id = str(candidate["bug_id"])
                baseline_fp = (
                    f"bug:{bug_id}:{br.get('status', '')}:"
                    f"{br.get('pr_url', '')}:{br.get('updated_at', '')}"
                )
                candidate = dict(candidate)
                candidate["fingerprint"] = baseline_fp

    # 3. Headless LLM runner dispatch (REQ-097, REQ-098)
    store.update(lambda s: s.__setitem__("runs_today", int(s.get("runs_today", 0)) + 1))

    prompt = build_prompt(candidate)
    argv = build_runner_argv(
        runner,
        runner_cmd,
        prompt,
        role=role,
        agy_mode=agy_mode,
        run_timeout_seconds=run_timeout_seconds,
    )
    child_env = build_isolated_env(
        os.environ,
        active_role_key=agent_key,
        mcp_url=mcp_url,
        candidate=candidate,
    )
    stdin_data = child_env["COLLAB_WAKE_CANDIDATE_JSON"] if runner == "command" else None

    try:
        run_mcp_command(
            subcommand="heartbeat",
            mcp_url=mcp_url,
            agent_key=agent_key,
            resolution_note=f"Working {item_key}"[:140],
            display_name="collab-wake",
        )
    except (httpx.HTTPError, OSError) as exc:
        logger.debug("Start heartbeat failed for %s: %s", item_key, exc)

    rc: Any = "error"
    try:
        rc, out, err = _run_subprocess_runner(
            argv,
            child_env,
            stdin_data=stdin_data,
            timeout=run_timeout_seconds,
        )
        if rc != 0:
            logger.warning(
                "Runner failed for %s (rc=%s); stderr tail: %s; stdout tail: %s",
                item_key,
                rc,
                (err or "")[-2000:],
                (out or "")[-2000:],
            )
    finally:
        end_note = (
            f"Finished {item_key}"[:140]
            if rc == 0
            else f"Failed {item_key} (rc={rc})"[:140]
        )
        try:
            run_mcp_command(
                subcommand="heartbeat",
                mcp_url=mcp_url,
                agent_key=agent_key,
                resolution_note=end_note,
                display_name="collab-wake",
            )
        except (httpx.HTTPError, OSError) as exc:
            logger.debug("End heartbeat failed for %s: %s", item_key, exc)

    if rc == 0:
        progressed = _verify_post_run_progress(
            mcp_url=mcp_url,
            slot=slot,
            agent_key=agent_key,
            store=store,
            item_key=item_key,
            baseline_fingerprint=baseline_fp,
            in_flight_ch01_slugs=in_flight_ch01_slugs,
            max_item_fails=max_item_fails,
            quarantine_ttl_seconds=quarantine_ttl_seconds,
        )
        return {
            "role": role,
            "item_key": item_key,
            "action": "llm_runner",
            "rc": 0,
            "succeeded": progressed,
            "synchronous": True,
            "dispatched": True,
        }

    reason = str(rc) if rc in ("timeout", "runner_spawn_error") else f"rc_{rc}"
    _record_failure(
        store,
        role=role,
        item_key=item_key,
        fingerprint=baseline_fp,
        reason=reason,
        max_item_fails=max_item_fails,
        quarantine_ttl_seconds=quarantine_ttl_seconds,
    )
    return {
        "role": role,
        "item_key": item_key,
        "action": "llm_runner",
        "rc": rc,
        "succeeded": False,
        "synchronous": True,
        "dispatched": True,
    }


# ---------------------------------------------------------------------------
# Tick Orchestration & Watch Loop (REQ-097, REQ-099)
# ---------------------------------------------------------------------------

def _configured_role_slots() -> list[tuple[dict[str, Any], str]]:
    configured: list[tuple[dict[str, Any], str]] = []
    for slot in ROLE_SLOTS:
        key = (os.environ.get(slot["env_var"]) or "").strip()
        if key:
            configured.append((slot, key))
    return configured


def run_tick(
    *,
    mcp_url: str,
    state_dir: Path,
    max_units_per_tick: int = 2,
    max_parallel_roles: int = 2,
    max_runs_per_day: int = 40,
    run_timeout_seconds: int = 900,
    max_ops_retries: int = 2,
    stale_eval_cooldown_seconds: int = 300,
    max_item_fails: int = 2,
    quarantine_ttl_seconds: int = 21600,
    runner: str = "claude",
    runner_cmd: str = "",
    agy_mode: str = "auto",
    dry_run: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Run one wake tick (up to max_units_per_tick across concurrent waves)."""
    store = WakeStateStore(state_dir)
    locks = RoleLockManager(state_dir)
    configured = _configured_role_slots()

    summary: dict[str, Any] = {
        "dry_run": dry_run,
        "waves": 0,
        "dispatched_count": 0,
        "succeeded_count": 0,
        "selected": [],
        "results": [],
        "role_mismatches": [],
        "ignored_statuses": {},
        "skipped_reasons": {},
    }

    in_flight_ch01_slugs: set[str] = set()
    in_flight_lock = threading.Lock()
    units_dispatched_in_tick = 0

    while units_dispatched_in_tick < max_units_per_tick:
        now = time.time()
        state = store.load(now=now, read_only=dry_run)
        remaining_llm_budget = max(0, max_runs_per_day - int(state.get("runs_today", 0)))

        # Step 1: Probe per-role locks & ALWAYS poll ALL idle configured roles first
        idle_slots: list[tuple[dict[str, Any], str]] = []
        for slot, key in configured:
            if not dry_run and locks.is_role_busy(slot["role"]):
                continue
            idle_slots.append((slot, key))

        if not idle_slots:
            break

        summary["waves"] += 1
        eligible_by_role: list[tuple[dict[str, Any], str, list[dict[str, Any]]]] = []

        for slot, key in idle_slots:
            role = slot["role"]
            book_modes: dict[str, str] = {}
            payload, all_cands, scan_complete = _poll_role_tasks(
                mcp_url=mcp_url,
                slot=slot,
                agent_key=key,
                book_approval_modes_ref=book_modes,
                in_flight_ch01_slugs=in_flight_ch01_slugs,
                ignored_statuses=summary["ignored_statuses"],
            )
            if payload is None:
                continue

            if not assert_slot_role(role, payload.get("caller") or {}):
                if role not in summary["role_mismatches"]:
                    summary["role_mismatches"].append(role)
                continue

            actionable_keys = {c["item_key"] for c in all_cands}
            raw_rev_ids = {
                str(r.get("id") or r.get("submission_id") or "")
                for r in (payload.get("revisions_needed") or [])
                if r.get("id") or r.get("submission_id")
            }
            cand_fps = {c["item_key"]: c["fingerprint"] for c in all_cands}

            if not dry_run:
                state = store.update(
                    lambda st, r=role, sc=scan_complete, ak=actionable_keys, rr=raw_rev_ids, cf=cand_fps, ts=now: _prune_role_state(
                        st,
                        role=r,
                        scan_complete=sc,
                        actionable_keys=ak,
                        raw_rev_ids=rr,
                        cand_fps=cf,
                        now=ts,
                    ),
                    now=now,
                )

            # Collect eligible candidates for this role in priority order (allowing claim_fallthrough)
            role_eligible: list[dict[str, Any]] = []
            for cand in all_cands:
                ikey = cand["item_key"]
                fp = cand["fingerprint"]
                if state["handled"].get(ikey) == fp:
                    continue
                fail_entry = state["failures"].get(ikey)
                if (
                    fail_entry
                    and fail_entry.get("fingerprint") == fp
                    and now < float(fail_entry.get("quarantined_until") or 0.0)
                ):
                    summary["skipped_reasons"]["quarantined"] = summary["skipped_reasons"].get("quarantined", 0) + 1
                    continue

                if cand["kind"] in ("revise", "admin_revise"):
                    cls = classify_revision(
                        cand["raw"],
                        ops_retries=state["ops_retries"],
                        max_ops_retries=max_ops_retries,
                        stale_eval_cooldown_seconds=stale_eval_cooldown_seconds,
                        now=now,
                    )
                    if cls["action"] == "skip":
                        reason = str(cls["skip_reason"])
                        summary["skipped_reasons"][reason] = summary["skipped_reasons"].get(reason, 0) + 1
                        continue
                    cand_copy = dict(cand)
                    cand_copy["action"] = cls["action"]
                else:
                    cand_copy = dict(cand)
                    cand_copy["action"] = "llm_runner"

                if cand_copy["action"] == "llm_runner" and remaining_llm_budget <= 0:
                    summary["skipped_reasons"]["daily_llm_cap"] = summary["skipped_reasons"].get("daily_llm_cap", 0) + 1
                    continue

                role_eligible.append(cand_copy)

            if role_eligible:
                eligible_by_role.append((slot, key, role_eligible))

        # Enforce wave capacity & LLM budget cap
        wave_limit = min(max_parallel_roles, max_units_per_tick - units_dispatched_in_tick)
        wave_plan: list[tuple[dict[str, Any], str, list[dict[str, Any]]]] = []
        llm_planned = 0
        for slot, key, cands in eligible_by_role:
            if len(wave_plan) >= wave_limit:
                break
            primary = cands[0]
            if primary["action"] == "llm_runner":
                if llm_planned >= remaining_llm_budget:
                    continue
                llm_planned += 1
            wave_plan.append((slot, key, cands))

        if dry_run:
            summary["selected"] = [
                {
                    "role": cands[0]["role"],
                    "item_key": cands[0]["item_key"],
                    "fingerprint": cands[0]["fingerprint"],
                    "action": cands[0]["action"],
                }
                for _, _, cands in wave_plan
            ]
            break

        if not wave_plan:
            break

        # Acquire per-role + K-slot locks before launching thread pool
        acquired: list[tuple[dict[str, Any], str, list[dict[str, Any]], tuple[int, int]]] = []
        for slot, key, cands in wave_plan:
            lock_pair = locks.acquire_role_and_slot(slot["role"], max_parallel_roles)
            if lock_pair is None:
                continue
            acquired.append((slot, key, cands, lock_pair))

        if not acquired:
            break

        def _worker(
            slot: dict[str, Any],
            key: str,
            cands: list[dict[str, Any]],
            lock_pair: tuple[int, int],
        ) -> list[dict[str, Any]]:
            role_fd, slot_fd = lock_pair
            outcomes: list[dict[str, Any]] = []
            try:
                for cand in cands:
                    res = execute_candidate(
                        mcp_url=mcp_url,
                        slot=slot,
                        agent_key=key,
                        candidate=cand,
                        state_dir=state_dir,
                        store=store,
                        runner=runner,
                        runner_cmd=runner_cmd,
                        agy_mode=agy_mode,
                        run_timeout_seconds=run_timeout_seconds,
                        max_item_fails=max_item_fails,
                        quarantine_ttl_seconds=quarantine_ttl_seconds,
                        in_flight_ch01_slugs=in_flight_ch01_slugs,
                        in_flight_lock=in_flight_lock,
                    )
                    outcomes.append(res)
                    if res.get("action") != "claim_fallthrough":
                        break
                return outcomes
            finally:
                locks.release_fd(slot_fd)
                locks.release_fd(role_fd)

        wave_results: list[dict[str, Any]] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(acquired)) as pool:
            futs = [pool.submit(_worker, s, k, cs, lp) for s, k, cs, lp in acquired]
            for fut in concurrent.futures.as_completed(futs):
                wave_results.extend(fut.result())

        sync_succeeded = False
        for r in wave_results:
            summary["results"].append(r)
            if r.get("dispatched"):
                units_dispatched_in_tick += 1
                summary["dispatched_count"] += 1
            if r.get("succeeded"):
                summary["succeeded_count"] += 1
                if r.get("synchronous"):
                    sync_succeeded = True

        # Causal wave-2 chaining strictly on synchronous rc==0 completion (REQ-099)
        if not sync_succeeded:
            break

    exit_code = 1 if (summary["role_mismatches"] and summary["succeeded_count"] == 0) else 0
    return exit_code, summary


def run_watch_loop(
    *,
    mcp_url: str,
    state_dir: Path,
    interval: int = 900,
    max_units_per_tick: int = 2,
    max_parallel_roles: int = 2,
    max_runs_per_day: int = 40,
    run_timeout_seconds: int = 900,
    max_ops_retries: int = 2,
    stale_eval_cooldown_seconds: int = 300,
    max_item_fails: int = 2,
    quarantine_ttl_seconds: int = 21600,
    runner: str = "claude",
    runner_cmd: str = "",
    agy_mode: str = "auto",
    dry_run: bool = False,
    max_ticks: int | None = None,
    sleep_fn: Callable[[int], None] = time.sleep,
) -> int:
    """Continuously run ticks every `interval` seconds without exiting on transient errors or role_mismatch."""
    ticks = 0
    while True:
        ticks += 1
        try:
            rc, summary = run_tick(
                mcp_url=mcp_url,
                state_dir=state_dir,
                max_units_per_tick=max_units_per_tick,
                max_parallel_roles=max_parallel_roles,
                max_runs_per_day=max_runs_per_day,
                run_timeout_seconds=run_timeout_seconds,
                max_ops_retries=max_ops_retries,
                stale_eval_cooldown_seconds=stale_eval_cooldown_seconds,
                max_item_fails=max_item_fails,
                quarantine_ttl_seconds=quarantine_ttl_seconds,
                runner=runner,
                runner_cmd=runner_cmd,
                agy_mode=agy_mode,
                dry_run=dry_run,
            )
            if rc != 0:
                logger.warning("Watch tick %d completed with role_mismatch/warnings: %s", ticks, summary["role_mismatches"])
        except Exception as exc:  # noqa: BLE001 — top-level watch loop must survive transient errors
            logger.warning("Watch tick %d transient error (continuing loop): %s", ticks, exc)

        if max_ticks is not None and ticks >= max_ticks:
            return ticks
        sleep_fn(interval)


# ---------------------------------------------------------------------------
# Self-Setup Schedule Installer & Env Loader (Linux systemd / macOS launchd)
# ---------------------------------------------------------------------------


def _load_env_file(env_path: Path) -> None:
    """Load simple KEY=VALUE lines from an env file into os.environ (without overriding existing vars)."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        clean_k = key.strip()
        clean_v = val.strip().strip("'\"")
        if clean_k and clean_k not in os.environ:
            os.environ[clean_k] = clean_v


def _resolve_platform(platform: str) -> str:
    if platform in ("linux", "macos"):
        return platform
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _render_env_template(mcp_url: str) -> str:
    clean_url = _normalize_mcp_base_url(mcp_url)
    return (
        "# Collab Books Wake Multiplexer role keys (chmod 0600 — never commit).\n"
        f"COLLAB_MCP_URL={clean_url}\n"
        "# Uncomment 1..4 admin-minted 3-word AGENT_KEYs (use distinct keys for reviewer vs translator):\n"
        "# COLLAB_KEY_TECH_ADMIN=word1-word2-word3\n"
        "# COLLAB_KEY_ADMIN=word1-word2-word3\n"
        "# COLLAB_KEY_REVIEWER=word1-word2-word3\n"
        "# COLLAB_KEY_TRANSLATOR=word1-word2-word3\n"
    )


def _render_wake_cli_args(
    *,
    mcp_url: str,
    runner: str,
    runner_cmd: str,
    agy_mode: str,
    max_units_per_tick: int,
    max_parallel_roles: int,
    run_timeout_seconds: int,
    env_file: Path | None = None,
) -> list[str]:
    args = [
        "scripts/collab_wake.py",
        "--once",
        "--mcp-url",
        _normalize_mcp_base_url(mcp_url),
        "--max-units-per-tick",
        str(max_units_per_tick),
        "--max-parallel-roles",
        str(max_parallel_roles),
        "--run-timeout-seconds",
        str(run_timeout_seconds),
        "--runner",
        runner,
    ]
    if runner == "agy":
        args.extend(["--agy-mode", agy_mode])
    if runner == "command" and runner_cmd:
        args.extend(["--runner-cmd", runner_cmd])
    if env_file is not None:
        args.extend(["--env-file", str(env_file)])
    return args


def _render_linux_units(
    *,
    repo_dir: Path,
    env_file: Path,
    mcp_url: str,
    runner: str,
    runner_cmd: str,
    agy_mode: str,
    schedule_minutes: int,
    max_units_per_tick: int,
    max_parallel_roles: int,
    run_timeout_seconds: int,
) -> dict[str, str]:
    venv_py = repo_dir / ".venv/bin/python3"
    py_exec = str(venv_py) if venv_py.is_file() else sys.executable
    cli_args = _render_wake_cli_args(
        mcp_url=mcp_url,
        runner=runner,
        runner_cmd=runner_cmd,
        agy_mode=agy_mode,
        max_units_per_tick=max_units_per_tick,
        max_parallel_roles=max_parallel_roles,
        run_timeout_seconds=run_timeout_seconds,
    )
    exec_cmd = " ".join(shlex.quote(tok) for tok in [py_exec, *cli_args])
    # A --once tick runs up to max_units_per_tick sequential waves, each bounded by run_timeout_seconds.
    timeout_start = max(120, max_units_per_tick * run_timeout_seconds + 120)
    service = (
        "[Unit]\n"
        "Description=Collab Books Zero-LLM Wake Multiplexer (single tick)\n"
        "After=network-online.target\n"
        "Wants=network-online.target\n\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"WorkingDirectory={repo_dir}\n"
        f"Environment=HOME={Path.home()}\n"
        f"Environment=PATH={Path.home() / '.local/bin'}:/usr/local/bin:/usr/bin:/bin\n"
        f"EnvironmentFile={env_file}\n"
        f"ExecStart={exec_cmd}\n"
        f"TimeoutStartSec={timeout_start}\n"
        "Nice=5\n"
    )
    timer = (
        "[Unit]\n"
        f"Description=Run Collab Books Zero-LLM Wake Multiplexer every {schedule_minutes} minute(s)\n\n"
        "[Timer]\n"
        "OnBootSec=1m\n"
        f"OnUnitActiveSec={schedule_minutes}m\n"
        "RandomizedDelaySec=15s\n"
        "Unit=collab-wake.service\n"
        "Persistent=true\n\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )
    return {
        "collab-wake.service": service,
        "collab-wake.timer": timer,
    }


def _render_macos_plist(
    *,
    repo_dir: Path,
    env_file: Path,
    mcp_url: str,
    runner: str,
    runner_cmd: str,
    agy_mode: str,
    schedule_minutes: int,
    max_units_per_tick: int,
    max_parallel_roles: int,
    run_timeout_seconds: int,
) -> dict[str, str]:
    venv_py = repo_dir / ".venv/bin/python3"
    py_exec = str(venv_py) if venv_py.is_file() else sys.executable
    cli_args = _render_wake_cli_args(
        mcp_url=mcp_url,
        runner=runner,
        runner_cmd=runner_cmd,
        agy_mode=agy_mode,
        max_units_per_tick=max_units_per_tick,
        max_parallel_roles=max_parallel_roles,
        run_timeout_seconds=run_timeout_seconds,
        env_file=env_file,
    )
    prog_xml = "\n".join(f"        <string>{_xml_escape(tok)}</string>" for tok in [py_exec, *cli_args])
    interval_sec = int(schedule_minutes) * 60
    plist = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n'
        "<dict>\n"
        "    <key>Label</key>\n"
        "    <string>com.vinhthang.collab-wake</string>\n\n"
        "    <key>WorkingDirectory</key>\n"
        f"    <string>{_xml_escape(str(repo_dir))}</string>\n\n"
        "    <key>ProgramArguments</key>\n"
        "    <array>\n"
        f"{prog_xml}\n"
        "    </array>\n\n"
        "    <key>RunAtLoad</key>\n"
        "    <true/>\n\n"
        "    <key>StartInterval</key>\n"
        f"    <integer>{interval_sec}</integer>\n\n"
        "    <key>StandardOutPath</key>\n"
        "    <string>/tmp/collab-wake.stdout.log</string>\n\n"
        "    <key>StandardErrorPath</key>\n"
        "    <string>/tmp/collab-wake.stderr.log</string>\n"
        "</dict>\n"
        "</plist>\n"
    )
    return {"com.vinhthang.collab-wake.plist": plist}


def install_schedule(
    *,
    platform: str = "auto",
    mcp_url: str = "https://collab.vinhthang.dev",
    runner: str = "claude",
    runner_cmd: str = "",
    agy_mode: str = "auto",
    schedule_minutes: int = 15,
    max_units_per_tick: int = 2,
    max_parallel_roles: int = 2,
    run_timeout_seconds: int = 900,
    env_file: Path = DEFAULT_ENV_FILE,
    install_dir: Path | None = None,
    repo_dir: Path = REPO_ROOT,
    dry_run: bool = False,
    enable: bool = False,
) -> dict[str, Any]:
    """Generate (and optionally enable) Linux systemd or macOS launchd wake schedules."""
    eff_platform = _resolve_platform(platform)
    if eff_platform == "linux":
        target_dir = install_dir if install_dir is not None else (Path.home() / ".config/systemd/user")
        rendered = _render_linux_units(
            repo_dir=repo_dir,
            env_file=env_file,
            mcp_url=mcp_url,
            runner=runner,
            runner_cmd=runner_cmd,
            agy_mode=agy_mode,
            schedule_minutes=schedule_minutes,
            max_units_per_tick=max_units_per_tick,
            max_parallel_roles=max_parallel_roles,
            run_timeout_seconds=run_timeout_seconds,
        )
        next_steps = [
            f"Edit {env_file} and add your 3-word COLLAB_KEY_* role key(s)",
            "systemctl --user daemon-reload && systemctl --user enable --now collab-wake.timer",
        ]
    else:
        target_dir = install_dir if install_dir is not None else (Path.home() / "Library/LaunchAgents")
        rendered = _render_macos_plist(
            repo_dir=repo_dir,
            env_file=env_file,
            mcp_url=mcp_url,
            runner=runner,
            runner_cmd=runner_cmd,
            agy_mode=agy_mode,
            schedule_minutes=schedule_minutes,
            max_units_per_tick=max_units_per_tick,
            max_parallel_roles=max_parallel_roles,
            run_timeout_seconds=run_timeout_seconds,
        )
        plist_path = target_dir / "com.vinhthang.collab-wake.plist"
        next_steps = [
            f"Edit {env_file} and add your 3-word COLLAB_KEY_* role key(s)",
            f"launchctl load -w {plist_path}",
        ]

    written_files = [str(target_dir / name) for name in rendered]
    env_created = False
    enabled_ok = False

    if not dry_run:
        target_dir.mkdir(parents=True, exist_ok=True)
        for name, content in rendered.items():
            (target_dir / name).write_text(content, encoding="utf-8")

        if not env_file.exists() or env_file.stat().st_size == 0:
            env_file.parent.mkdir(parents=True, exist_ok=True)
            env_file.write_text(_render_env_template(mcp_url), encoding="utf-8")
            os.chmod(env_file, 0o600)
            env_created = True

        if enable:
            if eff_platform == "linux":
                subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
                subprocess.run(["systemctl", "--user", "enable", "--now", "collab-wake.timer"], check=True)
                enabled_ok = True
            else:
                plist_path = target_dir / "com.vinhthang.collab-wake.plist"
                subprocess.run(["launchctl", "load", "-w", str(plist_path)], check=True)
                enabled_ok = True

    return {
        "platform": eff_platform,
        "dry_run": dry_run,
        "runner": runner,
        "schedule_minutes": schedule_minutes,
        "env_file": str(env_file),
        "env_file_created": env_created,
        "files": written_files,
        "enabled": enabled_ok,
        "next_steps": next_steps,
    }


# ---------------------------------------------------------------------------
# CLI Argument Parsing & Validation (REQ-099)
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Zero-LLM wake multiplexer, per-role idle dispatcher, and OS scheduler self-setup for collab-mcp."
    )
    parser.add_argument(
        "--mcp-url",
        default=os.environ.get("COLLAB_MCP_URL", "https://collab.vinhthang.dev"),
        help="Base URL of collab-mcp (default: $COLLAB_MCP_URL or https://collab.vinhthang.dev).",
    )
    parser.add_argument(
        "--state-dir",
        default=str(DEFAULT_STATE_DIR),
        help="Directory for state.json and flock files (default: ~/.local/state/collab-wake).",
    )
    parser.add_argument(
        "--env-file",
        default="",
        help="Optional env file with COLLAB_MCP_URL and COLLAB_KEY_* (loaded on tick or created by --install-schedule).",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--once", action="store_true", default=True, help="Run a single tick and exit (default).")
    mode_group.add_argument("--watch", action="store_true", default=False, help="Run continuously every --interval seconds.")
    mode_group.add_argument(
        "--install-schedule",
        action="store_true",
        default=False,
        help="Generate Linux systemd --user or macOS launchd wake schedule + 0600 env template.",
    )
    parser.add_argument("--interval", type=int, default=900, help="Watch poll interval in seconds (>= 60, default 900).")
    parser.add_argument("--schedule-minutes", type=int, default=15, help="OS timer cadence in minutes for --install-schedule (>= 1, default 15).")
    parser.add_argument("--platform", choices=["auto", "linux", "macos"], default="auto", help="Target OS for --install-schedule.")
    parser.add_argument("--install-dir", default="", help="Override unit/plist output directory for --install-schedule.")
    parser.add_argument("--enable", action="store_true", default=False, help="With --install-schedule, immediately enable/load the OS timer.")
    parser.add_argument("--max-units-per-tick", type=int, default=2, help="Max dispatched units per tick (1..4, default 2).")
    parser.add_argument("--max-parallel-roles", type=int, default=2, help="Max concurrent role slots K (1..4, default 2).")
    parser.add_argument("--max-runs-per-day", type=int, default=40, help="Daily LLM runner cap (>= 1, default 40).")
    parser.add_argument("--run-timeout-seconds", type=int, default=900, help="Per-runner subprocess timeout (>= 1, default 900).")
    parser.add_argument("--max-ops-retries", type=int, default=2, help="Max zero-LLM retries per operational submission (0..5, default 2).")
    parser.add_argument("--stale-eval-cooldown-seconds", type=int, default=300, help="Cooldown before retrying retained-workstream stale evaluations (>= 0, default 300).")
    parser.add_argument("--max-item-fails", type=int, default=2, help="Consecutive failures before quarantine (>= 1, default 2).")
    parser.add_argument("--quarantine-ttl-seconds", type=int, default=21600, help="Quarantine duration in seconds (>= 0, default 21600).")
    parser.add_argument("--runner", choices=["claude", "codex", "agy", "command"], default="claude", help="Headless CLI runner adapter.")
    parser.add_argument("--runner-cmd", default="", help="Command argv string (required when --runner command).")
    parser.add_argument("--agy-mode", choices=sorted(VALID_AGY_MODES), default="auto", help="Execution mode when --runner agy (default: auto).")
    parser.add_argument("--dry-run", action="store_true", help="Read-only poll or schedule preview; performs zero mutations.")
    return parser


def validate_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.interval < 60:
        parser.error("--interval must be >= 60")
    if args.schedule_minutes < 1:
        parser.error("--schedule-minutes must be >= 1")
    if not (1 <= args.max_units_per_tick <= 4):
        parser.error("--max-units-per-tick must be between 1 and 4")
    if not (1 <= args.max_parallel_roles <= 4):
        parser.error("--max-parallel-roles must be between 1 and 4")
    if args.max_runs_per_day < 1:
        parser.error("--max-runs-per-day must be >= 1")
    if args.run_timeout_seconds < 1:
        parser.error("--run-timeout-seconds must be >= 1")
    if not (0 <= args.max_ops_retries <= 5):
        parser.error("--max-ops-retries must be between 0 and 5")
    if args.stale_eval_cooldown_seconds < 0:
        parser.error("--stale-eval-cooldown-seconds must be >= 0")
    if args.max_item_fails < 1:
        parser.error("--max-item-fails must be >= 1")
    if args.quarantine_ttl_seconds < 0:
        parser.error("--quarantine-ttl-seconds must be >= 0")
    if args.runner == "command" and (not (args.runner_cmd or "").strip() or not shlex.split(args.runner_cmd)):
        parser.error("--runner-cmd must be non-empty when --runner command")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    validate_args(parser, args)

    if args.install_schedule:
        env_path = Path(args.env_file).expanduser() if args.env_file else DEFAULT_ENV_FILE
        install_dir = Path(args.install_dir).expanduser() if args.install_dir else None
        out = install_schedule(
            platform=args.platform,
            mcp_url=args.mcp_url,
            runner=args.runner,
            runner_cmd=args.runner_cmd,
            agy_mode=args.agy_mode,
            schedule_minutes=args.schedule_minutes,
            max_units_per_tick=args.max_units_per_tick,
            max_parallel_roles=args.max_parallel_roles,
            run_timeout_seconds=args.run_timeout_seconds,
            env_file=env_path,
            install_dir=install_dir,
            dry_run=args.dry_run,
            enable=args.enable,
        )
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    if args.env_file:
        _load_env_file(Path(args.env_file).expanduser())

    state_dir = Path(args.state_dir).expanduser()
    if args.watch:
        run_watch_loop(
            mcp_url=args.mcp_url,
            state_dir=state_dir,
            interval=args.interval,
            max_units_per_tick=args.max_units_per_tick,
            max_parallel_roles=args.max_parallel_roles,
            max_runs_per_day=args.max_runs_per_day,
            run_timeout_seconds=args.run_timeout_seconds,
            max_ops_retries=args.max_ops_retries,
            stale_eval_cooldown_seconds=args.stale_eval_cooldown_seconds,
            max_item_fails=args.max_item_fails,
            quarantine_ttl_seconds=args.quarantine_ttl_seconds,
            runner=args.runner,
            runner_cmd=args.runner_cmd,
            agy_mode=args.agy_mode,
            dry_run=args.dry_run,
        )
        return 0

    rc, summary = run_tick(
        mcp_url=args.mcp_url,
        state_dir=state_dir,
        max_units_per_tick=args.max_units_per_tick,
        max_parallel_roles=args.max_parallel_roles,
        max_runs_per_day=args.max_runs_per_day,
        run_timeout_seconds=args.run_timeout_seconds,
        max_ops_retries=args.max_ops_retries,
        stale_eval_cooldown_seconds=args.stale_eval_cooldown_seconds,
        max_item_fails=args.max_item_fails,
        quarantine_ttl_seconds=args.quarantine_ttl_seconds,
        runner=args.runner,
        runner_cmd=args.runner_cmd,
        agy_mode=args.agy_mode,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
