# Submission readiness: honest status

**This work is not ready for submission.** The engineering foundation is in place; the empirical evidence a journal needs does not exist yet and cannot be produced by software alone.

| Gate (from the proposal) | Status |
|---|---|
| Evidence contract, audit, identity and capture contracts | done, tested |
| Reproducible local benchmark with verified injections and raw-to-table regeneration | done (synthetic; cosmetic application variation) |
| Independent harness (Playwright) and second comparator (SSIM) | done, executed on the synthetic benchmark |
| Legacy workflow adapter as a separately executed baseline | done (legacy script run unchanged) |
| Bounded recapture with retained first attempts | done (synthetic: 34 to 28 invalid units remaining of 60) |
| Independently executed ablations, sensitivity, cost | done (synthetic) |
| Second browser | done for capture and the cohort harness (Firefox via WebDriver BiDi); synthetic subset only |
| Dev selection, freeze guard, held-out tables | done (synthetic) |
| Natural-cohort collection harness | done and tested with real browsers; no applications chosen |
| Replication package and CI | written; **Docker image not built, hosted CI not run** |
| Natural-failure cohort across independent applications | **not started** (needs people and authorisation) |
| Independent labels with agreement and adjudication | **not started** (format and validator done) |
| Held-out evaluation with frozen thresholds on real applications | **not started** |
| Structured literature review and novelty positioning | **not started** (4 anchors only) |
| Independent reproduction | **not started** |
| Manuscript | **not started** (claim map and plan exist; no text drafted, deliberately) |
| Venue and ranking-system verification | **not started** |

Next actions, in order of value: (1) literature search; (2) choose and authorise the natural-cohort frame (applications and version pairs) and run `cohort/`; (3) recruit reviewers and label; (4) build the Docker image and run hosted CI once; (5) independent reproduction; (6) manuscript.
