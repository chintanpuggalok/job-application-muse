"""iCIMS adapter — per-employer tenant portals (careers-<co>.icims.com).

Flow (mapped live 2026-12-29 on the Atlassian tenant, see FLOW.md; iCIMS
candidate guide for the post-login steps, which vary per employer):
  job page -> "Apply for This Job Online" -> Enter-Your-Email check ->
  create profile (login + password) OR log in -> resume upload (parses into
  profile) -> Candidate Profile ("Update Profile") -> screening questions ->
  EEO (voluntary) -> job-specific questions -> final Submit -> confirmation.

Safety, on top of engine/core.py's gate (dry-run default, approval required,
complete profile required, max 5/portal/day, human-paced delays):
- NEVER creates an account or sets a password. A password field / account
  gate raises NeedsUser(kind="login") so the user logs in himself on that
  employer's portal; the run then resumes on his authenticated session.
  Passwords/OTPs are never read, typed, or stored by this adapter.
- NEVER guesses an answer. Only questions with an approved answer in
  profile.yaml are filled (see classify_question); any other required field
  raises NeedsUser(kind="info") listing the exact labels.
- EEO questions: only an explicit decline/prefer-not-to-say option is
  selected; otherwise pause for the user.
- fill_form() walks intermediate wizard steps but NEVER clicks the final
  submit; PortalAdapter.submit() does that, behind assert_can_submit().
- Phone/resume filename are never logged (resume path may embed the phone).
"""
from __future__ import annotations

import re
from pathlib import Path

from engine.adapter import PortalAdapter
from engine.core import ROOT, Job, NeedsUser, Refused, human_delay

MAX_WIZARD_STEPS = 12

# Label patterns we have an approved answer for. Anything required that does
# not match one of these (or a profile field) pauses the run — never guess.
# Order matters: sponsorship before generic work-authorization.
_QUESTION_RULES = [
    (r"sponsor", "sponsorship"),                       # -> Yes (outside India)
    (r"authori[sz]ed to work.*\bindia\b|work.*\bindia\b.*authori", "work_auth_india"),
    (r"years? of (relevant )?experience|how many years", "years_experience"),
    (r"willing to relocate|open to relocation|relocat", "relocation"),
    (r"current (employer|company)", "current_company"),
    (r"current (job )?title|current role", "current_role"),
    (r"notice period", "notice_period"),               # null in profile -> pause
    (r"earliest start|start date|when can you (start|join)", "earliest_start"),
    (r"linkedin", "linkedin_url"),                     # null in profile -> pause
    (r"github", "github_url"),                         # null in profile -> pause
    (r"salary|compensation expectation|expected ctc|current ctc", "salary"),
    (r"gender|race|ethnic|veteran|disabilit|eeo|equal employment", "eeo"),
]


def classify_question(label: str) -> str | None:
    """Map a screening-question label to an answers-bank key, or None."""
    text = (label or "").lower()
    for pattern, key in _QUESTION_RULES:
        if re.search(pattern, text):
            return key
    return None


class Adapter(PortalAdapter):
    name = "icims"

    def __init__(self, profile, criteria, dry_run=True):
        super().__init__(profile, criteria, dry_run=dry_run)
        self._resume_uploaded = False

    # --- search / open -------------------------------------------------
    def search(self, page, query: str) -> list[Job]:
        """Search one tenant. `query` is '<tenant_base_url>|<keywords>' —
        iCIMS has no central board, so the tenant must be named explicitly.
        Returns candidate Jobs (still subject to criteria + approval)."""
        if "|" not in query:
            raise Refused("icims search needs '<tenant_base_url>|<keywords>' "
                          "(per-employer portals, no central iCIMS board)")
        base, keywords = (part.strip() for part in query.split("|", 1))
        page.goto(base, wait_until="domcontentloaded")
        human_delay(self.criteria)
        box = page.query_selector(self.selectors["search_keyword_input"])
        if box:
            box.fill(keywords)
            box.press("Enter")
            page.wait_for_load_state("domcontentloaded")
            human_delay(self.criteria)
        jobs, seen = [], set()
        for link in page.query_selector_all(self.selectors["job_link"]):
            href = link.get_attribute("href") or ""
            title = (link.inner_text() or "").strip()
            if not href or not title or href in seen:
                continue
            seen.add(href)
            jobs.append(Job(id=f"icims-{len(jobs)+1}", portal="icims",
                            company=base, title=title, url=href))
            if len(jobs) >= 20:  # human-paced, low volume
                break
        return jobs

    def open_job(self, page, job: Job):
        try:
            page.goto(job.url, wait_until="domcontentloaded")
        except Exception as e:
            # e.g. Atlassian tenant DNS NXDOMAIN during the Dec-2026 iCIMS
            # outage (verified live 2026-12-29): fail clean, retry later.
            raise Refused(f"icims: {job.company} portal did not load "
                          f"({type(e).__name__}); tenant may be down — "
                          "retry after the outage, nothing submitted") from e
        human_delay(self.criteria)
        self.detect_blockers(page, job)
        if "mode=apply" in job.url:
            return  # already on the application entry (Atlassian pattern)
        apply_btn = page.query_selector(self.selectors["apply_button"])
        if not apply_btn:
            raise Refused(f"icims: no Apply button found for {job.company} — "
                          f"{job.title}; portal layout may have changed, "
                          "re-map selectors.yaml from a browser run")
        href = apply_btn.get_attribute("href")
        if href:  # Apply often opens a new tab; stay on this page instead
            try:
                page.goto(href, wait_until="domcontentloaded")
            except Exception as e:
                raise Refused(f"icims: Apply target for {job.company} did "
                              f"not load ({type(e).__name__}); tenant may "
                              "be down — retry later, nothing submitted") from e
        else:
            apply_btn.click()
            page.wait_for_load_state("domcontentloaded")
        human_delay(self.criteria)

    # --- blockers --------------------------------------------------------
    def detect_blockers(self, page, job: Job):
        # CAPTCHA / OTP first (shared needles), then the iCIMS account gate.
        text = page.inner_text("body").lower()
        for kind, needles in {
            "captcha": ["captcha", "are you a robot", "verify you are human"],
            "otp": ["one-time passcode", "verification code", "enter the code"],
        }.items():
            if any(n in text for n in needles):
                raise NeedsUser(job.id, kind,
                                f"iCIMS hit a {kind} step for {job.company} — "
                                f"{job.title}. Please complete it in the browser "
                                "to resume; nothing was submitted.")
        if page.query_selector(self.selectors["password_input"]):
            raise NeedsUser(
                job.id, "login",
                f"iCIMS ({job.company}) needs a per-employer candidate login "
                f"to apply for {job.title}. Please log in / create the profile "
                "yourself in the browser (the script never sets a password), "
                "then resume — it will fill the form from profile.yaml and "
                "stop before submit in dry-run.")

    # --- form filling ----------------------------------------------------
    def _fill_if_present(self, page, key, value):
        sel = self.selectors.get(key)
        if sel and value and page.query_selector(sel):
            page.fill(sel, str(value))
            human_delay(self.criteria)
            return True
        return False

    def _answer_for(self, key: str):
        """Approved answer for a classify_question key, or None (= pause)."""
        p, answers = self.profile, self.profile.get("answers", {})
        return {
            "sponsorship": "Yes",            # required outside India (profile)
            "work_auth_india": "Yes",        # citizen, authorized
            "years_experience": str(p.get("years_experience", "")) or None,
            "relocation": "Yes" if p.get("target", {}).get("relocation") else None,
            "current_company": p.get("current_company"),
            "current_role": p.get("current_role"),
            "notice_period": answers.get("notice_period"),
            "earliest_start": answers.get("earliest_start"),
            "linkedin_url": answers.get("linkedin_url"),
            "github_url": answers.get("github_url"),
            # Salary expectation is per-job/currency — never auto-answered.
            "salary": None,
            "eeo": None,  # handled separately: decline option only
        }.get(key)

    def _fill_profile_fields(self, page):
        p = self.profile
        first, _, last = p["name"].partition(" ")
        self._fill_if_present(page, "first_name", first)
        self._fill_if_present(page, "last_name", last)
        self._fill_if_present(page, "email", p["email"])
        # Phone is filled into the form only — never logged anywhere.
        self._fill_if_present(page, "phone", p.get("phone"))
        self._fill_if_present(page, "city",
                              (p.get("location") or "").split(",")[0].strip())
        self._fill_if_present(page, "linkedin",
                              p.get("answers", {}).get("linkedin_url"))

    def _required_empty_labels(self, page) -> list[str]:
        """Labels of required fields still empty (excl. file/password)."""
        return page.evaluate("""() => {
          const labelFor = el => {
            if (el.id) { const l = document.querySelector(`label[for="${el.id}"]`);
                         if (l) return l.innerText.trim(); }
            const wrap = el.closest('label'); if (wrap) return wrap.innerText.trim();
            return el.getAttribute('aria-label') || el.name || el.id || '?';
          };
          const out = [];
          document.querySelectorAll('[required], [aria-required="true"]').forEach(el => {
            if (el.type === 'file' || el.type === 'password' || el.type === 'hidden') return;
            if ((el.type === 'radio' || el.type === 'checkbox')) {
              const group = document.querySelectorAll(`input[name="${el.name}"]`);
              if (![...group].some(g => g.checked)) out.push(labelFor(el));
            } else if (!el.value) out.push(labelFor(el));
          });
          return [...new Set(out)];
        }""")

    def _answer_screening(self, page, job: Job):
        """Answer required questions from the answers bank; pause on the rest."""
        for label in self._required_empty_labels(page):
            key = classify_question(label)
            if key == "eeo":
                decline = page.query_selector(
                    "label:has-text('decline' i), label:has-text('prefer not' i), "
                    "label:has-text('do not wish' i)")
                if decline:
                    decline.click()
                    human_delay(self.criteria)
                    continue
                raise NeedsUser(job.id, "info",
                                f"iCIMS ({job.company}) asks a voluntary EEO "
                                f"question with no decline option: {label!r}. "
                                "What should I select?")
            answer = self._answer_for(key) if key else None
            if answer is None:
                raise NeedsUser(
                    job.id, "info",
                    f"iCIMS form for {job.company} — {job.title} asks a "
                    f"required question I have no approved answer for: "
                    f"{label!r}. What should I put? (Nothing submitted.)")
            # Try select-by-label, then text input by label.
            try:
                page.get_by_label(re.compile(re.escape(label[:60]), re.I)).first.fill(answer)
            except Exception:
                try:
                    page.get_by_label(re.compile(re.escape(label[:60]), re.I)).first.select_option(label=answer)
                except Exception:
                    raise NeedsUser(job.id, "info",
                                    f"iCIMS ({job.company}): could not fill "
                                    f"{label!r} with the approved answer "
                                    "automatically — please fill it in the "
                                    "browser to resume.")
            human_delay(self.criteria)

    def fill_form(self, page, job: Job):
        """Walk the wizard to the final review/submit step. Never submits."""
        for _step in range(MAX_WIZARD_STEPS):
            self.detect_blockers(page, job)
            self._fill_profile_fields(page)
            if not self._resume_uploaded:
                self.upload_resume(page, job)  # early: parser pre-fills profile
            self._answer_screening(page, job)
            nxt = page.query_selector(self.selectors["next_button"])
            final = page.query_selector(self.selectors["submit_button"])
            # On the last page the only forward button is the final submit:
            # stop here. Dry-run screenshots it; live submit is gated upstream.
            if final and (not nxt or nxt == final):
                return
            if not nxt:
                return  # single-page form; review step reached
            nxt.click()
            page.wait_for_load_state("domcontentloaded")
            human_delay(self.criteria)
        raise Refused(f"icims: wizard exceeded {MAX_WIZARD_STEPS} steps for "
                      f"{job.company} — layout changed, re-map before retrying")

    def upload_resume(self, page, job: Job):
        sel = self.selectors.get("resume_upload")
        if not sel or not page.query_selector(sel):
            return  # some tenants ask later in the wizard; fill_form retries
        local = ROOT / "resume.pdf"
        resume = local if local.exists() else Path(
            self.profile.get("resume_path", "")).expanduser()
        if not resume.exists():
            raise NeedsUser(job.id, "info",
                            "Resume file not found in ~/workspace/auto-apply/ "
                            "(expected resume.pdf). Please add it to resume.")
        page.set_input_files(sel, str(resume))  # filename never logged
        self._resume_uploaded = True
        human_delay(self.criteria)

    def confirmation_text(self, page) -> str:
        text = page.inner_text(self.selectors.get("confirmation", "body"))
        for needle in ("thank you", "application submitted",
                       "successfully submitted", "application received"):
            idx = text.lower().find(needle)
            if idx >= 0:
                return text[max(0, idx - 80):idx + 320].strip()
        return text[:1000]
