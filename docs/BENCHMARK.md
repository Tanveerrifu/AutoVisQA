# Synthetic benchmark and experiment pipeline

```bash
python -m benchmark.build --apps 4 --force      # real crawler (Chrome), A/A repeats, recapture, SSIM, legacy, Playwright (~25 min)
python -m experiments.run                       # every method over every case -> experiments/out/units.json
python -m experiments.tables --stage dev        # select settings on dev apps -> selection.json, tables_dev.md
python -m experiments.freeze                    # freeze.json: hashes of config, selection and dev units
python -m experiments.tables --stage test       # held-out tables; refuses without a matching freeze
# or everything, tests included:  bash scripts/reproduce.sh repro
# second browser:                  python -m benchmark.build --apps 2 --browser firefox --out benchmark/out_firefox --force
```

Requires Node, `crawler/` and `analysis/` dependencies, and a Chrome installation for Puppeteer. Output goes to the git-ignored `benchmark/out/` and `experiments/out/`. The browser-free parts are covered by `tests/test_benchmark.py`, `tests/test_experiments.py`, `tests/test_annotations.py`, `tests/test_stats.py` and `tests/test_noise.py`; the full build is not part of CI.

## What it contains

A seeded local application generator (`benchmark/sites.py`): per-application palette, copy and card count, three pages, and a visitor counter that changes on every request (benign dynamics present in every mode, including the control). Cases are built per application:

| Mechanism | Family | How it arises | Ground truth (by construction) |
|---|---|---|---|
| `unchanged` | control | repeat capture of the base app | valid, no regression |
| `css_style` | regression | colours, hidden element, shifted button; same page height | valid, regression |
| `css_layout` | regression | cards stack in one column; grid pages change height | valid, regression |
| `delayed_fetch` | fault | content arrives via a slow request; captured before it | invalid |
| `delayed_timer` | fault | content arrives via a timer only; captured before it | invalid |
| `missing_asset` | fault | stylesheet and logo return 404 | invalid |
| `other_state` | fault | logged-in rendering captured while declared `auth=anon` | invalid |
| `wrong_page` | fault | `/products.html` serves home content with 200 | invalid (that page) |
| `redirect_login` | fault | `/products.html` redirects to a login page | invalid (that page) |
| `viewport` | fault | captured at 1024x700 against an 800x600 reference | invalid |
| `truncation` | fault | screenshot cut to 35% height, manifest rewritten consistently | invalid (that page) |
| `overwritten` | fault | a page's file replaced by another page's bytes after hashing | invalid (that page) |
| `missing_record` | fault | one page's comparison record deleted | invalid (that page) |

The unit of analysis is a (case, page) pair. Pages not named in a case's `invalid_pages` are valid negatives.

## Protocol safeguards implemented

- **Manifestation is verified** for every non-control case, using only image bytes and the crawler's own observations (never the audit): pixel change floors, shape change, final URL, digest of the file against the manifest. `validate_case_manifest` rejects a manifest with an unverified injection.
- **Cohorts**: the manifest cohort is `synthetic-injected` and the table script refuses any other value; annotation entries reject `label_source` other than `human`/`adjudication` and any detector-derived field.
- **Split by application** (hash of seed and id; an application never spans partitions). The only tuned quantity, the downstream pixel-difference threshold, is chosen on dev and frozen for test.
- **Raw-to-table regeneration**: `tables.py` reads only `units.json`. Denominators are printed as counts; abstentions and silent no-record passes are counted separately.
- Seeds, versions (Python, Node, pixelmatch, Puppeteer, git commit and dirty flag) and the command are stored in `cases.json`.

## Corrections made after first looking at data

The first manifestation check required every page to change height under `css_layout`; `/contact.html` has no card grid, so that expectation was wrong (the footer moves, the height does not). The check was corrected and re-run on the existing captures (`--reverify`, recorded in `provenance.manifestation_reverified`) without recapturing. No injected condition or detector was changed.

## What these results can and cannot say

- They show mechanisms and failure modes, not rates. Injected prevalence is a design choice.
- Applications differ only cosmetically (colours, copy, card counts), so the dev/test split is far less independent than a split across real applications; the near-identical dev and test rows reflect that. It demonstrates the protocol, not generalisation.
- With 2 applications per partition, project-level bootstrap intervals in `results.json` describe the sample only.
- Heights differ between most wrong-state and delayed captures here, so the audit often flags them through `PARTIAL_COMPARISON`; where heights match it reports them consistent (`delayed_timer`: 6/12 pairs; `other_state`: 4/12). Capture-time evidence does not see timer-driven rendering, a wrong state declared as the right label, or a wrong page served with 200. Treat the headline invalid-detection rate as an upper bound for this synthetic design.
- All 8 false exclusions (4 in each partition) are genuine `css_layout` regressions abstained as partial comparisons: validity checking reduces false alarms but also stops deciding on real height changes.
- The ablations are projections of one audit onto reason-code families, not independent executions.
- Not implemented: legacy-workflow and independent Playwright workflow adapters, a second comparator (SSIM), a second browser, recapture policies, and natural cohorts. They are listed in `IMPLEMENTATION_STATUS.md`.
