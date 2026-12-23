# Full implementation prompt: AutoVisQA journal upgrade

You are working in the AutoVisQA repository. Read `Q1_JOURNAL_UPGRADE_PROPOSAL.md`, the README, applicable repository instructions, and the implementation before editing. Build a reproducible research platform for studying evidence validity in visual regression testing. The intended publication direction is a substantial extension of the ICCIT pilot, with Information and Software Technology or Empirical Software Engineering as candidate journals. Do not claim journal readiness, novelty, acceptance, or empirical improvements without supporting evidence.

## Objective

Investigate whether evidence validation reduces incorrect visual-test decisions across independent applications and tools while preserving genuine regression detection at acceptable cost. Distinguish capture validity, record consistency, and actual application regressions. An internally consistent screenshot record does not prove that the intended application state was captured.

## Working constraints

- Preserve the historical archive, legacy backend, paper calculations, and their reproducible results. Introduce new versioned interfaces instead of silently changing historical semantics.
- Inspect current changes and avoid overwriting user work. Use local deterministic fixtures for development; do not crawl external applications, purchase services, or publish artifacts without task-specific authorization.
- Use standard libraries for file digests. File digests establish correspondence, not application correctness.
- Never invent experimental data, labels, citations, statistical significance, or completed benchmarks. Mark proposed experiments and incomplete milestones explicitly.
- Keep normal metadata variation distinct from confirmed inconsistency. Do not discard failed attempts or ambiguous records to improve metrics.
- Use meaningful regression and interoperability tests. Report exactly what was executed, what passed, and remaining limitations.
- Work sequentially unless parallel agent work is explicitly authorized. Implement concrete milestones rather than placeholder modules.

## Milestone 1: trustworthy validation foundation

Implement an additive `evl audit` command and Python API, preserving the existing `evl validate` and paper scripts as legacy interfaces.

1. Use explicit outcomes: `CONSISTENT_UNDER_CHECKS`, `INCONSISTENT`, `SUSPECT`, `UNVERIFIED`. Each result must show checks completed and skipped, reasons, and comparison coverage. Define outcome precedence. Missing checks must never count as success.
2. Validate record structure and numerical fields: integer nonnegative pixel counts, positive dimensions, exact comparison area, consistent percentage, original image sizes, crop flag, and well-formed provenance. Reject booleans and fractional counts; reject nonfinite values.
3. Preserve all manifest attempts, including capture errors. Detect duplicate page identities, colliding filenames, duplicate records, and orphan records without last-write-wins behavior. Reconcile counts in the report.
4. Specify and emit a versioned comparison contract from the current backend: backend/version, input representation, crop domain, masks/preprocessing, threshold, and antialias setting. Apply an arithmetic upper bound only to a supported contract, on identical domains and representations. Unknown or absent contracts must remain unverified.
5. Compare file digests and declared image metadata against actual inputs. Recognize that matching digests do not prove semantic capture correctness.
6. Report full-image versus overlap coverage. Cropped comparisons must not imply full-page verification.
7. Treat height, size, blank-floor, and timing heuristics as suspicion rather than conclusive invalidity; continue checking deterministic contradictions.
8. Add CLI policies for inconsistent evidence and strict completeness; empty runs, missing pairs/records, unsupported contracts, suspects and unverified cases must block strict mode. Use distinct exit codes for policy failure and execution/input errors.
9. Document migration and limits. Cover malformed records, missing data, failures, ambiguity, transparent PNGs, dimension changes, heuristics, and actual JavaScript-to-Python interoperability in tests.

Acceptance: all existing paper-number tests pass; new regression tests pass; v5-generated records can be audited end to end; missing evidence cannot produce a complete result; no historical artifact is rewritten by the implementation.

## Milestone 2: identity and capture contracts

Design explicit application state identity, including hash routes, meaningful query parameters, authentication role and viewport. Share conformance fixtures between JavaScript and Python. Version identity policies and preserve original URLs. Capture readiness around the screenshot instant, redirects, failed resources, browser/OS/device scale, fonts and timing components. Add bounded stabilization and recapture while retaining initial failures. Compare against established stabilization before making novelty claims.

Acceptance: route/state distinctions are preserved, conflicting policies cannot be silently compared, readiness metadata corresponds to capture time, and retry outcomes retain all attempts.

## Milestone 3: reproducible benchmark

Build runnable local application fixtures and controlled failure injection. Include delayed rendering, missing assets, truncation, wrong page/state/session, overwritten artifacts, missing records, and incompatible settings. Include unchanged pages, benign dynamics and genuine CSS/layout regressions. Verify every injected failure actually manifests. Provide a versioned case manifest, deterministic seeds and provenance. Keep synthetic cases separate from naturally observed failures.

Create an annotation format with independent labels for evidence validity and application regression, reviewer identity, confidence, disagreement and adjudication. Do not auto-label real cases using EVL predictions. Split by application before tuning; keep forks and repeated captures in the same partition.

Acceptance: one command generates the local benchmark and its provenance; another runs the detector and produces machine-readable results. No synthetic prevalence is represented as a real-world rate.

## Milestone 4: experiments and analysis

Implement configurable experiment runners for the legacy workflow, corrected v5, provenance-only, metadata-only, arithmetic-only, full EVL, and an independent Playwright workflow. Add another harness and a structurally different comparator when feasible. Do not apply pixel-count invariants to SSIM scores. Match capture budgets or report differences explicitly.

Provide raw-artifact-to-table regeneration, per-project and pooled metrics, verification coverage, unresolved outcomes, false exclusions, retained regression recall, and median/p95 end-to-end cost. Preserve paired comparisons. Support project-level bootstrap uncertainty and record seeds. Keep natural and injected cohorts separate. Freeze thresholds before held-out evaluation.

Acceptance: every result is traceable to inputs and configuration; all denominators reconcile; abstentions and collection failures remain visible; statistical scripts are validated against small known examples.

## Milestone 5: research and submission artifact

Complete a sourced related-work matrix and claim-to-evidence map. Prepare a conference-to-journal contribution table, research questions, methods, threats to validity and reproducibility instructions. Verify venue scope, conference extension rules, and required ranking system/year at submission time. Do not treat SJR Q1 as equivalent to JCR Q1.

Plan a natural cohort across diverse independently maintained applications, repeated sessions and multiple supported browsers. Treat the suggested 20–30 applications as a starting estimate; justify the final sample by clustering and desired precision. Obtain independent labels and an independent reproduction attempt before broad claims.

## Output and handoff

Maintain a short implementation status file listing completed, in-progress and pending milestones, exact reproduction commands, known compatibility constraints and test results. At each milestone report changed behavior, meaningful validation, and unresolved risks. Start by completing Milestone 1; subsequent empirical milestones require actual collected and independently labelled evidence, not fabricated completion claims.
