"""Portal adapter interface. One subclass per portal; selectors live in
adapters/<portal>/selectors.yaml so a site redesign = small YAML diff."""
from __future__ import annotations
from pathlib import Path
import yaml
from .core import ROOT, Job, NeedsUser, Refused, assert_can_submit, capture_failure, human_delay

class PortalAdapter:
    name = "base"
    def __init__(self, profile: dict, criteria: dict, dry_run: bool = True):
        self.profile, self.criteria, self.dry_run = profile, criteria, dry_run
        sel = ROOT / "adapters" / self.name / "selectors.yaml"
        self.selectors = yaml.safe_load(sel.read_text()) if sel.exists() else {}

    # --- to implement per portal (first mapped via Muse browser run) ---
    def search(self, page, query: str) -> list[Job]: raise NotImplementedError
    def open_job(self, page, job: Job): raise NotImplementedError
    def fill_form(self, page, job: Job): raise NotImplementedError
    def upload_resume(self, page, job: Job): raise NotImplementedError
    def confirmation_text(self, page) -> str: raise NotImplementedError

    # --- shared, safety-critical ---
    def detect_blockers(self, page, job: Job):
        """OTP / login wall / CAPTCHA / unknown required question -> pause."""
        text = page.inner_text("body").lower()
        for kind, needles in {
            "otp": ["one-time", "otp", "verification code"],
            "login": ["sign in to continue", "log in to apply"],
            "captcha": ["captcha", "are you a robot", "verify you are human"],
        }.items():
            if any(n in text for n in needles):
                raise NeedsUser(job.id, kind,
                                f"{self.name} hit a {kind} step for {job.company} — {job.title}. "
                                f"Please provide/approve it in chat to resume.")
    def submit(self, page, job: Job, run_dir: Path) -> str:
        assert_can_submit(job, self.profile, self.dry_run)   # gate, always
        sel = self.selectors.get("submit_button")
        if not sel:
            raise Refused(f"{self.name}: submit selector not mapped yet (browser-map first)")
        page.click(sel)
        human_delay(self.criteria)
        page.screenshot(path=str(run_dir / "confirmation.png"))
        return self.confirmation_text(page)
    def run_job(self, page, job: Job, run_dir: Path, log) -> str:
        try:
            self.open_job(page, job); log.event("opened")
            self.detect_blockers(page, job)
            self.fill_form(page, job); log.event("filled")
            self.upload_resume(page, job); log.event("resume uploaded")
            if self.dry_run:
                page.screenshot(path=str(run_dir / "dry-run-filled.png"))
                log.event("dry-run: stopped before submit")
                return "dry_run_ok"
            result = self.submit(page, job, run_dir)
            job.status = "applied"; log.event(f"submitted: {result[:200]}")
            return "applied"
        except NeedsUser:
            job.status = "needs_user"; raise
        except Exception as e:
            capture_failure(run_dir, page, e, self.name)
            job.status = "failed"; log.event(f"failed: {e}")
            raise
