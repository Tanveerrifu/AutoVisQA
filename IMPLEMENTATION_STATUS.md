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

## Completed today: coding items of the Q1 plan (synthetic evidence only)

| Item | Where | Executed check |
|---|---|---|
| Attempt roles (primary / superseded / repeat), kept in the audit report | `evl/audit.py`, `crawler/index.js`, v5, legacy `evl/core.py` | role tests; v5 and legacy pair primaries only; unknown role is an input error |
| Bounded recapture (`RECAPTURE`, `RECAPTURE_WAIT`), triggered only by recorded readiness | `crawler/index.js` | real Chrome against a delayed fetch: 2 superseded attempts, ready primary |
| A/A repeats (`REPEAT`), region noise masks, labelling page for unstable regions | `crawler/index.js`, `evl/noise.py`, `evl/noise_regions.py`, `python -m evl noise` | unit tests; page and labels template generated from real repeats |
| Declared URL lists with state labels (`URLS_FILE`) | `crawler/index.js` | crawler tests |
| Firefox capture (`BROWSER=firefox`, WebDriver BiDi, verified after launch) | `crawler/index.js` | real Firefox 164 capture; Chrome↔Firefox audit reports ENVIRONMENT_MISMATCH |
| SSIM comparator | `analysis/ssim_compare.js` | node tests; run on every benchmark case |
| Playwright `toHaveScreenshot` baseline, default and tuned | `baselines/playwright/` | node tests; real runs on every capture-level case |
| Legacy pipeline executed unchanged | `benchmark/build.py` (`run_legacy`) | run on every benchmark case |
| Independently executed ablations | `experiments/detectors.py` | 6 detectors, unit tests |
| Dev/test split, selection on dev, freeze guard, held-out tables | `experiments/tables.py`, `experiments/freeze.py` | test stage refuses a missing or mismatching freeze (tests) |
| Sensitivity (pixel threshold, readiness quiet limit, A/A mode/k/radius) and cost | `experiments/tables.py` | regenerated from raw units |
| Natural-cohort harness (git versions, worktrees, multi-browser, label sheets) | `cohort/`, `docs/COHORT.md` | end-to-end test with real Chrome and Firefox (`AVQ_BROWSER_TESTS=1`) |
| Replication package | `scripts/reproduce.sh`, `Dockerfile`, `CITATION.cff` | script syntax checked; **Docker image not built** (no daemon here) |
| CI: audit action, workflow for all suites | `.github/actions/evl-audit/`, `.github/workflows/tests.yml` | action step run locally with three policies; **hosted CI not run** |

Synthetic results (benchmark v2, Chrome, held-out apps app1 and app4, 78 page units, frozen dev selection) are in `experiments/out/tables_test.md`. Main readings, all synthetic:

- full audit: 35/40 invalid units flagged, 1/66 incorrect alarms, 4/38 valid units excluded (css_layout pages whose height changed, so v5 compares a cropped area: PARTIAL_COMPARISON), regression recall 6/12 among units it does not exclude.
- baselines never exclude evidence; incorrect alarms: pixel and legacy 10/66, SSIM 29/66, Playwright default 48/48 and tuned 34/48 (counter noise).
- bounded recapture: invalid units remaining 34 to 28 of 60 capture-level units.
- readiness quiet limit: 500 ms misses delayed_timer (0/6); 1000 ms catches it with 0/38 valid flagged; 2000 ms flags all valid units. Calibrating this limit on real applications remains open.
- A/A: the pre-specified setting (pixel, k=2, r=2) gives 31 incorrect alarms; only radius 8 reaches the neighbouring counter digit (5). Region mode changed no decision on this benchmark: the box around one changing digit does not cover the next digit.

- Firefox (benchmark/out_firefox, 2 apps, descriptive dev-stage tables in `experiments/out_firefox/`, not frozen): same pattern on 39 units of app2: full audit 19/20 invalid flagged, 0/33 incorrect alarms, 2/19 valid excluded; pixel 5/33, SSIM 17/33, Playwright default 24/24 incorrect alarms.

Still not code: natural cohort data, human labels and agreement, literature review, independent reproduction, manuscript.

## Verification

Executed locally:

```bash
python3 -m unittest discover -s tests -v
(cd analysis && node --test visual_diff_v5.test.mjs capture_contract.test.mjs ssim_compare.test.mjs)
(cd baselines/playwright && node --test run.test.mjs)
AVQ_BROWSER_TESTS=1 python3 -m unittest tests.test_cohort
(cd crawler && node --test fileBase.test.mjs)
git diff --check
python3 -m evl audit --help
```

Results on 23 December 2026: **162 Python tests (1 skipped: the real-browser cohort test, which passed separately with `AVQ_BROWSER_TESTS=1`), 11 analysis tests, 4 crawler tests and 2 Playwright-adapter tests passed.** Python tests include the historical pilot-number checks, Node-backend-to-Python interoperability and the cross-language differential test. The differential test was confirmed to fail when the JavaScript normalizer was deliberately altered (escape handling, then query-sort order). A manual end-to-end run also crawled a local static site twice with the real crawler in headless Chrome 127, ran v5 and passed `python -m evl audit --require-capture-evidence --require-complete`. That run is a smoke test on a trivial static site, not evidence about real applications. Hosted CI has been configured but was not executed remotely during this work.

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
| 3: benchmark and annotations | Synthetic part done; cohort harness done; natural data and human labels pending | Choose applications and versions, run `cohort/`, recruit reviewers |
| 4: comparative experiments | Executed on the synthetic benchmark (Chrome; Firefox subset) | Repeat on the natural cohort with a frozen plan |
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
