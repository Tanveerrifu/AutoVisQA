"""Deterministic local applications for the synthetic benchmark.

Each application (id + seed) has its own palette, copy and card count. The server renders one
application in one *mode* at a time; the build driver sets the mode before each capture. Every page
carries a visitor counter that changes on each request: benign dynamics that exist in all modes,
including the unchanged control.

Modes
  base              reference behaviour
  css_style         genuine regression, same page height (colours, hidden element, shifted button)
  css_layout        genuine regression that changes page height (cards stack in one column)
  delayed_fetch     main content arrives through a slow network request (visible to readiness evidence)
  delayed_timer     main content arrives through a timer only (invisible to readiness evidence)
  missing_asset     stylesheet and logo return 404
  other_state       a logged-in rendering of the same URLs
  wrong_page        /products.html serves the home page content with status 200
  redirect_login    /products.html redirects to /login.html
"""
from __future__ import annotations

import html
import json
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODES = ("base", "css_style", "css_layout", "delayed_fetch", "delayed_timer", "missing_asset",
         "other_state", "wrong_page", "redirect_login")
PAGES = ("/", "/products.html", "/contact.html")
LATE_MS = 2500

WORDS = ["Harbor", "Quartz", "Meadow", "Lantern", "Summit", "Cobalt", "Willow", "Ember", "Atlas", "Juniper",
         "Nimbus", "Tundra", "Saffron", "Orchid", "Pioneer", "Vertex"]


def app_spec(app_id: str, seed: int) -> dict:
    rng = random.Random(f"{seed}:{app_id}")
    hue = rng.randrange(0, 360)
    words = rng.sample(WORDS, 8)
    return {"id": app_id, "name": f"{words[0]} {words[1]}", "hue": hue, "cards": rng.randint(3, 6),
            "radius": rng.choice([2, 6, 12]), "base_px": rng.choice([15, 16, 17]),
            "items": words[2:], "visits_start": rng.randrange(100, 8000)}


def css(spec: dict, mode: str) -> str:
    h = spec["hue"]
    accent = f"hsl({h} 65% 40%)"
    rules = f"""
*{{box-sizing:border-box}} body{{margin:0;font:{spec['base_px']}px/1.5 sans-serif;color:#222;background:hsl({h} 30% 97%)}}
header{{display:flex;align-items:center;gap:16px;padding:14px 24px;background:{accent};color:#fff}}
header h1{{margin:0;font-size:22px;flex:1}} nav a{{color:#fff;margin-left:14px;text-decoration:none}}
main{{padding:24px;min-height:420px}} .cards{{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}}
.card{{background:#fff;border:1px solid #ccd;border-radius:{spec['radius']}px;padding:16px;height:120px}}
.cta{{display:inline-block;margin-top:20px;padding:10px 18px;background:{accent};color:#fff;border-radius:{spec['radius']}px}}
.note{{margin-top:16px;color:#556}} footer{{padding:12px 24px;background:#e8e8ef;font:13px monospace}}
#ticker{{width:170px}} input,textarea{{display:block;margin:8px 0;padding:6px;width:320px}}
@media (max-width:900px){{.cards{{grid-template-columns:1fr 1fr}}}}
"""
    if mode == "css_style":
        rules += (f"header{{background:hsl({(h + 140) % 360} 65% 35%)}} .cta{{margin-left:260px;background:#b00020}}"
                  " .note{visibility:hidden} .card{border-width:3px}")
    if mode == "css_layout":
        rules += ".cards{grid-template-columns:1fr !important} main{min-height:0}"
    return rules


def main_html(spec: dict, page: str, state: str) -> str:
    n = spec["cards"]
    if state == "logged_in":
        return (f"<h2>Account overview</h2><p>Signed in as Sam. Orders: 3. Balance: 120.40.</p>"
                f"<div class='cards'>{''.join(f'<div class=card><b>Order {i + 1}</b><br>Shipped</div>' for i in range(n))}</div>"
                "<a class=cta href='#'>Manage account</a>")
    if page == "/products.html":
        items = "".join(f"<div class=card><b>{html.escape(w)}</b><br>Item {i + 1} &middot; {10 + 7 * i}.00</div>"
                        for i, w in enumerate((spec["items"] * 2)[:n * 2]))
        return f"<h2>Products</h2><div class='cards'>{items}</div><a class=cta href='/contact.html'>Ask about stock</a>"
    if page == "/contact.html":
        return ("<h2>Contact</h2><form onsubmit='return false'><input placeholder='Name'><input placeholder='Email'>"
                "<textarea rows=4 placeholder='Message'></textarea><a class=cta href='#'>Send</a></form>")
    cards = "".join(f"<div class=card><b>{html.escape(spec['items'][i % 6])}</b><br>Feature {i + 1}</div>" for i in range(n))
    return (f"<h2>Welcome to {html.escape(spec['name'])}</h2><div class='cards'>{cards}</div>"
            "<a class=cta href='/products.html'>Browse products</a><p class=note>Free delivery on all orders.</p>")


def page_html(spec: dict, page: str, mode: str, visits: int) -> str:
    state = "logged_in" if mode == "other_state" else "anon"
    inner = main_html(spec, "/" if mode == "wrong_page" and page == "/products.html" else page, state)
    body = inner
    script = ""
    if mode == "delayed_fetch":
        body = "<div id=content><p>Loading&hellip;</p></div>"
        script = "fetch('/api/data?page=" + page + "').then(r=>r.json()).then(d=>{document.getElementById('content').innerHTML=d.html})"
    elif mode == "delayed_timer":
        body = "<div id=content><p>Loading&hellip;</p></div>"
        script = f"setTimeout(()=>{{document.getElementById('content').innerHTML={json.dumps(inner)}}},{LATE_MS})"
    greeting = "<span>Hi, Sam</span>" if state == "logged_in" else ""
    return (f"<!doctype html><html><head><meta charset=utf-8><title>{html.escape(spec['name'])}</title>"
            "<link rel=stylesheet href='/assets/site.css'></head><body>"
            f"<header><img src='/assets/logo.svg' width=36 height=36 alt=''><h1>{html.escape(spec['name'])}</h1>{greeting}"
            "<nav><a href='/'>Home</a><a href='/products.html'>Products</a><a href='/contact.html'>Contact</a></nav></header>"
            f"<main>{body}</main><footer><div id=ticker>Visitors: {visits:05d}</div></footer>"
            f"{'<script>' + script + '</script>' if script else ''}</body></html>")


LOGIN = ("<!doctype html><html><head><meta charset=utf-8><title>Sign in</title><link rel=stylesheet href='/assets/site.css'>"
         "</head><body><header><h1>Sign in</h1></header><main><p>Please sign in to continue.</p></main></body></html>")


class BenchServer:
    """Serves one application in one mode; thread-safe visitor counters."""

    def __init__(self, seed: int):
        self.seed = seed
        self.spec = app_spec("none", seed)
        self.mode = "base"
        self.visits = 0
        self.lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send(self, status, body, ctype="text/html; charset=utf-8", headers=()):
                data = body.encode("utf-8") if isinstance(body, str) else body
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    for k, v in headers:
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_GET(self):
                path, _, query = self.path.partition("?")
                mode, spec = outer.mode, outer.spec
                if path == "/assets/site.css":
                    return self.send(404, "not found") if mode == "missing_asset" else self.send(200, css(spec, mode), "text/css")
                if path == "/assets/logo.svg":
                    if mode == "missing_asset":
                        return self.send(404, "not found")
                    svg = f"<svg xmlns='http://www.w3.org/2000/svg' width='36' height='36'><circle cx='18' cy='18' r='16' fill='white'/></svg>"
                    return self.send(200, svg, "image/svg+xml")
                if path == "/api/data":
                    time.sleep(LATE_MS / 1000)
                    page = dict(p.split("=", 1) for p in query.split("&") if "=" in p).get("page", "/")
                    return self.send(200, json.dumps({"html": main_html(spec, page, "anon")}), "application/json")
                if path == "/login.html":
                    return self.send(200, LOGIN)
                if path in ("/index.html",):
                    path = "/"
                if path not in PAGES:
                    return self.send(404, "not found")
                if mode == "redirect_login" and path == "/products.html":
                    return self.send(302, "", headers=(("Location", "/login.html"),))
                with outer.lock:
                    outer.visits += 1
                    visits = spec["visits_start"] + outer.visits
                self.send(200, page_html(spec, path, mode, visits))

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def set(self, app_id: str, mode: str):
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode}")
        if self.spec["id"] != app_id:
            self.visits = 0          # counters continue across modes of one application
        self.spec = app_spec(app_id, self.seed)
        self.mode = mode

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
