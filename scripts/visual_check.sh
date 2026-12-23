#!/usr/bin/env bash
# Full visual check of one site from just its URL:
#   baseline (reused, or captured now with A/A repeats) -> current capture with bounded recapture
#   -> v5 pixel diff + SSIM -> evidence audit -> noise-review page -> one output folder.
#
#   bash scripts/visual_check.sh https://example.org
#
# Only check sites you are allowed to test. Settings (environment variables):
#   AVQ_WORK      work folder (default avq-work): baseline/ holds the kept reference, out/ this run's results
#   MAX_PAGES     pages to capture (default 10)          MAX_DEPTH   link depth from the URL (default 1)
#   BROWSER       chrome | firefox (default chrome)      WAIT_MS     settle wait per page (default 3000)
#   REPEAT        A/A captures per page for a new baseline (default 3)
#   RECAPTURE     re-shots while a page is not ready (default 2)
#   NEW_BASELINE  true: capture a fresh baseline even if one exists (default false)
#   POLICY        require-complete | fail-on-inconsistent | none (default fail-on-inconsistent)
# Exit: the audit policy's code (0 pass, 1 policy failed), 2 for bad input or a failed step.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
URL="${1:-${AVQ_URL:-}}"
WORK="$(mkdir -p "${AVQ_WORK:-avq-work}" && cd "${AVQ_WORK:-avq-work}" && pwd)"
MAX_PAGES="${MAX_PAGES:-10}"; MAX_DEPTH="${MAX_DEPTH:-1}"; BROWSER="${BROWSER:-chrome}"; WAIT_MS="${WAIT_MS:-3000}"
REPEAT="${REPEAT:-3}"; RECAPTURE="${RECAPTURE:-2}"; NEW_BASELINE="${NEW_BASELINE:-false}"; POLICY="${POLICY:-fail-on-inconsistent}"

die() { echo "visual-check: $*" >&2; exit 2; }
[[ "$URL" =~ ^https?://[^[:space:]]+$ ]] || die "give an http(s) URL, got '${URL}'"
[[ "$MAX_PAGES" =~ ^[0-9]+$ && "$MAX_PAGES" -ge 1 ]] || die "MAX_PAGES must be a positive integer"
[[ "$MAX_DEPTH" =~ ^[0-9]+$ ]] || die "MAX_DEPTH must be a nonnegative integer"
[[ "$WAIT_MS" =~ ^[0-9]+$ ]] || die "WAIT_MS must be milliseconds"
case "$BROWSER" in chrome|firefox) ;; *) die "BROWSER must be chrome or firefox" ;; esac
case "$POLICY" in require-complete|fail-on-inconsistent|none) ;; *) die "unknown POLICY $POLICY" ;; esac

SESSIONS="$WORK/results"; BASE="$WORK/baseline"; OUT="$WORK/out"
rm -rf "$OUT" "$SESSIONS"; mkdir -p "$OUT" "$SESSIONS"
log() { echo "== $*"; }

# Run the crawler into $SESSIONS and print the new session's folder name.
crawl() {  # label repeat recapture
  local before after
  before="$(ls "$SESSIONS")"
  (cd "$ROOT/crawler" && START_URL="$URL" RUN_LABEL="$1" REPEAT="$2" RECAPTURE="$3" BROWSER="$BROWSER" \
     MAX_DEPTH="$MAX_DEPTH" SCREENSHOT_LIMIT="$MAX_PAGES" WAIT_TIME="$WAIT_MS" SAVE_PDF=false \
     OUTPUT_DIR="$SESSIONS" node index.js) >> "$OUT/crawler.log" 2>&1 || die "crawler failed (see $OUT/crawler.log)"
  after="$(comm -13 <(echo "$before") <(ls "$SESSIONS"))"
  [ "$(echo "$after" | grep -c .)" = 1 ] || die "expected one new session, got: $after"
  [ -s "$SESSIONS/$after/summary.json" ] || die "session $after has no summary.json"
  local ok
  ok="$(python3 -c 'import json,sys; print(sum(1 for e in json.load(open(sys.argv[1])) if not e.get("error") and e.get("screenshotPath")))' \
        "$SESSIONS/$after/summary.json")"
  [ "$ok" -ge 1 ] || die "no page could be captured from $URL (see $OUT/crawler.log)"
  echo "$after"
}

# 1. Baseline: reuse the kept one for this URL and browser, or capture it now (with A/A repeats).
baseline_state=reused
if [ "$NEW_BASELINE" = true ] || [ ! -s "$BASE/NAME" ]; then
  baseline_state=new
  log "capturing a new baseline (REPEAT=$REPEAT)"
  REF="$(crawl avq-ref "$REPEAT" 0)"
  rm -rf "$BASE"; mkdir -p "$BASE"
  cp -R "$SESSIONS/$REF" "$BASE/"
  printf '%s\n' "$REF" > "$BASE/NAME"; printf '%s\n' "$URL" > "$BASE/URL"; printf '%s\n' "$BROWSER" > "$BASE/BROWSER"
else
  REF="$(cat "$BASE/NAME")"
  [ "$(cat "$BASE/URL")" = "$URL" ] || die "the kept baseline is for $(cat "$BASE/URL"), not $URL; set NEW_BASELINE=true"
  [ "$(cat "$BASE/BROWSER")" = "$BROWSER" ] || die "the kept baseline was captured in $(cat "$BASE/BROWSER"); set NEW_BASELINE=true"
  [ -d "$BASE/$REF" ] || die "baseline folder $REF is missing"
  log "reusing baseline $REF"
  cp -R "$BASE/$REF" "$SESSIONS/"
fi

# 2. Current capture, with bounded recapture while readiness evidence says not ready.
log "capturing the current state (RECAPTURE=$RECAPTURE)"
CUR="$(crawl avq-cur 1 "$RECAPTURE")"
[ "$CUR" != "$REF" ] || die "current and baseline sessions have the same name"

# 3. Compare: pixel diff (v5, with contract) and SSIM.
log "comparing $REF -> $CUR"
(cd "$ROOT/analysis" && node visual_diff_v5.js --results "$SESSIONS" --ref "$REF" --cur "$CUR" --out check) > "$OUT/compare.log" 2>&1 \
  || die "v5 comparison failed (see $OUT/compare.log)"
(cd "$ROOT/analysis" && node ssim_compare.js --results "$SESSIONS" --ref "$REF" --cur "$CUR" --out check) >> "$OUT/compare.log" 2>&1 \
  || echo "SSIM comparison failed; continuing without it (see $OUT/compare.log)"
RECORDS="$SESSIONS/visual_diffs_v5/check/visual_diff_summary.json"

# 4. Evidence audit, with capture evidence required. Its policy decides the exit code.
log "auditing the evidence (policy $POLICY)"
args=(--ref "$SESSIONS/$REF" --cur "$SESSIONS/$CUR" --records "$RECORDS" --require-capture-evidence
      --out "$OUT/audit.json" --markdown "$OUT/audit.md")
case "$POLICY" in require-complete) args+=(--require-complete) ;; fail-on-inconsistent) args+=(--fail-on-inconsistent) ;; esac
set +e; (cd "$ROOT" && python3 -m evl audit "${args[@]}") > "$OUT/audit.log" 2>&1; code=$?; set -e
[ "$code" -le 1 ] || { cat "$OUT/audit.log" >&2; die "audit could not run"; }

# 5. Noise review page from the baseline's A/A repeats (only when the baseline has them).
if (cd "$ROOT" && python3 -m evl noise --session "$SESSIONS/$REF" --out "$OUT/noise_review") > "$OUT/noise.log" 2>&1; then
  noise="noise_review/index.html"
else
  noise="not available (baseline without A/A repeats; see noise.log)"
fi

# 6. Collect everything in out/ and write a readable summary.
cp -R "$SESSIONS/visual_diffs_v5/check" "$OUT/diffs"
[ -d "$SESSIONS/ssim/check" ] && cp -R "$SESSIONS/ssim/check" "$OUT/ssim"
mkdir -p "$OUT/sessions"; cp -R "$SESSIONS/$REF" "$SESSIONS/$CUR" "$OUT/sessions/"
python3 - "$OUT" "$URL" "$BROWSER" "$REF" "$CUR" "$baseline_state" "$POLICY" "$code" "$noise" <<'PY'
import json, sys
from pathlib import Path
out, url, browser, ref, cur, state, policy, code, noise = sys.argv[1:]
out = Path(out)
audit = json.loads((out / "audit.json").read_text())
diff = {}
for rec in json.loads((out / "diffs" / "visual_diff_summary.json").read_text()):
    diff[rec.get("normalizedUrl") or rec.get("url") or rec.get("page")] = rec
ssim_path = out / "ssim" / "ssim_summary.json"
ssim = {}
if ssim_path.exists():
    data = json.loads(ssim_path.read_text())
    for rec in data.get("records", data) if isinstance(data, dict) else data:
        ssim[rec.get("normalizedUrl") or rec.get("url") or rec.get("page")] = rec.get("mssim")
rows = []
for p in audit["pairs"]:
    rec = diff.get(p["identity"], {})
    pct = rec.get("diffPercent", rec.get("diff_percent"))
    rows.append({"page": p["identity"], "evidence": p["status"],
                 "reasons": sorted({r["code"] for r in p["reasons"]}),
                 "diff_percent": pct, "mssim": ssim.get(p["identity"])})
run = {"url": url, "browser": browser, "baseline": ref, "baseline_state": state, "current": cur,
       "policy": policy, "policy_exit": int(code), "summary": audit["summary"], "pages": rows, "noise_review": noise}
(out / "run.json").write_text(json.dumps(run, indent=2))
fmt = lambda v, d: "n/a" if v is None else f"{v:.{d}f}"
lines = [f"## Visual check: {url}", "",
         f"* Browser: {browser}. Baseline: `{ref}` ({'captured in this run' if state == 'new' else 'reused'}). Current: `{cur}`.",
         f"* Policy `{policy}`: **{'passed' if code == '0' else 'failed'}**. Noise review: {noise}.",
         "* Only pages whose evidence is CONSISTENT_UNDER_CHECKS should be judged on their pixel difference.",
         "", "| page | evidence | reasons | changed % | SSIM |", "|---|---|---|---|---|"]
lines += [f"| {r['page']} | {r['evidence']} | {', '.join(r['reasons']) or '-'} | {fmt(r['diff_percent'], 3)} | {fmt(r['mssim'], 4)} |"
          for r in rows]
if state == "new":
    lines += ["", "The baseline was captured minutes before the current run, so this run is an A/A check: "
                  "any change shown is the site's own instability, not a regression."]
(out / "summary.md").write_text("\n".join(lines) + "\n\n" + (out / "audit.md").read_text())
PY
[ -n "${GITHUB_STEP_SUMMARY:-}" ] && cat "$OUT/summary.md" >> "$GITHUB_STEP_SUMMARY"
if [ -n "${GITHUB_OUTPUT:-}" ]; then
  { echo "baseline_state=$baseline_state"; echo "policy_exit=$code"; } >> "$GITHUB_OUTPUT"
fi
log "done: $OUT/summary.md (policy exit $code)"
exit "$code"
