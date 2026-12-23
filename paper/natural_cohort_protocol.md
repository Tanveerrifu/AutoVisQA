# Natural cohort and annotation protocol (to be run by people)

This protocol needs independently maintained applications and human reviewers. It cannot be completed by the tooling alone, and EVL output must never supply labels.

## Sampling frame and inclusion rules (to fix before collecting)

1. Define the frame (for example, public open-source web applications with a runnable release or a public demo that permits automated access) and record how candidates are listed.
2. Stratify by category: documentation, commerce, dashboards, content, forms, single-page applications with hash routes. Record the number sampled per stratum and the number excluded, with reasons.
3. Respect each site's terms and robots rules; prefer self-hosted pinned releases to live sites so reproduction does not depend on third parties. Do not crawl without authorisation.
4. Keep forks, templates and repeated captures of one project in one partition. Split by project before any tuning.
5. For each application specify 10 to 20 states (including at least one hash route and one authenticated state where available), the label declared for each state, and the capture schedule (repeated unchanged sessions across days).
6. Capture with Chromium and, where the tools allow, Firefox; compare each browser against its own baseline.

## Per-case record

Each case keeps: application and version, state identity (`stateId`, label, route policy), both session manifests (including failed attempts), comparison records, environment evidence, repeat captures for A/A, browser traces or DOM snapshots, and source diff between versions where known.

## Labelling

Two reviewers label every case independently using `benchmark/annotations.py` (template via `template_for`):

- `evidence_validity` (valid / invalid / cannot_tell): is the captured evidence a faithful basis for a decision? Use source changes, traces, DOM and repeat captures, not the detector.
- `regression` (present / absent / cannot_tell): did the application change in a user-visible, unintended way?
- confidence 1 to 5, blind-to-EVL flag (blind wherever feasible), rationale.

An adjudicator who is not one of the two reviewers resolves disagreements; `cannot_tell` is never counted as agreement and remains unresolved unless adjudicated. Report Cohen's kappa per dimension with interval and the number of unresolved cases.

## Gates before any natural-data claim

- [ ] Frame, inclusion rules, primary outcomes, minimum effect and clustering-based sample size written and dated before collection
- [ ] Thresholds frozen on development projects before held-out evaluation
- [ ] Two independent reviewers plus adjudication; agreement reported
- [ ] All attempts, failures and exclusions retained with denominators at every stage
- [ ] Independent reproduction attempt by someone outside the project
