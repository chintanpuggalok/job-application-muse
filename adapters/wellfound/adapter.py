"""wellfound adapter - skeleton. Flow must first be mapped in a Muse browser run
(login by the user, OTP pinged in chat), then selectors.yaml verified and
fill_form implemented against the real multi-step flow. Until then every
method raises so nothing runs half-blind."""
from engine.adapter import PortalAdapter
class Adapter(PortalAdapter):
    name = "wellfound"
    def _unmapped(self):
        raise NotImplementedError("wellfound flow not browser-mapped yet - see README 'Building a portal script'")
    def search(self, page, query): self._unmapped()
    def open_job(self, page, job): self._unmapped()
    def fill_form(self, page, job): self._unmapped()
    def upload_resume(self, page, job): self._unmapped()
    def confirmation_text(self, page): return page.inner_text("body")[:1000]
