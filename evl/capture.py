"""Capture contract: explicit page-state identity, readiness and environment evidence.

The JavaScript twin is analysis/capture_contract.js. Both are checked against
tests/fixtures/capture_contract.json. Semantics are specified in
docs/EVIDENCE_CONTRACT.md; this module never claims a page is *correct*, only
that declared identity is reproducible and recorded evidence is consistent.
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata

from .core import SESSION_PARAMS

IDENTITY_POLICIES = ("url-v2", "url-v2-hash")
READINESS_POLICY = "readiness-v1"
MIN_NETWORK_QUIET_MS = 500
MIN_DOM_QUIET_MS = 500

_ASCII_WS = " \t\r\n\f\v"
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_PATH_ENCODE = frozenset('"<>`{}')
_HEX = frozenset("0123456789abcdefABCDEF")
_URL_RE = re.compile(r"(?i)\A(https?)://([^/?#]*)([^?#]*)(?:\?([^#]*))?(?:#(.*))?\Z", re.DOTALL)
_HOST_RE = re.compile(r"\A[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?\Z")
_LABEL_RE = re.compile(r"\A[A-Za-z0-9_.:=-]{1,64}\Z")
_BROWSER_RE = re.compile(r"\A([A-Za-z][A-Za-z ]*)/(\d+)(?:\.\d+)*\Z")


def _pct(data: bytes) -> str:
    return "".join(chr(b) if chr(b) in _UNRESERVED else f"%{b:02X}" for b in data)


def _is_escape(text: str, i: int) -> bool:
    return text[i] == "%" and i + 2 < len(text) and text[i + 1] in _HEX and text[i + 2] in _HEX


def _percent_decode(text: str) -> bytes:
    """Lenient percent-decoding to bytes: a '%' without two hex digits stays literal."""
    out, i = bytearray(), 0
    while i < len(text):
        if _is_escape(text, i):
            out.append(int(text[i + 1:i + 3], 16))
            i += 3
        else:
            out.extend(text[i].encode("utf-8"))
            i += 1
    return bytes(out)


def _encode_component(text: str) -> str:
    """Path/hash-route segment: uppercase escapes, decode unreserved escapes, encode the rest."""
    out, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch == "%":
            if _is_escape(text, i):
                byte = int(text[i + 1:i + 3], 16)
                out.append(chr(byte) if chr(byte) in _UNRESERVED else f"%{byte:02X}")
                i += 3
            else:
                out.append("%25")
                i += 1
        elif ord(ch) > 0x7E or ch in _PATH_ENCODE:
            out.append("".join(f"%{b:02X}" for b in ch.encode("utf-8")))
            i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _normalize_path(path: str) -> str:
    segments = [_encode_component(s) for s in (path or "/").split("/")[1:]]
    out = []
    for seg in segments:
        if seg == ".":
            continue
        if seg == "..":
            if out:
                out.pop()
            continue
        out.append(seg)
    return "/" + "/".join(out).rstrip("/")


def _normalize_query(query: str | None) -> str:
    pairs = []
    for part in (query or "").split("&"):
        if not part:
            continue
        name, _, value = part.partition("=")
        decoded = []
        for piece in (name, value):
            raw = _percent_decode(piece.replace("+", " "))
            decoded.append(raw.decode("utf-8"))  # strict: invalid UTF-8 -> ValueError
        if decoded[0].lower() in SESSION_PARAMS:
            continue
        pairs.append((_pct(decoded[0].encode("utf-8")), _pct(decoded[1].encode("utf-8"))))
    return "&".join(f"{k}={v}" for k, v in sorted(pairs))


def _normalize_host(host: str) -> str:
    host = host.lower()
    if host.endswith("."):
        host = host[:-1]
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise ValueError(f"Invalid host: {exc}") from None
    if not _HOST_RE.match(host):
        raise ValueError("Invalid host")
    return host


def normalize_url_v2(raw: str, policy: str = "url-v2") -> str:
    """Canonical route identity. Raises ValueError for anything outside the contract."""
    if policy not in IDENTITY_POLICIES:
        raise ValueError(f"Unsupported identity policy: {policy}")
    if not isinstance(raw, str):
        raise ValueError("URL must be a string")
    text = raw.strip(_ASCII_WS)
    if "\\" in text or any(unicodedata.category(c)[0] in "ZC" for c in text):
        raise ValueError("URL contains whitespace, control, format or backslash characters")
    match = _URL_RE.match(text)
    if not match:
        raise ValueError("Only absolute http(s) URLs are supported")
    scheme, authority, path, query, fragment = match.groups()
    scheme = scheme.lower()
    if "@" in authority or "[" in authority or "]" in authority:
        raise ValueError("Userinfo and IPv6 hosts are not supported")
    host, sep, port = authority.rpartition(":") if ":" in authority else (authority, "", "")
    if sep and port and not (port.isascii() and port.isdigit() and len(port) <= 8 and 1 <= int(port) <= 65535):
        raise ValueError("Invalid port")
    if not host:
        raise ValueError("Missing host")
    port_text = "" if not port or int(port) == {"http": 80, "https": 443}[scheme] else str(int(port))
    out = f"{scheme}://{_normalize_host(host)}{':' + port_text if port_text else ''}{_normalize_path(path)}"
    normalized_query = _normalize_query(query)
    if normalized_query:
        out += "?" + normalized_query
    if policy == "url-v2-hash" and fragment is not None and (fragment.startswith("/") or fragment.startswith("!/")):
        bang = "!" if fragment.startswith("!") else ""
        body = fragment[len(bang):]
        hpath, _, hquery = body.partition("?")
        hq = _normalize_query(hquery)
        out += "#" + bang + _normalize_path(hpath) + ("?" + hq if hq else "")
    return out


def state_id(policy: str, route: str, label: str = "default") -> str:
    """SHA-256 of 'policy\\nroute\\nlabel'. The label is an operator declaration, not observed state."""
    if policy not in IDENTITY_POLICIES:
        raise ValueError(f"Unsupported identity policy: {policy}")
    if not isinstance(route, str) or not route:
        raise ValueError("route must be a nonempty string")
    if not isinstance(label, str) or not _LABEL_RE.match(label):
        raise ValueError("state label must match [A-Za-z0-9_.:=-]{1,64}")
    return hashlib.sha256(f"{policy}\n{route}\n{label}".encode("utf-8")).hexdigest()


def valid_label(label) -> bool:
    return isinstance(label, str) and bool(_LABEL_RE.match(label))


# ---- readiness -------------------------------------------------------------

def _is_int(value, minimum=0):
    return type(value) is int and minimum <= value <= 2**53 - 1


def _is_quiet(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def readiness_problems(ev: dict) -> list:
    bad = []
    if ev.get("readyState") not in ("loading", "interactive", "complete"):
        bad.append("readyState")
    if not _is_int(ev.get("mainStatus"), 100) or ev["mainStatus"] > 599:
        bad.append("mainStatus")
    if not _is_int(ev.get("pendingRequests")):
        bad.append("pendingRequests")
    for key in ("networkQuietMs", "domQuietMs"):
        if not _is_quiet(ev.get(key)):
            bad.append(key)
    if ev.get("fonts") not in ("loaded", "loading", "unsupported"):
        bad.append("fonts")
    if not _is_int(ev.get("imagesTotal")):
        bad.append("imagesTotal")
    if not _is_int(ev.get("imagesIncomplete")) or ("imagesTotal" not in bad and ev["imagesIncomplete"] > ev["imagesTotal"]):
        bad.append("imagesIncomplete")
    for key in ("heightBefore", "heightAfter"):
        if not _is_int(ev.get(key)):
            bad.append(key)
    return bad


def evaluate_readiness(ev, min_network_quiet_ms=MIN_NETWORK_QUIET_MS, min_dom_quiet_ms=MIN_DOM_QUIET_MS) -> dict:
    """Returns {'status': READY|NOT_READY|UNKNOWN|MALFORMED, 'codes': [...]}.

    The quiet-time limits are parameters only for sensitivity analysis; the contract value (and the
    JavaScript twin) use the defaults.
    """
    if ev is None:
        return {"status": "UNKNOWN", "codes": ["READINESS_MISSING"]}
    if not isinstance(ev, dict):
        return {"status": "MALFORMED", "codes": ["readiness"]}
    if ev.get("policy") != READINESS_POLICY:
        return {"status": "UNKNOWN", "codes": ["READINESS_POLICY_UNSUPPORTED"]}
    bad = readiness_problems(ev)
    if bad:
        return {"status": "MALFORMED", "codes": bad}
    codes = []
    if ev["readyState"] != "complete":
        codes.append("READY_STATE_NOT_COMPLETE")
    if not 200 <= ev["mainStatus"] <= 299:
        codes.append("HTTP_ERROR_STATUS")
    if ev["pendingRequests"] > 0:
        codes.append("PENDING_REQUESTS")
    if ev["networkQuietMs"] < min_network_quiet_ms:
        codes.append("NETWORK_NOT_QUIET")
    if ev["domQuietMs"] < min_dom_quiet_ms:
        codes.append("DOM_NOT_QUIET")
    if ev["fonts"] == "loading":
        codes.append("FONTS_NOT_LOADED")
    if ev["imagesIncomplete"] > 0:
        codes.append("IMAGES_INCOMPLETE")
    if ev["heightBefore"] != ev["heightAfter"]:
        codes.append("HEIGHT_CHANGED")
    return {"status": "NOT_READY" if codes else "READY", "codes": codes}


# ---- environment -----------------------------------------------------------

def environment_problems(env) -> list:
    if not isinstance(env, dict):
        return ["environment"]
    bad = []
    if not isinstance(env.get("browser"), str) or not _BROWSER_RE.match(env["browser"]):
        bad.append("browser")
    for key in ("platform", "locale", "timezone"):
        if not isinstance(env.get(key), str) or not env[key].strip():
            bad.append(key)
    dsf = env.get("deviceScaleFactor")
    if type(dsf) not in (int, float) or not math.isfinite(dsf) or dsf <= 0:
        bad.append("deviceScaleFactor")
    vp = env.get("viewport")
    if not isinstance(vp, dict) or not _is_int(vp.get("width"), 1) or not _is_int(vp.get("height"), 1):
        bad.append("viewport")
    if type(env.get("headless")) is not bool:
        bad.append("headless")
    return bad


def environment_mismatches(a: dict, b: dict) -> list:
    """Fields that may change rendering. Both environments must already be valid."""
    out = []
    ma, mb = _BROWSER_RE.match(a["browser"]), _BROWSER_RE.match(b["browser"])
    if ma.group(1) != mb.group(1) or ma.group(2) != mb.group(2):
        out.append("browser")
    for key in ("platform", "deviceScaleFactor"):
        if a[key] != b[key]:
            out.append(key)
    if a["viewport"]["width"] != b["viewport"]["width"] or a["viewport"]["height"] != b["viewport"]["height"]:
        out.append("viewport")
    for key in ("locale", "timezone", "headless"):
        if a[key] != b[key]:
            out.append(key)
    return out
