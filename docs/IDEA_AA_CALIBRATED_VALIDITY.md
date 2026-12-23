# New idea: A/A-calibrated verification of visual evidence

Status: **prototype with a first negative result.** Nothing here is validated on natural data, and novelty is not claimed (see "Prior work" below).

## Problem

The audit asks whether a record is *consistent*. It cannot tell a benign dynamic (a counter, a clock, a rotating banner, anti-aliasing noise) from an unintended change, so a downstream pixel threshold has to absorb that noise. A global threshold tuned on a few applications transfers poorly, and the synthetic benchmark shows the effect: a threshold selected on the dev applications (5%) misses every cropped `css_layout` regression, because a height change shrinks the compared overlap.

## Idea

Repeat the capture of the *reference* state in the same environment (an **A/A pair**). Any pixel that differs between the two repeats is, by observation, unstable for this page. The union of those pixels, dilated by a small radius, is a **per-state noise mask measured from the system itself**. A reference/current difference is then split into pixels inside the mask (unattributable) and outside it (candidate change). Verification outcome per pair becomes one of:

- `WITHIN_NOISE`: every difference falls inside the measured instability;
- `EXCEEDS_NOISE`: at least `min_pixels` differences fall outside it;
- `INDETERMINATE`: no usable A/A pair, different image sizes, or misaligned A/A captures. Never resolved by guessing.

It composes with the audit: an invalid or unverified pair stays excluded first; the A/A split only refines pairs the audit finds consistent. `evl/noise.py` implements it (`noise_mask`, `assess`); `aa_gated` in `experiments/tables.py` evaluates it.

## Hypotheses and how each could be falsified

| | Hypothesis | Falsified if |
|---|---|---|
| H1 | Per-state A/A masks cut false alarms from benign dynamics compared with the best single global threshold, at equal or better regression recall | on held-out applications the false-alarm rate is not lower, or recall falls, with project-level uncertainty reported |
| H2 | Mask quality depends on the number of repeats `k` and on mask shape (pixel union vs region bounding boxes); a small `k` is enough for most pages | recall/false alarms do not improve between k=2 and k=3..5, or masks keep leaking on natural dynamics |
| H3 | A/A instability is itself evidence: a state whose A/A pair is highly unstable is a poor regression oracle and should be reported as low-verifiability rather than decided | instability does not predict disagreement among repeated captures or human labels of "unchanged" |

## First result (synthetic, design-fixed parameters: radius 2, min_pixels 1, k=2)

The prototype **failed H1 as specified**:

- On the 12 unchanged control pairs, 7 were `EXCEEDS_NOISE`. On the held-out test applications, `aa_gated` produced 15/66 incorrect alarms against 1/66 for the full audit with a frozen pixel threshold (the figures are in `experiments/out/tables.md` after `python -m experiments.tables`).
- Cause, from the unit rows: the visitor counter carries digits (…99 → …100). One A/A pair only exposes the last digit's pixels, so a later capture changes neighbouring digit positions that the mask never saw (59 pixels outside the mask).
- Recall rose from 6/12 to 8/12, entirely from `css_layout` pairs on `/contact.html` where the pixel threshold missed a real 0.2% change; this should not be read as a general benefit given the false alarms.

The parameters were fixed before the run and were **not** adjusted after seeing results, so this row is an honest negative.

## Next experiment (to pre-register before running)

1. Region-level masks: bounding boxes of connected noise components, dilated, instead of the pixel union (targets the carry failure).
2. k ∈ {2, 3, 5} repeats; report recall and false alarms per k and the capture-cost increase (k-1 extra captures per reference state, amortised across later comparisons).
3. Choose radius and `min_pixels` on the dev applications only; freeze; evaluate on held-out applications and, later, the natural cohort.
4. Compare with the strongest baselines: Playwright-style stabilisation with `mask` regions and `maxDiffPixelRatio` ([docs](https://playwright.dev/docs/test-snapshots)), and a per-application tuned global threshold.
5. Test H3 against the independent human labels (`paper/natural_cohort_protocol.md`).

## Prior work (not yet reviewed)

A/A testing is established in online experimentation, and ignoring or masking volatile regions is a documented practice in screenshot-testing tools. A structured literature search must precede any novelty claim. The plausible contribution is narrower: *learning the mask per state from repeated captures and using the residual as an explicit verification state inside an evidence audit*, evaluated against stabilisation and fixed-mask baselines. That remains a hypothesis.

## Limits

A/A noise cannot reveal a deterministic fault that is present in both repeats (a persistently missing stylesheet, a cached wrong page). It measures variation, not correctness, and a regression that coincides with a noisy region is invisible to it.
