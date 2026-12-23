# Claim-to-evidence map

A claim may be written only at the strength of the evidence in its row. Update this table whenever evidence changes.

| Claim | Evidence now | Strength | Missing before it can appear in a paper |
|---|---|---|---|
| The audit reports explicit verification states and never counts a skipped check as success | unit and interoperability tests | implemented; verified on synthetic inputs | none for the implementation claim |
| Identity and readiness rules behave identically in JavaScript and Python | shared fixtures, generated differential test (mutation-checked) | supported for the stated grammar | IDNA and IPv6 are out of scope |
| EVL detects injected capture and record faults | synthetic benchmark, 13 mechanisms, 4 applications, verified manifestation | **mechanism-level only**; sensitivity is an upper bound because heights differ often in this design | natural failures, independent labels, held-out real applications |
| EVL reduces incorrect alarms relative to a pixel threshold | synthetic test partition (see `experiments/out/tables.md`) | synthetic; includes 4 false exclusions on genuine regressions | natural cohort, project-level analysis with enough applications |
| EVL preserves genuine regression detection | synthetic: abstains on every cropped `css_layout` pair | **not supported**; retained recall equals the pixel baseline on the held-out partition | recapture policy, evidence on real regressions |
| Capture-time readiness evidence identifies unready captures | synthetic `delayed_fetch`, `missing_asset`, `viewport` | supported only for those mechanisms; timer-driven rendering, wrong declared state and wrong page are not seen | calibration on real applications |
| A/A-calibrated masks reduce false alarms | one synthetic run | **contradicted** for k=2 pixel-union masks (counter carry) | pre-registered re-run, see the idea document |
| Invalid evidence is common in practice | pilot only (5 sites) | not established | natural cohort |
| EVL outperforms stabilisation / provenance-only baselines | synthetic held-out: incorrect alarms full audit 1/66 vs pixel 10/66, SSIM 29/66, Playwright default 48/48, tuned 34/48; each ablation detector executed separately flags at most 20/40 invalid units vs 35/40 | supported on synthetic data only; full audit abstains on 39/78 units | natural cohort with human labels |
| Cost is acceptable | synthetic, per page: capture 1.6 s median (whole session incl. browser start), audit 0.011 s, v5 0.041 s, SSIM 0.118 s, Playwright run 0.85 s | partial (local machine, small pages) | cost on real applications; recapture and A/A repeats multiply capture cost |
