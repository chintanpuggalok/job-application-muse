# Decision log

Why this project is built the way it is. Each decision records the context
that forced it, so future changes don't quietly undo the lesson.

## 1. Approval gate: nothing submits without explicit approval

**Decision:** A job must be in `approved` status in the queue before the
engine will submit it. The check lives in `engine/core.py`
(`assert_can_submit`), not in agent instructions.

**Why:** A commercial auto-apply service ("Autopilot") was tried first. It
drifted off-target — dozens of applications queued waiting on answers, most
of them India-based roles outside the target profile (wrong stack, wrong
seniority, wrong geography), nothing sent to employers, and the queue kept
growing until it paused itself. Volume without a gate produces noise, not
interviews. The fix is structural: candidate jobs are cheap to find, but a
human approves each submission (or a reviewed batch), with a fit reason
shown. An agent forgetting an instruction cannot bypass a code check.

## 2. Dry-run is the default

**Decision:** `run.py run <job>` fills the form and screenshots it, then
stops. Submitting requires an explicit `--live` flag *and* approved status
*and* a complete profile.

**Why:** The first run against any portal is exploratory — selectors may be
wrong, fields may map badly. Dry-run makes the failure mode "a screenshot
looks wrong" instead of "a wrong application was sent to a real employer."
It also gives the autofill preview: exactly what will be filled, per field,
before anything is submitted.

## 3. Rate limits and human pacing

**Decision:** Default caps of a few applications per day per portal, a daily
total cap, randomised human-paced delays between actions, and minutes
between applications (see `criteria.example.yaml`).

**Why:** Portals detect and punish automation bursts; employers also notice
spray-and-pray. The goal is a small number of well-targeted applications,
which is also what the approval gate produces. Pacing is a safety feature,
not a performance bug.

## 4. LinkedIn automation carries account risk — treat it specially

**Decision:** LinkedIn (Easy Apply) is supported but flagged: lowest volume,
visible browser, stop immediately on any warning/CAPTCHA/checkpoint and ping
the user.

**Why:** LinkedIn actively restricts accounts for automation, and there is
no official API for applying. Losing the account costs more than any single
application gains. The same caution applies, in decreasing order, to other
aggregators. ATS-hosted forms (Greenhouse/Lever/Ashby/Workday) are the
lowest-risk surface and are prioritised.

## 5. Scripts per ATS platform, not per company

**Decision:** Form engines are built per ATS platform (Greenhouse, Lever,
Ashby, Workday, SmartRecruiters, …); the company registry records which ATS
each company uses. Aggregators (LinkedIn, Indeed, Naukri, Wellfound) get
individual adapters because their flows are bespoke.

**Why:** Hundreds of companies share a handful of application-form systems.
One Greenhouse engine covers every Greenhouse-hosted posting; writing a
script per company would be 100× the maintenance for the same coverage.
The registry (`portals.yaml`) is grouped by ATS precisely so build order
follows coverage.

## 6. Registry scope: Fortune 500 + startups over 1,000 employees, hiring in India

**Decision:** The portal registry targets (a) Fortune 500 companies that
hire engineering roles in India and (b) startups/scaleups with 1,000+
employees that hire in India, each entry carrying careers URL, ATS platform,
and evidence of India hiring.

**Why:** That is the intersection of "large enough to sponsor/relocate and
pay senior bands" and "actually hires where the candidate is." Smaller
startups are covered opportunistically via aggregators (Wellfound) rather
than registry entries. Entries are verified from public sources; an
unverified ATS is marked `unknown`, never guessed.

## 7. Selectors live outside code

**Decision:** Every portal's selectors are in
`adapters/<portal>/selectors.yaml`; `adapter.py` contains only flow logic.

**Why:** Portals change their DOM constantly. When a run fails, the fix
should be a one-line selector diff informed by the captured failure
screenshot/HTML — not a code rewrite. This is what makes the
"build once in the browser, tweak on failure" loop cheap.

## 8. Script-building loop: browser first, then convert

**Decision:** Each portal script starts as one real, agent-driven browser
run (user logs in / approves OTP), which maps the flow; that map is then
converted into the adapter + selectors. Failures feed the tweak loop.

**Why:** Writing selectors blind from documentation guesses at the real
form. One observed run grounds the script in the actual pages, required
fields, and blockers (login walls, OTP, CAPTCHA) — and reveals which steps
must pause for the user.

## 9. No credential or OTP storage, ever

**Decision:** Passwords and OTPs are never written to files, logs, or the
queue. Login happens in a visible browser session by the user (or an
approved one-time code passed in-memory for that run). `.gitignore` covers
`.env`, `profile.yaml`, `queue.json`, `runs/`, screenshots and resume PDFs.

**Why:** An auto-apply tool touches the user's most sensitive accounts.
The blast radius of a leaked repo or log must be zero. A paused run that
pings the user is always preferable to a stored secret.

## 10. Answers bank as single source of truth; unknowns stay unknown

**Decision:** All form data comes from `profile.yaml`. Fields the user
hasn't supplied are listed under `needs_user`; submission is refused while
required ones are unset, and an unknown screening question pauses the run
for a ping instead of being guessed.

**Why:** Applications are legal-ish statements about a person. An agent
inventing a notice period, salary expectation (`<your target range>` is a
placeholder in the example for a reason), or work-authorisation answer can
do real damage. "Pause and ask" is the only acceptable failure mode.

## 11. Inform after every application, with evidence

**Decision:** Every successful submission reports back to the user with
confirmation text and a screenshot, and lands in the applications tracker
with status and next action.

**Why:** The user must always be able to answer "where have I applied, and
what happened?" Without evidence, "applied" is an agent claim; with a
confirmation capture, it is a record. It also prevents duplicate
applications — already-applied companies are excluded by criteria.

## 12. Intake UX: options, split questions, recommended default, remembered answers
Preferences/data intake splits compound questions into single questions wherever possible, offers tap options instead of free text wherever answers are bounded (notice period, work mode, relocation, sponsorship, start date...), and pre-marks a RECOMMENDED option derived from the user's known profile with a short why. Every answer is remembered in the answers bank (with timestamp/source), reused automatically in autofill previews and future forms, editable/forgettable per answer, and never re-asked once answered.

## 13. Login action button per site
Every site that requires login (LinkedIn, Indeed, Naukri, Wellfound, Workday employers...) gets a Login action button in the control panel that opens the browser at that site's login page and hands over to the user to sign in himself; passwords are never asked for or stored. Login state is tracked per portal (not logged in / login opened / logged in verified / session expired, last-checked). No-login ATS forms (most Greenhouse/Lever/Ashby) show "no login needed".

## 14. Secure-card Google login in details gathering
The preferences/data gathering workflow includes saving the user's Google login through a Secure Vault secure entry card, so Continue-with-Google sign-ins (Indeed, Wellfound, Naukri...) can proceed without repeated manual entry. Credentials go to secure storage only — never chat, never engine files, never the answers bank. Step is skippable; saved/not-saved state is shown.

## 15. Account creation with recommended passwords
If a portal needs an account, create it (user pre-authorised 2026-12-29). Use the browser/Google recommended strong password and store it in Google Password Manager (and Secure Vault where the flow offers it). Never invent a weak/shared password, never store passwords in engine files/chat/answers bank, never reuse the Google account password.

## 16. Auto-apply recommended jobs (fit >= 75)
User authorised 2026-12-29: keep applying to recommended jobs with fit score >= 75 without per-job approval; inform after each submission with confirmation evidence. Below 75 still needs approval. Daily caps, excluded companies, unknown-question pause, OTP/login ping, and Singapore/EU/US/India criteria still apply. Dry-run off for this lane.

## 17. Discovery via ATS site: queries, hourly sweep, no LinkedIn
Roles are discovered primarily by searching ATS boards directly with
search-engine `site:` queries — e.g. `site:job-boards.greenhouse.io`,
`site:jobs.ashbyhq.com`, `site:jobs.lever.co`,
`site:myworkdayjobs.com`, `site:jobs.smartrecruiters.com` — combined with
title ORs ("Senior Backend Engineer" OR "Staff Backend Engineer"),
location terms (remote/hybrid, India/APAC/Singapore/EU/US), stack terms
(Java/Python/Kotlin), exclusions (`-intern`), and a recency filter
(`after:<recent date>`) so fresh postings surface and applications go in
early, while the role is still being actively reviewed. This finds the
canonical ATS posting instead of aggregator copies, and each hit already
maps to a known form engine. The sweep runs hourly, rotating sources so
no portal is hammered. LinkedIn is excluded from sweeping entirely:
automated browsing there returned a rate-limit (HTTP 429), and the
account risk outweighs the marginal listings.

## 18. Knockout pre-check before applying
Before any submission, the posting's knockout criteria are checked against
the answers bank: work authorisation/sponsorship, required location or
relocation, mandatory experience level, and screening questions with
disqualifying answers. A role that would auto-reject on a knockout is
skipped or surfaced for a human decision instead of burning an
application. Resume and answers use accurate, standard terminology for
the role — no keyword stuffing, no hidden text — and the resume stays
clean and machine-parseable. Outcomes are tracked per application
(responded / rejected / silent) and the criteria/fit scoring adjusted
from what actually gets responses.

## 19. Salary display: INR equivalents; unlisted salary assumed to fit
Every candidate shows the original salary plus an approximate INR
equivalent (₹ lakh/year at a labelled rate) so EU/US/Singapore bands are
comparable at a glance. If a posting lists no salary, it is assumed to
fit the salary criteria: fit is not penalised and the role is not held
back for missing pay data. Only a listed salary clearly below target
counts against fit. No figure is ever invented for an unlisted salary.

## 20. Swipe deck for below-threshold jobs; resume-upload whitelist
Jobs below the auto-apply fit threshold (75) wait in a card deck: swipe
right to approve/apply, swipe left to skip, with buttons/keys and an
undo grace window before dispatch. Uploading the user's resume to job
application sites is pre-approved (whitelisted) so apply runs don't ask
per site; other personal documents still need approval, and a browser's
own first-time file-access prompt can only be approved by the user.
