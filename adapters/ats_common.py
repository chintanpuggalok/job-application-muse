"""Shared form-filling for ATS portals (Greenhouse/Lever/Ashby): most
scriptable, no account needed, direct application URL per job."""
from pathlib import Path
from engine.core import Job, NeedsUser, human_delay
from engine.adapter import PortalAdapter

class ATSAdapter(PortalAdapter):
    def search(self, page, query):
        raise NotImplementedError("ATS jobs come from Job Search space / company boards; "
                                  "queue them with a direct application URL")
    def open_job(self, page, job: Job):
        page.goto(job.url, wait_until="domcontentloaded")
        human_delay(self.criteria)
    def _fill_if_present(self, page, key, value):
        sel = self.selectors.get(key)
        if sel and value and page.query_selector(sel):
            page.fill(sel, str(value)); human_delay(self.criteria)
    def fill_form(self, page, job: Job):
        p = self.profile
        first, _, last = p["name"].partition(" ")
        self._fill_if_present(page, "first_name", first)
        self._fill_if_present(page, "last_name", last)
        self._fill_if_present(page, "name", p["name"])
        self._fill_if_present(page, "email", p["email"])
        self._fill_if_present(page, "phone", p.get("phone"))
        self._fill_if_present(page, "linkedin", p["answers"].get("linkedin_url"))
        # Unknown required questions -> pause for the user, never guess.
        required = page.query_selector_all("[required], [aria-required=true]")
        empty = [el.get_attribute("name") or el.get_attribute("id") or "?"
                 for el in required if not (el.input_value() if el.evaluate("e=>e.tagName!=='SELECT'") else "x")]
        if empty:
            raise NeedsUser(job.id, "unknown_question",
                            f"{self.name} form for {job.company} asks required fields "
                            f"I have no approved answer for: {empty}. What should I put?")
    def upload_resume(self, page, job: Job):
        sel = self.selectors.get("resume_upload")
        resume = Path(self.profile["resume_path"]).expanduser()
        if sel and page.query_selector(sel):
            page.set_input_files(sel, str(resume)); human_delay(self.criteria)
    def confirmation_text(self, page) -> str:
        return page.inner_text(self.selectors.get("confirmation", "body"))[:1000]
