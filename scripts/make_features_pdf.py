from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak,
                                KeepTogether, Preformatted)
from reportlab.graphics.shapes import Drawing, Rect, String, Line, Polygon

"""Regenerate docs/AutoVisQA_Features_and_Workflow.pdf (needs reportlab: pip install reportlab)."""
from pathlib import Path
OUT = str(Path(__file__).resolve().parent.parent / "docs" / "AutoVisQA_Features_and_Workflow.pdf")
ss = getSampleStyleSheet()
ink, accent, soft = colors.HexColor("#1f2937"), colors.HexColor("#1d4ed8"), colors.HexColor("#eef2ff")
B = ParagraphStyle("B", parent=ss["BodyText"], fontSize=9.5, leading=13.5, textColor=ink, spaceAfter=5)
S = ParagraphStyle("S", parent=B, fontSize=8.3, leading=11, spaceAfter=0)
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontSize=17, textColor=accent, spaceBefore=6, spaceAfter=7)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=12, textColor=ink, spaceBefore=9, spaceAfter=4, keepWithNext=1)
T = ParagraphStyle("T", parent=ss["Title"], fontSize=24, textColor=accent, alignment=0, spaceAfter=4)
Code = ParagraphStyle("Code", fontName="Courier", fontSize=8, leading=10.5, textColor=ink, backColor=colors.HexColor("#f3f4f6"),
                      borderPadding=5, spaceBefore=3, spaceAfter=8, leftIndent=4)

def P(t, st=B): return Paragraph(t, st)
def bullets(items): return [Paragraph("&bull;&nbsp;" + i, ParagraphStyle("bl", parent=B, leftIndent=12, firstLineIndent=-9, spaceAfter=2)) for i in items]

def table(rows, widths, head=True):
    data = [[Paragraph(str(c), S) for c in r] for r in rows]
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1 if head else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c7cbd4")),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if head:
        style += [("BACKGROUND", (0, 0), (-1, 0), soft)]
    t.setStyle(TableStyle(style))
    return t

def flow(boxes, width=176 * mm, height=84):
    d = Drawing(width, height)
    n = len(boxes); gap = 9; w = (width - gap * (n - 1)) / n
    for i, (title, sub) in enumerate(boxes):
        x = i * (w + gap)
        d.add(Rect(x, 6, w, height - 12, rx=4, ry=4, fillColor=soft, strokeColor=accent, strokeWidth=0.8))
        d.add(String(x + w / 2, height - 24, title, fontName="Helvetica-Bold", fontSize=7.6, textAnchor="middle", fillColor=ink))
        for j, line in enumerate(sub):
            d.add(String(x + w / 2, height - 40 - j * 11, line, fontName="Helvetica", fontSize=6.4, textAnchor="middle", fillColor=colors.HexColor("#4b5563")))
        if i < n - 1:
            ax = x + w + 1
            d.add(Polygon([ax, height / 2 + 3, ax + gap - 2, height / 2, ax, height / 2 - 3], fillColor=accent, strokeColor=accent))
    return d

def mono(t): return f"<font face='Courier'>{t}</font>"

def footer(canvas, doc):
    canvas.saveState(); canvas.setFont("Helvetica", 7.5); canvas.setFillColor(colors.HexColor("#6b7280"))
    canvas.drawString(18 * mm, 10 * mm, "AutoVisQA: new features and how the application works")
    canvas.drawRightString(192 * mm, 10 * mm, f"Page {doc.page}  |  status as of 23 Dec 2026"); canvas.restoreState()

s = []
s += [P("AutoVisQA", T), P("New features and how the full application works", ParagraphStyle("st", parent=B, fontSize=13, textColor=ink, spaceAfter=10)),
      P("<b>Status as of 23 December 2026.</b> This document describes what exists in the repository after the evidence-audit work (milestones 1 and 2), the benchmark, experiment and paper-preparation work (milestones 3 to 5), "
        "and the coding items of the Q1-journal plan (baselines, recapture, A/A repeats, second browser, freeze protocol, natural-cohort harness, replication package, CI action). "
        "Items marked <i>not done</i> are not implemented. All benchmark results here are <b>synthetic</b> and describe mechanisms, not real-world rates. The work is <b>not submission-ready</b> for a journal."),
      Spacer(1, 4)]

s += [P("1. What the application is for", H1),
      P("Screenshot-based visual regression testing compares a reference capture of each page with a current capture and raises an alarm when pixels differ. The pilot study behind the ICCIT 2026 paper found that this pipeline can be wrong for reasons "
        "unrelated to the application: a page captured before it finished rendering, a wrong page attached to a URL, a record that does not match the files it describes, or inconsistent counts. AutoVisQA adds an "
        "<b>Evidence Validation Layer (EVL)</b> that checks whether the evidence is trustworthy <i>before</i> a pixel threshold is applied, and says so explicitly when it cannot tell."),
      P("A consistent record is not proof that the right page state was captured, nor that the page has no regression. The tool reports consistency <i>under the declared checks</i>.")]

s += [P("2. How the full application works (end to end)", H1),
      flow([("1 Crawler", ["Chrome or Firefox", "screenshots + manifest", "readiness + environment"]),
            ("2 Sessions", ["summary.json + PNGs", "recapture, A/A repeats", "every attempt kept"]),
            ("3 Diff v5", ["pixelmatch 5.3.0", "pairs by identity", "records + contract"]),
            ("4 EVL audit", ["explicit states", "checks run / skipped", "coverage reported"]),
            ("5 Policy", ["exit codes for CI", "JSON report", "all attempts kept"])]),
      Spacer(1, 6),
      P("<b>Step 1, capture (<font face='Courier'>crawler/index.js</font>).</b> Starting from a URL, the crawler visits same-origin links, deduplicates pages by a versioned route identity, takes a full-page screenshot "
        "and writes one manifest entry per attempt (including errors). Each entry carries the original and normalized URL, final URL after redirects, identity policy, a declared state label and state ID, image size and SHA-256, "
        "readiness measurements taken just before the screenshot, and the browser environment. "
        "Optional: a declared URL list with per-state labels (<font face='Courier'>URLS_FILE</font>), bounded recapture while readiness says not ready (<font face='Courier'>RECAPTURE=n</font>; earlier attempts kept with role <i>superseded</i>), "
        "A/A repeat captures (<font face='Courier'>REPEAT=k</font>, role <i>repeat</i>) and Firefox (<font face='Courier'>BROWSER=firefox</font>)."),
      P("<b>Step 2, sessions.</b> A session is a folder with <font face='Courier'>summary.json</font> and <font face='Courier'>screenshots/</font>. One session is the reference, another is the current run."),
      P("<b>Step 3, comparison (<font face='Courier'>analysis/visual_diff_v5.js</font>).</b> Pages are paired by identity (duplicate identities are refused, not overwritten). Each pair is compared in the common top-left overlap. "
        "The record stores counts, geometry, both file digests and a versioned <b>comparison contract</b> (backend, version, representation, domain, threshold, antialias setting), plus the state ID when both sessions agree."),
      P("<b>Step 4, audit (<font face='Courier'>python -m evl audit</font>).</b> The auditor re-reads manifests, files and records and assigns each page pair one of four outcomes. It preserves every attempt and record, "
        "including ambiguous or orphaned ones, and lists which checks passed, failed or were skipped. Only primary attempts are paired; superseded and repeat attempts are listed per pair with their readiness."),
      P("<b>Step 5, policy.</b> Strict flags turn the audit into a CI gate with distinct exit codes (0 policy passed, 1 policy failed, 2 input or I/O error). "
        "<font face='Courier'>--markdown</font> appends a short summary (for example to a GitHub job summary); the composite action <font face='Courier'>.github/actions/evl-audit</font> wraps this.")]

s += [P("Outcome states", H2),
      table([["State", "Meaning"],
             ["CONSISTENT_UNDER_CHECKS", "Every required check passed for the declared identity, full images and a supported contract. Not proof of correct state or no regression."],
             ["INCONSISTENT", "A deterministic contradiction or ambiguity (impossible count, digest mismatch, duplicate identity, malformed record)."],
             ["SUSPECT", "Metadata or capture evidence suggests a problem (size/height/timing signals, not-ready capture, redirect divergence, environment mismatch). Heuristic, not ground truth."],
             ["UNVERIFIED", "Required evidence or supported checks are missing, or only part of the images were compared."]], [58, 118]),
      P("Precedence is inconsistent, then suspect, then unverified, then consistent. A skipped check never counts as success.", ParagraphStyle("n", parent=B, spaceBefore=4))]

s += [P("3. New features", H1)]
s += [P("Milestone 1: validation foundation", H2)] + bullets([
    "<b>Additive audit API and CLI</b> (<font face='Courier'>evl/audit.py</font>, <font face='Courier'>python -m evl audit</font>); legacy <font face='Courier'>validate</font> and paper numbers are unchanged.",
    "<b>Explicit outcomes</b> with per-check status and full-image versus overlap coverage; cropped comparisons never imply a full-page verification.",
    "<b>Strict record schema</b>: integer nonnegative counts, positive sizes, exact area, percentage agreement, crop flag, SHA-256 format; booleans, fractions and nonfinite or duplicate-key JSON rejected.",
    "<b>Nothing is dropped</b>: capture errors, duplicate identities, filename collisions, duplicate and orphan records are all reported.",
    "<b>Comparison contract</b> emitted by v5; an arithmetic upper bound (reported count cannot exceed unequal RGBA pixels) applies only to the supported pixelmatch 5.3.0 contract.",
    "<b>Digests and metadata</b> are computed from the same bytes decoded for image checks and compared with the manifest.",
    "<b>CI policies</b> (<font face='Courier'>--fail-on-inconsistent</font>, <font face='Courier'>--require-complete</font>) and a cross-language CI job."])
s += [P("Milestone 2: application identity and capture contracts", H2)] + bullets([
    "<b>Versioned route identity</b> (<font face='Courier'>url-v2</font>, <font face='Courier'>url-v2-hash</font> for hash-routed apps): scheme and host lowercased, default ports removed, dot segments resolved, "
    "escapes normalized, tracking parameters dropped, query sorted, result idempotent. Unsupported input raises an error instead of receiving a guessed identity.",
    "<b>Explicit state identity</b>: <font face='Courier'>stateId = sha256(policy, route, label)</font>; the label is an operator declaration, for example <font face='Courier'>auth=anon</font>. It is not observed.",
    "<b>Capture-time readiness evidence</b> (<font face='Courier'>readiness-v1</font>): ready state, HTTP status, in-flight requests, network and DOM quiet time, fonts, images, page height before and after the screenshot.",
    "<b>Environment evidence</b>: browser product and major version, platform, scale factor, viewport, locale, timezone, headless mode. Mismatches are reported as suspicion.",
    "<b>One shared fixture file</b> run by both JavaScript and Python, plus a generated differential test of about 1,500 URLs under both policies, confirmed to fail when the JavaScript normalizer is deliberately broken.",
    "<b>Opt-in</b> via <font face='Courier'>--require-capture-evidence</font>; old archives audit as before, and with the flag they are reported as unverified, not failed."])

s += [P("Milestones 3 to 5: benchmark, experiments and paper preparation", H2)] + bullets([
    "<b>Synthetic benchmark</b> (" + mono("benchmark/") + "): seeded local applications and 13 mechanisms (section 5). Every injected failure is checked to have actually occurred, independently of the audit code.",
    "<b>Annotation format</b> with two independent reviewers, confidence, adjudication and Cohen's kappa; entries from detector output are rejected.",
    "<b>Statistics</b>: Wilson intervals, kappa, macro-average and seeded project-level bootstrap, each validated on hand-computable examples.",
    "<b>Paper material</b> (" + mono("paper/") + "): research plan, conference-to-journal table, threats, claim-to-evidence map, natural-cohort protocol, readiness checklist."])
s += [P("Q1-plan coding items (December 2026)", H2)] + bullets([
    "<b>Attempt roles</b>: primary, superseded, repeat. v5, SSIM, the legacy validator and the audit pair primaries only; the audit still reports every other attempt. Unknown roles are input errors.",
    "<b>Bounded recapture</b> (" + mono("RECAPTURE") + ", " + mono("RECAPTURE_WAIT") + "): re-shoots only while the recorded readiness says not ready, never on image content.",
    "<b>A/A repeats</b> (" + mono("REPEAT") + "), pixel and region noise masks, and " + mono("python -m evl noise") + ": a self-contained HTML page where people label the cause of each unstable region.",
    "<b>Second browser</b>: Firefox through WebDriver BiDi, verified after launch (a silent fallback to Chrome was found and fixed).",
    "<b>Executed baselines</b>: SSIM (" + mono("analysis/ssim_compare.js") + "), Playwright " + mono("toHaveScreenshot") + " default and tuned (" + mono("baselines/playwright/") + "), and the legacy pipeline run unchanged.",
    "<b>Six ablation detectors executed separately</b> (" + mono("experiments/detectors.py") + "): structure, provenance, arithmetic, capture, pilot metadata, pilot full.",
    "<b>Dev, freeze, test</b>: settings selected on development applications, frozen with hashes of configuration, selection and dev data (" + mono("experiments.freeze") + "); the test stage refuses to run otherwise.",
    "<b>Sensitivity and cost</b> tables: pixel threshold, readiness quiet limit, A/A mode, repeats and radius; seconds per page for every stage.",
    "<b>Natural-cohort harness</b> (" + mono("cohort/") + "): checks out git versions in worktrees, starts each, captures several sessions and browsers, pairs them, writes blank label sheets.",
    "<b>Check from a URL</b>: " + mono(".github/workflows/visual-check.yml") + " and " + mono("scripts/visual_check.sh") + " run the whole process from just a URL.",
    "<b>Replication package</b>: " + mono("scripts/reproduce.sh") + " (one command), " + mono("Dockerfile") + ", " + mono("CITATION.cff") + "; CI workflow for all suites and an audit action."])

s += [P("4. The capture contract in detail", H1),
      table([["Part", "What is recorded or checked", "If absent / wrong"],
             ["Route identity", "url-v2 or url-v2-hash; original URL kept; normalized URL must reproduce from the URL", "absent: unverified; not reproducible: inconsistent"],
             ["State identity", "declared label and stateId; both sessions and the comparison record must agree", "label or ID mismatch: inconsistent"],
             ["Redirects", "final URL, redirected flag", "flag contradicts URL: inconsistent; sessions end on different URLs: suspect"],
             ["Readiness", "not ready if: loading, non-2xx status, pending requests, network or DOM quiet under 500 ms, fonts loading, images incomplete, height changed", "missing: unverified; malformed: inconsistent; not ready: suspect"],
             ["Environment", "browser and major version, platform, scale factor, viewport, locale, timezone, headless", "missing: unverified; malformed: inconsistent; mismatch: suspect"],
             ["Attempt role", "primary (default), superseded (recapture), repeat (A/A)", "unknown role: input error; only non-primary attempts: missing pair"]], [28, 90, 58]),
      Spacer(1, 6),
      P("The 500 ms thresholds are defaults; the sensitivity table shows that 1000 ms would catch timer-driven rendering on the synthetic apps without flagging valid pages, and 2000 ms flags every page. Calibration on real applications is open. "
        "Installed fonts are not recorded, so identical environment fields do not guarantee identical rendering. Recapture is bounded and every attempt stays in the manifest.")]

s += [P("5. Synthetic benchmark and what it showed", H1),
      P("A seeded generator builds small local applications (three pages, own palette and copy, and a visitor counter that changes on every request, so benign dynamics exist everywhere). "
        "Four applications produced 52 cases (13 mechanisms each); two form the development partition and two the held-out test partition. Ground truth is by construction. "
        "The reference session is captured with 5 A/A repeats; capture-level cases are also captured with bounded recapture (2 attempts, 1.5 s wait)."),
      table([["Mechanism", "What happens", "Truth"],
             ["unchanged", "repeat capture of the base app (control)", "valid, no regression"],
             ["css_style / css_layout", "genuine style change; layout change that alters page height", "valid, regression"],
             ["delayed_fetch / delayed_timer", "content arrives late via request / via timer only", "invalid"],
             ["missing_asset", "stylesheet and logo return 404", "invalid"],
             ["other_state", "logged-in view captured under an anonymous label", "invalid"],
             ["wrong_page / redirect_login", "a URL serves another page / redirects to login", "invalid (that page)"],
             ["viewport", "captured at a different viewport than the reference", "invalid"],
             ["truncation / overwritten / missing_record", "cut screenshot; file replaced after hashing; record deleted", "invalid (that page)"]], [48, 92, 36]),
      Spacer(1, 6), P("Held-out test partition, Chrome, 78 page pairs, settings frozen from the development partition (pixel 5%, SSIM 0.9, Playwright tuned 50 pixels, A/A pixel k=2 r=8):", B),
      table([["Method", "Invalid flagged", "False exclusions", "Incorrect alarms", "Regression recall", "Abstained"],
             ["pixel only / legacy pipeline", "0/40", "0/38", "10/66", "6/12", "0/78"],
             ["SSIM only", "0/40", "0/38", "29/66", "8/12", "0/78"],
             ["Playwright default*", "0/34", "0/26", "48/48", "12/12", "0/60"],
             ["Playwright tuned*", "0/34", "0/26", "34/48", "12/12", "0/60"],
             ["capture checks only", "20/40", "0/38", "4/66", "6/12", "20/78"],
             ["full EVL audit", "35/40", "4/38", "1/66", "6/12", "39/78"],
             ["A/A pre-specified (k=2, r=2)", "35/40", "4/38", "31/66", "8/12", "39/78"],
             ["A/A selected on dev (r=8)", "35/40", "4/38", "5/66", "8/12", "39/78"]], [44, 26, 27, 27, 27, 25]),
      P("* Playwright runs on capture-level cases only (60 units). Baselines never exclude evidence, so they cannot flag invalid inputs.", S),
      Spacer(1, 6)] + bullets([
    "The audit removes nearly all false alarms in this design, at a cost: it abstains on half the units, including every genuine regression that changes page height (4 valid css_layout pages excluded as partial comparisons).",
    "It catches timer-driven rendering, a wrongly declared state and a wrongly served page <b>only when page height differs</b>; where heights match it reports them consistent, so 35/40 is an upper bound for this design.",
    "<b>Bounded recapture</b> reduced invalid evidence among capture-level units from 34 to 28 of 60 (24 superseded attempts kept).",
    "<b>Firefox</b> (2 applications, descriptive): same pattern; full audit 19/20 invalid flagged, 0/33 incorrect alarms; pixel 5/33, SSIM 17/33, Playwright default 24/24.",
    "<b>Cost per page</b> (local machine): capture 1.6 s median including browser start, v5 0.041 s, SSIM 0.118 s, legacy 0.080 s, Playwright run 0.85 s, audit 0.011 s.",
    "Applications differ only cosmetically, so dev and test are not independent the way real applications would be. The numbers demonstrate the protocol, not generalization."])

s += [P("6. New idea: A/A-calibrated verification", H1),
      P("Capture the reference state several times in the same environment. Pixels that differ between repeats are unstable by observation; their union, dilated by a radius, is a per-page <b>noise mask</b> "
        "(region mode replaces each merged component by its bounding box). A reference/current difference is split into pixels inside the mask (unattributable) and outside it (candidate change): WITHIN_NOISE, EXCEEDS_NOISE or INDETERMINATE. "
        "The aim is to replace a global pixel threshold with a measured, per-page notion of benign variation."),
      P("<b>Result: negative so far.</b> The pre-specified setting (pixel, k=2, radius 2) raised 31/66 incorrect alarms against 10/66 for a tuned global threshold; more repeats help (k=5: 18). "
        "Only radius 8 removes the failure (5/66). Region mode changed none of 1,872 decisions: repeats change only the last counter digit, while a real capture carries into the neighbouring digit, which no box around the observed digit covers. "
        "Next candidate: masks attributed to a DOM element's box at capture time. Novelty is <i>not</i> claimed before a literature review.")]

s += [PageBreak(), P("7. How to run it", H1),
      P("<b>Install</b> (Node 18+, Python 3.10+):", B),
      Preformatted("""(cd analysis && npm install)
(cd crawler && npm install)                       # Puppeteer Chrome
(cd crawler && npx puppeteer browsers install firefox)   # only for BROWSER=firefox
(cd baselines/playwright && npm install && npx playwright install chromium firefox)  # baseline only
pip install -r requirements.txt""", Code),
      P("<b>Crawler options</b> (environment variables):", B),
      table([["Variable", "Meaning", "Default"],
             ["START_URL", "where crawling starts", "config.json"],
             ["RUN_LABEL", "session name prefix: results/&lt;label&gt;-&lt;date&gt;", "none"],
             ["URLS_FILE", "JSON list of URLs or {url, stateLabel}; no link following", "off"],
             ["STATE_LABEL / IDENTITY_POLICY", "declared state label; url-v2 or url-v2-hash", "default / url-v2"],
             ["RECAPTURE / RECAPTURE_WAIT", "max re-shots while not ready; wait in ms", "0 / 2000"],
             ["REPEAT", "A/A captures per page (1..20)", "1"],
             ["BROWSER", "chrome or firefox", "chrome"],
             ["OUTPUT_DIR", "where sessions are written", "../results"],
             ["WAIT_TIME, MAX_DEPTH, SCREENSHOT_LIMIT", "settle wait ms, link depth, page cap", "30000, 3, 20"]], [52, 92, 32]),
      Spacer(1, 6),
      P("<b>Everyday use</b>: capture, compare, audit:", B),
      Preformatted("""(cd crawler && START_URL=http://localhost:3000 RUN_LABEL=mysite RECAPTURE=2 node index.js)
#   ... deploy the change, run the same command again ...
(cd analysis && node visual_diff_v5.js --ref "mysite-<date1>" --cur "mysite-<date2>" --out mysite)
(cd analysis && node ssim_compare.js --results ../results \\
   --ref "mysite-<date1>" --cur "mysite-<date2>" --out mysite)        # optional SSIM
python3 -m evl audit --ref "results/mysite-<date1>" --cur "results/mysite-<date2>" \\
  --records results/visual_diffs_v5/mysite/visual_diff_summary.json \\
  --require-capture-evidence --require-complete --out audit.json --markdown audit.md
python3 -m evl noise --session "results/mysite-<date1>" --out noise_review   # needs REPEAT>=2""", Code),
      P("<b>From just a URL</b>: on GitHub open Actions, then <i>Visual check</i>, then <i>Run workflow</i>, and paste the URL. It installs the tools, keeps a baseline per URL and browser "
        "(first run: captured with A/A repeats, so that run is an A/A check), captures again with bounded recapture, runs the pixel diff, SSIM, the audit and the noise review, "
        "writes a per-page table to the job summary and uploads everything as an artifact. Inputs: url, max_pages (10), max_depth (1), browser, new_baseline, policy. Locally:", B),
      Preformatted("""bash scripts/visual_check.sh https://your.app      # results in avq-work/out/summary.md""", Code),
      P("<b>Synthetic benchmark and all tables</b>:", B),
      Preformatted("""python3 -m benchmark.build --apps 4 --force          # ~25 min, real browsers
python3 -m experiments.run                           # -> experiments/out/units.json
python3 -m experiments.tables --stage dev            # select on dev apps
python3 -m experiments.freeze                        # freeze.json
python3 -m experiments.tables --stage test           # -> experiments/out/tables_test.md
python3 -m benchmark.build --apps 2 --browser firefox --out benchmark/out_firefox --force
bash scripts/reproduce.sh repro                      # everything above plus tests, one command
docker build -t autovisqa . && docker run --rm -v "$PWD/repro:/avq/repro" autovisqa""", Code),
      P("<b>Natural cohort</b> (applications you are authorised to test; see docs/COHORT.md):", B),
      Preformatted("""python3 -m cohort.run --spec apps/<app>.json --out cohort_out/<app>
python3 -m cohort.compare --cohort cohort_out/<app>""", Code),
      P("<b>Tests and CI</b>:", B),
      Preformatted("""python3 -m unittest discover -s tests
AVQ_BROWSER_TESTS=1 python3 -m unittest tests.test_cohort        # real Chrome + Firefox
(cd analysis && node --test visual_diff_v5.test.mjs capture_contract.test.mjs ssim_compare.test.mjs)
(cd crawler && node --test fileBase.test.mjs)
(cd baselines/playwright && node --test run.test.mjs)
# GitHub: uses: ./.github/actions/evl-audit  with ref, cur, records, policy""", Code),
      table([["Folder", "Contents"],
             ["crawler/", "Puppeteer crawler (Chrome/Firefox, recapture, repeats, URL lists); legacy v3.9 kept for the pilot"],
             ["analysis/", "v5 diff backend, capture_contract.js, ssim_compare.js, older back-ends, tests"],
             ["evl/", "audit.py, capture.py, noise.py, noise_regions.py, core.py (legacy), CLI (audit, noise, validate)"],
             ["baselines/playwright/", "Playwright toHaveScreenshot adapter"],
             ["benchmark/", "sites.py (local apps), build.py (captures, faults, verification, comparators), annotations.py"],
             ["experiments/", "run.py, detectors.py, tables.py, freeze.py, stats.py, config.json"],
             ["cohort/", "run.py (collect from git versions), compare.py (pair, compare, label sheets)"],
             ["scripts/, Dockerfile", "reproduce.sh, visual_check.sh, make_features_pdf.py; reproduction image"],
             ["tests/", "Python tests incl. shared fixtures in tests/fixtures/capture_contract.json"],
             ["docs/, paper/", "evidence contract, benchmark, cohort, A/A idea; research plan, claim map, protocol, readiness"]], [36, 140])]

s += [P("8. Verification and current limits", H1),
      P("<b>Executed locally on 23 December 2026:</b> 162 Python tests (1 skipped by default: the real-browser cohort test, which passed separately), 11 analysis, 4 crawler and 2 Playwright-adapter tests. "
        "The 52-case Chrome benchmark and a 26-case Firefox benchmark were built with real browsers and run through every method. The audit action was run locally under three policies. Nothing has been committed."),
      P("<b>Not done:</b>")] + bullets([
    "Docker image not built (no Docker daemon on the build machine); hosted CI not run.",
    "A natural-failure cohort across independent applications, independent human labels, held-out evaluation on real applications, a literature review, an independent reproduction and the manuscript.",
    "State labels are declared, not observed; readiness thresholds are uncalibrated on real applications; IDNA edge cases and IPv6 hosts are unsupported as identities.",
    "Archives should be immutable during an audit; there is no filesystem lock. Existing records without the contract need regeneration, not relabeling."]) + [
    Spacer(1, 4), P("See " + mono("IMPLEMENTATION_STATUS.md") + " and " + mono("paper/SUBMISSION_READINESS.md") + " for the authoritative status.")]

doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=17 * mm,
                        title="AutoVisQA: new features and how the application works", author="")
doc.build(s, onFirstPage=footer, onLaterPages=footer)
print(OUT)
