/**
 * Capture contract: explicit page-state identity, readiness and environment evidence.
 * Python twin: evl/capture.py. Both are checked against tests/fixtures/capture_contract.json.
 * Semantics: docs/EVIDENCE_CONTRACT.md. This module only uses Node built-ins so the
 * crawler can import it without extra dependencies.
 */
import crypto from "node:crypto";
import { domainToASCII } from "node:url";

export const IDENTITY_POLICIES = ["url-v2", "url-v2-hash"];
export const READINESS_POLICY = "readiness-v1";
export const MIN_NETWORK_QUIET_MS = 500;
export const MIN_DOM_QUIET_MS = 500;

const SESSION_PARAMS = new Set(["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
  "gclid", "fbclid", "_ga", "sessionid", "sid", "ts", "cachebust"]);
const UNRESERVED = /^[A-Za-z0-9\-._~]$/;
const PATH_ENCODE = new Set(['"', "<", ">", "`", "{", "}"]);
const HEX = /^[0-9a-fA-F]$/;
const URL_RE = /^(https?):\/\/([^/?#]*)([^?#]*)(?:\?([^#]*))?(?:#([\s\S]*))?$/i;
const HOST_RE = /^[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?$/;
const LABEL_RE = /^[A-Za-z0-9_.:=-]{1,64}$/;
const BROWSER_RE = /^([A-Za-z][A-Za-z ]*)\/(\d+)(?:\.\d+)*$/;
const encoder = new TextEncoder();
const strictDecoder = new TextDecoder("utf-8", { fatal: true });

const hex2 = (b) => "%" + b.toString(16).toUpperCase().padStart(2, "0");
const pct = (bytes) => [...bytes].map((b) => (UNRESERVED.test(String.fromCharCode(b)) ? String.fromCharCode(b) : hex2(b))).join("");
const isEscape = (t, i) => t[i] === "%" && i + 2 < t.length && HEX.test(t[i + 1]) && HEX.test(t[i + 2]);

function percentDecode(text) {
  const out = [];
  for (let i = 0; i < text.length;) {
    if (isEscape(text, i)) { out.push(parseInt(text.slice(i + 1, i + 3), 16)); i += 3; }
    else { const ch = String.fromCodePoint(text.codePointAt(i)); out.push(...encoder.encode(ch)); i += ch.length; }
  }
  return Uint8Array.from(out);
}

function encodeComponent(text) {
  let out = "";
  for (let i = 0; i < text.length;) {
    const ch = String.fromCodePoint(text.codePointAt(i));
    if (ch === "%") {
      if (isEscape(text, i)) {
        const byte = parseInt(text.slice(i + 1, i + 3), 16);
        out += UNRESERVED.test(String.fromCharCode(byte)) ? String.fromCharCode(byte) : hex2(byte);
        i += 3;
      } else { out += "%25"; i += 1; }
    } else if (ch.codePointAt(0) > 0x7e || PATH_ENCODE.has(ch)) {
      out += [...encoder.encode(ch)].map(hex2).join(""); i += ch.length;
    } else { out += ch; i += ch.length; }
  }
  return out;
}

function normalizePath(path) {
  const out = [];
  for (const seg of (path || "/").split("/").slice(1).map(encodeComponent)) {
    if (seg === ".") continue;
    if (seg === "..") { out.pop(); continue; }
    out.push(seg);
  }
  return "/" + out.join("/").replace(/\/+$/, "");
}

function normalizeQuery(query) {
  const pairs = [];
  for (const part of (query || "").split("&")) {
    if (!part) continue;
    const eq = part.indexOf("=");
    const [name, value] = (eq < 0 ? [part, ""] : [part.slice(0, eq), part.slice(eq + 1)])
      .map((piece) => strictDecoder.decode(percentDecode(piece.replace(/\+/g, " "))));
    if (SESSION_PARAMS.has(name.toLowerCase())) continue;
    pairs.push([pct(encoder.encode(name)), pct(encoder.encode(value))]);
  }
  pairs.sort(([a, x], [b, y]) => (a < b ? -1 : a > b ? 1 : x < y ? -1 : x > y ? 1 : 0));
  return pairs.map(([k, v]) => `${k}=${v}`).join("&");
}

function normalizeHost(host) {
  host = host.toLowerCase();
  if (host.endsWith(".")) host = host.slice(0, -1);
  if (/[^\x00-\x7f]/.test(host)) {
    host = domainToASCII(host);
    if (!host) throw new Error("Invalid host");
  }
  if (!HOST_RE.test(host)) throw new Error("Invalid host");
  return host;
}

/** Canonical route identity. Throws for anything outside the contract. */
export function normalizeUrlV2(raw, policy = "url-v2") {
  if (!IDENTITY_POLICIES.includes(policy)) throw new Error(`Unsupported identity policy: ${policy}`);
  if (typeof raw !== "string") throw new Error("URL must be a string");
  const text = raw.replace(/^[ \t\r\n\f\v]+|[ \t\r\n\f\v]+$/g, "");
  if (text.includes("\\") || /[\p{Z}\p{C}]/u.test(text)) {
    throw new Error("URL contains whitespace, control, format or backslash characters");
  }
  const match = URL_RE.exec(text);
  if (!match) throw new Error("Only absolute http(s) URLs are supported");
  const scheme = match[1].toLowerCase();
  const [authority, path, query, fragment] = [match[2], match[3], match[4], match[5]];
  if (/[@[\]]/.test(authority)) throw new Error("Userinfo and IPv6 hosts are not supported");
  const colon = authority.lastIndexOf(":");
  const host = colon < 0 ? authority : authority.slice(0, colon);
  const port = colon < 0 ? "" : authority.slice(colon + 1);
  if (port && !(/^[0-9]{1,8}$/.test(port) && Number(port) >= 1 && Number(port) <= 65535)) throw new Error("Invalid port");
  if (!host) throw new Error("Missing host");
  const portText = !port || Number(port) === (scheme === "http" ? 80 : 443) ? "" : String(Number(port));
  let out = `${scheme}://${normalizeHost(host)}${portText ? ":" + portText : ""}${normalizePath(path)}`;
  const nq = normalizeQuery(query);
  if (nq) out += "?" + nq;
  if (policy === "url-v2-hash" && fragment !== undefined && (fragment.startsWith("/") || fragment.startsWith("!/"))) {
    const bang = fragment.startsWith("!") ? "!" : "";
    const body = fragment.slice(bang.length);
    const q = body.indexOf("?");
    const hq = normalizeQuery(q < 0 ? "" : body.slice(q + 1));
    out += "#" + bang + normalizePath(q < 0 ? body : body.slice(0, q)) + (hq ? "?" + hq : "");
  }
  return out;
}

export const validLabel = (label) => typeof label === "string" && LABEL_RE.test(label);

/** SHA-256 of "policy\nroute\nlabel". The label is an operator declaration, not observed state. */
export function stateId(policy, route, label = "default") {
  if (!IDENTITY_POLICIES.includes(policy)) throw new Error(`Unsupported identity policy: ${policy}`);
  if (typeof route !== "string" || !route) throw new Error("route must be a nonempty string");
  if (!validLabel(label)) throw new Error("state label must match [A-Za-z0-9_.:=-]{1,64}");
  return crypto.createHash("sha256").update(`${policy}\n${route}\n${label}`, "utf8").digest("hex");
}

// ---- readiness --------------------------------------------------------------

const isInt = (v, min = 0) => Number.isInteger(v) && v >= min && v <= Number.MAX_SAFE_INTEGER;
const isQuiet = (v) => typeof v === "number" && Number.isFinite(v) && v >= 0;
const isPlainObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

export function readinessProblems(ev) {
  const bad = [];
  if (!["loading", "interactive", "complete"].includes(ev.readyState)) bad.push("readyState");
  if (!isInt(ev.mainStatus, 100) || ev.mainStatus > 599) bad.push("mainStatus");
  if (!isInt(ev.pendingRequests)) bad.push("pendingRequests");
  for (const key of ["networkQuietMs", "domQuietMs"]) if (!isQuiet(ev[key])) bad.push(key);
  if (!["loaded", "loading", "unsupported"].includes(ev.fonts)) bad.push("fonts");
  if (!isInt(ev.imagesTotal)) bad.push("imagesTotal");
  if (!isInt(ev.imagesIncomplete) || (!bad.includes("imagesTotal") && ev.imagesIncomplete > ev.imagesTotal)) bad.push("imagesIncomplete");
  for (const key of ["heightBefore", "heightAfter"]) if (!isInt(ev[key])) bad.push(key);
  return bad;
}

/** Returns { status: READY|NOT_READY|UNKNOWN|MALFORMED, codes: [...] }. */
export function evaluateReadiness(ev) {
  if (ev === null || ev === undefined) return { status: "UNKNOWN", codes: ["READINESS_MISSING"] };
  if (!isPlainObject(ev)) return { status: "MALFORMED", codes: ["readiness"] };
  if (ev.policy !== READINESS_POLICY) return { status: "UNKNOWN", codes: ["READINESS_POLICY_UNSUPPORTED"] };
  const bad = readinessProblems(ev);
  if (bad.length) return { status: "MALFORMED", codes: bad };
  const codes = [];
  if (ev.readyState !== "complete") codes.push("READY_STATE_NOT_COMPLETE");
  if (ev.mainStatus < 200 || ev.mainStatus > 299) codes.push("HTTP_ERROR_STATUS");
  if (ev.pendingRequests > 0) codes.push("PENDING_REQUESTS");
  if (ev.networkQuietMs < MIN_NETWORK_QUIET_MS) codes.push("NETWORK_NOT_QUIET");
  if (ev.domQuietMs < MIN_DOM_QUIET_MS) codes.push("DOM_NOT_QUIET");
  if (ev.fonts === "loading") codes.push("FONTS_NOT_LOADED");
  if (ev.imagesIncomplete > 0) codes.push("IMAGES_INCOMPLETE");
  if (ev.heightBefore !== ev.heightAfter) codes.push("HEIGHT_CHANGED");
  return { status: codes.length ? "NOT_READY" : "READY", codes };
}

// ---- environment ------------------------------------------------------------

export function environmentProblems(env) {
  if (!isPlainObject(env)) return ["environment"];
  const bad = [];
  if (typeof env.browser !== "string" || !BROWSER_RE.test(env.browser)) bad.push("browser");
  for (const key of ["platform", "locale", "timezone"]) {
    if (typeof env[key] !== "string" || !env[key].trim()) bad.push(key);
  }
  if (typeof env.deviceScaleFactor !== "number" || !Number.isFinite(env.deviceScaleFactor) || env.deviceScaleFactor <= 0) bad.push("deviceScaleFactor");
  const vp = env.viewport;
  if (!isPlainObject(vp) || !isInt(vp.width, 1) || !isInt(vp.height, 1)) bad.push("viewport");
  if (typeof env.headless !== "boolean") bad.push("headless");
  return bad;
}

/** Fields that may change rendering. Both environments must already be valid. */
export function environmentMismatches(a, b) {
  const out = [];
  const ma = BROWSER_RE.exec(a.browser), mb = BROWSER_RE.exec(b.browser);
  if (ma[1] !== mb[1] || ma[2] !== mb[2]) out.push("browser");
  for (const key of ["platform", "deviceScaleFactor"]) if (a[key] !== b[key]) out.push(key);
  if (a.viewport.width !== b.viewport.width || a.viewport.height !== b.viewport.height) out.push("viewport");
  for (const key of ["locale", "timezone", "headless"]) if (a[key] !== b[key]) out.push(key);
  return out;
}
