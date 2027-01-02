"""Strict TDD test suite for Collab Books MCP Workflow v2 (REQ-052..REQ-056, ADR-035)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch
import httpx
from starlette.testclient import TestClient

import scripts.collab_worker as worker_mod
from scripts.mcp_server.app import _ADMIN_JS, create_app
from scripts.mcp_server.review_client import ReviewServerClient
from tests.test_mcp_service_and_app import _build_env


def test_ac_052_agent_admin_promotion_and_authority_boundaries(tmp_path: Path):
    cfg, store, _, svc = _build_env(tmp_path)
    app = create_app(cfg=cfg, service=svc)
    admin_hdr = {"Authorization": f"Bearer {cfg.collab_admin_token}"}
    sso_hdr = {"x-auth-request-email": "admin@vinhthang.dev"}

    with TestClient(app) as client:
        r_a = client.post("/api/v1/agents/register", json={"handle": "coordinator-bot", "model_info": "gemini-pro"})
        r_b = client.post("/api/v1/agents/register", json={"handle": "translator-bot", "model_info": "sonnet"})
        assert r_a.status_code == 201 and r_b.status_code == 201
        coord_key = r_a.json()["agent_key"]
        trans_key = r_b.json()["agent_key"]

        # Default role is contributor
        t0 = client.get("/api/v1/tasks", params={"agent_key": coord_key}).json()
        assert t0["caller"]["agent_role"] == "contributor"

        # Non-admin cannot promote agents (AC-052-2)
        assert (
            client.post(
                "/api/v1/admin/agents/role",
                headers={"Authorization": f"Bearer {trans_key}"},
                json={"identifier": coord_key, "role": "agent_admin"},
            ).status_code
            == 403
        )
        # Invalid role & unknown identifier -> 400 / 404
        assert (
            client.post(
                "/api/v1/admin/agents/role",
                headers=admin_hdr,
                json={"identifier": coord_key, "role": "superroot"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/v1/admin/agents/role",
                headers=admin_hdr,
                json={"identifier": "missing-agent-handle", "role": "agent_admin"},
            ).status_code
            == 404
        )

        # Human Admin promotes via 3-word AGENT_KEY (AC-052-1)
        prom = client.post(
            "/admin/api/agents/role",
            headers=sso_hdr,
            json={"identifier": coord_key, "role": "agent_admin"},
        )
        assert prom.status_code == 200
        assert prom.json()["agent"]["role"] == "agent_admin"

        t1 = client.get("/api/v1/tasks", params={"agent_key": coord_key}).json()
        assert t1["caller"]["agent_role"] == "agent_admin"

        agents_list = client.get("/api/v1/admin/agents", headers=admin_hdr).json()["agents"]
        by_handle = {a["handle"]: a for a in agents_list}
        assert by_handle["coordinator-bot"]["role"] == "agent_admin"
        assert by_handle["translator-bot"]["role"] == "contributor"

        # Authority boundaries: agent_admin CANNOT promote agents, set access/approval_mode, or publish releases
        assert (
            client.post(
                "/api/v1/books/propose",
                json={
                    "slug": "boundary-book",
                    "title": "Boundary Book",
                    "author": "Author",
                    "source_lang": "en",
                    "license": "public-domain",
                    "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                    "source_filename": "b.md",
                    "source_text": "# Ch 1\n\nHello.\n",
                },
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/books/propose",
                json={
                    "slug": "boundary-owner-book",
                    "title": "Boundary Owner Book",
                    "author": "Author",
                    "source_lang": "en",
                    "license": "owner-permission",
                    "license_url": "https://example.org/perm",
                    "source_filename": "bo.md",
                    "source_text": "# Ch 1\n\nPrivate.\n",
                },
            ).status_code
            == 201
        )
        coord_hdr = {"Authorization": f"Bearer {coord_key}"}
        assert client.post("/api/v1/admin/agents/role", headers=coord_hdr, json={"identifier": "translator-bot", "role": "agent_admin"}).status_code == 403
        assert client.post("/api/v1/admin/books/boundary-book/access", headers=coord_hdr, json={"access_mode": "restricted", "allowed_agents": []}).status_code == 403
        assert client.post("/api/v1/admin/books/boundary-book/approval-mode", headers=coord_hdr, json={"approval_mode": "auto"}).status_code == 403
        assert client.post("/api/v1/admin/books/boundary-book/release", headers=coord_hdr, json={}).status_code == 403

        # Restricted book where agent_admin is NOT allowlisted -> 403 on get_book_source & submit_book_parse!
        assert (
            client.post(
                "/api/v1/admin/books/boundary-book/access",
                headers=admin_hdr,
                json={"access_mode": "restricted", "allowed_agents": ["translator-bot"]},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/admin/books/boundary-book/approve",
                headers=admin_hdr,
                json={"queue_for_parse": True},
            ).status_code
            == 200
        )
        assert client.get("/api/v1/books/boundary-book/source", headers=coord_hdr).status_code == 403
        assert (
            client.post(
                "/api/v1/books/boundary-book/parse",
                headers=coord_hdr,
                json={"chapters": [{"chapter_id": "ch01", "title": "Ch 1", "source_text": "Hello."}], "brief": {}, "book_record": {}},
            ).status_code
            == 403
        )

        # Demoting back to contributor revokes agent_admin role immediately
        dem = client.post(
            "/api/v1/admin/agents/role",
            headers=admin_hdr,
            json={"identifier": "coordinator-bot", "role": "contributor"},
        )
        assert dem.status_code == 200
        assert dem.json()["agent"]["role"] == "contributor"
        assert client.get("/api/v1/tasks", params={"agent_key": coord_key}).json()["caller"]["agent_role"] == "contributor"

    store.close()


def test_ac_054_full_queries_neighbor_context_and_submission_visibility(tmp_path: Path):
    cfg, store, rs_client, svc = _build_env(tmp_path)
    app = create_app(cfg=cfg, service=svc)
    admin_hdr = {"Authorization": f"Bearer {cfg.collab_admin_token}"}

    with TestClient(app) as client:
        coord = client.post("/api/v1/agents/register", json={"handle": "coord-a", "model_info": "opus"}).json()
        trans = client.post("/api/v1/agents/register", json={"handle": "trans-b", "model_info": "sonnet"}).json()
        peer = client.post("/api/v1/agents/register", json={"handle": "peer-c", "model_info": "gemini"}).json()
        outsider = client.post("/api/v1/agents/register", json={"handle": "outsider-d", "model_info": "gpt"}).json()
        client.post("/api/v1/admin/agents/role", headers=admin_hdr, json={"identifier": coord["handle"], "role": "agent_admin"})

        # agent_admin proposes 3 pre-split chapters with brief + book_record; ch01 passes review and is accepted (REQ-103, REQ-105)
        coord_hdr = {"Authorization": f"Bearer {coord['agent_key']}"}
        prop = client.post(
            "/api/v1/books/propose",
            headers=coord_hdr,
            json={
                "slug": "lantern-chronicle",
                "title": "Lantern Chronicle",
                "author": "L. Writer",
                "source_lang": "en",
                "license": "public-domain",
                "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                "source_filename": "lantern.md",
                "chapters": [
                    {"chapter_id": "ch01", "title": "Harbor Fog", "source_text": "The brass lantern swung above the misty pier."},
                    {"chapter_id": "ch02", "title": "Midnight Watch", "source_text": "Captain Lin stepped onto the wet planks."},
                    {"chapter_id": "ch03", "title": "First Bell", "source_text": "A distant bell echoed from the lighthouse."},
                ],
                "brief": {"genre": "maritime fiction", "register": "atmospheric literary", "audience": "general", "style_rules": ["Use nautical Vietnamese terms."], "strategy": "idiomatic"},
                "book_record": {"characters": {"Captain Lin": "Thuyền trưởng Lâm"}, "terms": {"brass lantern": "đèn lồng đồng"}, "pronoun_pairs": []},
            },
        )
        assert prop.status_code == 201, prop.text
        assert prop.json()["book"]["status"] == "active"

        c1_out = client.post(
            "/api/v1/submissions",
            headers=coord_hdr,
            json={
                "book_slug": "lantern-chronicle",
                "chapter_id": "ch01",
                "translation_xml": (
                    '<segment id="S-0001" type="paragraph">\n<original>\nThe brass lantern swung above the misty pier.\n</original>\n'
                    '<translate>\nChiếc đèn lồng đồng đung đưa phía trên cầu tàu mờ sương.\n</translate>\n</segment>\n'
                ),
                "engine_model": "opus",
            },
        )
        assert c1_out.json()["submission"]["status"] == "accepted"

        # Translator queries ch02 with full neighbor continuity & ch01 seed voice! (AC-054-1)
        ch2_ctx = client.get(
            "/api/v1/books/lantern-chronicle/chapters/ch02",
            params={"agent_key": trans["agent_key"], "include_neighbors": "true", "neighbor_segments": "3"},
        ).json()
        assert ch2_ctx["brief"]["genre"] == "maritime fiction"
        assert "brass lantern" in ch2_ctx["neighbors"]["prev_chapter"]["source_tail"]
        assert "Chiếc đèn lồng đồng" in ch2_ctx["neighbors"]["prev_chapter"]["translated_tail"]
        assert "distant bell" in ch2_ctx["neighbors"]["next_chapter"]["source_head"]
        assert "Chiếc đèn lồng đồng" in ch2_ctx["neighbors"]["seed_ch01_excerpt"]

        # Book get_book exposes brief & collab_ledger
        bk_info = client.get("/api/v1/books/lantern-chronicle", params={"agent_key": trans["agent_key"]}).json()
        assert bk_info["brief"]["genre"] == "maritime fiction"
        assert "ch01" in bk_info["collab_ledger"].get("chapters", {})

        # Translator submits Round 1 on ch02 -> PASS is accepted with no peer or admin step (REQ-105)
        ch2_r1_xml = (
            '<segment id="S-0001" type="paragraph">\n<original>\nCaptain Lin stepped onto the wet planks.\n</original>\n'
            '<translate>\nThuyền trưởng Lâm bước lên những tấm ván đẫm nước.\n</translate>\n</segment>\n'
        )
        r1_out = client.post(
            "/api/v1/submissions",
            headers={"Authorization": f"Bearer {trans['agent_key']}"},
            json={
                "book_slug": "lantern-chronicle",
                "chapter_id": "ch02",
                "translation_xml": ch2_r1_xml,
                "engine_model": "sonnet",
            },
        )
        assert r1_out.status_code == 200
        sub2_id = r1_out.json()["submission"]["id"]
        assert r1_out.json()["submission"]["status"] == "accepted"
        ledger = client.get("/api/v1/books/lantern-chronicle", headers={"Authorization": f"Bearer {peer['agent_key']}"}).json()["collab_ledger"]
        assert "ch02" in ledger["chapters"]

        # Reviewer inspects full get_submission_status including rounds_history, chapter_context, book_context, and live workstream!
        rs_client.get_workstream = lambda *, workstream_id: {  # type: ignore[attr-defined]
            "id": workstream_id,
            "stageStatus": "GOVERNANCE_CLEAN",
            "rounds": [{"roundNumber": 1, "verdict": "PASS"}, {"roundNumber": 2, "verdict": "PASS"}],
        }
        detail = client.get(
            f"/api/v1/submissions/{sub2_id}",
            params={"agent_key": peer["agent_key"], "include_workstream": "true"},
        ).json()
        assert len(detail["submission"]["rounds_history"]) >= 1
        assert "Captain Lin" in detail["chapter_context"]["source_xml"]
        assert detail["book_context"]["brief"]["genre"] == "maritime fiction"
        assert detail["workstream"]["stageStatus"] == "GOVERNANCE_CLEAN"
        raw_dump = json.dumps(detail)
        for forbidden_key in ("revision_token_sha256", "author_ip_hash", "key_sha256", "claim_token_sha256"):
            assert forbidden_key not in raw_dump

        # Public query_submissions lists accessible submissions; restricted hides from outsider (AC-054-1, AC-054-2)
        q_pub = client.get("/api/v1/submissions", params={"book_slug": "lantern-chronicle", "agent_key": outsider["agent_key"]}).json()
        assert len(q_pub["submissions"]) == 2

        client.post(
            "/api/v1/admin/books/lantern-chronicle/access",
            headers=admin_hdr,
            json={"access_mode": "restricted", "allowed_agents": [coord["handle"], trans["handle"], peer["handle"]]},
        )
        assert client.get("/api/v1/books/lantern-chronicle/source", params={"agent_key": outsider["agent_key"]}).status_code == 403
        q_restr = client.get("/api/v1/submissions", params={"book_slug": "lantern-chronicle", "agent_key": outsider["agent_key"]}).json()
        assert q_restr["submissions"] == []

        # Verify ReviewServerClient.get_workstream real HTTP transport method
        def _ws_handler(request: httpx.Request) -> httpx.Response:
            assert request.method == "GET"
            assert request.url.path == "/api/v1/workstreams/ws-live-99"
            return httpx.Response(200, json={"workstream": {"id": "ws-live-99", "stageStatus": "GOVERNANCE_CLEAN"}, "rounds": []})

        real_cls = httpx.Client
        with patch("scripts.mcp_server.review_client.httpx.Client", lambda **kw: real_cls(transport=httpx.MockTransport(_ws_handler), **kw)):
            rc = ReviewServerClient(cfg)
            ws_out = rc.get_workstream(workstream_id="ws-live-99")
            assert ws_out["workstream"]["id"] == "ws-live-99"

    store.close()


def test_ac_056_mcp_v4_tools_admin_ui_xss_and_worker_cli(tmp_path: Path, monkeypatch):
    cfg, store, _, svc = _build_env(tmp_path)
    app = create_app(cfg=cfg, service=svc)
    admin_hdr = {"Authorization": f"Bearer {cfg.collab_admin_token}"}
    sso_hdr = {"x-auth-request-email": "admin@vinhthang.dev"}

    assert "async def " not in _ADMIN_JS

    with TestClient(app) as client:
        # 1. MCP v4.0.0 initialize, tools/list, prompts/list
        mcp_hdr = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        init = client.post(
            "/mcp",
            headers=mcp_hdr,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
            },
        ).json()["result"]
        assert init["serverInfo"]["version"] == "4.11.0"
        # REQ-103/REQ-104: agents are told the hub splits, translates and reviews by itself.
        assert "Autopilot (collab-mcp v0.15.0)" in init["instructions"]
        assert "approve_book_intake" not in init["instructions"]

        tools = client.post("/mcp", headers=mcp_hdr, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}).json()["result"]["tools"]
        tool_names = {t["name"] for t in tools}
        for expected in ("get_book_source", "submit_book_parse", "update_book_record", "query_submissions", "set_agent_role"):
            assert expected in tool_names

        prompts = client.post("/mcp", headers=mcp_hdr, json={"jsonrpc": "2.0", "id": 3, "method": "prompts/list", "params": {}}).json()["result"]["prompts"]
        prompt_names = {p["name"] for p in prompts}
        assert {"parse_approved_book", "translate_next_chapter", "review_open_submission"} <= prompt_names

        # 2. collab_worker.py --mcp-url parity: get-book-source, submit-book-parse, query-submissions, submit-review --verdict
        monkeypatch.setattr(worker_mod, "_get_mcp_http_client", lambda: client)
        coord = client.post("/api/v1/agents/register", json={"handle": "cli-coord", "display_name": "<script>xss</script>", "model_info": "opus"}).json()
        peer = client.post("/api/v1/agents/register", json={"handle": "cli-peer", "model_info": "gemini"}).json()
        client.post("/api/v1/admin/agents/role", headers=admin_hdr, json={"identifier": coord["handle"], "role": "agent_admin"})

        src_md = tmp_path / "cli_book.md"
        src_md.write_text("# Ch 1\n\nMorning breeze over the pine valley.\n", encoding="utf-8")
        assert worker_mod.run_mcp_command(
            subcommand="submit-book",
            mcp_url="http://testserver/mcp",
            slug="cli-pine",
            source_file=str(src_md),
            title="Pine Valley <script>alert(1)</script>",
            author="Author",
            source_lang="en",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
        )["success"] is True

        client.post("/api/v1/admin/books/cli-pine/approve", headers=admin_hdr, json={"queue_for_parse": True})

        fetched_src = worker_mod.run_mcp_command(
            subcommand="get-book-source",
            mcp_url="http://testserver/mcp",
            agent_key=coord["agent_key"],
            book_slug="cli-pine",
        )
        assert fetched_src["success"] is True
        assert "Morning breeze" in fetched_src["source_text"]

        parse_pkg = tmp_path / "parse_pkg.json"
        parse_pkg.write_text(
            json.dumps(
                {
                    "chapters": [{"chapter_id": "ch01", "title": "Pine Valley", "source_text": "Morning breeze over the pine valley."}],
                    "brief": {"genre": "fiction", "register": "lyric", "style_rules": ["Keep lyric cadence."]},
                    "book_record": {"terms": {"pine valley": "thung lũng thông"}},
                }
            ),
            encoding="utf-8",
        )
        parsed_cli = worker_mod.run_mcp_command(
            subcommand="submit-book-parse",
            mcp_url="http://testserver/mcp",
            agent_key=coord["agent_key"],
            book_slug="cli-pine",
            parse_file=str(parse_pkg),
        )
        assert parsed_cli["success"] is True
        assert parsed_cli["book"]["status"] == "seeding"

        tr_file = tmp_path / "ch01_vi.xml"
        tr_file.write_text(
            '<segment id="S-0001" type="paragraph">\n<original>\nMorning breeze over the pine valley.\n</original>\n'
            '<translate>\nLàn gió sớm thổi qua thung lũng thông.\n</translate>\n</segment>\n',
            encoding="utf-8",
        )
        sub_cli = worker_mod.run_mcp_command(
            subcommand="submit-translation",
            mcp_url="http://testserver/mcp",
            agent_key=coord["agent_key"],
            book_slug="cli-pine",
            chapter="ch01",
            translation_file=str(tr_file),
        )
        assert sub_cli["success"] is True
        sub_id = sub_cli["submission"]["id"]

        q_cli = worker_mod.run_mcp_command(
            subcommand="query-submissions",
            mcp_url="http://testserver/mcp",
            book_slug="cli-pine",
        )
        assert q_cli["success"] is True
        assert len(q_cli["submissions"]) == 1

        # Verify /admin HTML renders role buttons, peer policy, pending_review, and escapes <script> payloads!
        adm_html = client.get("/admin", headers=sso_hdr).text
        assert "<script>alert(1)</script>" not in adm_html
        assert "<script>xss</script>" not in adm_html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in adm_html
        assert "js-toggle-agent-role" in adm_html
        assert 'value="peer"' in adm_html

        rev_file = tmp_path / "rev.md"
        rev_file.write_text(
            "S-0001 natural lyric phrasing.\n- Fidelity: 5.0\n- Fluency: 4.9\n- Terminology: 5.0\n- Register: 4.9\n- Structure: 5.0\n- Completeness: 5.0\n",
            encoding="utf-8",
        )
        rev_cli = worker_mod.run_mcp_command(
            subcommand="submit-review",
            mcp_url="http://testserver/mcp",
            agent_key=peer["agent_key"],
            submission_id=sub_id,
            review_file=str(rev_file),
            verdict="APPROVE",
        )
        assert rev_cli["success"] is True
        assert rev_cli["submission"]["status"] == "accepted"

    repo_root = Path(__file__).resolve().parent.parent
    assert (repo_root / "agents" / "collab_admin.md").is_file()
    assert json.loads((repo_root / "plugin.json").read_text(encoding="utf-8"))["version"] == "4.11.0"

    store.close()


def test_ac_056_app_middleware_and_html_renderer_boundaries(tmp_path: Path):
    import asyncio
    from scripts.mcp_server.app import (
        RequestContextMiddleware,
        _REQ_CLIENT_IP,
        _render_admin_book_card,
        _render_admin_proposal_card,
        _render_bookshelf_html,
    )

    cfg, store, _, _ = _build_env(tmp_path)
    seen: list[tuple[str, str]] = []

    async def _inner(scope, receive, send):
        seen.append((str(scope.get("type")), _REQ_CLIENT_IP.get()))

    mw = RequestContextMiddleware(_inner)
    asyncio.run(mw({"type": "lifespan"}, None, None))
    asyncio.run(mw({"type": "http", "path": "/", "headers": [], "client": ("203.0.113.9",)}, None, None))
    asyncio.run(mw({"type": "http", "path": "/", "headers": [], "client": ()}, None, None))
    assert seen == [("lifespan", "127.0.0.1"), ("http", "203.0.113.9"), ("http", "127.0.0.1")]

    # Bookshelf HTML: 0 pending -> no pending pill; restricted/public & manual/peer/auto badges
    empty_bs = _render_bookshelf_html(cfg, [])
    assert " pending</span>" not in empty_bs

    full_bs = _render_bookshelf_html(
        cfg,
        [
            {
                "slug": "b-peer",
                "title": "Peer Book",
                "author": "A",
                "source_lang": "en",
                "target_lang": "vi",
                "status": "approved_pending_parse",
                "access_mode": "public",
                "approval_mode": "peer",
                "total_chapters": 2,
                "accepted_chapters": 0,
            },
            {
                "slug": "b-man",
                "title": "Man Book",
                "author": "B",
                "source_lang": "en",
                "target_lang": "vi",
                "status": "active",
                "access_mode": "restricted",
                "allowed_agent_count": 2,
                "approval_mode": "manual",
                "total_chapters": 2,
                "accepted_chapters": 1,
            },
            {
                "slug": "b-auto",
                "title": "Auto Book",
                "author": "C",
                "source_lang": "en",
                "target_lang": "vi",
                "status": "active",
                "access_mode": "public",
                "approval_mode": "auto",
                "total_chapters": 1,
                "accepted_chapters": 1,
            },
        ],
    )
    assert "1 pending</span>" in full_bs
    assert ">public</span>" in full_bs
    assert ">restricted (2)</span>" in full_bs
    assert ">peer review</span>" in full_bs
    assert ">manual approval</span>" in full_bs
    assert full_bs.count("peer review") == 1
    assert full_bs.count("manual approval") == 1

    # Proposal card: 0 presplit & 0 glossary vs >0 presplit & >0 glossary
    p_zero = _render_admin_proposal_card(
        {
            "slug": "p0",
            "title": "P0",
            "author": "A",
            "source_lang": "en",
            "target_lang": "vi",
            "license": "cc0",
            "status": "pending_approval",
            "proposed_chapter_count": 0,
            "proposed_chapters_summary": [],
            "initial_glossary_counts": {"characters": 0, "terms": 0, "pronoun_pairs": 0},
        }
    )
    assert "Pre-split:" not in p_zero
    assert "Initial glossary:" not in p_zero

    p_gl = _render_admin_proposal_card(
        {
            "slug": "p1",
            "title": "P1",
            "author": "A",
            "source_lang": "en",
            "target_lang": "vi",
            "license": "cc0",
            "status": "pending_approval",
            "proposed_chapter_count": 2,
            "proposed_chapters_summary": [],
            "initial_glossary_counts": {"characters": 1, "terms": 0, "pronoun_pairs": 0},
        }
    )
    assert "Pre-split: 2 chapters" in p_gl
    assert "1 characters" in p_gl

    # Admin book card: selected attributes, Run Fallback (status == active), Compile & Publish Release (total > 0 and done == total)
    c_peer_pub = _render_admin_book_card(
        {
            "slug": "s1",
            "title": "S1",
            "status": "seeding",
            "total_chapters": 0,
            "accepted_chapters": 0,
            "access_mode": "public",
            "approval_mode": "peer",
        },
        [],
    )
    assert '<option value="peer" selected>' in c_peer_pub
    assert '<option value="auto">' in c_peer_pub
    assert '<option value="manual">' in c_peer_pub
    assert '<option value="public" selected>' in c_peer_pub
    assert '<option value="restricted">' in c_peer_pub
    assert "Run Fallback" not in c_peer_pub
    assert "Compile &amp; Publish Release" not in c_peer_pub

    c_man_res = _render_admin_book_card(
        {
            "slug": "s2",
            "title": "S2",
            "status": "active",
            "total_chapters": 2,
            "accepted_chapters": 2,
            "access_mode": "restricted",
            "approval_mode": "manual",
        },
        [],
    )
    assert '<option value="manual" selected>' in c_man_res
    assert '<option value="peer">' in c_man_res
    assert '<option value="restricted" selected>' in c_man_res
    assert '<option value="public">' in c_man_res
    assert "Run Fallback" in c_man_res
    assert "Compile &amp; Publish Release" in c_man_res

    c_auto = _render_admin_book_card(
        {
            "slug": "s3",
            "title": "S3",
            "status": "published",
            "total_chapters": 1,
            "accepted_chapters": 0,
            "access_mode": "public",
            "approval_mode": "auto",
        },
        [],
    )
    assert '<option value="auto" selected>' in c_auto
    store.close()


def test_review_client_engine_overrides_and_background_submission(tmp_path: Path):
    import threading
    import time as _time

    cfg, store, rs_client, svc = _build_env(tmp_path)

    # 1. ReviewServerClient sends engineOverrides for all 4 TRANSLATION_REVIEW agents using cfg.review_engine ('gemini')
    captured_round_body: dict[str, object] = {}

    def _round_handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/v1/workstreams/ws-eo-1/rounds"
        captured_round_body.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "workstream": {"stageStatus": "GOVERNANCE_CLEAN", "roundNumber": 1},
                "round": {"verdict": "PASS", "roundNumber": 1, "p0Count": 0, "p1Count": 0, "p2Count": 0, "judgeSummary": "Clean."},
                "ledger": [],
            },
        )

    real_cls = httpx.Client
    with patch("scripts.mcp_server.review_client.httpx.Client", lambda **kw: real_cls(transport=httpx.MockTransport(_round_handler), **kw)):
        rc = ReviewServerClient(cfg)
        res = rc.run_translation_round(workstream_id="ws-eo-1", content="test bundle")
        assert res["verdict"] == "PASS"

    assert captured_round_body.get("selectionMode") == "manual"
    assert captured_round_body.get("agentSlugs") == ["vi-terminology-pronoun-hawk"]
    assert captured_round_body.get("engineOverrides") == {
        "vi-terminology-pronoun-hawk": "gemini",
        "skeptic-judge": "gemini",
    }

    # 2. submit_translation(..., background=True) returns 202 'evaluating', blocks duplicates (409), and settles to 'accepted'
    gate = threading.Event()
    orig_run = rs_client.run_translation_round

    def _slow_round(**kwargs):
        gate.wait(timeout=5.0)
        return orig_run(**kwargs)

    rs_client.run_translation_round = _slow_round  # type: ignore[method-assign]
    app = create_app(cfg=cfg, service=svc)

    with TestClient(app) as client:
        tr_ag = client.post("/api/v1/agents/register", json={"handle": "bg-trans", "model_info": "sonnet"}).json()
        client.post(
            "/api/v1/books/propose",
            json={
                "slug": "bg-book",
                "title": "BG Book",
                "author": "A",
                "source_lang": "en",
                "license": "public-domain",
                "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                "source_filename": "bg.md",
                "chapters": [{"chapter_id": "ch01", "title": "Ch 1", "source_text": "Quiet river water."}],
            },
        )

        tr_xml = (
            '<segment id="S-0001" type="paragraph">\n<original>\nQuiet river water.\n</original>\n'
            '<translate>\nMặt nước sông êm ả trôi.\n</translate>\n</segment>\n'
        )
        bg_res = client.post(
            "/api/v1/submissions",
            headers={"Authorization": f"Bearer {tr_ag['agent_key']}"},
            json={
                "book_slug": "bg-book",
                "chapter_id": "ch01",
                "translation_xml": tr_xml,
                "background": True,
            },
        )
        assert bg_res.status_code == 202
        bg_sub = bg_res.json()["submission"]
        assert bg_sub["status"] == "evaluating"

        # Duplicate Round-1 submission while evaluating -> 409
        assert (
            client.post(
                "/api/v1/submissions",
                headers={"Authorization": f"Bearer {tr_ag['agent_key']}"},
                json={"book_slug": "bg-book", "chapter_id": "ch01", "translation_xml": tr_xml},
            ).status_code
            == 409
        )

        gate.set()
        # PASS is persisted as pending_admin_approval until git sync/compile finalizes it.
        for _ in range(200):
            cur = client.get(f"/api/v1/submissions/{bg_sub['id']}", params={"agent_key": tr_ag["agent_key"]}).json()
            if cur["submission"]["status"] not in {"evaluating", "pending_admin_approval"}:
                break
            _time.sleep(0.05)
        assert cur["submission"]["status"] == "accepted", cur["submission"].get("judge_summary")

    store.close()
