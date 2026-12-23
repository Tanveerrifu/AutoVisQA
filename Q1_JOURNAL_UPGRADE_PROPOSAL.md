# AutoVisQA: journal readiness review and upgrade proposal

Review date: 23 December 2026. This assessment covers the repository, available pilot tables, implementation, and tests. The camera-ready manuscript referenced at `results/paper-iccit2026/1526.pdf` is absent, so this is not a manuscript-level review. Conference acceptance is reported by the README and was not independently verified.

## Recommendation

Develop AutoVisQA into an empirical study of **evidence validity in visual regression testing**, supported by a validator that distinguishes confirmed inconsistencies, suspected capture failures, and incomplete verification. The repository is a credible pilot and reusable prototype; the evidence currently available does not yet establish the generality or comparative benefit expected of a strong journal article.

Suggested title: **Beyond Screenshot Differences: Validating Evidence in Visual Regression Testing**.

Central research claim to investigate: explicit evidence validation reduces incorrect visual-test decisions across independent tools and applications while preserving detection of genuine regressions at acceptable cost. This is a hypothesis, not an established result.

The main contribution should be a general evidence model, an independently labelled benchmark, and demonstrated downstream benefit. Additional dashboards, AI summaries, or a larger collection of screenshots alone would not resolve the current research gaps.

## What is already strong

- The work isolates a concrete failure mode: a numerical screenshot difference can be computed from unsuitable or misattributed inputs.
- The archive contains inspectable captures and manifests, and the project preserves the legacy implementation alongside improved tooling.
- The pilot aggregation reproduces 35/260 collision-affected manifest entries, 9/81 pairs excluded by pre-arithmetic gates, and 3/72 impossible records among pairs reaching the arithmetic gate.
- v5 uses explicit sessions, URL-based matching, and input-file digests. These support reproducible provenance checks.
- There are runnable Python and Node tests and a CI workflow.

The three rates have different denominators and should remain separate. The 9/81 figure is a classification by the current gates, not by itself an independent estimate of all invalid evidence. The README also reports 5/17 detection of misattributed records; that is approximately 29% sensitivity within that particular set, not broad detection coverage. Five confirmed alerts do not establish a population false-positive rate of zero.

## Findings requiring attention before new experiments

| Priority | Repository evidence | Implication | Proposed upgrade |
|---|---|---|---|
| P0 | `evl/core.py:153,179`: pairs begin as `VALID`; missing records and metadata-only mode return that verdict | Unperformed checks can look like complete validation | Separate evidence status from checks completed; use `CONSISTENT_UNDER_CHECKS`, `INCONSISTENT`, `SUSPECT`, and `UNVERIFIED` |
| P0 | `evl/core.py:188`: reported counts are cast to integers without validating their range or original type | A negative count passes; fractional counts can be truncated | Validate schema, integer type, nonnegativity, comparison area, dimensions, and percentage consistency |
| P0 | `evl/core.py:103,114` and `load_records`: error entries are discarded and duplicate identities overwrite entries | Failures and ambiguity can disappear from the denominator | Preserve all attempts, reject ambiguous identities, and reconcile requested pages, captures, pairs, and records |
| P0 | `evl/core.py:166–177`: two of height, compressed size, small-file, and timing signals imply invalidity | Legitimate redesigns can trigger the same signals; valid simple pages compress well | Treat these as suspicion signals; validate against independently established labels and report false exclusion of real regressions |
| P0 | Raw recount converts to RGB; v5 operates on PNG image data and crops to the common region | The arithmetic rule needs explicit input-representation and comparison-domain assumptions | Define a versioned comparison contract for dimensions, channels, alpha handling, crop, masks, preprocessing, and counting semantics |
| P0 | Width is read but not included in the geometry signals; cropping discards non-overlapping content | Width changes or missing page regions may escape the gate | Record overlap coverage and geometry incompatibility explicitly; never treat a cropped comparison as full-page verification |
| P1 | Crawler collects `finalUrl`, `readyState`, viewport, dimensions, and digest, but `Capture` does not retain most of them | Collected evidence does not contribute to validation | Check capture metadata and manifest-to-file consistency; record environment and expected application state |
| P1 | Normalization drops fragments and selected query parameters, with separate Python and JavaScript implementations | Hash-routed applications and stateful URLs can be conflated | Introduce application-specific identity policies, preserve originals, and use shared cross-language conformance fixtures |
| P1 | Crawler samples readiness after screenshot/PDF generation; `timeTaken` includes more than navigation | Readiness and timing may not describe the image capture instant | Sample readiness around capture and split navigation, stabilization, screenshot, PDF, and total timings |
| P1 | `results/evl_final_analysis.py` combines stored CSV measurements and compares percentages | Passing the paper-number test does not independently regenerate every measurement from images | Build a raw-artifact-to-table pipeline with integer counts, exact denominators, and provenance for every derived row |
| P1 | `evl/cli.py` fails only for `INVALID` | Missing pairs, empty runs, and incomplete verification need an explicit CI policy | Add configurable completeness requirements and distinguish validation failure from execution failure |

Small temporary-fixture probes confirmed that identical white captures without records, a record with `diffPixels=-1`, and a width-mismatched pair without records currently return `VALID`. A white page or a dimension change is not automatically an error; these probes demonstrate the limits of the verdict, not the correctness of an alternative blanket rejection rule.

The arithmetic check should remain a one-sided consistency check. It cannot prove that an image depicts the intended application state. Its upper-bound interpretation applies only when a backend counts a subset of unequal pixels over the same representation and domain. Perceptual scores, region counts, or differently transformed images require their own contracts. Matching file digests establishes file correspondence, not semantic correctness of a capture or correctness of the reported count.

## Proposed journal contributions

1. **An evidence contract and explicit verification states.** Specify page/state identity, capture environment, input provenance, comparison domain, and backend semantics. Separate deterministic contradictions from heuristic warnings and unavailable evidence. State assumptions and non-guarantees.
2. **A benchmark of capture and record failures with independent labels.** Include natural failures, controlled fault injection, valid unchanged states, benign dynamics, and genuine visual regressions. Publish the annotation protocol and provenance of each case.
3. **An evaluation across independent tools and applications.** Establish whether problems extend beyond the original AutoVisQA defects and whether the validator adds value beyond ordinary stabilization and provenance checks.
4. **A study of decision quality and cost.** Measure incorrect passes, incorrect alarms, genuine regression retention, unresolved cases, and recapture overhead. Detection of invalid evidence alone is insufficient if filtering hides defects.

Provenance checks and stable capture policies are established engineering techniques. Their integration is useful, but research novelty must come from the evidence model, independently observed failure characteristics, and measured benefit. A structured literature review is needed before claiming novelty or priority.

## Experimental protocol

Use the existing five-site archive as a historical pilot, not as a development set that is later presented as an independent test set.

An initial planning target is 20–30 independently maintained applications from several categories: documentation, commerce, dashboards, content sites, forms, and interactive single-page applications. Include stateful flows and hash routes. Start with 10–20 specified states per application, repeat unchanged captures across multiple sessions, and use Chromium and Firefox where the tools support them. Compare each browser against its own baseline; cross-browser rendering differences are a separate condition. These are planning ranges, not journal requirements or a substitute for sample-size justification.

Use two complementary datasets:

- A **natural-failure cohort**, sampled according to documented inclusion rules and observed without deliberately introducing failures. Use this cohort for prevalence estimates.
- A **controlled cohort**, based on reproducible application versions, containing delayed rendering, failed assets, truncated captures, wrong page/state/session attachment, overwritten artifacts, missing records, and incompatible comparison settings. Include normal content updates and deliberate CSS/layout defects as controls. Use this cohort for sensitivity and mechanism analysis; its injected prevalence must not be represented as a real-world rate.

Every injected case must be checked for actual manifestation. Two reviewers should label evidence validity and application regression separately, blind to EVL predictions where feasible. Use source changes, browser traces, capture metadata, and repeat runs rather than the detector's own rules as ground truth. Record disagreement, adjudication, and unresolved cases; report inter-rater agreement with uncertainty.

Split by application or project before tuning. Keep related forks, templates, and repeated captures within the same partition. Choose thresholds on development data and freeze them before testing. Add a held-out failure family experiment if claiming generalization to unseen failures.

| Research question | Comparison or design | Primary outputs |
|---|---|---|
| RQ1: How frequently does invalid evidence occur, and why? | Natural cohort across applications and tools | Rates by failure class, tool and application; explicit denominators; cluster-aware uncertainty |
| RQ2: How accurately does EVL identify invalid or uncertain evidence? | Frozen configuration on held-out projects | Precision, recall, false-positive rate, confusion tables, and verification coverage; natural and injected cases separately |
| RQ3: Does EVL improve visual-test decisions? | Same cases with and without EVL | Incorrect passes and alarms, retained true-regression recall, abstention rate, and end-to-end outcomes after recapture |
| RQ4: Which checks contribute? | Provenance-only, metadata-only, arithmetic-only, and full-system ablations | Incremental detections, missed failures, false exclusions, cost, and overlap of findings |
| RQ5: What does deployment cost? | Repeated runs at fixed environments and image sizes | Median/p95 validation latency, memory, storage, full-pipeline overhead, retries and unresolved outcomes |

Required comparators should include the legacy pipeline, corrected v5 alone, v5 plus provenance checks, and full EVL. Add a mature independent screenshot workflow such as Playwright with its documented stabilization, plus another independent harness if feasible. Test downstream pixelmatch and a structurally different visual comparator such as SSIM, while applying arithmetic constraints only where semantically supported. Give all methods comparable capture budgets or report additional capture cost explicitly.

Playwright already waits for consecutive matching screenshots in its documented snapshot workflow and describes environment-sensitive rendering. Therefore, stabilization must be an explicit baseline, not presented as new by itself. [Playwright visual comparisons](https://playwright.dev/docs/test-snapshots).

For operational impact, report a decision table over evidence validity and true application outcome. Invalid evidence should lead to an explicit unresolved state or bounded recapture, not silently disappear from reported accuracy. Preserve the first failed attempt, limit retries, and show whether persistent regressions are hidden by repeated capture.

## Statistical and reporting requirements

- Declare primary outcomes, the application sampling frame, exclusion rules, and the minimum effect worth detecting before the final experiment.
- Base sample size on desired uncertainty and application-level clustering. Thousands of screenshot pairs from a handful of sites are not thousands of independent observations.
- Report per-application and macro-averaged outcomes alongside pooled rates. Use project-level bootstrap or suitable hierarchical analysis; preserve pairing when comparing methods.
- Publish confidence intervals and effect sizes. Handle multiple comparisons explicitly when testing many configurations; avoid selecting the best threshold after examining the test data.
- Keep rates for collection failures, invalid captures, incompatible comparisons, and inconsistent records distinct. Show all stage denominators and reasons for exclusions.
- Treat zero observed false alarms as a sample result. Report its uncertainty and the size of the valid-negative cohort.
- Run sensitivity analyses for metadata thresholds, image dimensions, compression, dynamic content, backend settings, and environment changes.
- Document selection bias, annotation uncertainty, synthetic-fault realism, application dependence, environment drift, and the difference between file identity and semantic state.

## Related-work positioning

The targeted web scan identifies useful anchors, not a complete literature review:

- [VISOR](https://aktemur.github.io/data/jss17.pdf): visual oracle automation using an image-processing pipeline; useful for separating visual-output interpretation from evidence validity.
- [An Empirical Analysis of UI-based Flaky Tests](https://weihang-wang.github.io/papers/UIFlaky-icse21.pdf): a related empirical foundation for UI-test unreliability.
- [An empirical study of web flaky tests, ICST 2025](https://conf.researchr.org/details/icst-2025/icst-2025-papers/9/An-empirical-study-of-web-flaky-tests-Understanding-and-unveiling-DOM-event-interact): examines 123 flaky tests across 49 projects and DOM interaction issues. It reinforces the need to separate capture validity from broader UI synchronization problems.

Create a comparison matrix covering failure assumptions, provenance checks, stabilization, screenshot-oracle semantics, ground truth, datasets, and downstream outcomes. Expand through backward/forward citation searches before asserting that a capability is absent from prior work.

## Journal choice and conference extension

**Information and Software Technology** is the first venue to investigate for a practical method supported by a rigorous empirical evaluation. Its scope explicitly includes testing, verification/validation, and empirical software engineering. Its SCImago page reports Q1 in Software for 2025. [Publisher scope](https://shop.elsevier.com/journals/information-and-software-technology/0950-5849); [SCImago record](https://www.scimagojr.com/journalsearch.php?clean=0&q=18732&tip=sid).

**Empirical Software Engineering** is a strong alternative if the principal contribution becomes the multi-project empirical investigation and explanation of failure mechanisms. SCImago reports Q1 in Software for 2025. [SCImago record](https://www.scimagojr.com/journalsearch.php?clean=0&q=18650&tip=sid).

**Journal of Systems and Software** is another plausible candidate for the framework and deployment evaluation. Its SCImago record covers testing and CI/build automation and reports a 2025 Q1 category. [SCImago record and scope](https://www.scimagojr.com/journalsearch.php?q=19309&tip=sid).

These are SJR-based observations, not verification of a JCR Q1 requirement. Q1 depends on ranking system, category and year. If the institutional requirement is specifically JCR Q1, verify the required category and edition in Clarivate before deciding; no acceptance probability is implied by venue fit.

The README describes an ICCIT 2026 conference paper. Explicitly cite and disclose that predecessor and provide an old-versus-new contribution table. EMSE's policy requires a significant contribution beyond a conference paper and clear disclosure of overlap at the beginning of the submission. There is no basis here for a universal percentage-of-new-content rule. [EMSE submission guidelines](https://link.springer.com/journal/10664/submission-guidelines).

| Existing contribution | Substantive journal extension |
|---|---|
| Five-site pilot and observed pipeline defects | Independently sampled applications, multiple workflows, and longitudinal observations |
| Arithmetic consistency check and metadata gates | Explicit comparison contracts, verification coverage, and validated distinction between contradiction and suspicion |
| Re-execution of selected suspicious records | Independent ground truth including valid controls, natural failures, and reproducible injected faults |
| Pilot timing measurements | Controlled end-to-end cost and decision-quality evaluation |
| Reusable tool and archive | Versioned benchmark, full raw-data regeneration, and independently reproduced artifact |

## Delivery sequence and submission gates

An indicative schedule is 12–16 weeks after scope and resources are fixed; annotation and natural-failure collection may take longer.

1. **Weeks 1–2:** resolve P0 semantics and schema issues; define the evidence contract; recover the manuscript and map prior contributions; complete the related-work search and protocol.
2. **Weeks 3–5:** implement benchmark manifests, failure injection, independent-harness adapters, annotations, and raw-to-table regeneration. Pilot the protocol on a small development cohort.
3. **Weeks 6–9:** collect the frozen evaluation corpus and natural observations; annotate and adjudicate; run baselines and ablations.
4. **Weeks 10–12:** perform statistical analysis, bounded-recapture evaluation, sensitivity analysis, and an independent reproduction attempt.
5. **Weeks 13–16:** write the paper and artifact documentation; complete a claim-to-evidence audit and venue-specific checks.

Suggested implementation deliverables are `schemas/`, `benchmark/`, `experiments/`, and an expanded `tests/` suite covering missing and malformed records, duplicate identity, failed captures, alpha semantics, geometry coverage, hash routes, and Python/JavaScript identity parity. Pin experimental dependencies and browser builds; make reproduction independent of live website changes.

Proceed to submission only when the core claims are supported by held-out evidence, the strongest relevant baseline has been compared fairly, exclusions and unresolved cases are visible, and all primary tables can be reproduced. Negative or mixed findings should change the claims rather than prompt selective reporting.

## Verification performed in this review

- `python3 -m unittest discover -s tests -v`: **8 passed**, including the two pilot-number regression tests.
- `node --test visual_diff_v5.test.mjs` in `analysis/`: **3 passed** (equivalent root invocation also passed).
- `node --test fileBase.test.mjs` in `crawler/`: **2 passed**. A root-directory invocation failed because configuration loading depends on the working directory; the documented invocation passed.
- Three temporary-fixture probes confirmed the verdict limitations described above.
- The pilot-number checks aggregate stored tables/manifests; this review did not rerun every backend attribution or the full ImageMagick recount, independently establish ground truth, or collect new experimental results.
- Source code was not changed. This proposal is the review deliverable.
