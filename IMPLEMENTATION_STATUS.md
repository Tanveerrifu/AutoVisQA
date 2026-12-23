# Journal upgrade implementation status

Updated: 23 December 2026.

## Completed: milestone 1, validation foundation

- Full reusable implementation prompt: `JOURNAL_BUILD_PROMPT.md`.
- Additive `evl.audit.audit_sessions` API and `python -m evl audit` command.
- Explicit consistency, inconsistency, suspicion and unverified outcomes; per-check execution status and full-image/overlap coverage.
- Strict runtime record schema and count/percentage/geometry checks, including duplicate JSON key and nonfinite value rejection.
- Preservation of manifest attempts and records, including failures; duplicate identity, filename collision, duplicate record and orphan record detection.
- Manifest metadata and file correspondence checks; digests computed from the same bytes decoded for image checks.
- Versioned comparison contract emitted by v5; RGBA upper-bound check for the supported pixelmatch 5.3.0 contract.
- CI policies for inconsistency or full verification; distinct policy and input-error exit codes.
- v5 refuses duplicate mapped page identities and invalid comparison options.
- Contract documentation and a dedicated cross-language CI job.

Legacy `validate`, `evl/core.py`, the legacy backend and historical paper scripts retain their original semantics. The new audit is the recommended interface for this upgrade. The audit schema version is independent of the legacy EVL version.

## Completed: milestone 2, application identity and capture contracts

- Versioned route identity (`url-v2`, `url-v2-hash`) implemented in `analysis/capture_contract.js` and `evl/capture.py`; unsupported inputs raise instead of receiving a guessed identity. The result is idempotent.
- Explicit state identity: `stateId = sha256(policy, route, label)` with an operator-declared label. `crawler/index.js` and v5 emit it; the audit checks that it reproduces and agrees across sessions and records.
- Capture-time readiness evidence (`readiness-v1`) measured before the screenshot, and environment evidence (browser, platform, scale factor, viewport, locale, timezone, headless), with explicit unverified / inconsistent / suspect outcomes.
- Opt-in `--require-capture-evidence` (`capture_evidence=True`); audit report version 1.1.0. Default audits and legacy archives keep their milestone-1 outcomes.
- One shared fixture file (`tests/fixtures/capture_contract.json`) is run by Python and JavaScript, plus a generated differential test (about 1,500 URLs × 2 policies).

## In progress: milestones 3 to 5 (infrastructure only; no empirical claims)

- **Milestone 3 (benchmark)**: seeded local applications, 13 mechanisms (controls, genuine regressions, capture-level and post-hoc faults), manifestation verified independently of the audit, versioned `cases.json` with provenance, split by application, annotation format with adjudication and agreement. Synthetic only. See `docs/BENCHMARK.md`.
- **Milestone 4 (experiments)**: `experiments/run.py` (raw per-unit rows) and `experiments/tables.py` (every table regenerated from those rows), pixel-only, ablation projections, full audit, and an A/A prototype; Wilson, kappa, macro-average and cluster bootstrap validated on hand-computable examples. **Missing**: legacy-workflow and Playwright adapters, SSIM comparator, second browser, independent-execution ablations, bounded recapture, end-to-end cost.
- **Milestone 5 (submission artifact)**: `paper/` holds the research plan, conference-extension table, threats, an incomplete related-work matrix (4 anchors), a claim-to-evidence map and the natural-cohort protocol. **Not done**: literature review, natural cohort, human labels, held-out evidence, independent reproduction, manuscript. `paper/SUBMISSION_READINESS.md` states plainly that the work is not submission-ready.
- **New idea**: A/A-calibrated verification (`evl/noise.py`, `docs/IDEA_AA_CALIBRATED_VALIDITY.md`). The first synthetic run **failed** its main hypothesis (a counter's digit carry defeats a single A/A pair); the follow-up is described as a pre-registerable experiment.

## Verification

Executed locally:

```bash
python3 -m unittest discover -s tests -v
(cd analysis && node --test visual_diff_v5.test.mjs capture_contract.test.mjs)
(cd crawler && node --test fileBase.test.mjs)
git diff --check
python3 -m evl audit --help
```

Results: **95 Python tests, 10 analysis tests (5 diff-backend, 5 capture-contract) and 2 crawler tests passed** (107 total, none skipped; the count includes the milestone 3 to 5 modules). Python tests include the historical pilot-number checks, Node-backend-to-Python interoperability and the cross-language differential test. The differential test was confirmed to fail when the JavaScript normalizer was deliberately altered (escape handling, then query-sort order). A manual end-to-end run also crawled a local static site twice with the real crawler in headless Chrome 127, ran v5 and passed `python -m evl audit --require-capture-evidence --require-complete`. That run is a smoke test on a trivial static site, not evidence about real applications. Hosted CI has been configured but was not executed remotely during this work.

The paper-number tests regenerate the existing derived JSON as part of their established behavior; no tracked historical artifact changed. Tests use temporary synthetic images. No new natural-failure cohort, independent labels, statistical effectiveness result or journal-readiness claim is produced by these tests.

## Run the new audit

Generate fresh records using the updated v5 backend, then audit them:

```bash
node analysis/visual_diff_v5.js --results results \
  --ref reference-session --cur current-session --out run
python3 -m evl audit \
  --ref results/reference-session --cur results/current-session \
  --records results/visual_diffs_v5/run/visual_diff_summary.json \
  --out audit.json --require-complete
```

Replace session names with actual capture directories. Existing records without the required schema/contract need regeneration from original inputs. Unsupported semantics stay unverified. Exit 1 from strict mode may be an expected unresolved or suspect case; inspect the JSON rather than treating all such cases as confirmed defects.

## Pending milestones

| Milestone | Status | Next concrete work |
|---|---|---|
| 2: application identity and capture contracts | Done, with limits below | Calibrate readiness thresholds on real applications; record installed fonts; observe (not just declare) application state |
| 3: benchmark and annotations | Synthetic part done; natural cohort and human labels pending | Natural cohort, reviewers, real applications |
| 4: comparative experiments | Harness and statistics done; baselines pending | Playwright and legacy adapters, SSIM, recapture, independently executed ablations, cost |
| 5: submission artifact | Plan and maps done; evidence pending | Literature review, held-out evidence, independent reproduction, manuscript |

## Current limits

- Without `--require-capture-evidence`, identity still trusts declared normalized URLs or the legacy fallback.
- With it, state labels are operator declarations and are not observed. Readiness thresholds (500 ms quiet) are uncalibrated defaults. Installed fonts and GPU/OS rendering differences are not recorded. Evidence shows what the crawler measured, not that the page is correct.
- IDNA edge cases (for example `ß`) and IPv6 hosts are outside the shared fixtures and not supported as identities.
- The arithmetic adapter supports 8-bit PNG input and pixelmatch 5.3.0 semantics only. It checks an upper bound, not exact backend re-execution.
- Cropped inputs never produce full-image completeness, even if overlap arithmetic passes.
- `--metadata-only` skips digests/arithmetic but still decodes images; its performance must not be equated with the pilot metadata timing result.
- Archives should be immutable during auditing; there is no filesystem lock.
- No human validity/regression labels have been collected. Heuristic suspicions are not ground truth.

See `docs/EVIDENCE_CONTRACT.md` for the exact state semantics, requirements and migration guidance.
