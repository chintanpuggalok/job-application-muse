"""Auto-apply engine core: profile, criteria, approval gate, run logging,
failure capture, and the needs_user (OTP/info) ping protocol.

Safety invariants (enforced here, not by convention):
- dry_run defaults ON; submit is refused in dry-run.
- submit is refused unless the queue job's status == "approved".
- submit is refused while profile.yaml has unresolved needs_user fields
  that the target form requires.
- passwords/OTPs are never written to disk.
"""
from __future__ import annotations
import json, random, time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

class Refused(Exception):
    """Engine refused an action (approval gate / dry-run / missing info)."""

class NeedsUser(Exception):
    """Run hit OTP / login / CAPTCHA / unknown question. Job pauses resumably."""
    def __init__(self, job_id: str, kind: str, question: str):
        super().__init__(question)
        self.job_id, self.kind, self.question = job_id, kind, question

@dataclass
class Job:
    id: str
    portal: str
    company: str
    title: str
    url: str
    status: str = "candidate"   # candidate -> approved -> applied | failed | needs_user
    notes: str = ""

def load_profile(path: Path = ROOT / "profile.yaml") -> dict:
    return yaml.safe_load(path.read_text())

def load_criteria(path: Path = ROOT / "criteria.yaml") -> dict:
    return yaml.safe_load(path.read_text())

def missing_profile_fields(profile: dict) -> list[str]:
    missing = []
    for f in profile.get("needs_user", []):
        val = profile.get(f, profile.get("answers", {}).get(f))
        if not val:
            missing.append(f)
    return missing

def passes_criteria(job: Job, criteria: dict) -> tuple[bool, str]:
    if job.company.lower() in [c.lower() for c in criteria["exclude_companies"]]:
        return False, f"excluded company: {job.company}"
    title = job.title.lower()
    hf = criteria["hard_filters"]
    if any(bad in title for bad in hf["title_must_not_match"]):
        return False, f"title blocklist: {job.title}"
    if not any(good in title for good in hf["title_must_match_any"]):
        return False, f"title no match: {job.title}"
    return True, "ok"

class Queue:
    def __init__(self, path: Path = ROOT / "queue.json"):
        self.path = path
        self.jobs: list[Job] = [Job(**j) for j in json.loads(path.read_text())["jobs"]] \
            if path.exists() else []
    def save(self):
        self.path.write_text(json.dumps({"jobs": [j.__dict__ for j in self.jobs]}, indent=2))
    def get(self, job_id: str) -> Job:
        for j in self.jobs:
            if j.id == job_id:
                return j
        raise KeyError(job_id)

@dataclass
class RunLog:
    job_id: str
    portal: str
    dry_run: bool
    started_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    events: list = field(default_factory=list)
    def event(self, msg: str):
        self.events.append({"at": datetime.now(timezone.utc).isoformat(), "msg": msg})
    def save(self, run_dir: Path):
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "run.json").write_text(json.dumps(self.__dict__, indent=2))

def human_delay(criteria: dict):
    lim = criteria["limits"]
    time.sleep(random.uniform(lim["min_delay_seconds_between_actions"],
                              lim["max_delay_seconds_between_actions"]))

def write_needs_user(exc: NeedsUser, path: Path = ROOT / "needs_user.json"):
    """Ping protocol: Muse reads this, asks the user in chat, then resumes
    the job with the answer passed in-memory (never persisted if secret)."""
    payload = {"job_id": exc.job_id, "kind": exc.kind, "question": exc.question,
               "at": datetime.now(timezone.utc).isoformat(),
               "resume": "answer in chat; Muse re-runs this job id with the answer"}
    path.write_text(json.dumps(payload, indent=2))
    return payload

def assert_can_submit(job: Job, profile: dict, dry_run: bool):
    if dry_run:
        raise Refused("dry-run is ON: fill-and-screenshot only, no submit")
    if job.status != "approved":
        raise Refused(f"approval gate: job {job.id} status={job.status!r}, need 'approved'")
    missing = missing_profile_fields(profile)
    if missing:
        raise Refused(f"profile incomplete, needs_user: {', '.join(missing)}")

def capture_failure(run_dir: Path, page, error: Exception, adapter_name: str):
    """Save screenshot + HTML + report so Muse can tweak selectors.yaml."""
    run_dir.mkdir(parents=True, exist_ok=True)
    try:
        page.screenshot(path=str(run_dir / "failure.png"))
        (run_dir / "failure.html").write_text(page.content())
    except Exception:
        pass
    report = (f"# Failure report\n- adapter: {adapter_name}\n"
              f"- error: {type(error).__name__}: {error}\n"
              f"- fix loop: compare failure.html against adapters/{adapter_name}/selectors.yaml, "
              f"update the broken selector (small diff), re-run dry-run.\n")
    (run_dir / "failure.md").write_text(report)
    return report
