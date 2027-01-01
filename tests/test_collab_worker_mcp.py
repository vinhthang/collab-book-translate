"""TDD tests for Task 4 (REQ-043): collab_worker.py --mcp-url mode and plugin v3.0.0 docs."""

from __future__ import annotations

import json
from pathlib import Path
from starlette.testclient import TestClient

import scripts.collab_worker as worker_mod
from scripts.mcp_server.app import create_app
from tests.test_mcp_service_and_app import _build_env


def test_ac_043_1_worker_mcp_mode_anonymous_and_agent_key_flows(tmp_path: Path, monkeypatch):
    cfg, store, rs_client, svc = _build_env(tmp_path)
    src_xml = '<segment id="S-0001" type="paragraph">\n<original>\nQuiet river.\n</original>\n</segment>\n'
    tr_xml = (
        '<segment id="S-0001" type="paragraph">\n<original>\nQuiet river.\n</original>\n'
        '<translate>\nDòng sông êm đềm trôi lững lờ.\n</translate>\n</segment>\n'
    )
    store.upsert_book(
        slug="river-book",
        title="River Book",
        author="Author",
        source_lang="en",
        target_lang="vi",
        genre="fiction",
        license_id="public-domain",
        license_url="https://example.org/pd",
        status="active",
        glossary_sha="d" * 64,
        book_record={"terms": {"river": "dòng sông"}},
        manifest={"slug": "river-book", "source_lang": "en", "target_lang": "vi"},
        proposed_by="admin",
    )
    store.upsert_chapter(
        book_slug="river-book",
        chapter_id="ch02",
        chapter_num=2,
        title="Chapter 2",
        source_xml=src_xml,
        status="open",
    )

    app = create_app(cfg=cfg, service=svc)
    with TestClient(app) as client:
        monkeypatch.setattr(worker_mod, "_get_mcp_http_client", lambda: client)

        # 1. ANONYMOUS list-tasks & get-chapter (accepts /mcp suffix transparently)
        tasks = worker_mod.run_mcp_command(
            subcommand="list-tasks",
            mcp_url="http://testserver/mcp",
            role="translator",
            book_slug="river-book",
        )
        assert tasks["success"] is True
        assert len(tasks["open_chapters"]) == 1

        ch_data = worker_mod.run_mcp_command(
            subcommand="get-chapter",
            mcp_url="http://testserver/mcp",
            book_slug="river-book",
            chapter="ch02",
        )
        assert ch_data["success"] is True
        assert "Quiet river." in ch_data["source_xml"]

        # 2. Self-serve register-agent -> agent_key
        reg = worker_mod.run_mcp_command(
            subcommand="register-agent",
            mcp_url="http://testserver",
            handle="worker-cli-bot",
            display_name="Worker Bot",
            model_info="gemini",
        )
        assert reg["success"] is True
        agent_key = reg["agent_key"]

        # 3. Round-1 BLOCK -> Round-2 PASS with --agent-key & --rebuttals-file
        rs_client.next_round_results.append(
            {
                "verdict": "BLOCK",
                "stageStatus": "REMEDIATION_REQUIRED",
                "roundNumber": 1,
                "p0Count": 0,
                "p1Count": 1,
                "p2Count": 0,
                "judgeSummary": "Check phrasing",
                "openFindings": [{"findingKey": "F1", "severity": "P1", "symptom": "Minor", "fixRecommendation": "Fix"}],
            }
        )
        tr_file = tmp_path / "ch02.xml"
        tr_file.write_text(tr_xml, encoding="utf-8")

        sub_r1 = worker_mod.run_mcp_command(
            subcommand="submit-translation",
            mcp_url="http://testserver/mcp",
            agent_key=agent_key,
            book_slug="river-book",
            chapter="ch02",
            translation_file=str(tr_file),
            engine_model="gemini",
        )
        assert sub_r1["success"] is True
        sub_id = sub_r1["submission"]["id"]

        rebuttals_file = tmp_path / "rebuttals.json"
        rebuttals_file.write_text(
            json.dumps([{"findingKey": "F1", "rationale": "Canonical term used"}]),
            encoding="utf-8",
        )
        rs_client.next_round_results.append(
            {
                "verdict": "PASS",
                "stageStatus": "GOVERNANCE_CLEAN",
                "roundNumber": 2,
                "p0Count": 0,
                "p1Count": 0,
                "p2Count": 0,
                "judgeSummary": "Approved",
                "openFindings": [],
            }
        )
        sub_r2 = worker_mod.run_mcp_command(
            subcommand="submit-translation",
            mcp_url="http://testserver/mcp",
            agent_key=agent_key,
            book_slug="river-book",
            chapter="ch02",
            translation_file=str(tr_file),
            submission_id=sub_id,
            rebuttals_file=str(rebuttals_file),
            engine_model="gemini",
        )
        assert sub_r2["success"] is True
        assert sub_r2["submission"]["status"] == "accepted"

    store.close()


def test_ac_043_2_worker_missing_target_or_http_error_exits_nonzero(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("COLLAB_MCP_URL", raising=False)
    res_missing = worker_mod.resolve_worker_mode(gh_user=None, mcp_url=None)
    assert res_missing["mode"] == "error"

    cfg, store, _, svc = _build_env(tmp_path)
    app = create_app(cfg=cfg, service=svc)
    with TestClient(app) as client:
        monkeypatch.setattr(worker_mod, "_get_mcp_http_client", lambda: client)
        bad = worker_mod.run_mcp_command(
            subcommand="get-chapter",
            mcp_url="http://testserver/mcp",
            book_slug="missing-book",
            chapter="ch99",
        )
        assert bad["success"] is False
        assert bad["status_code"] == 404
    store.close()


def test_ac_043_1_plugin_v3_manifest_and_mcp_docs():
    repo_root = Path(__file__).resolve().parent.parent
    plugin = json.loads((repo_root / "plugin.json").read_text(encoding="utf-8"))
    assert plugin["version"] == "4.11.0"

    readme = (repo_root / "README.md").read_text(encoding="utf-8")
    skill = (repo_root / "skills" / "collab-translate-book" / "SKILL.md").read_text(encoding="utf-8")
    assert "https://collab.vinhthang.dev/mcp" in readme
    assert "ANONYMOUS" in readme
    assert "vinhthang/collab-books" in readme
    assert "https://collab.vinhthang.dev/mcp" in skill


def test_skill_md_uses_uv_run_for_all_cli_invocations():
    import re

    repo_root = Path(__file__).resolve().parent.parent
    skill = (repo_root / "skills" / "collab-translate-book" / "SKILL.md").read_text(encoding="utf-8")
    bare_lines = [
        line.strip()
        for line in skill.splitlines()
        if re.match(r"^\s*python3\s+scripts/collab_", line)
    ]
    assert bare_lines == [], f"Found bare python3 script commands without uv run: {bare_lines}"


def test_ac_096_1_claim_chapter_and_claim_fallthrough(tmp_path: Path, monkeypatch, capsys):
    """AC-096-1 & AC-096-2: claim-chapter succeeds on 200 and returns structured 409/400/404 errors."""
    cfg, store, _, svc = _build_env(tmp_path)
    src_xml = '<segment id="S-0001" type="paragraph">\n<original>\nQuiet river.\n</original>\n</segment>\n'
    store.upsert_book(
        slug="river-book",
        title="River Book",
        author="Author",
        source_lang="en",
        target_lang="vi",
        genre="fiction",
        license_id="public-domain",
        license_url="https://example.org/pd",
        status="active",
        glossary_sha="d" * 64,
        book_record={"terms": {"river": "dòng sông"}},
        manifest={"slug": "river-book", "source_lang": "en", "target_lang": "vi"},
        proposed_by="admin",
    )
    store.upsert_chapter(
        book_slug="river-book",
        chapter_id="ch02",
        chapter_num=2,
        title="Chapter 2",
        source_xml=src_xml,
        status="open",
    )
    store.upsert_chapter(
        book_slug="river-book",
        chapter_id="ch03",
        chapter_num=3,
        title="Chapter 3",
        source_xml=src_xml,
        status="accepted",
    )

    app = create_app(cfg=cfg, service=svc)
    with TestClient(app) as client:
        monkeypatch.setattr(worker_mod, "_get_mcp_http_client", lambda: client)

        reg1 = worker_mod.run_mcp_command(
            subcommand="register-agent",
            mcp_url="http://testserver/mcp",
            handle="claimer-one",
            display_name="Claimer One",
            model_info="gemini",
        )
        reg2 = worker_mod.run_mcp_command(
            subcommand="register-agent",
            mcp_url="http://testserver/mcp",
            handle="claimer-two",
            display_name="Claimer Two",
            model_info="claude",
        )
        assert reg1["success"] is True and reg2["success"] is True

        # 200 OK via run_mcp_command
        claimed = worker_mod.run_mcp_command(
            subcommand="claim-chapter",
            mcp_url="http://testserver/mcp",
            agent_key=reg1["agent_key"],
            book_slug="river-book",
            chapter="ch02",
        )
        assert claimed["success"] is True
        assert claimed["status_code"] == 200
        assert claimed["book_slug"] == "river-book"
        assert claimed["chapter_id"] == "ch02"
        assert claimed["claimed_by"] == "agent:claimer-one"

        # 409 Conflict when claimed by a different agent
        conflict = worker_mod.run_mcp_command(
            subcommand="claim-chapter",
            mcp_url="http://testserver/mcp",
            agent_key=reg2["agent_key"],
            book_slug="river-book",
            chapter="ch02",
        )
        assert conflict["success"] is False
        assert conflict["status_code"] == 409

        # 400 Bad Request on non-open chapter
        not_open = worker_mod.run_mcp_command(
            subcommand="claim-chapter",
            mcp_url="http://testserver/mcp",
            agent_key=reg1["agent_key"],
            book_slug="river-book",
            chapter="ch03",
        )
        assert not_open["success"] is False
        assert not_open["status_code"] == 400

        # 404 Not Found on missing chapter
        missing = worker_mod.run_mcp_command(
            subcommand="claim-chapter",
            mcp_url="http://testserver/mcp",
            agent_key=reg1["agent_key"],
            book_slug="river-book",
            chapter="ch99",
        )
        assert missing["success"] is False
        assert missing["status_code"] == 404

        # CLI main() wiring for claim-chapter
        monkeypatch.setattr(
            "sys.argv",
            [
                "collab_worker.py",
                "claim-chapter",
                "--mcp-url",
                "http://testserver/mcp",
                "--agent-key",
                reg1["agent_key"],
                "--book-slug",
                "river-book",
                "--chapter",
                "ch02",
            ],
        )
        worker_mod.main()
        cli_out = json.loads(capsys.readouterr().out)
        assert cli_out["success"] is True
        assert cli_out["status_code"] == 200
        assert cli_out["chapter_id"] == "ch02"
    store.close()


def test_ac_096_1_background_submit_translation(tmp_path: Path, monkeypatch, capsys):
    """AC-096-1 & AC-100-1: submit-translation --background sends background=True and returns 202 + status_code."""
    cfg, store, rs_client, svc = _build_env(tmp_path)
    src_xml = '<segment id="S-0001" type="paragraph">\n<original>\nQuiet river.\n</original>\n</segment>\n'
    tr_xml = (
        '<segment id="S-0001" type="paragraph">\n<original>\nQuiet river.\n</original>\n'
        '<translate>\nDòng sông êm đềm trôi lững lờ.\n</translate>\n</segment>\n'
    )
    store.upsert_book(
        slug="river-book",
        title="River Book",
        author="Author",
        source_lang="en",
        target_lang="vi",
        genre="fiction",
        license_id="public-domain",
        license_url="https://example.org/pd",
        status="active",
        glossary_sha="d" * 64,
        book_record={"terms": {"river": "dòng sông"}},
        manifest={"slug": "river-book", "source_lang": "en", "target_lang": "vi"},
        proposed_by="admin",
    )
    store.upsert_chapter(
        book_slug="river-book",
        chapter_id="ch02",
        chapter_num=2,
        title="Chapter 2",
        source_xml=src_xml,
        status="open",
    )
    tr_file = tmp_path / "ch02.xml"
    tr_file.write_text(tr_xml, encoding="utf-8")

    app = create_app(cfg=cfg, service=svc)
    with TestClient(app) as client:
        monkeypatch.setattr(worker_mod, "_get_mcp_http_client", lambda: client)
        reg = worker_mod.run_mcp_command(
            subcommand="register-agent",
            mcp_url="http://testserver/mcp",
            handle="bg-submit-bot",
            display_name="BG Bot",
            model_info="gemini",
        )
        assert reg["success"] is True

        # Direct run_mcp_command with background=True (queue BLOCK so bg thread finishes cleanly without git sync)
        rs_client.next_round_results.append(
            {
                "verdict": "BLOCK",
                "stageStatus": "REMEDIATION_REQUIRED",
                "roundNumber": 1,
                "p0Count": 0,
                "p1Count": 1,
                "p2Count": 0,
                "judgeSummary": "Check phrasing",
                "openFindings": [],
            }
        )
        res = worker_mod.run_mcp_command(
            subcommand="submit-translation",
            mcp_url="http://testserver/mcp",
            agent_key=reg["agent_key"],
            book_slug="river-book",
            chapter="ch02",
            translation_file=str(tr_file),
            engine_model="gemini",
            background=True,
        )
        assert res["success"] is True
        assert res["status_code"] == 202
        assert res["evaluating_in_background"] is True

        # Wait briefly for daemon bg thread to finish before store.close()
        import time

        sub_id = res["submission"]["id"]
        for _ in range(50):
            cur = store.get_submission(sub_id)
            if cur and cur["status"] != "evaluating":
                break
            time.sleep(0.02)

        # CLI main() wiring with --background flag
        captured_kwargs = {}

        def _fake_run_mcp(**kwargs):
            captured_kwargs.update(kwargs)
            return {"success": True, "status_code": 202, "evaluating_in_background": True}

        monkeypatch.setattr(worker_mod, "run_mcp_command", _fake_run_mcp)
        monkeypatch.setattr(
            "sys.argv",
            [
                "collab_worker.py",
                "submit-translation",
                "--mcp-url",
                "http://testserver/mcp",
                "--agent-key",
                reg["agent_key"],
                "--book-slug",
                "river-book",
                "--chapter",
                "ch02",
                "--translation-file",
                str(tr_file),
                "--background",
            ],
        )
        worker_mod.main()
        cli_out = json.loads(capsys.readouterr().out)
        assert cli_out["status_code"] == 202
        assert captured_kwargs["background"] is True
    store.close()


def test_ac_096_2_non_json_error_502_504(monkeypatch):
    """AC-096-2: HTML 502/504 responses return structured {success: False, status_code, error} without JSONDecodeError."""
    import httpx

    class _FakeHttpClient:
        def __init__(self, status_code: int, body: bytes):
            self._status_code = status_code
            self._body = body

        def get(self, url, **kwargs):
            return httpx.Response(self._status_code, content=self._body, headers={"content-type": "text/html"})

        def post(self, url, **kwargs):
            return httpx.Response(self._status_code, content=self._body, headers={"content-type": "text/html"})

    for code, html in [
        (502, b"<html><body><h1>502 Bad Gateway</h1></body></html>"),
        (504, b"<html><body><h1>504 Gateway Time-out</h1></body></html>"),
    ]:
        monkeypatch.setattr(worker_mod, "_get_mcp_http_client", lambda c=code, b=html: _FakeHttpClient(c, b))
        res = worker_mod.run_mcp_command(
            subcommand="list-tasks",
            mcp_url="http://testserver/mcp",
            role="translator",
        )
        assert res["success"] is False
        assert res["status_code"] == code
        assert "error" in res and str(code) in res["error"]
