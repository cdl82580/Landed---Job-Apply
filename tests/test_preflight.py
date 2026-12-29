"""Pre-flight clarifying questions: formatting, generator, endpoint."""

import apply


class TestFormatClarifications:
    def test_format_clarifications_empty(self):
        assert apply.format_clarifications(None) == ""
        assert apply.format_clarifications({}) == ""
        assert apply.format_clarifications({"Q": "  ", " ": "A"}) == ""

    def test_format_clarifications_drops_blank_answers(self):
        out = apply.format_clarifications({"Q1": "A1", "Q2": "   "})
        assert "Q1" in out and "Q2" not in out

    def test_format_clarifications_caps_entries_and_length(self):
        many = {f"Q{i}": "a" for i in range(6)}
        assert apply.format_clarifications(many).count("- Q:") == 4
        out = apply.format_clarifications({"Q": "x" * 5000})
        assert out.count("x") == 1000

    def test_format_matches_aq_block(self):
        assert apply.format_clarifications({"Q1": "A1"}) == (
            "\n\nThe candidate provided these additional details:\n- Q: Q1\n  A: A1\n"
        )


# ---------------------------------------------------------------------------
# clarifications reach the agent configs
# ---------------------------------------------------------------------------
from pathlib import Path
from unittest.mock import MagicMock, patch

import api
from tests.test_runs import JD, PREP_BODY, RUN_BODY, _seed_user_with_resume

CLAR = {"Which angle?": "Lead with the migration story"}


def _captured_run_fn(authed_client, path, body):
    with patch("api.threading.Thread") as mock_thread:
        mock_thread.return_value = MagicMock()
        r = authed_client.post(path, json=body)
    assert r.status_code == 200, r.text
    return mock_thread.call_args.kwargs["args"][5]


class TestClarificationsReachConfigs:
    def test_run_request_passes_clarifications_to_workflow_config(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        fn = _captured_run_fn(authed_client, "/api/run", {**RUN_BODY, "clarifications": CLAR})
        with patch("api.run_workflow") as rw:
            rw.return_value = MagicMock(run_dir=Path("."), folder_url="", resume_path=Path("r"))
            fn(Path("x.docx"), lambda m: None)
        assert rw.call_args.kwargs["config"].clarifications == CLAR

    def test_run_request_without_clarifications_defaults_none(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        fn = _captured_run_fn(authed_client, "/api/run", RUN_BODY)
        with patch("api.run_workflow") as rw:
            rw.return_value = MagicMock(run_dir=Path("."), folder_url="", resume_path=Path("r"))
            fn(Path("x.docx"), lambda m: None)
        assert rw.call_args.kwargs["config"].clarifications is None

    def test_prep_request_passes_clarifications(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        fn = _captured_run_fn(authed_client, "/api/prep", {**PREP_BODY, "clarifications": CLAR})
        with patch("api.generate_interview_prep") as gp:
            gp.return_value = MagicMock(run_dir=Path("."), folder_url="", prep_path=Path("p"))
            fn(Path("x.docx"), lambda m: None)
        assert gp.call_args.kwargs["config"].clarifications == CLAR

    def test_thankyou_request_passes_clarifications(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        body = {"job_posting": JD, "company": "Acme", "role": "SE",
                "round_type": "Hiring Manager", "clarifications": CLAR}
        fn = _captured_run_fn(authed_client, "/api/thankyou", body)
        with patch("apply.generate_thank_you_email") as gt:
            gt.return_value = MagicMock(run_dir=Path("."), folder_url="", docx_path=Path("d"),
                                        email_text="e", subject="s")
            fn(Path("x.docx"), lambda m: None)
        assert gt.call_args.args[0].clarifications == CLAR

    def test_optimize_and_aq_models_accept_clarifications(self):
        o = api.OptimizeRequest(app_id="a", folder_id="f", instruction="i", company="c",
                                role="r", clarifications=CLAR)
        q = api.AQRequest(question="q", job_posting="j", company="c", role="r", clarifications=CLAR)
        assert o.clarifications == CLAR and q.clarifications == CLAR


def test_resume_analysis_prompt_contains_answers():
    seen = {}

    def fake_claude(system, user, **kw):
        seen["user"] = user
        raise RuntimeError("stop")

    cfg = apply.WorkflowConfig(progress=lambda m: None, clarifications=CLAR)
    with patch("apply.claude", fake_claude):
        try:
            apply.step2_analyze("JD", "resume", "profile", "Acme", "SE", None,
                                {"tagline": "t", "summary_1": "s"}, "job1: X", cfg)
        except RuntimeError:
            pass
    assert "A: Lead with the migration story" in seen["user"]


# ---------------------------------------------------------------------------
# generate_preflight_questions
# ---------------------------------------------------------------------------
import json as _json


def _gen(agent="resume", reply=None, fields=None):
    seen = {}

    def fake_claude(system, user, **kw):
        seen["system"], seen["user"] = system, user
        return reply if isinstance(reply, str) else _json.dumps(reply)

    cfg = apply.WorkflowConfig(progress=lambda m: None)
    with patch("apply.claude", fake_claude), \
         patch("apply._read_preflight_inputs", return_value=("JD text", "resume text", "profile text")):
        out = apply.generate_preflight_questions(agent, fields or {"job_posting": "JD text"}, cfg)
    return out, seen


class TestGeneratePreflightQuestions:
    def test_returns_parsed_questions(self):
        out, _ = _gen(reply={"questions": [
            {"text": "Which story?", "choices": ["A", "B"]}, {"text": "Seniority?", "choices": None}]})
        assert out == [{"id": "q1", "text": "Which story?", "choices": ["A", "B"]},
                       {"id": "q2", "text": "Seniority?", "choices": None}]

    def test_truncates_to_four(self):
        out, _ = _gen(reply={"questions": [{"text": f"q{i}"} for i in range(7)]})
        assert len(out) == 4

    def test_bad_json_returns_empty(self):
        assert _gen(reply="not json at all")[0] == []

    def test_wrong_shape_returns_empty(self):
        assert _gen(reply={"questions": "x"})[0] == []

    def test_items_without_text_are_dropped(self):
        out, _ = _gen(reply={"questions": [{"text": "  "}, {"choices": ["a"]}, {"text": "ok"}]})
        assert [q["text"] for q in out] == ["ok"]

    def test_prompt_mentions_agent_purpose(self):
        _, seen = _gen("resume", {"questions": []})
        assert "framing angle" in seen["system"]
        _, seen = _gen("prep", {"questions": []})
        assert "interviewer" in seen["system"]

    def test_unknown_agent_raises(self):
        import pytest
        with pytest.raises(ValueError):
            _gen("nope", {"questions": []})


# ---------------------------------------------------------------------------
# POST /api/preflight
# ---------------------------------------------------------------------------
import time

QS = [{"id": "q1", "text": "Which story?", "choices": None}]
PF_BODY = {"agent": "resume", "fields": {"job_posting": JD, "company": "Acme", "role": "SE"}}


class TestPreflightEndpoint:
    def test_requires_auth(self, client):
        assert client.post("/api/preflight", json=PF_BODY).status_code == 401

    def test_unknown_agent_422(self, authed_client):
        r = authed_client.post("/api/preflight", json={**PF_BODY, "agent": "nope"})
        assert r.status_code == 422

    def test_admin_forbidden(self, admin_client, admin_record):
        _seed_user_with_resume(admin_record)
        assert admin_client.post("/api/preflight", json=PF_BODY).status_code == 403

    def test_returns_questions(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        with patch("api.generate_preflight_questions", return_value=QS) as g:
            r = authed_client.post("/api/preflight", json=PF_BODY)
        assert r.status_code == 200
        assert r.json() == {"questions": QS}
        assert g.call_args.args[0] == "resume"
        assert g.call_args.args[1]["company"] == "Acme"

    def test_exception_returns_empty(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        with patch("api.generate_preflight_questions", side_effect=RuntimeError("boom")):
            r = authed_client.post("/api/preflight", json=PF_BODY)
        assert r.status_code == 200 and r.json() == {"questions": []}

    def test_timeout_returns_empty(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        with patch("api.generate_preflight_questions", side_effect=lambda *a, **k: time.sleep(0.5) or QS), \
             patch("api._PREFLIGHT_TIMEOUT_S", 0.05):
            r = authed_client.post("/api/preflight", json=PF_BODY)
        assert r.status_code == 200 and r.json() == {"questions": []}

    def test_missing_resume_returns_empty(self, authed_client):
        with patch("api.generate_preflight_questions", return_value=QS) as g:
            r = authed_client.post("/api/preflight", json=PF_BODY)
        assert r.status_code == 200 and r.json() == {"questions": []}
        g.assert_not_called()

    def test_empty_job_posting_ok(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        with patch("api.generate_preflight_questions", return_value=QS) as g:
            r = authed_client.post("/api/preflight", json={"agent": "optimize", "fields": {"instruction": "tighten"}})
        assert r.status_code == 200 and r.json() == {"questions": QS}
        assert g.call_args.args[1] == {"instruction": "tighten"}


# ---------------------------------------------------------------------------
# AQ uses pre-flight instead of mid-run clarification
# ---------------------------------------------------------------------------
AQ_BODY = {"question": "Why us?", "job_posting": JD, "company": "Acme", "role": "SE"}


def test_aq_prompt_never_requests_clarification():
    seen = {}

    def fake_claude(system, user, **kw):
        seen["user"] = user
        return '{"draft_answer": "Because.", "follow_ups": []}'

    cfg = apply.AppQuestionConfig(question="Why us?", job_posting="JD", company="Acme", role="SE",
                                  progress=lambda m: None, profile_text="p", clarifications=CLAR)
    with patch("apply.claude", fake_claude), \
         patch("apply.step1_read_inputs", return_value=("JD", "resume", "profile")):
        result = apply.generate_app_question_answer(cfg)
    assert "needs_clarification" not in seen["user"]
    assert "A: Lead with the migration story" in seen["user"]
    assert result.answer == "Because."


def test_aq_worker_does_not_block_or_ask(authed_client, user_record):
    _seed_user_with_resume(user_record)
    worker = _captured_target(authed_client, "/api/aq", {**AQ_BODY, "clarifications": CLAR})
    fake = apply.AppQuestionResult(answer="Because.", char_count=8, follow_ups=[])
    with patch("api.generate_app_question_answer", return_value=fake) as g:
        worker()
    assert g.call_count == 1
    assert g.call_args.args[0].clarifications == CLAR
    entry = next(iter(api._app_questions.values()))
    assert entry["status"] == "done"
    events = []
    while True:
        m = entry["queue"].get_nowait()
        if m is None:
            break
        events.append(m["type"])
    assert "clarification" not in events and "done" in events


def _captured_target(authed_client, path, body):
    with patch("api.threading.Thread") as mock_thread:
        mock_thread.return_value = MagicMock()
        r = authed_client.post(path, json=body)
    assert r.status_code == 200, r.text
    return mock_thread.call_args.kwargs["target"]


# ---------------------------------------------------------------------------
# Frontend wiring (static check; behavior verified in a browser, see ledger)
# ---------------------------------------------------------------------------
def test_agents_page_gates_every_agent_form_with_preflight():
    html = (Path(__file__).resolve().parent.parent / "frontend" / "agents.html").read_text()
    for agent in ("resume", "optimize", "aq", "prep", "thankyou"):
        assert f"preflightGate('{agent}'" in html
    assert html.count("withClarifications(") >= 5
    assert "aqClarifyCard" not in html and "/clarify" not in html


# ---------------------------------------------------------------------------
# Final-review fixes
# ---------------------------------------------------------------------------
import threading as _threading
from types import SimpleNamespace


class TestPreflightHardening:
    def test_rate_limited_after_30_calls(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        with patch("api.generate_preflight_questions", return_value=[]):
            codes = [authed_client.post("/api/preflight", json=PF_BODY).status_code for _ in range(31)]
        assert codes[:30] == [200] * 30 and codes[30] == 429

    def test_unknown_fields_are_dropped(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        fields = {"company": "Acme", "role": "SE", "evil": "x" * 10, "job_posting": JD}
        with patch("api.generate_preflight_questions", return_value=[]) as g:
            authed_client.post("/api/preflight", json={"agent": "resume", "fields": fields})
        assert set(g.call_args.args[1]) == {"company", "role", "job_posting"}

    def test_runs_on_dedicated_small_pool(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        name = lambda *a, **k: [{"id": "q1", "text": _threading.current_thread().name, "choices": None}]
        with patch("api.generate_preflight_questions", side_effect=name):
            r = authed_client.post("/api/preflight", json=PF_BODY)
        assert r.json()["questions"][0]["text"].startswith("preflight")
        assert api._preflight_pool._max_workers == 2

    def test_generator_uses_short_timeout(self):
        seen = {}

        def fake_claude(system, user, **kw):
            seen.update(kw)
            return '{"questions": []}'

        cfg = apply.WorkflowConfig(progress=lambda m: None)
        with patch("apply.claude", fake_claude), \
             patch("apply._read_preflight_inputs", return_value=("j", "r", "p")):
            apply.generate_preflight_questions("resume", {}, cfg)
        assert seen["timeout"] <= 14

    def test_claude_timeout_disables_retries(self):
        resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="hi")])
        client = MagicMock()
        stream = client.with_options.return_value.messages.stream.return_value
        stream.__enter__.return_value.get_final_message.return_value = resp
        with patch("apply._get_client", return_value=client):
            assert apply.claude("s", "u", timeout=5) == "hi"
        client.with_options.assert_called_once_with(timeout=5, max_retries=0)


def test_agents_page_preflight_busy_is_per_form_and_ids_snapshotted():
    html = (Path(__file__).resolve().parent.parent / "frontend" / "agents.html").read_text()
    assert "_preflightBusy = new WeakSet()" in html
    for snap in ("const optAppId", "const aqAppId", "const prepAppId", "const tyAppId"):
        assert snap in html


# ---------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------
def test_aq_clarify_route_is_gone(authed_client, user_record):
    _seed_user_with_resume(user_record)
    r = authed_client.post("/api/aq/some-id/clarify", json={"answers": {"q": "a"}})
    assert r.status_code == 410
    assert "preflight" in r.json()["detail"].lower()


def test_preflight_model_failure_is_logged(caplog):
    cfg = apply.WorkflowConfig(progress=lambda m: None)

    def boom(*a, **k):
        raise RuntimeError("anthropic down")

    with patch("apply.claude", boom), \
         patch("apply._read_preflight_inputs", return_value=("j", "r", "p")), \
         caplog.at_level("WARNING", logger="apply"):
        assert apply.generate_preflight_questions("resume", {}, cfg) == []
    assert "anthropic down" in caplog.text


def test_no_dead_clarification_code_left():
    root = Path(__file__).resolve().parent.parent
    assert not hasattr(apply.AppQuestionResult(answer="", char_count=0, follow_ups=[]), "needs_clarification")
    assert "_submit_aq_clarifications" not in (root / "slack_bot.py").read_text()
    assert "clarify_event" not in (root / "api.py").read_text()
    assert "two-phase" not in (root / "frontend" / "index.html").read_text()


# ---------------------------------------------------------------------------
# Deferred minors: prompts, Drive context, UI details
# ---------------------------------------------------------------------------
import pytest

FOLDER = "drive-folder-1"


def _capture_prompt(fn, *args, **kwargs):
    seen = {}

    def fake_claude(system, user, **kw):
        seen["user"] = user
        raise RuntimeError("stop")

    with patch("apply.claude", fake_claude):
        with pytest.raises(Exception):
            fn(*args, **kwargs)
    return seen["user"]


class TestAllAgentPromptsCarryAnswers:
    def test_prep_prompt(self, tmp_path):
        cfg = apply.InterviewPrepConfig(round_type="Hiring Manager", focus="", progress=lambda m: None,
                                        profile_text="p", master_resume=tmp_path / "r.docx", clarifications=CLAR)
        with patch("apply.OUTPUT_DIR", tmp_path), patch("apply.extract_resume_text", return_value="resume"), \
             patch("apply._parse_styled_resume", return_value={}):
            user = _capture_prompt(apply.generate_interview_prep, "JD", "Acme", "SE", cfg)
        assert "A: Lead with the migration story" in user

    def test_thankyou_prompt(self, tmp_path):
        cfg = apply.ThankYouConfig(job_posting="JD", company="Acme", role="SE", round_type="Hiring Manager",
                                   progress=lambda m: None, profile_text="p",
                                   master_resume=tmp_path / "r.docx", clarifications=CLAR)
        with patch("apply.OUTPUT_DIR", tmp_path), patch("apply.extract_resume_text", return_value="resume"):
            user = _capture_prompt(apply.generate_thank_you_email, cfg)
        assert "A: Lead with the migration story" in user

    def test_optimize_resume_prompt(self, tmp_path):
        cfg = apply.OptimizeConfig(folder_id=FOLDER, instruction="tighten", company="Acme", role="SE",
                                   optimize_cover_letter=False, progress=lambda m: None, clarifications=CLAR)
        service = MagicMock()
        service.files.return_value.get.return_value.execute.return_value = {"name": "Acme_SE"}
        files = [{"id": "1", "name": "Resume_X.docx"}, {"id": "2", "name": "CoverLetter_X.docx"}]
        with patch("apply.OUTPUT_DIR", tmp_path), patch("apply._gdrive_service", return_value=service), \
             patch("apply._gdrive_list_files", return_value=files), \
             patch("apply.get_gdrive_job_posting", return_value="JD"), \
             patch("apply._gdrive_download_file", return_value=b"x"), \
             patch("apply._parse_styled_resume", return_value={"jobs": []}), \
             patch("apply._build_resume_field_map", return_value={}):
            user = _capture_prompt(apply.optimize_run, cfg)
        assert "A: Lead with the migration story" in user


class TestPreflightDriveContext:
    def _post(self, authed_client, agent, fields):
        with patch("api.generate_preflight_questions", return_value=[]) as g:
            r = authed_client.post("/api/preflight", json={"agent": agent, "fields": fields})
        assert r.status_code == 200
        return g.call_args.args[1]

    def test_resume_with_jd_folder_gets_drive_jd(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        with patch("api._user_allowed_folder_ids", return_value={FOLDER}), \
             patch("api.get_gdrive_job_posting", return_value="DRIVE JD"):
            got = self._post(authed_client, "resume", {"jd_folder_id": FOLDER, "company": "Acme"})
        assert got["job_posting"] == "DRIVE JD" and "jd_folder_id" not in got

    def test_folder_not_owned_is_ignored(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        with patch("api._user_allowed_folder_ids", return_value=set()), \
             patch("api.get_gdrive_job_posting") as drive:
            got = self._post(authed_client, "resume", {"jd_folder_id": FOLDER})
        drive.assert_not_called()
        assert "job_posting" not in got

    def test_optimize_gets_jd_and_ticked_documents(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        ctx = {"job_posting": "J", "tailored_resume": "R", "cover_letter": "C"}
        with patch("api._user_allowed_folder_ids", return_value={FOLDER}), \
             patch("api.fetch_run_folder_context",
                   side_effect=lambda fid, cfg, r, c: {**ctx, "cover_letter": "C" if c else ""}) as f:
            got = self._post(authed_client, "optimize", {
                "folder_id": FOLDER, "instruction": "x", "optimize_resume": "true", "optimize_cover_letter": "false"})
        assert f.call_args.args[2:] == (True, False)
        assert got["job_posting"] == "J" and got["tailored_resume"] == "R" and "cover_letter" not in got


class TestFetchRunFolderContext:
    def test_fetches_only_ticked_documents_and_jd(self, tmp_path):
        files = [{"id": "1", "name": "Resume_X.docx"}, {"id": "2", "name": "Resume_X_ATS.docx"},
                 {"id": "3", "name": "CoverLetter_X.docx"}]
        cfg = apply.WorkflowConfig(progress=lambda m: None)
        downloaded = []
        with patch("apply._gdrive_service", return_value=MagicMock()), \
             patch("apply._gdrive_list_files", return_value=files), \
             patch("apply.get_gdrive_job_posting", return_value="JD"), \
             patch("apply._gdrive_download_file", side_effect=lambda s, i: downloaded.append(i) or b"x"), \
             patch("apply.extract_resume_text", return_value="TEXT"):
            ctx = apply.fetch_run_folder_context(FOLDER, cfg, True, False)
        assert downloaded == ["1"]
        assert ctx == {"job_posting": "JD", "tailored_resume": "TEXT", "cover_letter": ""}

    def test_drive_failure_returns_empty_context(self):
        cfg = apply.WorkflowConfig(progress=lambda m: None)
        with patch("apply._gdrive_service", side_effect=RuntimeError("no drive")):
            ctx = apply.fetch_run_folder_context(FOLDER, cfg, True, True)
        assert ctx == {"job_posting": "", "tailored_resume": "", "cover_letter": ""}


def test_agents_page_minor_ui_fixes():
    html = (Path(__file__).resolve().parent.parent / "frontend" / "agents.html").read_text()
    assert "_aqSkipPreflight" in html                 # refinement chips skip the questions step
    assert "async function preflightGate(agent, fields, anchorEl, placeBefore" in html
    assert "jd_folder_id: _runJdFolderId" in html     # resume pre-flight sends the Drive JD folder
    assert "optimize_resume: String(doResume)" in html


# ---------------------------------------------------------------------------
# Latency
# ---------------------------------------------------------------------------
class TestPreflightLatency:
    def test_prompt_asks_for_short_output_and_small_budget(self):
        seen = {}

        def fake_claude(system, user, **kw):
            seen["system"], seen["max_tokens"] = system, kw["max_tokens"]
            return '{"questions": []}'

        cfg = apply.WorkflowConfig(progress=lambda m: None)
        with patch("apply.claude", fake_claude), \
             patch("apply._read_preflight_inputs", return_value=("j", "r", "p")):
            apply.generate_preflight_questions("resume", {}, cfg)
        assert "at most 3 questions" in seen["system"]
        assert "at most 20 words" in seen["system"]
        assert seen["max_tokens"] <= 600

    def test_storage_reads_happen_off_the_event_loop(self, authed_client, user_record):
        _seed_user_with_resume(user_record)
        threads = []
        real_get = api.storage.get_resume

        def spy(uid):
            threads.append(_threading.current_thread().name)
            return real_get(uid)

        with patch("api.storage.get_resume", spy), patch("api.generate_preflight_questions", return_value=[]):
            authed_client.post("/api/preflight", json=PF_BODY)
        assert threads and threads[0].startswith("preflight")

    def test_logs_stage_timings(self, authed_client, user_record, caplog):
        _seed_user_with_resume(user_record)
        with patch("api.generate_preflight_questions", return_value=QS), caplog.at_level("INFO"):
            authed_client.post("/api/preflight", json=PF_BODY)
        line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("preflight agent=resume"))
        assert "questions=1" in line and "load=" in line and "generate=" in line


class TestPreflightStageTimings:
    def test_generator_fills_timings(self):
        cfg = apply.WorkflowConfig(progress=lambda m: None)
        timings = {}
        with patch("apply.claude", return_value='{"questions": []}'), \
             patch("apply._read_preflight_inputs", return_value=("j", "r", "p")):
            apply.generate_preflight_questions("resume", {}, cfg, timings=timings)
        assert set(timings) == {"read", "model"} and all(v >= 0 for v in timings.values())

    def test_log_line_has_stage_split_and_a_visible_handler(self, authed_client, user_record, caplog):
        _seed_user_with_resume(user_record)

        def gen(agent, fields, config, timings=None):
            timings.update(read=0.4, model=2.1)
            return QS

        with patch("api.generate_preflight_questions", side_effect=gen), caplog.at_level("INFO"):
            authed_client.post("/api/preflight", json=PF_BODY)
        line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("preflight agent=resume"))
        assert "read=0.4s" in line and "model=2.1s" in line
        import logging
        assert any(isinstance(h, logging.StreamHandler) for h in api.logger.handlers)


# ---------------------------------------------------------------------------
# Resume text without pandoc (6.8s per call on the Fly machine)
# ---------------------------------------------------------------------------
import zipfile

DOCX_XML = (
    '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
    '<w:p><w:r><w:t>Corey Laverdiere</w:t></w:r></w:p>'
    '<w:p><w:r><w:t xml:space="preserve">Solutions </w:t></w:r><w:r><w:t>&amp; Integration</w:t></w:r></w:p>'
    '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Python</w:t></w:r></w:p></w:tc>'
    '<w:tc><w:p><w:r><w:t>APIs</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
    '</w:body></w:document>'
)


def _write_docx(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", DOCX_XML)
    return path


class TestQuickDocxText:
    def test_extracts_paragraphs_runs_entities_and_table_cells(self, tmp_path):
        text = apply._quick_docx_text(_write_docx(tmp_path / "r.docx"))
        assert text.split("\n") == ["Corey Laverdiere", "Solutions & Integration", "Python", "APIs"]

    def test_preflight_reads_resume_without_pandoc(self, tmp_path):
        seen = {}

        def fake_claude(system, user, **kw):
            seen["user"] = user
            return '{"questions": []}'

        cfg = apply.WorkflowConfig(progress=lambda m: None, profile_text="PROFILE",
                                   master_resume=_write_docx(tmp_path / "r.docx"))
        with patch("apply.claude", fake_claude), patch("apply.run", side_effect=AssertionError("pandoc used")):
            apply.generate_preflight_questions("resume", {"job_posting": "THE JD"}, cfg)
        assert "Solutions & Integration" in seen["user"] and "THE JD" in seen["user"] and "PROFILE" in seen["user"]
