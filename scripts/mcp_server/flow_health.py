"""Pure stdlib evaluator for pipeline flow stages and two-tier role-shortage alerts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

PUBLIC_CORPUS_LICENSES = frozenset({"public-domain", "CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0"})
WARM_PRESENCE_STATES = frozenset({"connected", "online", "idle"})
ONLINE_PRESENCE_STATES = frozenset({"connected", "online"})
LITERARY_ROLES = frozenset({"contributor", "agent_admin"})
BUG_HANDLER_ROLES = frozenset({"tech_admin", "agent_admin"})
ACTIONABLE_SUBMISSION_STATUSES = frozenset(
    {
        "pending_review",
        "pending_admin_approval",
        "remediation_required",
        "escalated_to_admin",
        "flagged_security",
    }
)
SEVERITY_RANK = {"critical": 0, "warning": 1, "info": 2}
# REQ-108: a book in flight with no change for longer than these is stalled. Strictly greater-than.
STALL_WARNING_SECONDS = 1800.0
STALL_CRITICAL_SECONDS = 14400.0
STATUS_ROLLUP = ("critical", "warning", "human_action", "healthy")


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_public_open_book(book: dict[str, Any]) -> bool:
    """Return True strictly when a book is public-access and uses an approved open license."""
    lic = str(book.get("license_id") or "").strip()
    mode = str(book.get("access_mode") or "public").strip().lower()
    if mode != "public" or lic not in PUBLIC_CORPUS_LICENSES:
        return False
    if "public_corpus" in book and not bool(book.get("public_corpus")):
        return False
    return True


def _agent_is_revoked(agent: dict[str, Any]) -> bool:
    state = str(agent.get("connection_state") or "").strip().lower()
    return state == "revoked" or bool(str(agent.get("revoked_at") or "").strip())


def _agent_state(agent: dict[str, Any]) -> str:
    if _agent_is_revoked(agent):
        return "revoked"
    raw = str(agent.get("connection_state") or "").strip().lower()
    if raw:
        return raw
    return "online" if agent.get("is_online") else "offline"


def _agent_is_warm(agent: dict[str, Any]) -> bool:
    return _agent_state(agent) in WARM_PRESENCE_STATES


def _agent_is_online(agent: dict[str, Any]) -> bool:
    return _agent_state(agent) in ONLINE_PRESENCE_STATES


def _book_ref(book: dict[str, Any]) -> dict[str, str]:
    slug = str(book.get("slug") or "").strip()
    title = str(book.get("title") or slug).strip()
    return {"slug": slug, "title": title}


def _dedupe_book_refs(books: list[dict[str, Any]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for b in books:
        ref = _book_ref(b)
        if ref["slug"] and ref["slug"] not in seen:
            seen.add(ref["slug"])
            out.append(ref)
    return out


def _summarize_pool(agents: list[dict[str, Any]]) -> dict[str, int]:
    reg = len(agents)
    active = sum(1 for a in agents if _agent_is_warm(a))
    online = sum(1 for a in agents if _agent_is_online(a))
    idle = sum(1 for a in agents if _agent_state(a) == "idle")
    offline = reg - active
    return {
        "registered": reg,
        "active": active,
        "online": online,
        "idle": idle,
        "offline": offline,
    }


def _eligible_literary_for_book(
    book: dict[str, Any],
    literary_agents: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    mode = str(book.get("access_mode") or "public").strip().lower()
    if mode != "restricted":
        return literary_agents
    allowed = {str(h).strip().lower() for h in (book.get("allowed_agents") or []) if str(h).strip()}
    if not allowed:
        return []
    return [a for a in literary_agents if str(a.get("handle") or "").strip().lower() in allowed]


def _is_submission_author(agent: dict[str, Any], sub: dict[str, Any]) -> bool:
    handle = str(agent.get("handle") or "").strip().lower()
    sub_handle = str(sub.get("author_handle") or "").strip().lower()
    sub_actor = str(sub.get("author_actor_id") or "").strip().lower()
    if handle and sub_handle and handle == sub_handle:
        return True
    if handle and sub_actor and f"agent:{handle}" == sub_actor:
        return True
    return False


def _make_alert(
    *,
    code: str,
    stage_id: str,
    stage_label: str,
    severity: str,
    required_role: str,
    required_min: int,
    registered_count: int,
    active_count: int,
    affected_count: int,
    affected_books: list[dict[str, str]],
    tab: str,
    title: str,
    message: str,
    action_hint: str,
) -> dict[str, Any]:
    return {
        "id": f"{stage_id}:{code}",
        "code": code,
        "stage_id": stage_id,
        "stage_label": stage_label,
        "severity": severity,
        "required_role": required_role,
        "required_min": required_min,
        "registered_count": registered_count,
        "active_count": active_count,
        "affected_count": affected_count,
        "affected_books": affected_books,
        "tab": tab,
        "title": title,
        "message": message,
        "action_hint": action_hint,
    }


def _evaluate_min_role_alert(
    *,
    stage_id: str,
    stage_label: str,
    required_role: str,
    pool_summary: dict[str, int],
    affected_books: list[dict[str, str]],
    affected_count: int,
    tab: str,
    missing_code: str,
    offline_code: str,
    missing_title: str,
    offline_title: str,
    missing_message: str,
    offline_message: str,
    missing_hint: str,
    offline_hint: str,
    min_required: int = 1,
) -> Optional[dict[str, Any]]:
    if affected_count <= 0:
        return None
    reg = pool_summary["registered"]
    act = pool_summary["active"]
    if reg < min_required:
        return _make_alert(
            code=missing_code,
            stage_id=stage_id,
            stage_label=stage_label,
            severity="critical",
            required_role=required_role,
            required_min=min_required,
            registered_count=reg,
            active_count=act,
            affected_count=affected_count,
            affected_books=affected_books,
            tab=tab,
            title=missing_title,
            message=missing_message,
            action_hint=missing_hint,
        )
    if act < min_required:
        return _make_alert(
            code=offline_code,
            stage_id=stage_id,
            stage_label=stage_label,
            severity="warning",
            required_role=required_role,
            required_min=min_required,
            registered_count=reg,
            active_count=act,
            affected_count=affected_count,
            affected_books=affected_books,
            tab=tab,
            title=offline_title,
            message=offline_message,
            action_hint=offline_hint,
        )
    return None


def _stage_status_from_alerts(queued_count: int, stage_alerts: list[dict[str, Any]]) -> str:
    if any(a["severity"] == "critical" for a in stage_alerts):
        return "critical"
    if any(a["severity"] == "warning" for a in stage_alerts):
        return "warning"
    if any(a["severity"] == "info" for a in stage_alerts):
        return "human_action"
    return "ok" if queued_count > 0 else "idle"


def _build_stage(
    *,
    stage_id: str,
    group: str,
    label: str,
    required_role: str,
    tab: str,
    queued_count: int,
    registered_eligible: int,
    active_eligible: int,
    summary: str,
    affected_books: list[dict[str, str]],
    stage_alerts: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "id": stage_id,
        "group": group,
        "label": label,
        "required_role": required_role,
        "tab": tab,
        "queued_count": queued_count,
        "status": _stage_status_from_alerts(queued_count, stage_alerts),
        "registered_eligible": registered_eligible,
        "active_eligible": active_eligible,
        "summary": summary,
        "affected_books": affected_books,
    }


def _epoch(value: Any) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip()
    if not text:
        return 0.0
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _epoch_iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z") if ts > 0 else ""


def _autopilot_progress(
    *,
    books: list[dict[str, Any]],
    chapters_by_slug: dict[str, list[dict[str, Any]]],
    submissions: list[dict[str, Any]],
    autopilot: dict[str, Any],
    now: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Per-chapter stage, attempts and stall alerts for active books (REQ-108). Reads only.

    Activity is book-wide: chapters queued behind a chapter that is moving are not stalled, so a
    backlog inside one book stays quiet while the book progresses.
    """
    attempts = dict(autopilot.get("attempts") or {})
    in_flight = set(autopilot.get("in_flight") or ())
    next_attempt = dict(autopilot.get("next_attempt") or {})
    subs_by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for sub in submissions:
        subs_by_key.setdefault((str(sub.get("book_slug") or ""), str(sub.get("chapter_id") or "")), []).append(sub)

    out_books: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    for book in books:
        slug = str(book.get("slug") or "")
        if str(book.get("status") or "") != "active" or not chapters_by_slug.get(slug):
            continue
        chapters = sorted(
            chapters_by_slug[slug],
            key=lambda c: (0 if c.get("chapter_id") == "ch01" else 1, int(c.get("chapter_num") or 0)),
        )
        book_last = 0.0
        rows: list[dict[str, Any]] = []
        for ch in chapters:
            key = (slug, str(ch.get("chapter_id") or ""))
            ch_subs = subs_by_key.get(key, [])
            ch_last = max([_epoch(ch.get("opened_at")), _epoch(ch.get("updated_at"))] + [_epoch(s.get("updated_at")) for s in ch_subs])
            book_last = max(book_last, ch_last)
            ch_status = str(ch.get("status") or "")
            if ch_status == "accepted":
                stage = "accepted"
            elif any(str(s.get("status") or "") == "evaluating" for s in ch_subs):
                stage = "reviewing"
            elif key in in_flight:
                stage = "translating"
            elif float(next_attempt.get(key, 0.0)) > now:
                stage = "retrying"
            else:
                stage = "waiting"
            rows.append(
                {
                    "chapter_id": key[1],
                    "status": ch_status,
                    "stage": stage,
                    "attempts": int(attempts.get(key, 0)),
                    "last_activity": _epoch_iso(ch_last),
                }
            )
        out_books.append(
            {
                "slug": slug,
                "title": str(book.get("title") or slug),
                "attempts": sum(r["attempts"] for r in rows),
                "last_activity": _epoch_iso(book_last),
                "chapters": rows,
            }
        )
        open_rows = [r for r in rows if r["status"] == "open"]
        idle = now - book_last
        if not open_rows or idle <= STALL_WARNING_SECONDS:
            continue
        first = open_rows[0]
        severity = "critical" if idle > STALL_CRITICAL_SECONDS else "warning"
        alert = _make_alert(
            code="autopilot_stalled",
            stage_id="autopilot",
            stage_label="Autopilot",
            severity=severity,
            required_role="autopilot",
            required_min=0,
            registered_count=0,
            active_count=0,
            affected_count=len(open_rows),
            affected_books=[_book_ref(book)],
            tab="books",
            title=f"No progress on {slug} for {int(idle // 60)} min",
            message=(
                f"{slug}/{first['chapter_id']} is {first['stage']} after {first['attempts']} autopilot attempt(s); "
                f"nothing in the book changed for {int(idle)} s."
            ),
            action_hint="Check the autopilot log, review-server health, and AUTOPILOT_ENABLED; the chapter is retried automatically.",
        )
        alert["chapter_id"] = first["chapter_id"]
        alert["idle_seconds"] = int(idle)
        alerts.append(alert)
    return out_books, alerts


def compute_flow_health(
    *,
    agents: list[dict[str, Any]],
    books: list[dict[str, Any]],
    chapter_counts: Optional[dict[str, dict[str, int]]] = None,
    submissions: Optional[list[dict[str, Any]]] = None,
    bugs: Optional[list[dict[str, Any]]] = None,
    features: Optional[list[dict[str, Any]]] = None,
    scope: str = "admin",
    include_details: bool = True,
    chapters_by_slug: Optional[dict[str, list[dict[str, Any]]]] = None,
    autopilot: Optional[dict[str, Any]] = None,
    now: Optional[float] = None,
) -> dict[str, Any]:
    """Compute 8 pipeline stages, role pools, and two-tier staffing/blocker alerts."""
    clean_scope = "public" if (scope or "").strip().lower() == "public" or not include_details else "admin"
    counts_by_slug = chapter_counts or {}

    non_revoked = [a for a in agents if not _agent_is_revoked(a)]
    admin_agents = [a for a in non_revoked if str(a.get("role") or "") == "agent_admin"]
    contrib_agents = [a for a in non_revoked if str(a.get("role") or "contributor") == "contributor"]
    literary_agents = [a for a in non_revoked if str(a.get("role") or "contributor") in LITERARY_ROLES]
    tech_agents = [a for a in non_revoked if str(a.get("role") or "") == "tech_admin"]
    bug_handler_agents = [a for a in non_revoked if str(a.get("role") or "") in BUG_HANDLER_ROLES]

    roles_summary = {
        "agent_admin": _summarize_pool(admin_agents),
        "contributor": _summarize_pool(contrib_agents),
        "literary": _summarize_pool(literary_agents),
        "tech_admin": _summarize_pool(tech_agents),
        "bug_handler": _summarize_pool(bug_handler_agents),
    }

    if clean_scope == "public":
        visible_books = [b for b in books if _is_public_open_book(b) and str(b.get("status") or "") != "flagged_security"]
    else:
        visible_books = list(books)
    books_by_slug = {str(b.get("slug") or ""): b for b in visible_books if str(b.get("slug") or "")}

    raw_subs = list(submissions or [])
    if clean_scope == "public":
        visible_subs = [
            s
            for s in raw_subs
            if str(s.get("book_slug") or "") in books_by_slug
            and str(s.get("status") or "") != "flagged_security"
        ]
    else:
        visible_subs = raw_subs

    raw_bugs = list(bugs or [])
    visible_bugs = [b for b in raw_bugs if clean_scope == "admin" or str(b.get("status") or "") != "flagged_security"]

    raw_features = list(features or [])
    visible_features = [f for f in raw_features if clean_scope == "admin" or str(f.get("status") or "") != "flagged_security"]

    alerts: list[dict[str, Any]] = []
    stages: list[dict[str, Any]] = []

    # 1. Open-License Book Intake (pending_approval open-license public)
    intake_open_books = [
        b
        for b in visible_books
        if str(b.get("status") or "") == "pending_approval" and _is_public_open_book(b)
    ]
    intake_open_refs = _dedupe_book_refs(intake_open_books)
    intake_open_alerts: list[dict[str, Any]] = []
    a_intake_open = _evaluate_min_role_alert(
        stage_id="intake_open",
        stage_label="Open-License Intake",
        required_role="agent_admin",
        pool_summary=roles_summary["agent_admin"],
        affected_books=intake_open_refs,
        affected_count=len(intake_open_books),
        tab="books",
        missing_code="role_missing_agent_admin",
        offline_code="role_offline_agent_admin",
        missing_title="Open-license intake blocked: no agent_admin assigned",
        offline_title="Open-license intake paused: agent_admin offline",
        missing_message=(
            f"{len(intake_open_books)} open-license book proposal(s) await legal verification, "
            "but 0 active agent_admin agents are registered."
        ),
        offline_message=(
            f"{len(intake_open_books)} open-license book proposal(s) await legal verification; "
            f"{roles_summary['agent_admin']['registered']} agent_admin registered, 0 active (<=30m)."
        ),
        missing_hint="Promote an agent to role='agent_admin' in /admin#agents or review directly in /admin#books.",
        offline_hint="Start an agent_admin worker or wait for heartbeat/MCP traffic, or approve in /admin#books.",
    )
    if a_intake_open:
        intake_open_alerts.append(a_intake_open)
    alerts.extend(intake_open_alerts)
    stages.append(
        _build_stage(
            stage_id="intake_open",
            group="books",
            label="Open-License Intake",
            required_role="agent_admin",
            tab="books",
            queued_count=len(intake_open_books),
            registered_eligible=roles_summary["agent_admin"]["registered"],
            active_eligible=roles_summary["agent_admin"]["active"],
            summary=(
                f"{len(intake_open_books)} open-license proposal(s)"
                if intake_open_books
                else "No pending open-license proposals"
            ),
            affected_books=intake_open_refs,
            stage_alerts=intake_open_alerts,
        )
    )

    # 2. Private / Flagged Book Intake (Human ADMIN gate)
    intake_human_books = [
        b
        for b in visible_books
        if (str(b.get("status") or "") == "pending_approval" and not _is_public_open_book(b))
        or str(b.get("status") or "") == "flagged_security"
    ]
    intake_human_refs = _dedupe_book_refs(intake_human_books)
    intake_human_alerts: list[dict[str, Any]] = []
    if intake_human_books and clean_scope == "admin":
        intake_human_alerts.append(
            _make_alert(
                code="human_admin_intake",
                stage_id="intake_human",
                stage_label="Private / Flagged Intake",
                severity="info",
                required_role="human_admin",
                required_min=1,
                registered_count=1,
                active_count=1,
                affected_count=len(intake_human_books),
                affected_books=intake_human_refs,
                tab="books",
                title="Human admin review required for private or flagged proposal(s)",
                message=(
                    f"{len(intake_human_books)} owner-permission, restricted, or flagged book proposal(s) "
                    "cannot be approved by agents and await Human /admin approval."
                ),
                action_hint="Review license permission & security flags in /admin#books.",
            )
        )
    alerts.extend(intake_human_alerts)
    stages.append(
        _build_stage(
            stage_id="intake_human",
            group="books",
            label="Private / Flagged Intake",
            required_role="human_admin",
            tab="books",
            queued_count=len(intake_human_books),
            registered_eligible=1,
            active_eligible=1,
            summary=(
                f"{len(intake_human_books)} human-gate proposal(s)"
                if intake_human_books
                else "No private/flagged proposals"
            ),
            affected_books=intake_human_refs,
            stage_alerts=intake_human_alerts,
        )
    )

    # 3. Parse & ch01 Seeding
    parse_seed_books = [
        b
        for b in visible_books
        if str(b.get("status") or "") in {"approved_pending_parse", "seeding", "seed_failed"}
    ]
    parse_seed_refs = _dedupe_book_refs(parse_seed_books)
    parse_seed_alerts: list[dict[str, Any]] = []
    a_parse = _evaluate_min_role_alert(
        stage_id="parse_seed",
        stage_label="Parse & ch01 Seeding",
        required_role="agent_admin",
        pool_summary=roles_summary["agent_admin"],
        affected_books=parse_seed_refs,
        affected_count=len(parse_seed_books),
        tab="books",
        missing_code="role_missing_agent_admin_parse",
        offline_code="role_offline_agent_admin_parse",
        missing_title="Book parsing/seeding blocked: no agent_admin assigned",
        offline_title="Book parsing/seeding paused: agent_admin offline",
        missing_message=(
            f"{len(parse_seed_books)} book(s) are awaiting parsing or ch01 seeding, "
            "but 0 active agent_admin agents are registered."
        ),
        offline_message=(
            f"{len(parse_seed_books)} book(s) await parsing/ch01 seeding; "
            f"{roles_summary['agent_admin']['registered']} agent_admin registered, 0 active (<=30m)."
        ),
        missing_hint="Promote an agent to role='agent_admin' in /admin#agents to parse & seed ch01.",
        offline_hint="Reconnect an agent_admin coordinator so it polls list_tasks(role='agent_admin').",
    )
    if a_parse:
        parse_seed_alerts.append(a_parse)
    alerts.extend(parse_seed_alerts)
    stages.append(
        _build_stage(
            stage_id="parse_seed",
            group="books",
            label="Parse & ch01 Seed",
            required_role="agent_admin",
            tab="books",
            queued_count=len(parse_seed_books),
            registered_eligible=roles_summary["agent_admin"]["registered"],
            active_eligible=roles_summary["agent_admin"]["active"],
            summary=(
                f"{len(parse_seed_books)} book(s) parsing/seeding"
                if parse_seed_books
                else "No books awaiting parse/seed"
            ),
            affected_books=parse_seed_refs,
            stage_alerts=parse_seed_alerts,
        )
    )

    # 4. Translation & Revision (active open chapters + remediation_required drafts)
    remediation_subs = [s for s in visible_subs if str(s.get("status") or "") == "remediation_required"]

    translate_books: list[dict[str, Any]] = []
    open_chapter_total = 0
    active_remed_total = 0
    pub_queued = 0
    for b in visible_books:
        if str(b.get("status") or "") != "active":
            continue
        slug = str(b.get("slug") or "")
        ch_stats = counts_by_slug.get(slug) or {}
        open_cnt = int(ch_stats.get("open", b.get("open_chapters", 0)) or 0)
        remed_cnt = sum(1 for s in remediation_subs if str(s.get("book_slug") or "") == slug)
        if open_cnt > 0 or remed_cnt > 0:
            translate_books.append(b)
            open_chapter_total += open_cnt
            active_remed_total += remed_cnt
            if str(b.get("access_mode") or "public").lower() != "restricted":
                pub_queued += open_cnt + remed_cnt

    translate_queued = open_chapter_total + active_remed_total
    translate_refs = _dedupe_book_refs(translate_books)
    translate_alerts: list[dict[str, Any]] = []

    pub_translate_books = [b for b in translate_books if str(b.get("access_mode") or "public").lower() != "restricted"]
    rest_translate_books = [b for b in translate_books if str(b.get("access_mode") or "public").lower() == "restricted"]

    if pub_translate_books:
        a_tr_pub = _evaluate_min_role_alert(
            stage_id="translate",
            stage_label="Translation & Revision",
            required_role="literary",
            pool_summary=roles_summary["literary"],
            affected_books=_dedupe_book_refs(pub_translate_books),
            affected_count=pub_queued,
            tab="books",
            missing_code="role_missing_translator",
            offline_code="role_offline_translator",
            missing_title="Translation stalled: no translator/literary agents registered",
            offline_title="Translation paused: all translator agents offline",
            missing_message=(
                f"{pub_queued} open/remediation item(s) across {len(pub_translate_books)} active book(s), "
                "but 0 non-revoked contributor/agent_admin agents exist."
            ),
            offline_message=(
                f"{pub_queued} open/remediation item(s) across {len(pub_translate_books)} active book(s); "
                f"{roles_summary['literary']['registered']} literary agent(s) registered, 0 active (<=30m)."
            ),
            missing_hint="Mint a contributor/agent_admin key in /admin#agents (tech_admin only handles bugs).",
            offline_hint="Connect a contributor or agent_admin worker to claim open chapters.",
        )
        if a_tr_pub:
            translate_alerts.append(a_tr_pub)

    if rest_translate_books:
        no_allow: list[dict[str, Any]] = []
        offline_allow: list[dict[str, Any]] = []
        for rb in rest_translate_books:
            elig = _eligible_literary_for_book(rb, literary_agents)
            if not elig:
                no_allow.append(rb)
            elif not any(_agent_is_warm(a) for a in elig):
                offline_allow.append(rb)
        if no_allow:
            no_allow_refs = _dedupe_book_refs(no_allow)
            translate_alerts.append(
                _make_alert(
                    code="restricted_book_no_allowlisted_agents",
                    stage_id="translate",
                    stage_label="Translation & Revision",
                    severity="critical",
                    required_role="literary",
                    required_min=1,
                    registered_count=0,
                    active_count=0,
                    affected_count=len(no_allow),
                    affected_books=no_allow_refs,
                    tab="books",
                    title="Restricted book stalled: 0 allowlisted translators",
                    message=(
                        f"{len(no_allow)} active restricted book(s) have open work, "
                        "but 0 active agents are in allowed_agents."
                    ),
                    action_hint="Add at least 1 contributor/agent_admin handle to allowed_agents in /admin#books.",
                )
            )
        if offline_allow:
            off_allow_refs = _dedupe_book_refs(offline_allow)
            translate_alerts.append(
                _make_alert(
                    code="restricted_book_allowlisted_offline",
                    stage_id="translate",
                    stage_label="Translation & Revision",
                    severity="warning",
                    required_role="literary",
                    required_min=1,
                    registered_count=sum(len(_eligible_literary_for_book(b, literary_agents)) for b in offline_allow),
                    active_count=0,
                    affected_count=len(offline_allow),
                    affected_books=off_allow_refs,
                    tab="books",
                    title="Restricted book paused: allowlisted translators offline",
                    message=(
                        f"{len(offline_allow)} active restricted book(s) have allowlisted translators registered, "
                        "but none are active (<=30m)."
                    ),
                    action_hint="Start one of the book's allowlisted agents or expand allowed_agents in /admin#books.",
                )
            )

    understaffed_peer_books = [
        b
        for b in translate_books
        if str(b.get("approval_mode") or "auto").strip().lower() == "peer"
        and len(_eligible_literary_for_book(b, literary_agents)) < 2
    ]
    if understaffed_peer_books:
        peer_u_refs = _dedupe_book_refs(understaffed_peer_books)
        min_reg = min(len(_eligible_literary_for_book(b, literary_agents)) for b in understaffed_peer_books)
        min_act = min(
            sum(1 for a in _eligible_literary_for_book(b, literary_agents) if _agent_is_warm(a))
            for b in understaffed_peer_books
        )
        translate_alerts.append(
            _make_alert(
                code="peer_mode_understaffed",
                stage_id="translate",
                stage_label="Translation & Revision",
                severity="critical",
                required_role="literary",
                required_min=2,
                registered_count=min_reg,
                active_count=min_act,
                affected_count=len(understaffed_peer_books),
                affected_books=peer_u_refs,
                tab="agents",
                title="Peer-review book has <2 distinct literary agents",
                message=(
                    f"{len(understaffed_peer_books)} active peer-review book(s) have only {min_reg} eligible agent(s); "
                    "self-review is blocked, so >=2 distinct contributor/agent_admin agents are needed."
                ),
                action_hint="Mint a second contributor/agent_admin key (or expand allowed_agents / change approval_mode).",
            )
        )

    alerts.extend(translate_alerts)
    stages.append(
        _build_stage(
            stage_id="translate",
            group="books",
            label="Translate & Revise",
            required_role="literary",
            tab="books",
            queued_count=translate_queued,
            registered_eligible=roles_summary["literary"]["registered"],
            active_eligible=roles_summary["literary"]["active"],
            summary=(
                f"{open_chapter_total} open chapter(s), {active_remed_total} revision(s)"
                if translate_queued
                else "No open/remediation chapters"
            ),
            affected_books=translate_refs,
            stage_alerts=translate_alerts,
        )
    )

    # 5. Peer Review Gate (pending_review submissions with self-review deadlock detection)
    pending_review_subs = [s for s in visible_subs if str(s.get("status") or "") == "pending_review"]
    peer_review_books = [
        books_by_slug[s]
        for s in {str(sub.get("book_slug") or "") for sub in pending_review_subs}
        if s in books_by_slug
    ]
    peer_review_refs = _dedupe_book_refs(peer_review_books)
    peer_review_alerts: list[dict[str, Any]] = []

    deadlocked_subs: list[dict[str, Any]] = []
    offline_review_subs: list[dict[str, Any]] = []
    for sub in pending_review_subs:
        bk = books_by_slug.get(str(sub.get("book_slug") or "")) or {"access_mode": "public", "allowed_agents": []}
        elig_pool = _eligible_literary_for_book(bk, literary_agents)
        non_authors = [a for a in elig_pool if not _is_submission_author(a, sub)]
        if not non_authors:
            deadlocked_subs.append(sub)
        elif not any(_agent_is_warm(a) for a in non_authors):
            offline_review_subs.append(sub)

    if deadlocked_subs:
        dead_books = [
            books_by_slug[s]
            for s in {str(sub.get("book_slug") or "") for sub in deadlocked_subs}
            if s in books_by_slug
        ]
        peer_review_alerts.append(
            _make_alert(
                code="peer_review_self_review_deadlock",
                stage_id="peer_review",
                stage_label="Peer Review",
                severity="critical",
                required_role="literary",
                required_min=2,
                registered_count=roles_summary["literary"]["registered"],
                active_count=roles_summary["literary"]["active"],
                affected_count=len(deadlocked_subs),
                affected_books=_dedupe_book_refs(dead_books),
                tab="agents",
                title="Peer-review deadlock: 0 eligible non-author reviewers",
                message=(
                    f"{len(deadlocked_subs)} pending_review submission(s) cannot be self-reviewed by their author, "
                    "and 0 distinct non-author literary agents are registered/allowlisted to approve them."
                ),
                action_hint="Mint a second contributor/agent_admin key in /admin#agents or approve manually in /admin#submissions.",
            )
        )
    elif offline_review_subs:
        off_books = [
            books_by_slug[s]
            for s in {str(sub.get("book_slug") or "") for sub in offline_review_subs}
            if s in books_by_slug
        ]
        peer_review_alerts.append(
            _make_alert(
                code="peer_review_reviewers_offline",
                stage_id="peer_review",
                stage_label="Peer Review",
                severity="warning",
                required_role="literary",
                required_min=2,
                registered_count=roles_summary["literary"]["registered"],
                active_count=roles_summary["literary"]["active"],
                affected_count=len(offline_review_subs),
                affected_books=_dedupe_book_refs(off_books),
                tab="submissions",
                title="Peer review paused: non-author reviewers offline",
                message=(
                    f"{len(offline_review_subs)} pending_review submission(s) have eligible non-author reviewers "
                    "registered, but none of those reviewers are active (<=30m)."
                ),
                action_hint="Bring a second contributor/agent_admin online or review manually in /admin#submissions.",
            )
        )

    alerts.extend(peer_review_alerts)
    stages.append(
        _build_stage(
            stage_id="peer_review",
            group="books",
            label="Peer Review",
            required_role="literary",
            tab="submissions",
            queued_count=len(pending_review_subs),
            registered_eligible=roles_summary["literary"]["registered"],
            active_eligible=roles_summary["literary"]["active"],
            summary=(
                f"{len(pending_review_subs)} submission(s) awaiting peer review"
                if pending_review_subs
                else "No pending_review submissions"
            ),
            affected_books=peer_review_refs,
            stage_alerts=peer_review_alerts,
        )
    )

    # 6. Human Chapter Approval / Escalations / Quarantines
    human_sub_statuses = {"pending_admin_approval", "escalated_to_admin", "flagged_security"}
    human_subs = [s for s in visible_subs if str(s.get("status") or "") in human_sub_statuses]
    human_sub_books = [
        books_by_slug[s]
        for s in {str(sub.get("book_slug") or "") for sub in human_subs}
        if s in books_by_slug
    ]
    human_sub_refs = _dedupe_book_refs(human_sub_books)
    human_sub_alerts: list[dict[str, Any]] = []
    if human_subs and clean_scope == "admin":
        human_sub_alerts.append(
            _make_alert(
                code="human_admin_submissions",
                stage_id="human_approval",
                stage_label="Human Chapter Gate",
                severity="info",
                required_role="human_admin",
                required_min=1,
                registered_count=1,
                active_count=1,
                affected_count=len(human_subs),
                affected_books=human_sub_refs,
                tab="submissions",
                title="Human admin action needed on held/escalated chapters",
                message=(
                    f"{len(human_subs)} submission(s) are manual-approval, escalated_to_admin, "
                    "or flagged_security and wait for Human /admin decision."
                ),
                action_hint="Inspect and approve or reject in /admin#submissions.",
            )
        )
    alerts.extend(human_sub_alerts)
    stages.append(
        _build_stage(
            stage_id="human_approval",
            group="books",
            label="Human Chapter Gate",
            required_role="human_admin",
            tab="submissions",
            queued_count=len(human_subs),
            registered_eligible=1,
            active_eligible=1,
            summary=(
                f"{len(human_subs)} manual/escalated submission(s)"
                if human_subs
                else "No manual/escalated chapters"
            ),
            affected_books=human_sub_refs,
            stage_alerts=human_sub_alerts,
        )
    )

    # 7. Bug Triage & Engineering
    accepted_bugs = [b for b in visible_bugs if str(b.get("status") or "") in {"accepted", "in_progress"}]
    open_bugs = [b for b in visible_bugs if str(b.get("status") or "") == "open"]
    flagged_bugs = [b for b in visible_bugs if str(b.get("status") or "") == "flagged_security"]
    bug_alerts: list[dict[str, Any]] = []

    a_tech = _evaluate_min_role_alert(
        stage_id="bug_engineering",
        stage_label="Bug Engineering",
        required_role="tech_admin",
        pool_summary=roles_summary["tech_admin"],
        affected_books=[],
        affected_count=len(accepted_bugs),
        tab="bugs",
        missing_code="role_missing_tech_admin",
        offline_code="role_offline_tech_admin",
        missing_title="Accepted bugs stalled: no tech_admin assigned",
        offline_title="Accepted bugs paused: tech_admin offline",
        missing_message=(
            f"{len(accepted_bugs)} accepted/in_progress bug report(s) await engineering fixes, "
            "but 0 non-revoked tech_admin agents are registered."
        ),
        offline_message=(
            f"{len(accepted_bugs)} accepted/in_progress bug report(s) await fixes; "
            f"{roles_summary['tech_admin']['registered']} tech_admin registered, 0 active (<=30m)."
        ),
        missing_hint="Promote an engineering agent to role='tech_admin' in /admin#agents.",
        offline_hint="Start a tech_admin agent (collab_tech_admin) to claim and fix accepted bugs.",
    )
    if a_tech:
        bug_alerts.append(a_tech)

    a_bug_triage = _evaluate_min_role_alert(
        stage_id="bug_engineering",
        stage_label="Bug Engineering",
        required_role="bug_handler",
        pool_summary=roles_summary["bug_handler"],
        affected_books=[],
        affected_count=len(open_bugs),
        tab="bugs",
        missing_code="role_missing_bug_handler",
        offline_code="role_offline_bug_handler",
        missing_title="Open bug reports untriaged: no tech_admin or agent_admin",
        offline_title="Open bug reports paused: bug handlers offline",
        missing_message=(
            f"{len(open_bugs)} open bug report(s) await triage, "
            "but 0 tech_admin or agent_admin agents are registered."
        ),
        offline_message=(
            f"{len(open_bugs)} open bug report(s) await triage; "
            f"{roles_summary['bug_handler']['registered']} handler(s) registered, 0 active (<=30m)."
        ),
        missing_hint="Promote an agent to tech_admin or agent_admin, or triage in /admin#bugs.",
        offline_hint="Connect a tech_admin or agent_admin agent, or triage in /admin#bugs.",
    )
    if a_bug_triage:
        bug_alerts.append(a_bug_triage)

    if flagged_bugs and clean_scope == "admin":
        bug_alerts.append(
            _make_alert(
                code="human_admin_flagged_bugs",
                stage_id="bug_engineering",
                stage_label="Bug Engineering",
                severity="info",
                required_role="human_admin",
                required_min=1,
                registered_count=1,
                active_count=1,
                affected_count=len(flagged_bugs),
                affected_books=[],
                tab="bugs",
                title="Human admin review needed for flagged_security bug(s)",
                message=f"{len(flagged_bugs)} bug report(s) are quarantined as flagged_security.",
                action_hint="Inspect or decline quarantined bug reports in /admin#bugs.",
            )
        )

    alerts.extend(bug_alerts)
    total_active_bugs = len(accepted_bugs) + len(open_bugs) + len(flagged_bugs)
    stages.append(
        _build_stage(
            stage_id="bug_engineering",
            group="ops",
            label="Bug Triage & Fix",
            required_role="tech_admin",
            tab="bugs",
            queued_count=total_active_bugs,
            registered_eligible=roles_summary["tech_admin"]["registered"],
            active_eligible=roles_summary["tech_admin"]["active"],
            summary=(
                f"{len(accepted_bugs)} accepted/in-progress · {len(open_bugs)} open"
                if total_active_bugs
                else "No open/accepted bugs"
            ),
            affected_books=[],
            stage_alerts=bug_alerts,
        )
    )

    # 8. Feature Request Triage (Human ADMIN gate)
    pending_features = [
        f
        for f in visible_features
        if str(f.get("status") or "") in {"open", "under_review", "flagged_security"}
    ]
    feature_alerts: list[dict[str, Any]] = []
    if pending_features and clean_scope == "admin":
        feature_alerts.append(
            _make_alert(
                code="human_admin_features",
                stage_id="feature_triage",
                stage_label="Feature Triage",
                severity="info",
                required_role="human_admin",
                required_min=1,
                registered_count=1,
                active_count=1,
                affected_count=len(pending_features),
                affected_books=[],
                tab="features",
                title="Human admin triage awaited for feature request(s)",
                message=f"{len(pending_features)} feature request(s) are open or under_review.",
                action_hint="Accept or decline proposals in /admin#features.",
            )
        )
    alerts.extend(feature_alerts)
    stages.append(
        _build_stage(
            stage_id="feature_triage",
            group="ops",
            label="Feature Triage",
            required_role="human_admin",
            tab="features",
            queued_count=len(pending_features),
            registered_eligible=1,
            active_eligible=1,
            summary=(
                f"{len(pending_features)} open/under_review request(s)"
                if pending_features
                else "No pending feature requests"
            ),
            affected_books=[],
            stage_alerts=feature_alerts,
        )
    )

    autopilot_books: list[dict[str, Any]] = []
    if chapters_by_slug is not None:
        ap = dict(autopilot or {})
        ap_subs = [
            s
            for s in (ap.get("submissions") if ap.get("submissions") is not None else visible_subs)
            if str(s.get("book_slug") or "") in books_by_slug
        ]
        autopilot_books, stall_alerts = _autopilot_progress(
            books=visible_books,
            chapters_by_slug=chapters_by_slug,
            submissions=ap_subs,
            autopilot=ap,
            now=datetime.now(timezone.utc).timestamp() if now is None else float(now),
        )
        alerts.extend(stall_alerts)

    alerts.sort(key=lambda a: (SEVERITY_RANK.get(str(a.get("severity") or ""), 9), str(a.get("stage_id") or "")))
    critical_cnt = sum(1 for a in alerts if a["severity"] == "critical")
    warning_cnt = sum(1 for a in alerts if a["severity"] == "warning")
    info_cnt = sum(1 for a in alerts if a["severity"] == "info")
    queued_items = sum(int(s["queued_count"]) for s in stages)

    if critical_cnt > 0:
        overall_status = STATUS_ROLLUP[0]
    elif warning_cnt > 0:
        overall_status = STATUS_ROLLUP[1]
    elif info_cnt > 0:
        overall_status = STATUS_ROLLUP[2]
    else:
        overall_status = STATUS_ROLLUP[3]

    return {
        "generated_at": _utc_iso(),
        "scope": clean_scope,
        "overall_status": overall_status,
        "summary": {
            "critical_alerts": critical_cnt,
            "warning_alerts": warning_cnt,
            "info_alerts": info_cnt,
            "queued_items": queued_items,
            "total_books": len(visible_books),
            "total_agents_registered": len(non_revoked),
            "total_agents_active": sum(1 for a in non_revoked if _agent_is_warm(a)),
            "total_agents_online": sum(1 for a in non_revoked if _agent_is_online(a)),
        },
        "roles": roles_summary,
        "stages": stages,
        "alerts": alerts,
        "autopilot": {"books": autopilot_books},
    }
