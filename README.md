# AutoVisQA

**Evidence validation for automated visual regression testing.**

AutoVisQA is a screenshot-based visual regression harness (Puppeteer crawler + pixel-diff back-ends)
together with the capture archive and analysis scripts behind the paper:

> T. Hasan, **"When Screenshot Diffing Lies: Detecting Invalid Evidence in Automated Visual
> Regression Testing,"** in *Proc. 29th International Conference on Computer and Information
> Technology (IEEE ICCIT 2026)*. Accepted for oral presentation.

For an overview of the additions on the `new-features` branch, see
[New Features](NEW_FEATURES_README.md).

---

## Why this exists

A visual regression pipeline captures a page, captures it again later, diffs the two screenshots
and thresholds the changed-pixel count. The diff always returns a number, even when its inputs are
meaningless: a blank pre-render capture, two different pages paired by a colliding filename, or a
stored record computed on the wrong pair of screenshots.

This project treats **evidence validity** as a separate stage that runs *before* any threshold
decision. Its key check is a simple arithmetic invariant:

```
D_reported <= D_raw
```

A diff tool may report *fewer* changed pixels than actually differ (tolerances, masking), but it can
never report *more*. Any record that does is impossible, with no ground-truth label needed.

## What it does and how it works

AutoVisQA answers two questions for every page. The usual tool answers only the second:

1. **Is this comparison trustworthy evidence?** Were the right two screenshots compared, of the same
   page in the same state, captured when the page was ready, in the same environment, and is the
   stored diff record possible for those images?
2. **Only if so: did the page change?** This is the pixel diff, then a threshold.

### The pipeline

```
 reference run                current run
 ─────────────                ───────────
 crawler  ──► session A       crawler  ──► session B        screenshots + summary.json manifest
   │  records per page: URL identity, state label, readiness, browser environment,
   │  every attempt (failed, recaptured, repeated) kept with its role
   ▼
 diff back-end (v5)  ──► comparison records             changed pixels, %, geometry, contract
   ▼
 evidence audit (evl audit)                             checks before any threshold
   ▼
 per page: CONSISTENT_UNDER_CHECKS | SUSPECT | INCONSISTENT | UNVERIFIED
   ▼
 only CONSISTENT pages go to the threshold ──► PASS / ALARM
 every other page is withheld with its reasons (abstain), never counted as a pass
```

### Step by step

| Step | Component | What happens |
|---|---|---|
| 1. Capture | `crawler/index.js` (Puppeteer; Chrome or Firefox) | Opens each page (by following links, or from a declared `URLS_FILE` list) and saves a full-page screenshot. For every page it records a versioned **route identity** (`url-v2`), a declared **state label** and a `stateId` hash. It also records **readiness evidence** measured just before the shot (document state, HTTP status, pending requests, network and DOM quiet time, fonts, images, height stability) and the **environment** (browser version, platform, scale factor, viewport, locale, time zone). |
| 1a. Recapture (optional) | `RECAPTURE=n` | If the readiness evidence says the page was not ready, it waits and captures again, up to *n* times. Earlier attempts stay in the manifest as `superseded`, so nothing is hidden. |
| 1b. A/A repeats (optional) | `REPEAT=k` | Captures the same unchanged page *k* times. The differences between them show what the page changes by itself (counters, animations). |
| 2. Compare | `analysis/visual_diff_v5.js` (pixelmatch) | Pairs pages of the two sessions by identity, refuses ambiguous pairs, and writes one record per page with the backend version and options (the comparison contract). Optional extra comparators are `analysis/ssim_compare.js` and the Playwright baseline in `baselines/playwright/`. |
| 3. Audit | `python -m evl audit` (`evl/audit.py`) | Runs explicit checks and reports which ones ran. **Structure:** missing, duplicate and orphan pages and records. **Provenance:** the file digests and sessions in each record match the manifest. **Arithmetic:** reported changed pixels ≤ actual differing pixels, recomputed from the images. **Coverage:** whether the whole image was compared or only a cropped overlap. **Capture** (with `--require-capture-evidence`): identity reproduces, the page was ready, and the environments match. |
| 4. Decide | Policy flags or the GitHub action | `--require-complete` fails the run unless every page is consistent under checks, and `--fail-on-inconsistent` blocks only proven contradictions. Exit codes are 0 (policy passed), 1 (policy failed) and 2 (input error). |

What the four outcomes mean:

* **CONSISTENT_UNDER_CHECKS**: every applicable check ran and passed. This does not prove that the
  page is correct; it means no check found the evidence untrustworthy.
* **INCONSISTENT**: a check proved a contradiction, for example an impossible pixel count or a
  digest that does not match the file.
* **SUSPECT**: signals of a bad capture, for example a page that was not ready, an environment
  mismatch or an unexpected final URL.
* **UNVERIFIED**: a check could not run (missing evidence, cropped comparison). A skipped check is
  never treated as success.

Precedence: INCONSISTENT > SUSPECT > UNVERIFIED > CONSISTENT.

### Supporting tools

| Tool | What it is for |
|---|---|
| `python -m evl noise --session S --out D` | Builds noise masks from A/A repeats and a self-contained HTML page where people label the cause of each unstable region |
| `python -m benchmark.build` | Seeded local test applications with 13 injected mechanisms (regressions, unready captures, wrong page or state, corrupted records). Every injection is verified from the images, independently of the audit |
| `python -m experiments.run` / `experiments.tables` / `experiments.freeze` | Runs every method (pixel, legacy, SSIM, Playwright, 6 ablations, full audit, A/A) on the benchmark. Settings are selected on dev applications, frozen, then evaluated once on held-out applications. Every table is regenerated from raw rows |
| `python -m cohort.run` / `cohort.compare` | Collects real applications: checks out git versions, starts each one, captures in several browsers and sessions, pairs them, and writes blank sheets for human labelling ([docs/COHORT.md](docs/COHORT.md)) |
| `bash scripts/reproduce.sh` | One command: tests, benchmark, all methods, dev selection, freeze, held-out tables |
| `.github/actions/evl-audit` | CI step that audits two sessions, writes a Markdown summary to the job page, and fails by policy |
| `.github/workflows/visual-check.yml` | Run the whole process on GitHub from just a URL (Actions tab, Run workflow) |

A minimal end-to-end run:

```bash
# 1. capture twice (before and after a change), with readiness-triggered recapture
(cd crawler && START_URL=http://localhost:3000 RUN_LABEL=mysite RECAPTURE=2 node index.js)
#    ... deploy the change ... then run the same command again
# 2. compare the two sessions
(cd analysis && node visual_diff_v5.js --ref "mysite-<date1>" --cur "mysite-<date2>" --out mysite)
# 3. audit, then decide
python3 -m evl audit --ref "results/mysite-<date1>" --cur "results/mysite-<date2>" \
  --records results/visual_diffs_v5/mysite/visual_diff_summary.json \
  --require-capture-evidence --require-complete --out audit.json --markdown audit.md
```

## Complete guide

This section holds the same material as the PDF
[docs/AutoVisQA_Features_and_Workflow.pdf](docs/AutoVisQA_Features_and_Workflow.pdf), which is
regenerated by `python3 scripts/make_features_pdf.py` (needs `pip install reportlab`). Every benchmark
result below is **synthetic**: it shows mechanisms, not real-world rates. The work is **not**
submission-ready for a journal.

### Features

**Milestone 1, validation foundation**

* `evl/audit.py` and `python -m evl audit`, an additive API and CLI. The legacy `validate` command and
  the paper's numbers are unchanged.
* Explicit outcomes with the status of each check, and coverage reported as full image or overlap
  only. A cropped comparison never counts as full-page verification.
* Strict record schema: counts must be nonnegative integers, sizes positive, the area exact, the
  percentage consistent, plus a crop flag and SHA-256 format. Booleans, fractions, nonfinite values
  and duplicate JSON keys are rejected.
* Nothing is dropped: capture errors, duplicate identities, filename collisions, and duplicate or
  orphan records are all reported.
* v5 emits a comparison contract. The arithmetic upper bound (a reported count cannot exceed the
  unequal RGBA pixels) applies only to the supported pixelmatch 5.3.0 contract.
* Digests and metadata are computed from the same bytes that the image checks decode.
* CI policies `--fail-on-inconsistent` and `--require-complete`, and a cross-language CI job.

**Milestone 2, application identity and capture contracts**

* Versioned route identity: `url-v2`, and `url-v2-hash` for hash-routed apps. Scheme and host are
  lowercased, default ports removed, dot segments resolved, escapes normalized, tracking parameters
  dropped and the query sorted. The result is idempotent, and unsupported input raises an error
  instead of getting a guessed identity.
* State identity: `stateId = sha256(policy, route, label)`. The label is an operator declaration
  (for example `auth=anon`); it is not observed.
* Readiness evidence (`readiness-v1`) measured just before the shot: ready state, HTTP status,
  in-flight requests, network and DOM quiet time, fonts, images, and page height before and after.
* Environment evidence: browser and major version, platform, scale factor, viewport, locale, time
  zone and headless mode.
* One fixture file shared by JavaScript and Python, plus a generated differential test of about
  1,500 URLs. The test was confirmed to fail when the JavaScript normalizer was deliberately broken.
* Opt-in through `--require-capture-evidence`. Old archives audit as before; with the flag they are
  reported as unverified, not failed.

**Milestones 3 to 5, benchmark, experiments and paper preparation**

* Synthetic benchmark (`benchmark/`) with 13 mechanisms. Every injected failure is checked to have
  really occurred, independently of the audit code.
* Annotation format: two independent reviewers, confidence, adjudication and Cohen's kappa. Entries
  derived from detector output are rejected.
* Statistics: Wilson intervals, kappa, macro-average and a seeded project-level bootstrap, each
  validated on hand-computable examples.
* `paper/`: research plan, threats to validity, claim-to-evidence map, natural-cohort protocol and a
  readiness checklist.

**Q1-plan coding items (December 2026)**

* Attempt roles `primary`, `superseded` and `repeat`. v5, SSIM, the legacy validator and the audit
  pair only primaries; the audit lists every other attempt per pair.
* Bounded recapture (`RECAPTURE`, `RECAPTURE_WAIT`). It re-shoots only while the recorded readiness
  says the page is not ready, never because of image content.
* A/A repeats (`REPEAT`), pixel and region noise masks, and `python -m evl noise`, which builds an
  HTML page for labelling the cause of each unstable region.
* Firefox through WebDriver BiDi, verified after launch (a silent fallback to Chrome was found and
  fixed).
* Executed baselines: SSIM, Playwright `toHaveScreenshot` (default and tuned), and the legacy
  pipeline run unchanged.
* Six ablation detectors, each executed separately (`experiments/detectors.py`).
* Dev, freeze, test protocol (`experiments.freeze`). The test stage refuses to run without a
  matching freeze.
* Sensitivity tables (pixel threshold, readiness quiet limit, A/A mode, repeats and radius) and
  per-stage cost.
* Natural-cohort harness (`cohort/`) over git versions, browsers and sessions, with blank label
  sheets ([docs/COHORT.md](docs/COHORT.md)).
* Replication package (`scripts/reproduce.sh`, `Dockerfile`, `CITATION.cff`), a CI workflow for every
  suite, and the `evl-audit` GitHub action.

### The capture contract

| Part | What is recorded or checked | If absent or wrong |
|---|---|---|
| Route identity | `url-v2` or `url-v2-hash`; original URL kept; the normalized URL must reproduce from the URL | absent: unverified; not reproducible: inconsistent |
| State identity | declared label and `stateId`; both sessions and the comparison record must agree | label or ID mismatch: inconsistent |
| Redirects | final URL, redirected flag | flag contradicts URL: inconsistent; sessions end on different URLs: suspect |
| Readiness | not ready if loading, non-2xx status, pending requests, network or DOM quiet under 500 ms, fonts loading, images incomplete, or height changed | missing: unverified; malformed: inconsistent; not ready: suspect |
| Environment | browser and major version, platform, scale factor, viewport, locale, time zone, headless | missing: unverified; malformed: inconsistent; mismatch: suspect |
| Attempt role | `primary` (default), `superseded` (recapture), `repeat` (A/A) | unknown role: input error; only non-primary attempts: missing pair |

The 500 ms limits are defaults. On the synthetic apps, 1000 ms catches timer-driven rendering without
flagging valid pages, and 2000 ms flags every page; calibration on real applications is still open.
Installed fonts are not recorded, so identical environment fields do not guarantee identical
rendering.

### Synthetic benchmark and results

A seeded generator builds small local applications: three pages each, with their own palette and
copy, and a visitor counter that changes on every request, so benign dynamic content exists
everywhere. Four applications give 52 cases (13 mechanisms each). Two applications form the
development partition and two the held-out test partition. Ground truth is known by construction.
References are captured with 5 A/A repeats, and capture-level cases are also captured with bounded
recapture (2 attempts, 1.5 s wait).

| Mechanism | What happens | Truth |
|---|---|---|
| unchanged | repeat capture of the base app (control) | valid, no regression |
| css_style / css_layout | genuine style change; layout change that alters page height | valid, regression |
| delayed_fetch / delayed_timer | content arrives late, via a request or via a timer only | invalid |
| missing_asset | stylesheet and logo return 404 | invalid |
| other_state | logged-in view captured under an anonymous label | invalid |
| wrong_page / redirect_login | a URL serves another page, or redirects to login | invalid (that page) |
| viewport | captured at a different viewport than the reference | invalid |
| truncation / overwritten / missing_record | cut screenshot; file replaced after hashing; record deleted | invalid (that page) |

Results on the held-out partition: Chrome, 78 page pairs, settings frozen from the development
partition (pixel 5%, SSIM 0.9, Playwright tuned 50 pixels, A/A pixel k=2 r=8):

| Method | Invalid flagged | False exclusions | Incorrect alarms | Regression recall | Abstained |
|---|---|---|---|---|---|
| pixel only / legacy pipeline | 0/40 | 0/38 | 10/66 | 6/12 | 0/78 |
| SSIM only | 0/40 | 0/38 | 29/66 | 8/12 | 0/78 |
| Playwright default* | 0/34 | 0/26 | 48/48 | 12/12 | 0/60 |
| Playwright tuned* | 0/34 | 0/26 | 34/48 | 12/12 | 0/60 |
| capture checks only | 20/40 | 0/38 | 4/66 | 6/12 | 20/78 |
| full EVL audit | 35/40 | 4/38 | 1/66 | 6/12 | 39/78 |
| A/A pre-specified (k=2, r=2) | 35/40 | 4/38 | 31/66 | 8/12 | 39/78 |
| A/A selected on dev (r=8) | 35/40 | 4/38 | 5/66 | 8/12 | 39/78 |

\* Playwright runs on capture-level cases only (60 units). Baselines never exclude evidence, so they
cannot flag invalid inputs.

* The audit removes nearly all false alarms in this design, at a cost: it abstains on half the
  units, including every genuine regression that changes page height (4 valid `css_layout` pages
  excluded as partial comparisons).
* It catches timer-driven rendering, a wrongly declared state and a wrongly served page only when
  page height differs. Where heights match it reports them consistent, so 35/40 is an upper bound
  for this design.
* Bounded recapture reduced invalid evidence among capture-level units from 34 to 28 of 60, with 24
  superseded attempts kept.
* Firefox (2 applications, descriptive only) shows the same pattern. Full audit: 19/20 invalid
  flagged, 0/33 incorrect alarms. Incorrect alarms for the baselines: pixel 5/33, SSIM 17/33,
  Playwright default 24/24.
* Cost per page on a local machine: capture 1.6 s median (including browser start), v5 0.041 s,
  SSIM 0.118 s, legacy 0.080 s, Playwright run 0.85 s, audit 0.011 s.
* The applications differ only cosmetically, so dev and test are not as independent as real
  applications would be. The numbers demonstrate the protocol, not generalization.

Full tables, sensitivity and cost: `experiments/out/tables_test.md` after a run.

### New idea: A/A-calibrated verification

Capture the reference state several times in the same environment. Pixels that differ between the
repeats are unstable by observation. Their union, dilated by a radius, is a per-page noise mask; in
region mode each merged component is replaced by its bounding box. A reference/current difference is
then split into pixels inside the mask (unattributable) and outside it (candidate change), giving
`WITHIN_NOISE`, `EXCEEDS_NOISE` or `INDETERMINATE`.

**The result so far is negative.** The pre-specified setting (pixel mode, k=2, radius 2) raised 31/66
incorrect alarms, against 10/66 for a tuned global threshold. More repeats help (k=5: 18), and only
radius 8 removes the failure (5/66). Region mode changed none of 1,872 decisions: the repeats change
only the last counter digit, while a real capture carries into the neighbouring digit, and no box
around the observed digit covers that. The next candidate is masks attributed to a DOM element's box
at capture time. Novelty is not claimed before a literature review. Details:
[docs/IDEA_AA_CALIBRATED_VALIDITY.md](docs/IDEA_AA_CALIBRATED_VALIDITY.md).

### How to run

**Install** (Node 18+, Python 3.10+):

```bash
(cd analysis && npm install)
(cd crawler && npm install)                                   # Puppeteer Chrome
(cd crawler && npx puppeteer browsers install firefox@stable) # only for BROWSER=firefox
(cd baselines/playwright && npm install && npx playwright install chromium firefox)   # baseline only
pip install -r requirements.txt
```

**Crawler options** (environment variables):

| Variable | Meaning | Default |
|---|---|---|
| `START_URL` | where crawling starts | `config.json` |
| `RUN_LABEL` | session name prefix: `results/<label>-<date>` | none |
| `URLS_FILE` | JSON list of URLs or `{url, stateLabel}`; no link following | off |
| `STATE_LABEL` / `IDENTITY_POLICY` | declared state label; `url-v2` or `url-v2-hash` | `default` / `url-v2` |
| `RECAPTURE` / `RECAPTURE_WAIT` | maximum re-shots while not ready; wait in ms | 0 / 2000 |
| `REPEAT` | A/A captures per page (1..20) | 1 |
| `BROWSER` | `chrome` or `firefox` | `chrome` |
| `OUTPUT_DIR` | where sessions are written | `../results` |
| `WAIT_TIME`, `MAX_DEPTH`, `SCREENSHOT_LIMIT` | settle wait in ms, link depth, page cap | 30000, 3, 20 |

**From just a URL (GitHub Actions)**

In the repository's **Actions** tab, choose **Visual check**, then **Run workflow**, paste the URL and
run it. Only check sites you are allowed to test. The workflow
([.github/workflows/visual-check.yml](.github/workflows/visual-check.yml)) runs everything:

1. Installs Node, Python and the browser.
2. **Baseline:** on the first run for a URL and browser, it captures a baseline with 3 A/A repeats and
   keeps it in the Actions cache. Later runs reuse that baseline; tick *new_baseline* after an
   intended change.
3. **Current capture:** captures the site again, with bounded recapture while pages are not ready.
4. **Compare:** pixel diff (v5) and SSIM.
5. **Audit:** evidence audit with capture evidence required.
6. **Noise review:** builds the noise-review page from the A/A repeats.
7. **Report:** writes a per-page table (evidence state, reasons, changed %, SSIM) to the job summary,
   and uploads everything as an artifact (`out/summary.md`, `run.json`, `audit.json`, diffs, SSIM,
   both sessions, `noise_review/index.html`, the baseline).
8. **Fail or pass** by the chosen policy.

On the first run the baseline is only minutes old, so that run is an A/A check: it shows the site's
own instability, not regressions.

| Input | Meaning | Default |
|---|---|---|
| `url` | site to check | required |
| `max_pages` / `max_depth` | pages to capture; link depth from the URL (0 = only this page) | 10 / 1 |
| `browser` | `chrome` or `firefox` | `chrome` |
| `new_baseline` | capture a fresh baseline | off |
| `policy` | `fail-on-inconsistent`, `require-complete` or `none` | `fail-on-inconsistent` |

Cached baselines are deleted by GitHub after 7 days without use. The artifact keeps a copy for 30
days.

The same steps run locally with `bash scripts/visual_check.sh <url>`. Its settings are environment
variables: `MAX_PAGES`, `MAX_DEPTH`, `BROWSER`, `WAIT_MS`, `REPEAT`, `RECAPTURE`, `NEW_BASELINE`,
`POLICY`, and `AVQ_WORK` (default `avq-work/`).

**Everyday use: capture, compare, audit**

```bash
(cd crawler && START_URL=http://localhost:3000 RUN_LABEL=mysite RECAPTURE=2 node index.js)
#   ... deploy the change, then run the same command again ...
(cd analysis && node visual_diff_v5.js --ref "mysite-<date1>" --cur "mysite-<date2>" --out mysite)
(cd analysis && node ssim_compare.js --results ../results \
   --ref "mysite-<date1>" --cur "mysite-<date2>" --out mysite)        # optional SSIM
python3 -m evl audit --ref "results/mysite-<date1>" --cur "results/mysite-<date2>" \
  --records results/visual_diffs_v5/mysite/visual_diff_summary.json \
  --require-capture-evidence --require-complete --out audit.json --markdown audit.md
python3 -m evl noise --session "results/mysite-<date1>" --out noise_review   # needs REPEAT>=2
```

**Synthetic benchmark and all tables**

```bash
python3 -m benchmark.build --apps 4 --force          # ~25 min, real browsers
python3 -m experiments.run                           # -> experiments/out/units.json
python3 -m experiments.tables --stage dev            # select settings on dev apps
python3 -m experiments.freeze                        # -> freeze.json
python3 -m experiments.tables --stage test           # -> experiments/out/tables_test.md
python3 -m benchmark.build --apps 2 --browser firefox --out benchmark/out_firefox --force
bash scripts/reproduce.sh repro                      # everything above plus tests, one command
docker build -t autovisqa . && docker run --rm -v "$PWD/repro:/avq/repro" autovisqa
```

**Natural cohort** (only applications you are authorised to test; see [docs/COHORT.md](docs/COHORT.md)):

```bash
python3 -m cohort.run --spec apps/<app>.json --out cohort_out/<app>
python3 -m cohort.compare --cohort cohort_out/<app>
```

**Tests and CI**

```bash
python3 -m unittest discover -s tests
AVQ_BROWSER_TESTS=1 python3 -m unittest tests.test_cohort        # real Chrome + Firefox
(cd analysis && node --test visual_diff_v5.test.mjs capture_contract.test.mjs ssim_compare.test.mjs)
(cd crawler && node --test fileBase.test.mjs)
(cd baselines/playwright && node --test run.test.mjs)
```

In a GitHub workflow:

```yaml
- uses: ./.github/actions/evl-audit
  with:
    ref: results/<reference session>
    cur: results/<current session>
    records: results/visual_diffs_v5/<label>/visual_diff_summary.json
    policy: require-complete        # or fail-on-inconsistent, none
```

### Verification and current limits

Executed locally on 23 December 2026:

* 162 Python tests passed. One test is skipped by default (the real-browser cohort test); it passed
  separately.
* 11 analysis, 4 crawler and 2 Playwright-adapter tests passed.
* The 52-case Chrome benchmark and a 26-case Firefox benchmark were built with real browsers and run
  through every method.
* The audit action was run locally under three policies.

Not done:

* The Docker image has not been built, and hosted CI has not run.
* A natural-failure cohort across independent applications, independent human labels, held-out
  evaluation on real applications, a literature review, an independent reproduction and the
  manuscript.
* State labels are declared, not observed. Readiness thresholds are not calibrated on real
  applications. IDNA edge cases and IPv6 hosts are unsupported as identities.
* Archives should not change during an audit (there is no filesystem lock). Existing records without
  the contract need regeneration, not relabelling.

See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) and
[paper/SUBMISSION_READINESS.md](paper/SUBMISSION_READINESS.md) for the authoritative status.

## Main findings (pilot, 5 documentation sites, 81 matched capture pairs)

| Measure | Result | 95% CI |
|---|---|---|
| Manifest entries colliding on filename within a session (CAR) | 35 / 260 = **13.5%** | 9.8–18.1% |
| Matched pairs that are invalid evidence (IPR) | 9 / 81 = **11.1%** | 6.0–19.8% |
| Records reaching the arithmetic gate that are impossible (IRR) | 3 / 72 = **4.2%** | 1.4–11.5% |

* Re-executing the diff back-end reproduced every impossible record exactly. All of them were real
  pipeline defects: records computed on a different session pair, or on a different page after a
  filename collision inside the diff tool. **No false alarms (5/5).**
* The invariant is one-sided: it caught 5 of the 17 records attached to the wrong pair.
* Metadata-only checks cost 2.6 ms/pair; pixel-level checks cost 232 ms/pair. They catch
  disjoint failures, so you need both.

## Repository layout

| Path | Contents |
|---|---|
| `crawler/` | Puppeteer crawler. Writes `results/<session>/summary.json` and full-page screenshots |
| `analysis/visual_diff.js` | Diff back-end that produced the stored records (pixelmatch 5.3.0, threshold 0.1, `includeAA: true`) |
| `analysis/*.py` | Report, dashboard and AI-insight utilities from the original AutoVisQA harness |
| `results/<subject>-*-30-Aug-2026*/` | Pilot capture archive: 5 subjects, 2–3 sessions each, crawled 2026-08-30 |
| `results/visual_diffs/<subject>/` | Stored comparison records checked in the paper |
| `results/evl_final_analysis.py` | Evidence Validation Layer (Algorithm 1). Reproduces the paper's main numbers |
| `results/evidence_inventory.py` | Within-session filename-collision counts |
| `results/paper-iccit2026/scripts/` | Ground-truth and cross-check scripts |
| `results/paper-iccit2026/data/` | Per-pair tables used by `evl_final_analysis.py` |
| `evl/` | Evidence Validation Layer as a reusable Python package and CLI |
| `evl/audit.py`, `evl/capture.py`, `evl/noise.py`, `evl/noise_regions.py` | Evidence audit, capture contracts, A/A noise masks, region labelling page |
| `analysis/capture_contract.js`, `analysis/ssim_compare.js` | JavaScript twin of the capture contracts; SSIM comparator |
| `baselines/playwright/` | Playwright `toHaveScreenshot` baseline adapter |
| `benchmark/`, `experiments/` | Synthetic benchmark, all methods, selection, freeze, tables |
| `cohort/` | Natural-cohort collection over git versions and browsers |
| `scripts/reproduce.sh`, `Dockerfile`, `CITATION.cff` | Replication package |
| `scripts/visual_check.sh`, `.github/workflows/visual-check.yml` | Full check of a site from just its URL (local or GitHub Actions) |
| `docs/`, `paper/` | Contract, benchmark, cohort and idea docs; research plan and readiness status |
| `tests/` | Unit and paper-regression tests |
| `results/paper-iccit2026/1526.pdf` | Camera-ready paper |

## Quick start

Requirements: Node.js 18+, Python 3.10+ (`pip install -r requirements.txt`), and (optional) ImageMagick 6.9+.

```bash
git clone https://github.com/Tanveerrifu/AutoVisQA.git
cd AutoVisQA
(cd analysis && npm install)
(cd crawler && npm install)
pip install -r requirements.txt
```

### Reproduce the paper's numbers

```bash
cd results
python3 evidence_inventory.py      # CAR: 35/260 collision-affected manifest entries
python3 evl_final_analysis.py      # 81 pairs -> 8 F6-tainted, 1 geometry-invalid, 72 reach the gate, 3 impossible

cd paper-iccit2026/scripts
node reexecute_backend.mjs python  # which session pair reproduces each stored record
                                   # (also: wikipedia, github-docs, nodejs, mdn)
python3 realign_records.py         # every stored record vs. the pair it actually describes
python3 imagemagick_recount.py     # raw-pixel recount cross-checked with ImageMagick
```

### Run your own crawl and diff

See [Typical workflow](#typical-workflow) below (crawler v4 + diff back-end v5 + EVL).

## New in v2: evidence-aware tooling

### Journal upgrade: explicit evidence audit

New work can use `python -m evl audit` for explicit verification states. It preserves failed
attempts and ambiguous identities, validates record fields and provenance, and reports which
checks ran. Metadata signals produce suspicion; missing evidence is never called fully verified.
The updated v5 backend emits a versioned comparison contract, including the actual backend version.

```bash
python -m evl audit --ref results/reference-session --cur results/current-session \
  --records results/visual_diffs_v5/run/visual_diff_summary.json \
  --out audit.json --require-complete
```

`--require-complete` blocks unresolved, suspect, inconsistent and empty runs. Use
`--fail-on-inconsistent` to block only confirmed inconsistencies. Exit codes are 0 for policy
success, 1 for policy failure, and 2 for input/IO errors. A consistent record does not prove that
the intended page state was captured or that the page has no regression.

For capture-time evidence, crawl with the updated `crawler/index.js` (it records a versioned
route identity, a declared state label, readiness measurements and the browser environment) and add
`--require-capture-evidence` to make those checks part of completeness. Sessions captured before this
change stay auditable without the flag; with it they are reported as unverified, not failed.

### Benchmark, experiments and journal-preparation material

`python -m benchmark.build`, `python -m experiments.run` and `python -m experiments.tables` build a
seeded synthetic benchmark with verified fault injection and regenerate every result table from raw rows
(see [docs/BENCHMARK.md](docs/BENCHMARK.md)). These results are synthetic and show mechanisms, not
real-world rates. `paper/` holds the research plan, claim-to-evidence map and natural-cohort protocol, and
[docs/IDEA_AA_CALIBRATED_VALIDITY.md](docs/IDEA_AA_CALIBRATED_VALIDITY.md) describes a new idea with its
first (negative) prototype result. The work is **not** submission-ready; see `paper/SUBMISSION_READINESS.md`.

Also available: Playwright, SSIM and legacy baselines executed on every case; bounded recapture
(`RECAPTURE=n`) and A/A repeats (`REPEAT=k`) in the crawler, with superseded attempts kept in the audit;
Firefox capture (`BROWSER=firefox`); `python -m evl noise` to label unstable regions; a dev/freeze/test
protocol (`experiments.freeze`); a natural-cohort harness over git versions ([docs/COHORT.md](docs/COHORT.md));
`bash scripts/reproduce.sh` (one command), a `Dockerfile`, and a GitHub action
(`.github/actions/evl-audit`) that writes the audit to the job summary.

The existing `validate` command and paper scripts retain their historical semantics. Old v5
records need regeneration to carry the new contract; do not relabel them without reproducing them.
See the [contract and limitations](docs/EVIDENCE_CONTRACT.md),
[full build prompt](JOURNAL_BUILD_PROMPT.md), and [implementation status](IMPLEMENTATION_STATUS.md).

### Existing tools and pilot compatibility

The study found two defects in the original pipeline (filename collisions and records attached to the
wrong session pair). The repository now ships fixed tools. The originals are kept unchanged so the
paper stays reproducible.

| Tool | What it does |
|---|---|
| `python -m evl validate` | The Evidence Validation Layer as a reusable CLI: pairs pages by normalized URL, flags F1/F6/F7, metadata anomalies (H, S, B, T), impossible records (F8) and, for v5 records, records that describe different files (F8H). `--fail-on-invalid` makes it a CI gate. |
| `analysis/visual_diff_v5.js` | Diff back-end v5: explicit `--ref/--cur` sessions, pages matched by normalized URL (no `_2` suffix stripping), and every record stores both screenshots' SHA-256, sizes and session names. |
| `crawler/index.js` (v4.0) | De-duplicates pages by normalized URL, writes collision-free stable filenames (`<path>__<hash>.png`), and records final URL, redirects, `readyState`, dimensions, file size and SHA-256 in `summary.json`. The pilot's crawler is kept as `crawler/index_v3.9_legacy.js`. |
| `tests/` and `.github/workflows/tests.yml` | Unit tests for every failure class, plus a regression test that the archive still reproduces the paper's numbers. |

### Typical workflow

```bash
# 1. Crawl twice (before and after a change)
cd crawler && RUN_LABEL=mysite node index.js        # ... deploy ... then again
# 2. Diff with the v5 back-end
cd ../analysis
node visual_diff_v5.js --ref "mysite-<date1>" --cur "mysite-<date2>" --out mysite
# 3. Validate the evidence before trusting any number
cd ..
python3 -m evl validate \
  --ref "results/mysite-<date1>" --cur "results/mysite-<date2>" \
  --records results/visual_diffs_v5/mysite/visual_diff_summary.json \
  --out results/visual_diffs_v5/mysite/evl_report.json --fail-on-invalid
```

Example on the pilot archive (original records, Wikipedia):

```text
$ python3 -m evl validate --ref "results/wikipedia-30-Aug-2026(12_44PM)" \
      --cur "results/wikipedia-final-30-Aug-2026(12_56PM)" \
      --records results/visual_diffs/wikipedia/visual_diff_summary.json
  Impossible records (F8)                  2
   [F2/F3/F4/F9] https://en.wikipedia.org/wiki/Special:Random  signals=H,S
   [F8] https://en.wikipedia.org/wiki/Special:RecentChanges  reported=376635 raw=0
   [F8] https://en.wikipedia.org/wiki/Special:Search  reported=17 raw=0
```

The CLI pairs pages by URL, so its pair counts can differ slightly from the paper's file-level
pairing; the paper's exact numbers come from `results/evl_final_analysis.py`.

### Running the tests

```bash
python3 -m unittest discover -s tests -v
(cd analysis && node --test visual_diff_v5.test.mjs)
(cd crawler && node --test fileBase.test.mjs)
```

## Failure taxonomy

| ID | Failure | ID | Failure |
|---|---|---|---|
| F1 | Missing / unreadable capture | F6 | Colliding filenames |
| F2 | Truncated / pre-render capture | F7 | Page missing from one session |
| F3 | Unstable geometry | F8 | Impossible record (`D_reported > D_raw`) |
| F4 | File-size anomaly | F9 | Abnormal metadata (load time, viewport) |
| F5 | Pair mismatch | | |

Thresholds used in the pilot (identical for every subject): height ratio `τH = 2`,
file-size ratio `τS = 5`, blank floor `τB = 50 KB`, and a per-session Tukey fence on load time.

## Known issue

`analysis/visual_diff.js` (v4, used in the pilot) normalizes filenames with `/_\d+\.png$/ → .png`, so a capture such as
`about_2.png` silently replaces `about.png` in its comparison map. It is left unmodified because the
paper studies the records it produced. Use `analysis/visual_diff_v5.js` for new work: it fixes this and
stores content hashes so the EVL can detect misattributed records exactly.

## Configuration and secrets

`config.json` holds report thresholds and notification settings. **Never commit credentials.**
Provide the SMTP password through the `SMTP_PASSWORD` environment variable.

## Citation

```bibtex
@inproceedings{hasan2026screenshot,
  author    = {Tanvir Hasan},
  title     = {When Screenshot Diffing Lies: Detecting Invalid Evidence in Automated Visual Regression Testing},
  booktitle = {Proc. 29th International Conference on Computer and Information Technology (ICCIT)},
  publisher = {IEEE},
  year      = {2026}
}
```

## Contact

Tanvir Hasan, Independent Researcher, Dhaka, Bangladesh. tanvir.cse.cu@gmail.com
