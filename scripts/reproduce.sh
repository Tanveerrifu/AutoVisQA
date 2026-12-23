#!/usr/bin/env bash
# One command: tests, benchmark build, all methods, dev selection, freeze, held-out tables.
#   bash scripts/reproduce.sh [output-dir] [--freeze path/to/published/freeze.json]
# With --freeze, the published freeze is used and the test stage refuses to run unless this rebuild
# reproduces the same configuration, dev selection and dev data. Without it, a fresh freeze is made.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-repro}"; shift || true
FREEZE=""
if [ "${1:-}" = "--freeze" ]; then FREEZE="$2"; fi
mkdir -p "$OUT"
log() { echo "== $*" | tee -a "$OUT/reproduce.log"; }

log "versions"; { python3 --version; node --version; git rev-parse HEAD 2>/dev/null || true; } | tee -a "$OUT/reproduce.log"
log "unit and interoperability tests"
python3 -m unittest discover -s tests 2>&1 | tail -3 | tee -a "$OUT/reproduce.log"
(cd analysis && node --test visual_diff_v5.test.mjs capture_contract.test.mjs ssim_compare.test.mjs) >> "$OUT/reproduce.log" 2>&1
(cd crawler && node --test fileBase.test.mjs) >> "$OUT/reproduce.log" 2>&1
(cd baselines/playwright && node --test run.test.mjs) >> "$OUT/reproduce.log" 2>&1
log "benchmark build (real browsers; several minutes)"
python3 -m benchmark.build --out "$OUT/bench" --force >> "$OUT/reproduce.log" 2>&1
log "all methods"
python3 -m experiments.run --bench "$OUT/bench" --out "$OUT/experiments" >> "$OUT/reproduce.log" 2>&1
log "dev selection"
python3 -m experiments.tables --units "$OUT/experiments/units.json" --out "$OUT/experiments" --stage dev > /dev/null
if [ -n "$FREEZE" ]; then cp "$FREEZE" "$OUT/experiments/freeze.json"; else python3 -m experiments.freeze --out "$OUT/experiments"; fi
log "held-out tables"
python3 -m experiments.tables --units "$OUT/experiments/units.json" --out "$OUT/experiments" --stage test > /dev/null
log "done: $OUT/experiments/tables_test.md"
