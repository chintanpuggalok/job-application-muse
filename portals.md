# Job portal registry — summary

Compiled 2026-12-29 from web search for a senior backend engineer profile (, Java/Kotlin/Python, Bengaluru; India senior roles + remote EU/US sponsorship). Full registry: `portals.yaml` — **100 entries: 51 Fortune 500 segment, 49 startup/scaleup 1000+ segment; 61 high / 33 med / 6 low backend relevance.**

Caveats baked into the data:
- Every `careers_url` was copied verbatim from search results, never constructed. Several are single-job or filtered-search URLs evidencing the portal/ATS; they may expire — normalise to the portal root on the first browser run per portal.
- `ats_platform` is only named where the URL domain/snippet evidences it. `custom` (68) means own-domain portal, underlying ATS unknown until first run — notes flag known ones (Eightfold at Morgan Stanley, iCIMS at Atlassian, Recruitee at Lenskart, Kula at Slice, Oracle Cloud CX at JPMorgan/Honeywell/American Express-style URLs, SuccessFactors-style at ExxonMobil/SAP).
- Segment flags: Accenture (Ireland HQ), SAP (Germany HQ) and Airbnb are not strict US Fortune 500; several "startup1000+" entries are public scaleups, subsidiaries (LinkedIn/Microsoft) or consultancies (Thoughtworks, EPAM) — flagged in notes. Employee counts are snippet-reported where stated, otherwise marked unverified.
- Notable omissions (India hiring evidenced but no official careers URL surfaced in search, so not guessed): Amazon, Meta, Walmart Global Tech, Lowe's India, Optum/UnitedHealth, Johnson & Johnson, Booking Holdings, GitHub, HashiCorp, Confluent, Elastic, Workday, Revolut, Agoda, Zscaler, Nutanix, ThoughtSpot. Worth a follow-up verification pass — Walmart/Optum/Amazon/Meta especially.
- Check the registry against your own already-applied list and exclude those companies until cooldown. Groww board is referrals-only per snippet. Unacademy entry is caution-flagged (stale postings/layoffs).

## Counts by ATS platform (decides script build order)

| ATS | Count | Autofill implication |
|---|---|---|
| custom (own-domain, underlying unknown) | 68 | Biggest bucket: first browser run per portal must classify the real ATS (many will resolve to Phenom/Eightfold/iCIMS/SuccessFactors/Oracle CX/SmartRecruiters embeds), then reuse that adapter |
| workday | 14 | One Workday adapter covers Salesforce, Cisco, Intel, Nvidia, HPE, HP, PayPal, Mastercard, Wells Fargo, Pfizer, Chevron, BrowserStack, Zendesk, CrowdStrike |
| smartrecruiters | 8 | Visa, Western Digital, LinkedIn, Grab, PhonePe, Zomato, Freshworks, Unacademy |
| greenhouse | 6 | Razorpay, Groww, GitLab, MongoDB, Rubrik, Airbnb |
| lever | 2 | Meesho, Paytm |
| ashby | 2 | Ramp, Notion |

Build order: **Greenhouse + Lever + Ashby first** (short forms, usually no account, resume upload + few questions — fastest wins, and they cover high-fit Indian startups), **then SmartRecruiters, then Workday** (largest enterprise coverage but hardest: per-employer account creation, email verification, long parsed-history re-entry, conditional screening/knockout questions). Custom portals get classified on first run and folded into whichever adapter matches.

## Top 20 priority portals

Scriptable ATS + high backend fit + Bengaluru/India-remote first:
1. Razorpay (Greenhouse, Bengaluru, Lead SDE Java/Go/Python)
2. PhonePe (SmartRecruiters, Bengaluru backend at his level bands)
3. Meesho (Lever, Bengaluru SDE IV Backend)
4. Paytm (Lever, Bengaluru Java/Spring/Kafka)
5. Freshworks (SmartRecruiters, Lead/Staff Backend BLR/HYD)
6. Zomato (SmartRecruiters, backend Java/Go/Python)
7. GitLab (Greenhouse, Bangalore roles; check country eligibility)
8. Rubrik (Greenhouse, Bengaluru Principal/Senior)
9. Atlassian (Bengaluru/India-remote Senior/Principal Backend)
10. Stripe (Bangalore core infra + payments backend)
11. Databricks (Bangalore Senior Staff Backend)
12. Flipkart (Bengaluru Principal/Tech Lead, distributed systems)
13. Swiggy (Bengaluru SDE II/III backend, Kafka/Redis)
14. PayPal (Workday, Bengaluru Java/Spring/Kafka — direct fit)
15. Visa (SmartRecruiters, Bengaluru Staff Java Backend)
16. Target (Bengaluru Target Tech Lead Backend Java/Kotlin)
17. Disney (Bengaluru Identity Java/Scala/Kotlin microservices)
18. Uber (Bengaluru/Hyderabad Senior/Staff backend)
19. Wise (Hyderabad Senior Backend Java/Kotlin/Kafka)
20. Grab (SmartRecruiters, Bangalore Lead Backend)

Next tier: Microsoft, Google, Adobe, Salesforce, Apple (IS&T Java), Oracle OCI, ServiceNow, NetApp, BrowserStack, Slice, Zepto, Cars24, Pine Labs, MakeMyTrip, JPMorgan, Goldman Sachs, Morgan Stanley, Citi, Capital One, LinkedIn, Okta, HubSpot, Zendesk, CrowdStrike.

## Automation / CAPTCHA / blocking notes

- **Greenhouse/Lever/Ashby**: generally no account, short single-page forms, resume upload + custom questions. Easiest to autofill; Greenhouse may email a verification code on submit — engine must ping the user / check mailbox rather than stall. Lever custom free-text questions need profile answers, not blanks.
- **SmartRecruiters**: structured forms, usually no account wall upfront; moderate.
- **Workday**: hardest mainstream ATS. Per-employer account + email verification + password, multi-step wizard, resume parsing that mangles history (must verify parsed fields), conditional sections and knockout screening questions (work auth/sponsorship/salary/location) where a wrong answer auto-rejects. Budget a human-in-loop first run per tenant; reuse account after.
- **Taleo / SuccessFactors / Oracle CX / iCIMS / Eightfold** (inside the custom bucket): account walls, session timeouts, dynamic JS forms, frequent CAPTCHA/bot challenges and OTP/email verification. Treat as assisted/manual-packet portals: engine prefills what it can, pings the user for login/OTP/CAPTCHA, never solves CAPTCHAs or evades bot detection.
- **LinkedIn/Indeed/Naukri** (aggregators, not in this registry): strongest anti-automation enforcement; LinkedIn terms prohibit bots/unauthorised automation and account restriction is a real risk. Keep human-paced, low volume, approval-gated, stop on any warning.
- Universal rules for the engine: approval queue before submit, dry-run default, few applications/day/portal, stop-and-ping on CAPTCHA/OTP/login/unknown knockout question, screenshot + log every failure and tweak selectors, never store passwords/OTPs.

Sources for automation notes: search results 2026-12-29 — jobstraight.com ATS comparison, careerhawk.info Greenhouse/Lever/Ashby guide, applygoat.com auto-apply blockers, onwardscout.com CAPTCHA/login handoff analysis.
