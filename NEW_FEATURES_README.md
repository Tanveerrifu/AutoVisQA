# New Features

This document summarizes the features added on the `new-features` branch. For the project
background, installation, and historical pilot workflow, see the main [README](README.md).

## 1. Evidence audit

The new `python -m evl audit` command adds an explicit audit interface without changing the
historical behavior of `python -m evl validate`. The audit reports each comparison as
`CONSISTENT_UNDER_CHECKS`, `INCONSISTENT`, `SUSPECT`, or `UNVERIFIED`, and records which checks
passed, failed, or were skipped.

It validates manifest and record schemas, page identities, file metadata and digests, duplicate
or ambiguous entries, image coverage, and the supported arithmetic relationship between the raw
pixel difference and the reported count. Reports retain attempts and records even when they cannot
be paired. Optional strict policies make incomplete evidence or confirmed inconsistencies fail a
CI job.

```bash
python -m evl audit \
  --ref results/reference-session \
  --cur results/current-session \
  --records results/visual_diffs_v5/run/visual_diff_summary.json \
  --out audit.json \
  --require-complete
```

The audit checks internal evidence consistency; it does not prove that the intended application
state was captured or that a page has no visual regression. See
[the evidence contract](docs/EVIDENCE_CONTRACT.md) for supported formats, outcomes, and limits.

## 2. Capture identity and readiness evidence

The Python and JavaScript capture-contract implementations share fixtures and test URL handling
against each other. The updated crawler records versioned route identity, an operator-declared
state label and state ID, redirects, readiness measurements, browser environment, image dimensions,
file size, and SHA-256 digest.

The diff backend emits a versioned comparison contract and screenshot hashes. It matches pages by
normalized URL and rejects ambiguous identities instead of silently choosing a file. The crawler
also deduplicates normalized URLs and writes stable, collision-resistant screenshot names.

Use `--require-capture-evidence` with `evl audit` to include state identity, readiness, and
environment checks in audit completeness. This is opt-in so older capture archives remain
inspectable. These fields are evidence about what the crawler measured, not proof that the declared
state is correct.

## 3. Synthetic benchmark and annotation tools

`python -m benchmark.build` creates seeded local applications and captures a synthetic benchmark.
It covers unchanged controls, genuine visual regressions, and injected capture or record faults
such as delayed content, missing assets, wrong pages, viewport mismatches, truncation, overwritten
files, and missing records.

The builder records provenance, splits by application, and verifies that each injected condition
manifested independently of the audit. Annotation helpers validate blinded human labels, keep
evidence validity separate from application regression, calculate reviewer agreement, and preserve
unresolved disagreements for adjudication.

```bash
python -m benchmark.build --apps 4 --force
```

This is a synthetic benchmark: its injected fault prevalence is a design choice and must not be
reported as a real-world failure rate. Details and protocol safeguards are in
[docs/BENCHMARK.md](docs/BENCHMARK.md).

## 4. Reproducible experiments and statistics

`python -m experiments.run` runs the audit and the A/A prototype over benchmark cases and writes
raw per-case, per-page rows. `python -m experiments.tables` regenerates result tables from those
rows. The supporting statistics module includes Wilson intervals, Cohen's kappa, macro-averages,
and seeded cluster bootstrap intervals.

```bash
python -m experiments.run
python -m experiments.tables
```

The current experiment harness has explicit limitations: some baselines are projections of the same
audit rather than independent implementations, and independent Playwright and legacy-workflow
adapters, a second comparator/browser, and natural-cohort measurements are not implemented.

## 5. A/A-calibrated noise prototype

`evl/noise.py` estimates a per-state pixel noise mask from repeated captures of the same state and
separates later differences into pixels inside and outside that mask. It reports
`WITHIN_NOISE`, `EXCEEDS_NOISE`, or `INDETERMINATE`; it complements the audit and does not replace
it.

The first synthetic run failed its primary hypothesis: one repeated pair did not reveal every
dynamic change, causing false alarms. This is a research prototype, not a validated regression
detector. See [the experiment notes](docs/IDEA_AA_CALIBRATED_VALIDITY.md).

## 6. Research planning and status

The `paper/` directory contains the research plan, claim-to-evidence map, natural-cohort protocol,
related-work matrix, and submission-readiness assessment. These documents distinguish implemented
engineering from evidence that still requires external applications, independent reviewers, and
further experiments. The project is **not submission-ready**; see
[paper/SUBMISSION_READINESS.md](paper/SUBMISSION_READINESS.md).

## Tests

Run the Python and JavaScript tests from the repository root:

```bash
python3 -m unittest discover -s tests -v
(cd analysis && node --test visual_diff_v5.test.mjs capture_contract.test.mjs)
(cd crawler && node --test fileBase.test.mjs)
```

The tests cover implementation behavior and synthetic fixtures. They do not establish effectiveness
on natural failures or independent applications.
