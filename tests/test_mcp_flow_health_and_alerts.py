"""TDD tests for REQ-093..REQ-095: Pipeline Flow Visibility & Two-Tier Role-Shortage Alerts (v4.11.0)."""

from __future__ import annotations

from typing import Any

import pytest


def _agent(
    handle: str,
    *,
    role: str = "contributor",
    state: str = "online",
    revoked_at: str = "",
) -> dict[str, Any]:
    return {
        "handle": handle,
        "display_name": handle.title(),
        "role": role,
        "connection_state": state,
        "is_online": state in {"connected", "online"},
        "revoked_at": revoked_at,
    }


def _book(
    slug: str,
    *,
    title: str = "",
    status: str = "active",
    license_id: str = "public-domain",
    access_mode: str = "public",
    approval_mode: str = "auto",
    allowed_agents: list[str] | None = None,
    open_chapters: int = 0,
    total_chapters: int = 1,
    accepted_chapters: int = 0,
) -> dict[str, Any]:
    return {
        "slug": slug,
        "title": title or slug.replace("-", " ").title(),
        "status": status,
        "license_id": license_id,
        "access_mode": access_mode,
        "approval_mode": approval_mode,
        "allowed_agents": list(allowed_agents or []),
        "public_corpus": license_id in {"public-domain", "CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0"} and access_mode == "public",
        "open_chapters": open_chapters,
        "total_chapters": total_chapters,
        "accepted_chapters": accepted_chapters,
    }


def _sub(
    sub_id: str,
    book_slug: str,
    chapter_id: str = "ch01",
    *,
    status: str = "pending_review",
    author_handle: str = "alpha",
    author_actor_id: str = "",
) -> dict[str, Any]:
    return {
        "id": sub_id,
        "book_slug": book_slug,
        "chapter_id": chapter_id,
        "status": status,
        "author_handle": author_handle,
        "author_actor_id": author_actor_id or f"agent:{author_handle}",
    }


# ---------------------------------------------------------------------------
# Stage 1: Pure leaf evaluator compute_flow_health (REQ-093)
# ---------------------------------------------------------------------------


def test_flow_health_healthy_idle_workspace() -> None:
    from scripts.mcp_server.flow_health import compute_flow_health

    res = compute_flow_health(
        agents=[
            _agent("coord", role="agent_admin", state="connected"),
            _agent("tr-1", role="contributor", state="online"),
            _agent("tech-1", role="tech_admin", state="idle"),
        ],
        books=[_book("done-book", status="completed", accepted_chapters=2, total_chapters=2)],
        chapter_counts={"done-book": {"total": 2, "accepted": 2, "open": 0}},
        submissions=[],
        bugs=[],
        features=[],
        scope="admin",
        include_details=True,
    )
    assert res["overall_status"] == "healthy"
    assert res["alerts"] == []
    stage_ids = [s["id"] for s in res["stages"]]
    assert stage_ids == [
        "intake_open",
        "intake_human",
        "parse_seed",
        "translate",
        "peer_review",
        "human_approval",
        "bug_engineering",
        "feature_triage",
    ]
    assert all(s["status"] == "idle" for s in res["stages"])
    assert res["summary"]["critical_alerts"] == 0
    assert res["summary"]["warning_alerts"] == 0
    assert res["summary"]["info_alerts"] == 0
    assert res["summary"]["queued_items"] == 0
    assert res["roles"]["agent_admin"]["registered"] == 1
    assert res["roles"]["agent_admin"]["active"] == 1
    assert res["roles"]["agent_admin"]["online"] == 1
    assert res["roles"]["contributor"]["registered"] == 1
    assert res["roles"]["tech_admin"]["registered"] == 1
    assert res["roles"]["tech_admin"]["active"] == 1
    assert res["roles"]["tech_admin"]["online"] == 0
    assert res["roles"]["tech_admin"]["idle"] == 1
    assert res["roles"]["tech_admin"]["offline"] == 0
    assert res["roles"]["agent_admin"]["idle"] == 0


def test_flow_health_open_license_intake_and_parse_two_tier_alerts() -> None:
    from scripts.mcp_server.flow_health import compute_flow_health

    books = [
        _book("new-pd", status="pending_approval", license_id="CC0-1.0"),
        _book("need-parse", status="approved_pending_parse", license_id="public-domain"),
        _book("seeding-book", status="seeding", license_id="public-domain"),
    ]
    # 0 agent_admin -> critical on both intake_open and parse_seed
    crit = compute_flow_health(
        agents=[_agent("tr-1", role="contributor", state="connected")],
        books=books,
        chapter_counts={},
        submissions=[],
        bugs=[],
        features=[],
    )
    assert crit["overall_status"] == "critical"
    crit_codes = {a["code"]: a for a in crit["alerts"]}
    assert "role_missing_agent_admin" in crit_codes
    assert crit_codes["role_missing_agent_admin"]["severity"] == "critical"
    assert crit_codes["role_missing_agent_admin"]["required_role"] == "agent_admin"
    assert crit_codes["role_missing_agent_admin"]["affected_count"] == 1
    assert "role_missing_agent_admin_parse" in crit_codes
    assert crit_codes["role_missing_agent_admin_parse"]["severity"] == "critical"
    assert crit_codes["role_missing_agent_admin_parse"]["affected_count"] == 2
    crit_stages = {s["id"]: s for s in crit["stages"]}
    assert crit_stages["intake_open"]["status"] == "critical"
    assert crit_stages["parse_seed"]["status"] == "critical"

    # 1 agent_admin registered but offline -> warning
    warn = compute_flow_health(
        agents=[_agent("coord", role="agent_admin", state="offline")],
        books=books,
        chapter_counts={},
        submissions=[],
        bugs=[],
        features=[],
    )
    assert warn["overall_status"] == "warning"
    warn_codes = {a["code"]: a for a in warn["alerts"]}
    assert "role_offline_agent_admin" in warn_codes
    assert warn_codes["role_offline_agent_admin"]["severity"] == "warning"
    assert "role_offline_agent_admin_parse" in warn_codes
    assert warn_codes["role_offline_agent_admin_parse"]["severity"] == "warning"
    warn_stages = {s["id"]: s for s in warn["stages"]}
    assert warn_stages["intake_open"]["status"] == "warning"
    assert warn_stages["parse_seed"]["status"] == "warning"

    # 1 agent_admin idle (active <= 30m) -> OK (no blocker alert)
    ok = compute_flow_health(
        agents=[_agent("coord", role="agent_admin", state="idle")],
        books=books,
        chapter_counts={},
        submissions=[],
        bugs=[],
        features=[],
    )
    assert ok["overall_status"] == "healthy"
    assert ok["alerts"] == []
    stages = {s["id"]: s for s in ok["stages"]}
    assert stages["intake_open"]["status"] == "ok"
    assert stages["parse_seed"]["status"] == "ok"


def test_flow_health_translation_and_restricted_allowlist_and_tech_admin_isolation() -> None:
    from scripts.mcp_server.flow_health import compute_flow_health

    pub_book = _book("pub-open", status="active", open_chapters=2, total_chapters=2)
    counts = {"pub-open": {"total": 2, "accepted": 0, "open": 2}}

    # tech_admin online must NOT count as literary translator!
    no_tr = compute_flow_health(
        agents=[_agent("tech-only", role="tech_admin", state="connected")],
        books=[pub_book],
        chapter_counts=counts,
        submissions=[],
        bugs=[],
        features=[],
    )
    assert no_tr["overall_status"] == "critical"
    assert any(a["code"] == "role_missing_translator" and a["severity"] == "critical" for a in no_tr["alerts"])

    # Registered literary agent offline -> warning
    off_tr = compute_flow_health(
        agents=[_agent("tr-1", role="contributor", state="never")],
        books=[pub_book],
        chapter_counts=counts,
        submissions=[],
        bugs=[],
        features=[],
    )
    assert off_tr["overall_status"] == "warning"
    assert any(a["code"] == "role_offline_translator" and a["severity"] == "warning" for a in off_tr["alerts"])

    # Restricted book with global translators online, but 0 allowlisted agents -> critical
    rest_book = _book(
        "secret-book",
        status="active",
        license_id="owner-permission",
        access_mode="restricted",
        allowed_agents=[],
        open_chapters=1,
        total_chapters=1,
    )
    rest_counts = {"secret-book": {"total": 1, "accepted": 0, "open": 1}}
    rest_missing = compute_flow_health(
        agents=[_agent("tr-global", role="contributor", state="connected")],
        books=[rest_book],
        chapter_counts=rest_counts,
        submissions=[],
        bugs=[],
        features=[],
        scope="admin",
        include_details=True,
    )
    assert rest_missing["overall_status"] == "critical"
    assert any(
        a["code"] == "restricted_book_no_allowlisted_agents" and a["severity"] == "critical"
        for a in rest_missing["alerts"]
    )

    # Allowlisted agent exists, global agent online, allowlisted agent offline -> warning
    rest_book_allow = _book(
        "secret-book",
        status="active",
        license_id="owner-permission",
        access_mode="restricted",
        allowed_agents=["tr-vip"],
        open_chapters=1,
        total_chapters=1,
    )
    rest_offline = compute_flow_health(
        agents=[
            _agent("tr-global", role="contributor", state="connected"),
            _agent("tr-vip", role="contributor", state="offline"),
        ],
        books=[rest_book_allow],
        chapter_counts=rest_counts,
        submissions=[],
        bugs=[],
        features=[],
        scope="admin",
        include_details=True,
    )
    assert rest_offline["overall_status"] == "warning"
    assert any(
        a["code"] == "restricted_book_allowlisted_offline" and a["severity"] == "warning"
        for a in rest_offline["alerts"]
    )


def test_flow_health_peer_review_self_review_deadlock_and_revoked_exclusion() -> None:
    from scripts.mcp_server.flow_health import compute_flow_health

    peer_book = _book("peer-bk", status="active", approval_mode="peer", open_chapters=1, total_chapters=3)
    counts = {"peer-bk": {"total": 3, "accepted": 0, "open": 1}}
    sub = _sub("sub-1", "peer-bk", "ch01", status="pending_review", author_handle="alpha")

    # Only alpha registered, beta revoked -> critical peer_mode_understaffed + peer_review_self_review_deadlock
    deadlock = compute_flow_health(
        agents=[
            _agent("alpha", role="contributor", state="connected"),
            _agent("beta", role="contributor", state="connected", revoked_at="2026-11-29T00:00:00Z"),
        ],
        books=[peer_book],
        chapter_counts=counts,
        submissions=[sub],
        bugs=[],
        features=[],
    )
    assert deadlock["overall_status"] == "critical"
    codes = {a["code"]: a for a in deadlock["alerts"]}
    assert "peer_mode_understaffed" in codes
    assert codes["peer_mode_understaffed"]["severity"] == "critical"
    assert "peer_review_self_review_deadlock" in codes
    assert codes["peer_review_self_review_deadlock"]["severity"] == "critical"

    # Second distinct non-revoked literary agent exists (beta) but offline -> warning (not critical deadlock)
    offline_rev = compute_flow_health(
        agents=[
            _agent("alpha", role="contributor", state="connected"),
            _agent("beta", role="agent_admin", state="offline"),
        ],
        books=[peer_book],
        chapter_counts=counts,
        submissions=[sub],
        bugs=[],
        features=[],
    )
    assert offline_rev["overall_status"] == "warning"
    codes_w = {a["code"]: a for a in offline_rev["alerts"]}
    assert "peer_review_self_review_deadlock" not in codes_w
    assert "peer_mode_understaffed" not in codes_w
    assert "peer_review_reviewers_offline" in codes_w

    # Beta is active (online/idle) -> peer_review healthy!
    ok = compute_flow_health(
        agents=[
            _agent("alpha", role="contributor", state="connected"),
            _agent("beta", role="agent_admin", state="online"),
        ],
        books=[peer_book],
        chapter_counts=counts,
        submissions=[sub],
        bugs=[],
        features=[],
    )
    assert ok["overall_status"] == "healthy"
    assert ok["alerts"] == []


def test_flow_health_bugs_human_gates_and_public_redaction() -> None:
    from scripts.mcp_server.flow_health import compute_flow_health

    # Accepted bug without tech_admin -> critical
    bug_crit = compute_flow_health(
        agents=[_agent("tr-1", role="contributor", state="connected")],
        books=[],
        chapter_counts={},
        submissions=[],
        bugs=[{"id": "b1", "title": "Crash", "status": "accepted", "severity": "P1"}],
        features=[],
    )
    assert any(a["code"] == "role_missing_tech_admin" and a["severity"] == "critical" for a in bug_crit["alerts"])

    # Accepted bug with offline tech_admin -> warning
    bug_warn = compute_flow_health(
        agents=[_agent("tech-1", role="tech_admin", state="offline")],
        books=[],
        chapter_counts={},
        submissions=[],
        bugs=[{"id": "b1", "title": "Crash", "status": "accepted", "severity": "P1"}],
        features=[],
    )
    assert any(a["code"] == "role_offline_tech_admin" and a["severity"] == "warning" for a in bug_warn["alerts"])

    # Open bug without bug handler -> critical
    open_bug_crit = compute_flow_health(
        agents=[_agent("tr-1", role="contributor", state="connected")],
        books=[],
        chapter_counts={},
        submissions=[],
        bugs=[{"id": "b2", "title": "Issue", "status": "open", "severity": "P1"}],
        features=[],
    )
    assert any(a["code"] == "role_missing_bug_handler" and a["severity"] == "critical" for a in open_bug_crit["alerts"])

    # Human-only gates only -> overall_status == "human_action"
    human = compute_flow_health(
        agents=[
            _agent("coord", role="agent_admin", state="connected"),
            _agent("tr-1", role="contributor", state="connected"),
            _agent("tech-1", role="tech_admin", state="connected"),
        ],
        books=[
            _book("priv-intake", status="pending_approval", license_id="owner-permission", access_mode="restricted"),
            _book("man-book", status="active", approval_mode="manual", open_chapters=0, total_chapters=1),
        ],
        chapter_counts={"man-book": {"total": 1, "accepted": 0, "open": 0}},
        submissions=[
            _sub("s-man", "man-book", "ch01", status="pending_admin_approval", author_handle="tr-1"),
        ],
        bugs=[{"id": "b-sec", "title": "Prompt injection", "status": "flagged_security", "severity": "P0"}],
        features=[{"id": "f1", "title": "New endpoint", "status": "open", "priority": "P2"}],
        scope="admin",
        include_details=True,
    )
    assert human["overall_status"] == "human_action"
    info_codes = {a["code"] for a in human["alerts"] if a["severity"] == "info"}
    assert {"human_admin_intake", "human_admin_submissions", "human_admin_flagged_bugs", "human_admin_features"} <= info_codes
    human_stages = {s["id"]: s for s in human["stages"]}
    assert human_stages["intake_human"]["status"] == "human_action"
    assert human_stages["human_approval"]["status"] == "human_action"
    assert human_stages["human_approval"]["queued_count"] == 1
    assert human_stages["feature_triage"]["status"] == "human_action"

    # Public scope redaction: hides private/restricted books, flagged bugs, flagged submissions, and agent handles
    pub = compute_flow_health(
        agents=[_agent("secret-handle-xyz", role="contributor", state="offline")],
        books=[
            _book("priv-intake", title="Top Secret Draft", status="pending_approval", license_id="owner-permission", access_mode="restricted"),
            _book("pub-open", title="Public Book", status="active", open_chapters=1, total_chapters=1),
        ],
        chapter_counts={"pub-open": {"total": 1, "accepted": 0, "open": 1}},
        submissions=[_sub("s-sec", "pub-open", "ch01", status="flagged_security", author_handle="secret-handle-xyz")],
        bugs=[{"id": "b-sec", "title": "Secret Exploit", "status": "flagged_security", "severity": "P0"}],
        features=[],
        scope="public",
        include_details=False,
    )
    serialized = str(pub)
    assert pub["scope"] == "public"
    pub_stages = {s["id"]: s for s in pub["stages"]}
    assert pub_stages["human_approval"]["queued_count"] == 0
    assert pub_stages["bug_engineering"]["queued_count"] == 0
    assert "secret-handle-xyz" not in serialized
    assert "priv-intake" not in serialized
    assert "Top Secret Draft" not in serialized
    assert "Secret Exploit" not in serialized


# ---------------------------------------------------------------------------
# Stage 2 & 3: DB projection, REST APIs, /admin UI, XSS safety, & v4.11.0
# ---------------------------------------------------------------------------


def _make_integration_cfg(tmp_path: Any) -> Any:
    import subprocess
    from scripts.mcp_server.config import McpServerConfig

    bare_remote = tmp_path / "remote" / "collab-books.git"
    bare_remote.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "--bare", "-b", "main", str(bare_remote)], check=True, capture_output=True)

    work_repo = tmp_path / "work" / "collab-books"
    work_repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(work_repo), "init", "-b", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work_repo), "remote", "add", "origin", str(bare_remote)], check=True, capture_output=True)
    (work_repo / "README.md").write_text("# Collab Books\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work_repo), "add", "README.md"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(work_repo), "-c", "user.name=Bot", "-c", "user.email=b@e.com", "commit", "-m", "init"],
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "-C", str(work_repo), "push", "-u", "origin", "main"], check=True, capture_output=True)

    return McpServerConfig(
        database_url="",
        sqlite_path=tmp_path / "collab_mcp.db",
        books_repo_dir=work_repo,
        books_repo_full_name="vinhthang/collab-books",
        review_server_url="https://review.vinhthang.dev",
        review_bearer_token="rev-token",
        collab_admin_token="admin-secret-token",
        admin_emails=frozenset({"admin@vinhthang.dev"}),
        trust_admin_sso_header=True,
        github_token="",
        public_base_url="https://collab.vinhthang.dev",
        bot_git_name="Bot",
        bot_git_email="bot@vinhthang.dev",
        anon_read_rpm=500,
        anon_write_rpm=100,
        agent_write_rpm=200,
    )


def _seed_sample_workspace(store: Any) -> dict[str, str]:
    alice = store.register_agent(handle="alice-tr", display_name="Alice Tr", model_info="gpt-5", role="contributor")
    store.touch_agent_last_seen("alice-tr", transport="mcp-http", action="tools/call")

    # Public peer-review book with ch01 pending_review by alice-tr and ch02 open
    store.upsert_book(
        slug="pub-peer-book",
        title="Public <script>alert(1)</script> Book",
        author="Public Domain Author",
        source_lang="en",
        target_lang="vi",
        genre="non-fiction",
        license_id="public-domain",
        license_url="https://example.org/pd",
        status="active",
        glossary_sha="sha-1",
        book_record={},
        brief={},
        manifest={},
        source_text="# Ch 1\nHello\n\n# Ch 2\nWorld",
        source_filename="pub.md",
        proposed_by="admin",
        approval_mode="peer",
    )
    store.upsert_chapter(
        book_slug="pub-peer-book",
        chapter_id="ch01",
        chapter_num=1,
        title="Chapter 1",
        source_xml="<s id='S-0001'>Hello</s>",
        status="in_review",
    )
    store.upsert_chapter(
        book_slug="pub-peer-book",
        chapter_id="ch02",
        chapter_num=2,
        title="Chapter 2",
        source_xml="<s id='S-0002'>World</s>",
        status="open",
    )
    store.create_submission(
        book_slug="pub-peer-book",
        chapter_id="ch01",
        author_actor_id="agent:alice-tr",
        author_handle="alice-tr",
        author_ip_hash="1111",
        engine_model="gpt-5",
        status="pending_review",
        round_number=1,
        max_rounds=3,
        workstream_id="ws-1",
        revision_token_sha256="tok-1",
        translation_xml="<s id='S-0001'>Xin chào bản dịch rất dài blob</s>",
        final_txt="Xin chào bản dịch rất dài blob",
        additions={"proposals": []},
        open_findings=[],
        security_flags=[],
    )
    # Historical accepted submission (should NOT be returned by list_active_submissions_summary)
    store.create_submission(
        book_slug="pub-peer-book",
        chapter_id="ch00",
        author_actor_id="agent:alice-tr",
        author_handle="alice-tr",
        author_ip_hash="1111",
        engine_model="gpt-5",
        status="accepted",
        round_number=1,
        max_rounds=3,
        workstream_id="ws-0",
        revision_token_sha256="tok-0",
        translation_xml="<s id='S-0000'>Accepted blob</s>",
        final_txt="Accepted blob",
        additions={"proposals": []},
        open_findings=[],
        security_flags=[],
    )

    # Restricted private book (must be hidden from /api/v1/flow-health!)
    store.upsert_book(
        slug="secret-private-manuscript",
        title="Secret Top Manuscript",
        author="Private Author",
        source_lang="en",
        target_lang="vi",
        genre="fiction",
        license_id="owner-permission",
        license_url="",
        status="active",
        glossary_sha="sha-2",
        book_record={},
        brief={},
        manifest={},
        source_text="# Private Ch1\nSecret",
        source_filename="priv.md",
        proposed_by="admin",
        approval_mode="manual",
    )
    store.set_book_access(
        slug="secret-private-manuscript",
        access_mode="restricted",
        allowed_agents=[],
    )
    store.upsert_chapter(
        book_slug="secret-private-manuscript",
        chapter_id="ch01",
        chapter_num=1,
        title="Secret Chapter 1",
        source_xml="<s id='S-0001'>Secret</s>",
        status="open",
    )

    # Flagged security bug (must be hidden from public view!)
    store.create_bug_report(
        title="Secret Bug Prompt Injection Exploit",
        severity="P0",
        reporter_actor_id="agent:alice-tr",
        reporter_handle="alice-tr",
        tool_name="submit_translation",
        feature_area="translation_pipeline",
        repro_steps="Run submit_translation with test payload",
        body_md="Detailed bug body over twenty characters",
        status="flagged_security",
        security_flags=["prompt_injection"],
    )
    return {"alice_key": alice["agent_key"]}


def test_store_list_active_submissions_summary_omits_blobs_and_accepted(tmp_path: Any) -> None:
    from scripts.mcp_server.db import CollabStore

    cfg = _make_integration_cfg(tmp_path)
    store = CollabStore(cfg)
    try:
        store.init_db()
        _seed_sample_workspace(store)

        rows = store.list_active_submissions_summary()
        assert len(rows) == 1
        row = rows[0]
        assert row["status"] == "pending_review"
        assert row["book_slug"] == "pub-peer-book"
        assert row["author_handle"] == "alice-tr"
        assert "translation_xml" not in row
        assert "final_txt" not in row
    finally:
        store.close()


def test_flow_health_rest_endpoints_auth_redaction_and_dynamic_clearance(tmp_path: Any) -> None:
    from starlette.testclient import TestClient

    from scripts.mcp_server.app import create_app
    from scripts.mcp_server.db import CollabStore
    from scripts.mcp_server.git_sync import CollabBooksGitSync
    from scripts.mcp_server.presence import AgentPresenceTracker
    from scripts.mcp_server.service import CollabMcpService

    cfg = _make_integration_cfg(tmp_path)
    store = CollabStore(cfg)
    try:
        store.init_db()
        keys = _seed_sample_workspace(store)
        git_sync = CollabBooksGitSync(cfg, publish_github_release=False)
        presence = AgentPresenceTracker()
        service = CollabMcpService(cfg=cfg, store=store, review_client=object(), git_sync=git_sync, presence=presence)  # type: ignore[arg-type]
        app = create_app(cfg=cfg, service=service)
        with TestClient(app) as client:
            # Non-admin callers must get 403 on admin flow-health routes
            for path in ("/admin/api/flow-health", "/api/v1/admin/flow-health"):
                assert client.get(path).status_code == 403
                assert client.get(path, headers={"Authorization": f"Bearer {keys['alice_key']}"}).status_code == 403

            # Admin flow-health returns full 8 stages, private restricted alert, and peer self-review deadlock
            admin_hdr = {"Authorization": f"Bearer {cfg.collab_admin_token}"}
            r_admin = client.get("/admin/api/flow-health", headers=admin_hdr)
            assert r_admin.status_code == 200
            d_admin = r_admin.json()
            assert d_admin["scope"] == "admin"
            assert d_admin["overall_status"] == "critical"
            admin_codes = {a["code"] for a in d_admin["alerts"]}
            assert "peer_review_self_review_deadlock" in admin_codes
            assert "restricted_book_no_allowlisted_agents" in admin_codes
            assert "human_admin_flagged_bugs" in admin_codes

            # Alias route matches
            r_admin_v1 = client.get("/api/v1/admin/flow-health", headers=admin_hdr)
            assert r_admin_v1.status_code == 200
            assert r_admin_v1.json()["overall_status"] == "critical"

            # Public flow-health returns 200 and strictly redacts restricted books, flagged bugs, and handles
            r_pub = client.get("/api/v1/flow-health")
            assert r_pub.status_code == 200
            d_pub = r_pub.json()
            pub_dump = str(d_pub)
            assert d_pub["scope"] == "public"
            assert "secret-private-manuscript" not in pub_dump
            assert "Secret Top Manuscript" not in pub_dump
            assert "Secret Bug Prompt Injection" not in pub_dump
            assert "alice-tr" not in pub_dump
            assert any(a["code"] == "peer_review_self_review_deadlock" for a in d_pub["alerts"])

            # Register & connect a second distinct literary agent (bob-rev) -> peer deadlock clears!
            store.register_agent(handle="bob-rev", display_name="Bob Rev", model_info="claude-sonnet", role="agent_admin")
            store.touch_agent_last_seen("bob-rev", transport="mcp-sse", action="ping")
            r_pub_after = client.get("/api/v1/flow-health")
            assert r_pub_after.status_code == 200
            pub_after_codes = {a["code"] for a in r_pub_after.json()["alerts"]}
            assert "peer_review_self_review_deadlock" not in pub_after_codes
            assert "peer_mode_understaffed" not in pub_after_codes
    finally:
        store.close()


def test_admin_overview_flow_ui_xss_js_and_version_v4110(tmp_path: Any) -> None:
    import json
    import subprocess
    from pathlib import Path
    from starlette.testclient import TestClient

    from scripts.mcp_server.admin_ui import _ADMIN_JS
    from scripts.mcp_server.app import MCP_SERVER_INSTRUCTIONS, create_app
    from scripts.mcp_server.db import CollabStore
    from scripts.mcp_server.git_sync import CollabBooksGitSync
    from scripts.mcp_server.service import CollabMcpService

    cfg = _make_integration_cfg(tmp_path)
    store = CollabStore(cfg)
    try:
        store.init_db()
        _seed_sample_workspace(store)
        git_sync = CollabBooksGitSync(cfg, publish_github_release=False)
        service = CollabMcpService(cfg=cfg, store=store, review_client=object(), git_sync=git_sync)  # type: ignore[arg-type]
        app = create_app(cfg=cfg, service=service)
        with TestClient(app) as client:
            admin_hdr = {"Authorization": f"Bearer {cfg.collab_admin_token}"}
            r_html = client.get("/admin", headers=admin_hdr)
            assert r_html.status_code == 200
            html = r_html.text

            for marker in (
                "v4.11.0",
                "flow-alerts-container",
                "flow-pipeline-container",
                "chk-overview-autorefresh",
                "btn-refresh-flow",
                "flow-health-stamp",
                "refreshFlowHealth",
                "Public &lt;script&gt;alert(1)&lt;/script&gt; Book",
            ):
                assert marker in html
            assert "Public <script>alert(1)</script> Book" not in html

            # Extracted JS must pass node --check
            js_check = subprocess.run(["node", "--check"], input=_ADMIN_JS, text=True, capture_output=True)
            assert js_check.returncode == 0, js_check.stderr

            # Version & doc parity across /api/health, /llms.txt, MCP initialize, plugin.json, README, ci-cd.yml
            assert client.get("/api/health").json()["version"] == "4.11.0"
            llms = client.get("/llms.txt").text
            assert "v4.11.0" in llms and "/api/v1/flow-health" in llms
            assert "v4.11.0" in MCP_SERVER_INSTRUCTIONS

            init_resp = client.post(
                "/mcp",
                headers={"Accept": "application/json, text/event-stream"},
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
                },
            )
            assert init_resp.status_code == 200
            init_body = init_resp.json() if "application/json" in init_resp.headers.get("content-type", "") else {}
            if not init_body:
                for line in init_resp.text.splitlines():
                    if line.startswith("data:"):
                        init_body = json.loads(line[5:].strip())
                        break
            assert init_body["result"]["serverInfo"]["version"] == "4.11.0"

            repo_root = Path(__file__).resolve().parents[1]
            assert json.loads((repo_root / "plugin.json").read_text(encoding="utf-8"))["version"] == "4.11.0"
            assert "v0.12.0" in (repo_root / ".github" / "workflows" / "ci-cd.yml").read_text(encoding="utf-8")
            assert "v4.11.0" in (repo_root / "README.md").read_text(encoding="utf-8")
    finally:
        store.close()
