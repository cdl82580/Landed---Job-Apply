# Pre-flight Clarifying Questions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Before resume, prep, thank-you, optimize and AQ agents run, ask the user up to 4 skippable, JD-specific questions and feed the answers into the agent prompt.

**Architecture:** Stateless `POST /api/preflight` makes one Claude call and returns 0-4 questions. The agent forms call it on submit, show questions inline, then send answers as an optional `clarifications` dict on the existing run request. Each agent config carries `clarifications` and its prompt appends one shared formatted block (the format AQ uses today).

**Tech Stack:** FastAPI (`api.py`), `apply.py` (Claude calls via `claude()`), vanilla JS in `frontend/agents.html`, pytest (`tests/`), Playwright UI tests (`tests/ui`).

**Spec:** `docs/superpowers/specs/2026-12-29-preflight-questions-design.md`

## Global Constraints

- Max 4 questions, one round only.
- Pre-flight failure, malformed model output, or a 15s timeout returns `{"questions": []}` (never an error, never blocks a run).
- `clarifications` is optional on every request model; existing payloads stay valid.
- Resume-builder, Slack and Teams flows are unchanged.
- Keep `POST /api/aq/{id}/clarify` for one release (untouched).
- Admin accounts are rejected (403) like other run endpoints.
- Web stays 1 machine; pre-flight holds no server state.
- Answers are not persisted beyond the run request.

## Review Focus

- Blank/whitespace answers: dropped, so the prompt never gets empty `A:` lines (Task 1 test).
- Oversized answers or >4 entries from a client: capped (1000 chars each, 4 entries) server-side (Task 1 test).
- Claude returns non-JSON, wrong shape, or >4 questions: result is `[]` / truncated to 4 (Task 2 test).
- Empty JD (resume agent with `jd_folder_id` only, optimize with no JD): pre-flight still returns without error (Task 3 test).
- Unknown `agent` value: 422; unauthenticated: 401; admin: 403 (Task 3 test).
- User skips everything: the run request carries no `clarifications` and behaves exactly as before (Task 5 UI test).

---

### Task 1: `clarifications` plumbing in agent prompts

**Files:**
- Modify: `apply.py` (configs at ~89, ~118, ~172, ~200; prompts in `step2_analyze` ~559, `generate_interview_prep` ~2565, `generate_thank_you_email` ~3014, `optimize_run` ~3430)
- Modify: `api.py` (request models ~1742-1810; the four `*Config(...)` constructions in `create_run`, `create_prep`, thank-you, optimize endpoints)
- Test: `tests/test_preflight.py` (create)

**Interfaces:**
- Produces: `apply.format_clarifications(clarifications: dict[str, str] | None) -> str` returns `""` when nothing usable, else `"\n\nThe candidate provided these additional details:\n- Q: <q>\n  A: <a>\n..."`. Drops blank questions/answers, keeps at most 4 entries, truncates each answer to 1000 chars.
- Produces: `clarifications: dict[str, str] | None = None` on `WorkflowConfig`, `InterviewPrepConfig`, `ThankYouConfig`, `OptimizeConfig` (AQConfig already has it) and on `RunRequest`, `PrepRequest`, `ThankYouRequest`, `OptimizeRequest`, `AQRequest`.

- [ ] **Step 1: Write failing tests** in `tests/test_preflight.py`: `test_format_clarifications_empty` (`None`, `{}`, all-blank -> `""`), `test_format_clarifications_drops_blank_answers`, `test_format_clarifications_caps_entries_and_length` (6 entries -> 4 `- Q:` lines; 5000-char answer -> 1000 chars), `test_format_matches_aq_block` (output for `{"Q1":"A1"}` equals `"\n\nThe candidate provided these additional details:\n- Q: Q1\n  A: A1\n"`).
- [ ] **Step 2:** Run `python -m pytest tests/test_preflight.py -v`; expect FAIL (`format_clarifications` undefined).
- [ ] **Step 3:** Implement `format_clarifications` in `apply.py` near `_parse_claude_json`; make the existing AQ block (`apply.py:2842`) call it instead of building the string inline.
- [ ] **Step 4:** Add the `clarifications` field to the four configs and five request models. In each prompt (`step2_analyze`, prep, thank-you, optimize resume and cover-letter prompts) append `{format_clarifications(config.clarifications)}` right after the job posting/context block, before the instructions. Pass `req.clarifications` through when `api.py` builds each config.
- [ ] **Step 5:** Add `test_run_request_accepts_clarifications` (POST `/api/run` with `clarifications` and `api.threading.Thread` patched returns 200, same style as `tests/test_runs.py`) and one prompt-level test: patch `apply.claude` to capture the prompt, call `generate_thank_you_email` pieces if feasible, otherwise assert via `step2_analyze` that the captured user prompt contains `A: A1`. Run `python -m pytest tests/test_preflight.py tests/test_runs.py -v`; expect PASS.
- [ ] **Step 6:** Commit.

### Task 2: Pre-flight question generator

**Files:**
- Modify: `apply.py` (add after `generate_app_question_answer`)
- Test: `tests/test_preflight.py`

**Interfaces:**
- Consumes: `claude(system, user, max_tokens, config)`, `_parse_claude_json`, `step1_read_inputs(job_posting, config) -> (job_posting, resume_text, profile)`, `WorkflowConfig`.
- Produces: `PREFLIGHT_AGENTS: frozenset[str] = {"resume","prep","thankyou","optimize","aq"}` and `generate_preflight_questions(agent: str, fields: dict[str, str], config: WorkflowConfig) -> list[dict]` where each item is `{"id": "q1", "text": str, "choices": list[str] | None}`, max 4, `[]` on any parse/shape problem.

- [ ] **Step 1: Write failing tests** with `apply.claude` patched: `test_returns_parsed_questions` (valid JSON of 2 questions -> 2 items with ids `q1`,`q2`), `test_truncates_to_four`, `test_bad_json_returns_empty`, `test_wrong_shape_returns_empty` (`{"questions": "x"}`), `test_items_without_text_are_dropped`, `test_prompt_mentions_agent_purpose` (captured system prompt for `agent="resume"` contains "framing angle"; for `"prep"` contains "interviewer").
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement. One system prompt shared, plus a per-agent `_PREFLIGHT_FOCUS: dict[str, str]` describing what decisions that agent makes (resume: framing angle, which stories lead, which competencies; prep: round emphasis, weak spots to rehearse, interviewer context; thankyou: what to reference, tone, follow-ups promised; optimize: what the instruction leaves ambiguous; aq: which experience/angle). Instruct Claude: ask only what the resume, profile, JD and fields cannot answer; return `{"questions":[{"text":..., "choices":[...]|null}]}` and `{"questions": []}` when nothing is worth asking; JSON only. Use `max_tokens=1500`. Wrap parsing so any exception returns `[]`.
- [ ] **Step 4:** Run tests; expect PASS. Commit.

### Task 3: `POST /api/preflight`

**Files:**
- Modify: `api.py` (new `PreflightRequest` model near the other request models; endpoint after the run endpoints)
- Test: `tests/test_preflight.py`

**Interfaces:**
- Consumes: `generate_preflight_questions`, `PREFLIGHT_AGENTS`.
- Produces: `POST /api/preflight` body `{agent: str, fields: dict[str, str], model?: str}` -> `{"questions": [{"id","text","choices"}]}`. 401 unauth, 403 admin, 422 unknown agent. Runs the Claude call in an executor under `asyncio.wait_for(..., 15)`; any exception or timeout -> `{"questions": []}`. Loads the user's resume/profile from storage like `create_run`; if missing, returns `{"questions": []}` (the run endpoint will report the real error). Truncates each field value to 8000 chars.

- [ ] **Step 1: Write failing tests** (fixtures `client`, `authed_client`, `user_record`, `_seed_user_with_resume` from `tests/test_runs.py`, with `api.generate_preflight_questions` patched): `test_requires_auth` (401), `test_unknown_agent_422`, `test_admin_forbidden` (use the admin fixture pattern from `tests/test_admin.py`), `test_returns_questions`, `test_exception_returns_empty`, `test_timeout_returns_empty` (patch the generator to sleep past a patched `api._PREFLIGHT_TIMEOUT_S = 0.05`), `test_missing_resume_returns_empty`, `test_empty_job_posting_ok` (fields without `job_posting`).
- [ ] **Step 2:** Run; expect FAIL (404).
- [ ] **Step 3:** Implement with module constant `_PREFLIGHT_TIMEOUT_S = 15`. Write the resume bytes to a temp docx exactly as `_aq_worker` does and unlink it in `finally`; build a `WorkflowConfig` with `model=req.model or _get_active_model()`.
- [ ] **Step 4:** Run `python -m pytest tests/test_preflight.py -v`; expect PASS. Commit.

### Task 4: AQ moves to pre-flight

**Files:**
- Modify: `apply.py` (`generate_app_question_answer` prompt ~2850-2920)
- Modify: `api.py` (`_aq_worker` ~3105-3140)
- Test: `tests/test_preflight.py`

**Interfaces:**
- Consumes: `AppQuestionConfig.clarifications` (already exists), `format_clarifications`.

- [ ] **Step 1: Write failing tests:** `test_aq_prompt_never_requests_clarification` (patched `apply.claude` captures the prompt; assert it does not contain `needs_clarification": true` and still returns an answer from `{"draft_answer": "x", "follow_ups": []}`), `test_aq_worker_does_not_block` (patched `generate_app_question_answer` returning a normal result; `POST /api/aq`, run the worker thread synchronously, status reaches `done` with no `clarification` event on the queue).
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Remove instruction 2 (the `needs_clarification` branch) from the AQ prompt so it always drafts, keeping the `AppQuestionResult` fields for compatibility. In `_aq_worker`, delete the phase-1/phase-2 wait; call `generate_app_question_answer(config)` once with `config.clarifications = req.clarifications`. Leave `/api/aq/{id}/clarify` as is.
- [ ] **Step 4:** Run `python -m pytest tests -k "aq or preflight" -v`; expect PASS. Commit.

### Task 5: Inline questions UI on all agent forms

**Files:**
- Modify: `frontend/agents.html` (submit handlers at ~1848 run, ~2164 optimize, ~2378 aq, ~2612 prep, ~2843 thankyou; remove the AQ `clarification` stream branch at ~2411-2480 once unused)
- Test: `tests/ui/test_agent_page.py`

**Interfaces:**
- Produces (JS, in `agents.html`): `async function preflightGate(agent, fields, anchorEl) -> Promise<Record<string,string>>`. Calls `POST /api/preflight` with a "Checking for questions…" state on `anchorEl`; if no questions, resolves `{}` immediately; otherwise renders a panel (`id="preflightPanel"`) above the submit button with one input per question (radio chips when `choices` present, plus free text), a primary "Run with answers" button and a secondary "Run without questions" button; resolves `{question_text: answer}` for non-blank answers, or `{}` when skipped. Network/HTTP failure resolves `{}`.

- [ ] **Step 1: Write failing UI tests** in `tests/ui/test_agent_page.py` using the file's existing fixtures and `page.route` to stub `/api/preflight` and `/api/run`: `test_preflight_questions_shown_and_answers_sent` (stub returns 2 questions; fill form, submit, panel visible, answer one, click "Run with answers", captured `/api/run` body has `clarifications` with exactly that one answer); `test_preflight_skip_sends_no_clarifications` ("Run without questions" -> body lacks `clarifications`); `test_preflight_empty_runs_immediately` (stub `{"questions": []}` -> no panel, `/api/run` called); `test_preflight_failure_runs_immediately` (stub 500).
- [ ] **Step 2:** Run `python -m pytest tests/ui/test_agent_page.py -k preflight -v`; expect FAIL.
- [ ] **Step 3:** Implement `preflightGate` once; in each of the five submit handlers, after validation and before the progress reset, add `const c = await preflightGate('<agent>', {job_posting, company, role, ...agent-specific fields}, submitBtn); if (Object.keys(c).length) body.clarifications = c;`. Agent keys: `resume`, `optimize`, `aq`, `prep`, `thankyou`. Guard against double submit while the panel is open (disable submit). Delete the dead AQ clarification UI and `/api/aq/${aq_id}/clarify` fetch.
- [ ] **Step 4:** Run the UI tests; expect PASS. Then open the app in the preview browser and manually run one real resume form with a real JD, confirming questions appear and the answer text shows up in the run (check server log or prompt debug).
- [ ] **Step 5:** Commit.

### Task 6: Docs

**Files:**
- Modify: `README.md`, `JobApply.postman_collection.json` (add `/api/preflight` request; add optional `clarifications` to the run/prep/aq/thankyou/optimize example bodies), `frontend/api-docs.html` if it lists endpoints, `kb/` articles only if the directory exists and an agent article mentions AQ clarifying questions.

- [ ] **Step 1:** Make the edits. Validate the Postman JSON with `python -c "import json;json.load(open('JobApply.postman_collection.json'))"`; expect no output.
- [ ] **Step 2:** Run `python -m pytest -q`; expect PASS. Commit.
