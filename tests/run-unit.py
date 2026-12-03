#!/usr/bin/env python3
"""tests/index.html 단위 테스트만 빠르게 돌리는 보조 스크립트 (node가 없을 때)."""
import os, sys, json, threading, functools, http.server, socketserver
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.path.dirname(ROOT)
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", os.path.join(WS, ".cache", "pw-browsers"))
libs = os.path.join(WS, ".cache", "deb", "libs", "usr", "lib", "x86_64-linux-gnu")
if os.path.isdir(libs):
    os.environ["LD_LIBRARY_PATH"] = libs + ((":" + os.environ["LD_LIBRARY_PATH"]) if os.environ.get("LD_LIBRARY_PATH") else "")
from playwright.sync_api import sync_playwright

PORT = 8851

class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

socketserver.TCPServer.allow_reuse_address = True
httpd = socketserver.TCPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
threading.Thread(target=httpd.serve_forever, daemon=True).start()

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    pg = b.new_page(viewport={"width": 390, "height": 844})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:%d/tests/index.html" % PORT)
    pg.wait_for_function("() => window.__testSummary", timeout=120000)
    s = pg.evaluate("() => window.__testSummary")
    print("단위 테스트 %d개 중 %d개 통과 · 실패 %d" % (s["total"], s["passed"], s["failed"]))
    for f in s["failures"]:
        print("  ✗ " + f["name"] + "  << " + (f.get("detail") or ""))
    if errs:
        print("JS 오류:", errs)
    b.close()
httpd.shutdown()
sys.exit(0 if s["failed"] == 0 and not errs else 1)
