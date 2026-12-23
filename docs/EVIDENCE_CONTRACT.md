# Evidence audit contract, version 1 (audit report 1.1.0)

`python -m evl audit` is the additive research interface. `python -m evl validate` and `evl.core` retain the historical semantics used by the pilot. Audit reports have their own `audit_version`; this is independent of the legacy package/report version.

## Outcomes and coverage

| Outcome | Meaning |
|---|---|
| `CONSISTENT_UNDER_CHECKS` | Every required check passed for the declared identity, full images, and supported record contract; this does not establish correct application state or the absence of a visual regression |
| `INCONSISTENT` | A deterministic contradiction or ambiguity was found, including a malformed record under the required schema |
| `SUSPECT` | Metadata suggests a possible capture problem; the heuristics are not ground truth |
| `UNVERIFIED` | Required evidence or supported checks are missing, or the comparison covers only part of the images |

Precedence is inconsistent, suspect, unverified, then consistent. All findings collected before an early return remain in `reasons`. `checks` records `PASS`, `FAIL`, or `SKIPPED`; a skipped check never contributes to completeness. Dependency failures can prevent later checks from running. A metadata check can finish successfully while producing suspicion signals; those signals remain visible and prevent completeness.

`summary.complete` is true only for a nonempty run with every identity consistent and no run-level issues. It refers to these checks, not semantic page correctness. Unmatched records, duplicate identities, capture errors and unmatched pages remain visible. All original manifest attempts and records are included with indices, even where ambiguity prevents pairing. Attempt counts and unique-identity counts are different denominators.

## Comparison record

The updated `analysis/visual_diff_v5.js` emits `comparisonContract` with these supported values:

```json
{
  "version": 1,
  "backend": "pixelmatch",
  "backendVersion": "5.3.0",
  "representation": "rgba8",
  "domain": "top-left-overlap",
  "preprocessing": "none",
  "mask": "none",
  "metric": "changed-pixel-count",
  "threshold": 0.1,
  "includeAA": true
}
```

The actual installed backend version is emitted. The auditor currently supports 5.3.0 only; another version remains unverified until its behavior is evaluated. Threshold must be finite in [0,1], and `includeAA` must be boolean. Extra contract fields are not silently ignored: the contract becomes unsupported. `tool` is descriptive metadata; `comparisonContract` is authoritative for arithmetic-check semantics.

Records require nonempty `normalizedUrl`, `refFile`, `curFile`, `refSession`, and `curSession`; lowercase 64-digit `refSha256` and `curSha256`; positive integer `width`, `height`, and `totalPixels`; two-element positive-integer `refSize` and `curSize`; boolean `cropped`; nonnegative integer `diffPixels`; and finite `diffPercent` in [0,100]. Integer fields must fit JavaScript's safe integer range. Booleans and numeric strings are not counts.

The runtime validator additionally enforces area equality, count bounds, percentage agreement within four-decimal rounding (0.000050001 percentage points), input dimensions, session/file correspondence, and input-file digests. Duplicate JSON keys and nonfinite JSON constants are rejected as input errors.

Records without the required fields fail the record schema. Records with all required fields but absent or unknown comparison semantics are unverified. Do not attach a contract to old records merely to make them pass; regenerate them from their actual inputs and settings.

## Arithmetic scope

Images must currently be PNG files with an 8-bit source depth, decoded to RGBA. Other formats/depths remain unverified. The audit counts pixels with any unequal RGBA channel in the same common top-left rectangle as the backend. Including alpha avoids treating alpha-only differences as impossible reports.

For this supported backend contract, the reported count cannot exceed the number of unequal RGBA pixels. Passing this bound is necessary but not sufficient for correct counting. The audit does not rerun pixelmatch or establish equality with its output. It does not apply this rule to SSIM or other perceptual/region scores.

File digests are computed from the same bytes decoded by the auditor. Capture archives should be immutable during an audit; manifests and records are read once, but the command does not lock the filesystem. File correspondence does not prove correct URL, rendering readiness, authentication, or intended page state.

`coverage` reports overlap dimensions, pixel count, fractions of each input image, and whether both full images are covered. Arithmetic may pass for a cropped overlap while the overall pair remains unverified or suspect.

## Identity and metadata limits

By default, identity uses the manifest's declared `normalizedUrl`, falling back to the historical normalizer. Duplicate declared identities are rejected instead of selecting the last entry. The versioned policy below is verified only with `--require-capture-evidence`.

Available manifest width, height, byte length and digest are checked against the file. Height/size ratios, small-file floor and per-session timing outliers are heuristics; two signals produce suspicion, not a conclusive capture-failure label. A small blank-looking file alone does not prove invalidity.

Without `--require-capture-evidence`, readiness, redirects, browser compatibility, intended state and viewport semantics are not validated. Even with it, both images may depict the same wrong page and still be internally consistent: the capture contract checks *recorded evidence*, not that the application showed the intended content. This limitation must remain explicit in research claims.

`--metadata-only` skips digest comparisons and arithmetic and can never produce a complete audit. It still decodes images to check readability/dimensions, so it is not a reproduction of the pilot's metadata timing benchmark.

## Capture contract (opt in)

`python -m evl audit --require-capture-evidence` (API: `audit_sessions(..., capture_evidence=True)`) adds three checks per pair, `state_identity`, `readiness` and `environment`, to completeness. `crawler/index.js` and `analysis/visual_diff_v5.js` emit the evidence; `analysis/capture_contract.js` and `evl/capture.py` implement the same rules and are checked against `tests/fixtures/capture_contract.json` plus a generated differential test. Without the flag these checks are absent from `checks` and legacy archives keep their milestone-1 outcome.

### Route identity: `url-v2` and `url-v2-hash`

Only absolute `http`/`https` URLs are accepted; anything else raises an error instead of receiving a guessed identity. After trimming ASCII whitespace the input must contain no Unicode separator/control/format characters and no backslash. Userinfo, IPv6 hosts and invalid ports are rejected. Then:

- scheme and host are lowercased; one trailing host dot is dropped; non-ASCII hosts become punycode; the host must match `[a-z0-9]([a-z0-9._-]*[a-z0-9])?`. Default ports (80/443) are dropped, other ports kept without leading zeros.
- path: percent-escapes get uppercase hex, escapes of unreserved characters (`%7E`) are decoded, a `%` not followed by two hex digits becomes `%25`, non-ASCII characters and the ASCII characters `"`, `<`, `>`, backtick, `{` and `}` are UTF-8 percent-encoded, `.`/`..` segments are resolved, all trailing slashes are removed (root stays `/`). Escaped reserved characters such as `%2F` stay escaped. Duplicate slashes are kept.
- query: split on `&`, `+` means space, strict UTF-8 percent-decoding (invalid UTF-8 is an error), parameters named like the session/tracking list (case-insensitive, after decoding) are dropped, the rest re-encoded (unreserved characters literal, everything else `%XX`) and sorted by encoded name then encoded value. `a` and `a=` are the same.
- fragment: dropped under `url-v2`. Under `url-v2-hash` a fragment beginning `/` or `!/` is a hash route and is kept, normalized as path plus query; other fragments (`#top`) are dropped.

The result is idempotent. IDNA beyond ordinary lowercase labels (for example `ß`) is not covered by the shared fixtures and should not be relied on.

### State identity

`stateId = sha256("<policy>\n<route>\n<label>")`, where `label` is `[A-Za-z0-9_.:=-]{1,64}`. The crawler takes the label from `STATE_LABEL`/`stateLabel` (default `default`). **The label is an operator declaration; nothing observes login state, locale or data.** The audit only verifies that both sides declare the same label, that each `stateId` reproduces, and that comparison records carry the same `stateId` (copied by v5 only when both sessions agree).

| Finding | Severity |
|---|---|
| no or unsupported `identityPolicy` on either side, or different policies | `UNVERIFIED` |
| `url` does not reproduce the declared `normalizedUrl`, `stateId` does not reproduce, different labels, `redirected` flag contradicts `finalUrl` | `INCONSISTENT` |
| different final URLs after redirects, unparseable/non-http final URL | `SUSPECT` |
| missing `finalUrl`; record without `stateId` | `UNVERIFIED` |
| record `stateId` differs | `INCONSISTENT` |

### Readiness (`readiness-v1`)

Measured by the crawler immediately before the screenshot, and `heightAfter` immediately after: `readyState`, main-frame `mainStatus`, `pendingRequests`, `networkQuietMs`, `domQuietMs` (since the last DOM mutation), `fonts` (`document.fonts.status`), `imagesTotal`/`imagesIncomplete`, `heightBefore`/`heightAfter`. Not ready means, in this order: `READY_STATE_NOT_COMPLETE`, `HTTP_ERROR_STATUS` (not 2xx), `PENDING_REQUESTS`, `NETWORK_NOT_QUIET` (<500 ms), `DOM_NOT_QUIET` (<500 ms), `FONTS_NOT_LOADED`, `IMAGES_INCOMPLETE`, `HEIGHT_CHANGED`. Absent or unsupported-policy evidence is `UNVERIFIED`, malformed evidence is `INCONSISTENT`, and not-ready evidence is `SUSPECT`. The thresholds are conservative defaults, not calibrated values. Pages with long-polling requests, lazy images below the fold, or broken images will be reported as not ready; that is the evidence, not a verdict that the page is wrong. The crawler never retries or filters a capture based on readiness.

### Environment

`browser` (product and major version), `platform`, `deviceScaleFactor`, `viewport`, `locale`, `timezone` and `headless` must match between sessions. Missing is `UNVERIFIED`, malformed `INCONSISTENT`, a mismatch `SUSPECT` (pixels may differ for reasons unrelated to the application). Fonts installed on the machine are not recorded, so identical environment fields do not guarantee identical rendering.

### Attempt roles (recapture and repeats)

Manifest entries may carry `role`: `primary` (default when absent), `superseded` (an earlier attempt replaced by bounded recapture, `RECAPTURE=n`), or `repeat` (an A/A repeat capture, `REPEAT=k`). Only primary entries are paired by v5, SSIM, the legacy validator and the audit. The others stay in the report: per-pair `other_attempts` lists them with their readiness codes, and the summary counts `superseded_attempts` and `repeat_captures`. An unknown role is an input error. An identity that has only non-primary entries appears as an unmatched page instead of disappearing. Recapture is bounded and its trigger is only the recorded readiness evidence; it cannot hide a capture, because every attempt stays in the manifest.

### Migration

Sessions from earlier crawlers keep working without the flag. With it they are `UNVERIFIED`; recapture rather than adding fields by hand. Identities from earlier crawlers and `url-v2` can differ for URLs with default ports, dot segments, escapes or tied query keys, which then appear as unmatched pages. Do not mix policies in one comparison.

## CLI policy

```bash
python -m evl audit \
  --ref results/reference-session \
  --cur results/current-session \
  --records results/visual_diffs_v5/run/visual_diff_summary.json \
  --out audit.json --require-complete
```

Exit 0: requested policy passed (without a policy flag, inspection only).

Exit 1: `--fail-on-inconsistent` found an inconsistency, or `--require-complete` found any unresolved evidence, suspicion, inconsistency or empty run.

Exit 2: input/IO/argument error. Invalid JSON, absent manifest and unwritable output are examples.

Strict completeness is a deliberately conservative CI policy, not an empirical claim that every excluded pair is invalid. Preserve the report and inspect or recapture unresolved cases.

## Reproduction

```bash
python3 -m unittest discover -s tests -v
(cd analysis && node --test visual_diff_v5.test.mjs)
(cd crawler && node --test fileBase.test.mjs)
(cd analysis && node --test capture_contract.test.mjs)
```

`tests/test_capture_contract.py` checks the Python side against the same fixtures and compares both implementations on about 1,500 generated URLs (each under both policies).

`tests/test_audit.py` includes a real Node-backend-to-Python integration test using temporary synthetic inputs. It requires Node and installed analysis dependencies; a dedicated CI job installs both runtimes. These fixtures test functional correctness, not research effectiveness.
