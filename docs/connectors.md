# Connectors and integrations

What this project connects to, how each connection authenticates, and what
it is used for. Rule zero: **no passwords or OTPs are stored anywhere in
this project** — authentication is either a connector's own OAuth, a
browser session the user logged into, or a one-time code approved in chat
and passed in-memory for a single run.

## Used

### Gmail (connector, OAuth)
- **For:** application status changes (confirmations, rejections, interview
  invites) feeding the applications tracker; finding OTP / verification
  mail when a portal emails a code; recruiter replies.
- **Auth:** the mail connector's OAuth grant, scoped to the user's mailbox.
  The engine itself never sees mail credentials.
- **Notes:** OTP mail is read only for the specific sign-in in progress, and
  the code is handed to the browser step through a protected reference —
  never printed, logged, or saved.

### Google Calendar (connector, OAuth)
- **For:** interview rounds and deadlines surfaced next to applications in
  the tracker; reminders before rounds.
- **Auth:** calendar connector OAuth. Read-mostly; events are created only
  when the user asks.

### Browser session (user-logged-in)
- **For:** the first mapping run of every portal script, and any step that
  needs a human: login, OTP entry, CAPTCHA, checkpoint challenges.
- **Auth:** the user logs in themselves in the live browser; the agent
  continues from that session. Sessions are not exported or persisted by
  this project.

## Portals — no official apply API

None of the aggregators offer a public "apply on behalf of a user" API.
They are driven through the browser/scripts, at low volume, with the user
owning the account and the login.

| Portal | Route | Needs | Risk notes |
|---|---|---|---|
| LinkedIn (Easy Apply) | Browser session + script | User login; OTP ping if challenged | **Highest account-restriction risk.** Few/day, human-paced, stop on any warning. |
| Indeed | Browser session + script | User login | CAPTCHA-prone; pause and ping rather than solve loops. |
| Naukri | Browser session + script | User login; profile completeness matters | Frequent OTP; resumable pause handles it. |
| Wellfound | Browser session + script | User login; startup profile | Best surface for smaller startups outside the registry. |

## ATS form engines — the scalable layer

Most companies in `portals.yaml` host applications on an ATS. One engine
per platform covers every company on it; forms are usually public (no
account needed to apply), which makes this the lowest-risk, highest-coverage
layer. Build order follows registry counts per platform.

| ATS | Form style | Needs |
|---|---|---|
| Greenhouse | Public hosted form, resume upload + custom questions | Answers bank; unknown required questions pause for ping |
| Lever | Public hosted form, similar to Greenhouse | Answers bank |
| Ashby | Public hosted form, modern React UI | Answers bank; selectors churn more — tweak loop matters |
| Workday | Account-gated, multi-page wizard | User creates account/logs in per tenant; slowest flow, highest friction |
| SmartRecruiters / Taleo / SuccessFactors | Varies, often account-gated | As Workday; build only if registry counts justify it |
| Custom careers sites | Bespoke | Mapped once in browser like aggregators; only for high-value targets |

## Planned / optional

- **Job-board aggregator APIs** (remote-job boards with real APIs) for role
  discovery into the approval queue — discovery only; submission still goes
  through the gate.
- **Email status watcher** — scheduled Gmail check that updates tracker
  stages (applied → screening → interviewing → closed) automatically.
- **Calendar holds** — tentative holds for interview windows once a round
  is confirmed.

## What is deliberately not connected

- No credential vault entries for portal passwords: logins stay with the
  user in the browser.
- No CAPTCHA-solving services: a CAPTCHA means pause and ping.
- No mass-messaging/recruiter-spam tooling: this applies to roles the user
  approved, nothing else.
