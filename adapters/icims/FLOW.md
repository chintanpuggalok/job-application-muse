# iCIMS flow — mapping notes (2026-12-29 dry-run build)

## What was verified live (browser, dry-run, nothing entered/submitted)
- Atlassian wrapper job page: `https://www.atlassian.com/company/careers/details/25569`
  — H1 "Senior Backend Software Engineer", "Engineering | Bengaluru, India |
  Remote, Remote". Apply link text exactly **"Apply for this job"** (twice),
  href `https://globalcareers-atlassian.icims.com/jobs/25569/senior-backend-software-engineer/job?mode=apply`,
  opens in a **new tab** (adapter navigates same-page via the href instead).
- Listings page `https://www.atlassian.com/company/careers/all-jobs` shows an
  outage banner: iCIMS (their ATS) has had an outage since **Dec 17, 12:00am
  EST**; job openings viewable, applications temporarily unavailable.
- Clicking Apply landed on a DNS error page for
  `globalcareers-atlassian.icims.com` (NXDOMAIN). PowerSchool tenant
  `careers3-powerschool.icims.com` (Senior Software Engineer 1, Bengaluru,
  job 53111) and Cotiviti tenant `careers-cotiviti.icims.com` (Senior Software Engineer, US remote, job 23985) failed the same way — three tenants, consistent with a platform-wide iCIMS outage / DNS failure in this browser. So the iCIMS form itself was **not**
  observable on 2026-12-29 — post-login selectors remain UNVERIFIED.

## Expected flow once iCIMS is back (iCIMS candidate guide, per-employer)
1. Job page → **Apply for This Job Online** (label varies per tenant).
2. **Enter Your Email** check (new vs returning candidate).
3. New: create profile — name, email, **login name + password** (or social
   sign-in: Google/LinkedIn/Microsoft/Facebook where offered) → Submit Profile.
   Returning: **Log Back In!** (top right). No shared login across employers.
4. Resume upload (device/Drive/Dropbox/OneDrive) — parser pre-fills profile;
   every parsed field must be checked.
5. Candidate Profile page → **Update Profile**.
6. Screening questions → EEO (voluntary) → job-specific questions.
7. Final submit → confirmation page; application appears on Dashboard.

## Adapter behaviour (`adapter.py` + `selectors.yaml`)
- `search("<tenant_base_url>|<keywords>")` — no central iCIMS board exists.
- `open_job`: loads job URL (clean `Refused` if tenant is down), follows the
  Apply href same-page, skips the click if URL already has `mode=apply`.
- Account gate: any password field → `NeedsUser(kind="login")`. The script
  **never creates an account or sets/types a password**; the user logs in
  himself per employer, then the run resumes. CAPTCHA/OTP likewise pause.
- `fill_form`: fills profile fields from `profile.yaml`, uploads
  `resume.pdf` early (filename/phone never logged), answers screening
  questions only from the approved answers bank (sponsorship=Yes outside
  India, India work-auth=Yes, years≈3, relocation=Yes, current role/company),
  EEO only via an explicit decline option. Anything else required →
  `NeedsUser(kind="info")` with the exact label. Walks wizard Next/Continue/
  Update Profile steps, **stops at final submit** (dry-run screenshots it;
  live submit stays behind approval + complete-profile gate in core).
- Missing profile answers that will pause a real run today: notice period,
  LinkedIn URL, GitHub URL, earliest start (all null in `profile.yaml`),
  plus salary expectation (per-job, never auto-answered).

## To finish verification (when the outage clears)
Re-run one dry-run on a fitting tenant (e.g. Atlassian job 25569), with
the user logging in at the account gate; diff the real form against
`selectors.yaml`, tweak selectors (small diff), confirm the script reaches
the final review/submit step, then mark the portal built in the Space.
