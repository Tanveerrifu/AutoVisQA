# Research plan, threats and venue checks

This file is a plan, not a result. Nothing below has been run on natural data.

## Research questions (from Q1_JOURNAL_UPGRADE_PROPOSAL.md)

| RQ | Question | Needs | Status |
|---|---|---|---|
| RQ1 | How often does invalid evidence occur, and why? | natural cohort, independent labels | not started |
| RQ2 | How accurately does EVL identify invalid or uncertain evidence? | frozen configuration on held-out applications | harness exists (synthetic only) |
| RQ3 | Does EVL improve visual-test decisions? | same cases with and without EVL, bounded recapture | decision table exists (synthetic only); recapture not implemented |
| RQ4 | Which checks contribute? | ablations | post-hoc projections only; no independent executions |
| RQ5 | What does deployment cost? | repeated runs, fixed environments | audit latency only; capture and end-to-end cost missing |
| RQ6 (new) | Does an A/A-calibrated noise mask reduce false alarms without losing regressions? | docs/IDEA_AA_CALIBRATED_VALIDITY.md | first synthetic result negative |

## Primary outcomes to declare before the final experiment

Incorrect alarms and incorrect passes against independent regression labels; retained regression recall; abstention (unresolved) rate; false exclusions of valid evidence; end-to-end cost including recapture. Declare the application sampling frame, exclusion rules and the minimum effect worth detecting, and size the sample from application-level clustering and desired precision (the 20 to 30 applications in the proposal is a starting estimate, not a justification).

## Conference-to-journal contribution table

Cite and disclose the ICCIT 2026 predecessor at the start of the submission.

| Existing contribution | Journal extension | Evidence that exists now |
|---|---|---|
| Five-site pilot and pipeline defects | Independently sampled applications, several workflows, longitudinal sessions | none (natural cohort not collected) |
| Arithmetic consistency check and metadata gates | Explicit contracts, verification coverage, contradiction vs suspicion | implemented and tested (milestones 1 and 2) |
| Re-execution of suspicious records | Independent ground truth with valid controls, natural failures, reproducible injected faults | injected benchmark only; no independent labels |
| Pilot timing | Controlled end-to-end cost and decision quality | audit latency only |
| Tool and archive | Versioned benchmark, raw-to-table regeneration, independent reproduction | benchmark and regeneration exist; no independent reproduction |

## Threats to validity (current)

- **Construct**: file identity and recorded readiness are not semantic correctness; state labels are declared, not observed.
- **Internal**: synthetic faults are written by the same author as the detector; manifestation checks use independent code paths but the same understanding of the failure. Readiness thresholds are uncalibrated defaults.
- **External**: three-page seeded applications are not real applications; dev and test applications differ only cosmetically; one browser and one OS; natural prevalence unknown.
- **Statistical**: units within an application are not independent; two clusters per partition cannot support interval claims.
- **Annotation**: no human labels exist yet; agreement uncertainty is unknown.
- **Reporting**: the verifier expectation for `css_layout` was corrected after first inspection (documented in docs/BENCHMARK.md).

## Venue checks to perform at submission time (not done here)

- Verify scope, article-type and conference-extension rules on the publisher pages for Information and Software Technology, Empirical Software Engineering and Journal of Systems and Software (the proposal lists SCImago pages and the EMSE guideline link).
- Decide which ranking system the institution requires. SJR Q1 is not the same as JCR Q1; check the category and edition in the required database when submitting.
- No acceptance probability is implied by venue fit.
