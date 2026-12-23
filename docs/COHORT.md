# Natural cohort: collecting real evidence

The synthetic benchmark shows mechanisms. Claims about real applications need a natural cohort: independently
maintained applications, declared states, repeated sessions, more than one browser, and human labels. These
tools do the collection and the mechanical parts. Choosing applications, authorising access and labelling stay with people.

## 1. Describe each application

```json
{
  "app": "docs-site",
  "repo": "/path/to/checkout",
  "versions": {"before-fix": "<parent commit>", "after-fix": "<fix commit>"},
  "start": {"cmd": ["npm", "run", "serve", "--", "--port", "{port}"], "cwd": "{worktree}",
            "ready_url": "http://127.0.0.1:{port}/", "timeout_s": 120},
  "base_url": "http://127.0.0.1:{port}",
  "states": [{"path": "/", "stateLabel": "auth=anon"}, {"path": "/#/settings", "stateLabel": "auth=anon"}],
  "capture": {"sessions": 3, "repeat": 3, "recapture": 2, "recapture_wait_ms": 1500, "wait_ms": 1500,
              "browsers": ["chrome", "firefox"], "viewport": [1366, 768], "identity_policy": "url-v2-hash"}
}
```

Prefer self-hosted pinned releases: reproduction then does not depend on live sites, and versions before and after a
known UI bug fix give real regressions with source-level ground truth. Use `{"live": null}` without `repo` only for an
application you are authorised to test.

## 2. Collect

```bash
python -m cohort.run --spec apps/docs-site.json --out cohort_out/docs-site
```

Each version is checked out into a temporary git worktree, started, polled until ready, captured for every browser
and session (with A/A repeats and bounded recapture), stopped, and removed. All versions share one port, because the
port is part of the page identity. `cohort.json` lists every session.

## 3. Compare and prepare labelling

```bash
python -m cohort.compare --cohort cohort_out/docs-site
python -m evl noise --session cohort_out/docs-site/sessions/<session> --out noise_review/<session>
```

`compare` pairs sessions within one browser only: repeated sessions of one version (unchanged pairs) and consecutive
versions (change pairs). It writes v5 and SSIM records and the full audit to `results/`, and blank annotation sheets
(no detector output) to `labels/`. `evl noise` builds a page where reviewers label the cause of each unstable region.

## 4. Label, then analyse

Two reviewers fill the sheets independently; an adjudicator who is neither resolves disagreements
(`benchmark.annotations.reconcile`, `agreement`, `noise_label_errors`). Fix the analysis plan, freeze thresholds on
development applications (`experiments.freeze`), and evaluate held-out applications once. The procedure and gates are
in `paper/natural_cohort_protocol.md`.
