import sys; sys.path.insert(0, ".")
from engine.core import (Job, Refused, NeedsUser, load_profile, load_criteria,
                         missing_profile_fields, passes_criteria,
                         assert_can_submit, write_needs_user)
from adapters.greenhouse.adapter import Adapter

profile, criteria = load_profile(), load_criteria()
job = Job(id="t1", portal="greenhouse", company="Acme",
          title="Senior Backend Engineer", url="https://example.invalid/apply")

def expect_refused(fn, needle):
    try: fn()
    except Refused as e: assert needle in str(e), e
    else: raise AssertionError("expected Refused")

def test_profile_loading():
    assert profile["name"]
    assert "@" in profile["email"]
    # unknown fields stay unknown, never invented
    assert set(missing_profile_fields(profile)) == {
        "phone", "notice_period", "linkedin_url", "github_url", "earliest_start"}

def test_dry_run_refuses_submit():
    expect_refused(lambda: assert_can_submit(job, profile, dry_run=True), "dry-run")
    a = Adapter(profile, criteria, dry_run=True)
    expect_refused(lambda: a.submit(page=None, job=job, run_dir=None), "dry-run")

def test_approval_gate():
    candidate = Job(**{**job.__dict__, "status": "candidate"})
    expect_refused(lambda: assert_can_submit(candidate, profile, dry_run=False), "approval gate")

def test_incomplete_profile_refuses_even_when_approved():
    approved = Job(**{**job.__dict__, "status": "approved"})
    expect_refused(lambda: assert_can_submit(approved, profile, dry_run=False), "needs_user")

def test_criteria_excludes_applied_and_offtarget():
    criteria["exclude_companies"] = ["HackerRank", "Netflix", "Kotak 811"]  # example config ships empty
    for company in ["HackerRank", "Netflix", "Kotak 811"]:
        ok, _ = passes_criteria(Job(id="x", portal="lever", company=company,
                                    title="Senior Backend Engineer", url="u"), criteria)
        assert not ok, company
    ok, _ = passes_criteria(Job(id="x", portal="lever", company="Acme",
                                title="Frontend Engineer", url="u"), criteria)
    assert not ok
    ok, _ = passes_criteria(job, criteria); assert ok

def test_needs_user_ping(tmp_path=None):
    import tempfile, json
    from pathlib import Path
    p = Path(tempfile.mkdtemp()) / "needs_user.json"
    payload = write_needs_user(NeedsUser("t1", "otp", "Enter the OTP sent to your email"), p)
    assert json.loads(p.read_text())["kind"] == "otp"
    assert "password" not in json.dumps(payload).lower()

if __name__ == "__main__":
    for name, fn in sorted({k: v for k, v in globals().items() if k.startswith("test_")}.items()):
        fn(); print("PASS", name)
