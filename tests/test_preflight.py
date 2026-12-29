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
         patch("apply.step1_read_inputs", return_value=("JD text", "resume text", "profile text")):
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
