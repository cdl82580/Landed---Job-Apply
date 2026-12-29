# Chatbot KB drafts: pre-flight clarifying questions

Drafts only — nothing here is in the live KB. The live KB (54 articles) is stored in Tigris and edited through the
admin dashboard KB tab (or `POST/PUT /api/admin/kb/articles`). Article fields: `id`, `category`, `title`, `snippet`,
`readTime`, `body` (HTML), `adminOnly`.

Two new articles, then six edits to existing ones. Four of those still describe the old behavior (the agent pausing
mid-run to ask questions) and are wrong today.

---

## New article 1 (user-facing)

- **id:** `wf-preflight-questions`
- **category:** `workflow`
- **title:** Clarifying Questions Before a Run
- **snippet:** Why the agent forms sometimes ask a few questions before they start, how to answer or skip them, and when you won't see them.
- **readTime:** 2 min
- **adminOnly:** false

```html
<h2>What It Is</h2>
<p>Before the Resume, Optimize, Application Questions, Interview Prep and Thank You agents start, the web app can ask you up to three short questions. They are specific to your job description and resume — for example, "Which story should lead: the migration project or the platform build?" or "Do you have hands-on experience with X, which your resume doesn't show?" Your answers go into the agent's prompt so the output fits better the first time.</p>

<h2>How to Use It</h2>
<ol>
  <li>Fill in the form as usual and click the submit button (Generate, Optimize Documents, Generate Answer, and so on)</li>
  <li>After a few seconds, a box of questions appears above the button. Click a suggested answer to fill it in, or type your own</li>
  <li>Click <strong>Run with answers</strong> to start with what you filled in, or <strong>Run without questions</strong> to skip them entirely</li>
</ol>
<p>Every question is optional. Leave any blank and it is ignored. You can answer one and skip the rest.</p>

<h2>When You Won't See Questions</h2>
<ul>
  <li><strong>Nothing worth asking.</strong> If your inputs already answer what the agent needs, the run simply starts</li>
  <li><strong>The question step failed or was slow.</strong> It never blocks a run — if it errors or takes longer than 15 seconds, the run starts without questions</li>
  <li><strong>You've used it a lot.</strong> It is limited to 30 times per hour. After that the run starts without questions until the limit resets</li>
  <li><strong>Slack and Teams.</strong> Runs started from the bots don't ask questions; they answer directly from your resume, the JD and your profile</li>
  <li><strong>Build Master Resume.</strong> The resume builder wizard doesn't use it</li>
</ul>

<h2>What It Looks At</h2>
<p>The job description, your master resume, your Profile &amp; Voice Guide, and whatever you typed in the form. For the Resume form, if the job description box is empty but the selected application has a saved JD in Drive, it reads that one. For Optimize, it also reads the JD and the text of the documents you ticked, so it can ask about what is actually in them. It only reads Drive folders that belong to your own applications.</p>

<h2>What Happens to Your Answers</h2>
<p>They are added to the agent's prompt for that one run and are not stored anywhere else. Next time you run the same form you'll get a fresh set of questions.</p>

<h2>Troubleshooting</h2>
<ul>
  <li><strong>The questions never appear.</strong> Expected when there is nothing to ask. If you always get none, check that your master resume and Profile &amp; Voice Guide are saved — without both, the step is skipped</li>
  <li><strong>It feels slow.</strong> It normally takes about 3 seconds. If it takes much longer than that, tell us — the form will give up and run after 15 seconds</li>
  <li><strong>I clicked a refinement suggestion on an Application Questions answer and no questions appeared.</strong> That's intentional; refinements re-run straight away</li>
</ul>
```

---

## New article 2 (admin-only, troubleshooting)

- **id:** `admin-preflight`
- **category:** `admin`
- **title:** Pre-flight Questions — API & Troubleshooting
- **snippet:** How POST /api/preflight works, its limits and failure modes, and how to read its timing log.
- **readTime:** 3 min
- **adminOnly:** true

```html
<h2>Overview</h2>
<p><code>POST /api/preflight</code> returns clarifying questions for one of five agents (<code>resume</code>, <code>prep</code>, <code>thankyou</code>, <code>optimize</code>, <code>aq</code>) before the run starts. It is stateless: nothing is held on the server between the question step and the run. The client sends the user's answers as <code>clarifications</code> (<code>{question text: answer}</code>) on the normal run request. Full field list and examples are in the API reference.</p>

<h2>Behavior</h2>
<ul>
  <li>One Claude call using the active model with a 12 second client timeout and retries disabled. The prompt asks for at most 3 one-sentence questions; the server accepts up to 4</li>
  <li>The endpoint never fails a run: any error, a missing resume or profile, an unparseable model reply, or a 15 second overall timeout returns <code>{"questions": []}</code></li>
  <li>Admin accounts get 403, unknown agents get 422, and more than 30 calls per hour from one IP gets 429</li>
  <li>Only whitelisted <code>fields</code> keys are used. <code>jd_folder_id</code> (resume) and <code>folder_id</code> (optimize) are resolved to Drive context only if the folder is linked to one of the caller's applications; otherwise they are ignored</li>
  <li>It runs on its own two-thread pool so slow model calls can't starve the SSE progress streams</li>
</ul>

<h2>Reading the Timing Log</h2>
<p>Each call logs one line, visible in <code>fly logs</code>:</p>
<pre>preflight agent=resume questions=2 load=0.5s generate=2.2s read=0.0s model=2.2s model_id=claude-sonnet-5</pre>
<ul>
  <li><code>load</code> — storage reads (resume, profile, model setting), run concurrently</li>
  <li><code>read</code> — extracting resume text. This reads the .docx XML directly; it used to call pandoc, which took about 7 seconds per call on the Fly machine</li>
  <li><code>model</code> — the Claude call. It scales with output length, which is why the prompt asks for short questions</li>
  <li>Healthy total is about 3 seconds end to end. A <code>model</code> value near 12s means the client timeout is being hit</li>
</ul>

<h2>Troubleshooting</h2>
<ul>
  <li><strong>Users report questions never appear.</strong> Look for <code>Pre-flight question generation failed</code> or <code>Pre-flight failed for agent</code> warnings (they include the stack trace). Common causes: Anthropic errors, a bad active-model setting, or the user has no resume/profile saved</li>
  <li><strong>Questions appear but ignore Drive documents.</strong> The folder isn't linked to one of the user's applications, or Drive auth has expired (see Google Drive Auth Errors)</li>
  <li><strong>Many 429s.</strong> The limit is per IP; users behind a shared office or VPN address share it</li>
</ul>
```

---

## Edits to existing articles (stale text)

### `gs-agents-overview` (All the Agents) — replace in the table row

Find:
```
Answer to a freeform application question, with clarification follow-ups
```
Replace with:
```
Answer to a freeform application question, with optional pre-run clarifying questions
```

### `wf-web-app` (Using the Web App) — Application Questions section

Find:
```
The agent may ask clarifying questions before generating — answer them and it refines. Output includes
```
Replace with:
```
Before it runs you may be asked a few clarifying questions — answer them or choose Run without questions (see "Clarifying Questions Before a Run"). Output includes
```
Also add, as a new sentence at the end of the first paragraph of this article's agent overview (wherever the Generate button is introduced): "Most agent forms can ask a few optional clarifying questions before they run."

### `slack-job-commands` (Slack: Job & Run Commands) — `/aq`

Find:
```
The agent may ask clarifying questions before generating — answer them in the follow-up modal and the final answer is posted back to you.
```
Replace with:
```
The bot answers directly from your resume, JD, and profile and posts the answer back to you. For clarifying questions before the run, use the web app's Application Questions form.
```

### `teams-job-commands` (Teams: Job & Run Commands) — `aq`

Find:
```
The bot may ask clarifying questions before generating a final answer.
```
Replace with:
```
The bot answers directly from your resume, JD, and profile. For clarifying questions before the run, use the web app's Application Questions form.
```

### `wf-optimize` (Optimize Run) — add a section before "Authorization"

```html
<h2>Clarifying Questions</h2>
<p>When you click Optimize, the form may first ask a couple of questions about your instruction — for example, which part of the resume matters most or how far to go. It can see the job description and the text of the documents you ticked. All answers are optional; choose Run without questions to skip. See "Clarifying Questions Before a Run".</p>
```

### `wf-interview-prep` (Interview Prep) — append at the end

```html
<h2>Clarifying Questions</h2>
<p>Before generating, the form may ask a few questions based on the JD, your resume and the round you picked — for example, which story to rehearse or how to handle a gap. They are optional and only used for that one prep doc. See "Clarifying Questions Before a Run".</p>
```

---

## Notes

- `admin-api-docs` (API Reference) doesn't list endpoints in its body (it points at the rendered `/api-docs.html`), so no edit is needed.
- `admin-chatbot` mentions "clarifying question" but about the support chatbot's own escalation flow — unrelated, leave as is.
- Publishing: with your OK I can create `wf-preflight-questions` and `admin-preflight` and apply the six edits through the admin KB API using your signed-in session. I haven't written anything to the live KB.
