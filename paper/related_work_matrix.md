# Related-work matrix (incomplete: anchors only)

Only sources already named in `Q1_JOURNAL_UPGRADE_PROPOSAL.md` appear here. A structured search with backward and forward citation chasing is **not done**; no claim that a capability is absent from prior work is supported yet.

| Work | Link | Relevant to | Failure assumptions | Provenance checks | Stabilisation | Oracle semantics | Ground truth / data | Downstream outcome |
|---|---|---|---|---|---|---|---|---|
| VISOR, visual oracle automation | https://aktemur.github.io/data/jss17.pdf | separating output interpretation from evidence validity | TODO | TODO | TODO | image-processing pipeline (per the proposal) | TODO | TODO |
| Empirical analysis of UI-based flaky tests (ICSE 2021) | https://weihang-wang.github.io/papers/UIFlaky-icse21.pdf | UI-test unreliability | TODO | TODO | TODO | n/a | TODO | TODO |
| Empirical study of web flaky tests (ICST 2025) | https://conf.researchr.org/details/icst-2025/icst-2025-papers/9/An-empirical-study-of-web-flaky-tests-Understanding-and-unveiling-DOM-event-interact | capture validity vs wider UI synchronisation | TODO | TODO | TODO | n/a | 123 flaky tests across 49 projects (per the proposal) | TODO |
| Playwright visual comparisons | https://playwright.dev/docs/test-snapshots | required stabilisation baseline | environment-sensitive rendering is documented | no | waits for consecutive matching screenshots; masks and ratio options | pixel comparison | n/a | n/a |

Searches still required: visual regression testing and screenshot-oracle studies, web test flakiness, A/A testing and noise estimation in experimentation, visual-difference metrics (SSIM and perceptual), baseline-update and approval workflows in screenshot tools, record/replay stabilisation. Cells marked TODO must be filled from the papers themselves, not from memory or summaries.
