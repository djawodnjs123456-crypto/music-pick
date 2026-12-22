#!/usr/bin/env python3
"""🎵 뮤직픽 v25 검증 — 직접 찍기 패드 맨 윗줄 공통 구령 2개 + 스텝트레이닝 ×2 버튼 숨김

1) (로컬) 단위 테스트(tests/index.html) 전부 통과 + JS 오류 0
2) 버전/캐시: Patch 1.0.25 · ?v=25 · sw.js musicpick-v25
   core.js: tapPadCues · uiCuesInGroup (double: true 제외)
   app.js: renderTapPads → C.tapPadCues · renderPalette/addAll → C.uiCuesInGroup · pin-cue/pin-start
   index.html CSS: .tap-pad.pin-cue(연노랑) · .tap-pad.pin-start(연보라)
3) 오디오 그대로: start_gyeorugi.wav · count_1234.wav · step_01~16.mp3(×2 8개 포함) HTTP 200 + 로컬 sha256 일치
4) 홈(390×844): Patch 1.0.25 배지 · 가로 넘침 0 · '스텝트레이닝 8'
5) 스텝트레이닝 탭: 효과음 버튼 8개만(×2 8개 숨김) · 2열 4줄 · '이 그룹 모두 담기'도 8개
   탭 위 바로 쓰는 구령 2개(st_count → st_gyeorugi) 그대로 · 390/360px 넘침·잘림 0
6) 직접 찍기 패드 (390×844 · 360×780):
   · 음악품새 탭 17개 = 맨 윗줄 공통 구령 2개 + 음악품새 15개
   · 스텝트레이닝 탭 10개 = 맨 윗줄 공통 구령 2개 + 기본 효과음 8개(×2 없음)
   · 맨 윗줄 두 칸 나란히: 📣 구령 (3, 2, 1 GO!)[연노랑] · 📣 겨루기스텝 시작[연보라]
   · 두 톤이 일반 패드(흰색)·×2 패드와 색으로 구분 · 텍스트/버튼 넘침·잘림·겹침 0
7) 탭 → 타임라인: 0.01초 단위 atSec · beats null · 즉시 미리듣기 1회(이중 재생 0)
   · 일시정지+슬라이더 6.00초에서 st_count / 7.99초에서 st_gyeorugi → 정확한 atSec
   · 재생 중 탭 → 누른 시각 ±0.25초 · monitor 1회 · sched 0회 · 실제 AudioBufferSourceNode.start 1회
   · v20 재생 바 · ⏪-5초/⏩+5초/↺ 처음부터/⏸·▶ 그대로
8) v22 카드 인라인 음량 슬라이더 · v23 피하기 · v24 겨루기스텝/발바꾸기 유지 · 미리 듣기
9) 저장 타임라인 호환: ×2(s08·s16) 포함 저장분 그대로 복원 · 버튼/패드에는 ×2 없음
10) 최종 스크린샷 downloads/music-pick-v25-tap-cues-<local|live>.png · 1280×800 · 실패 요청 0 · JS 오류 0

    python3 tests/verify-v25.py            # 로컬(http://127.0.0.1:8860)
    python3 tests/verify-v25.py --live     # 라이브(GitHub Pages)
"""
import base64
import functools
import hashlib
import http.server
import json
import math
import os
import re
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.path.dirname(ROOT)
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", os.path.join(WS, ".cache", "pw-browsers"))
_libs = os.path.join(WS, ".cache", "deb", "libs", "usr", "lib", "x86_64-linux-gnu")
if os.path.isdir(_libs):
    os.environ["LD_LIBRARY_PATH"] = _libs + ((":" + os.environ["LD_LIBRARY_PATH"]) if os.environ.get("LD_LIBRARY_PATH") else "")

from playwright.sync_api import sync_playwright  # noqa: E402

LIVE = "--live" in sys.argv
PORT = 8860
BASE = "https://djawodnjs123456-crypto.github.io/music-pick" if LIVE else "http://127.0.0.1:%d" % PORT
SHOTS = os.path.join(WS, "downloads")
os.makedirs(SHOTS, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="musicpick-v25-")
TAG = "live" if LIVE else "local"
FINAL_SHOT = os.path.join(SHOTS, "music-pick-v25-tap-cues-%s.png" % TAG)
POOM_SHOT = os.path.join(SHOTS, "music-pick-v25-tap-poomsae-%s.png" % TAG)
TAP360_SHOT = os.path.join(SHOTS, "music-pick-v25-tap-360-%s.png" % TAG)
HOME_SHOT = os.path.join(SHOTS, "music-pick-v25-home-%s.png" % TAG)

TRACK_DUR = 24.0
GYEORUGI_SEC = 2.049
STEP_X2_IDS = ["s08", "s09", "s10", "s11", "s12", "s13", "s14", "s16"]
STEP_X2_FILES = ["step_08.mp3", "step_09.mp3", "step_10.mp3", "step_11.mp3",
                 "step_12.mp3", "step_13.mp3", "step_14.mp3", "step_16.mp3"]
STEP_SHOWN = ["s01", "s02", "s03", "s04", "s05", "s06", "s07", "s15"]
STEP_SHOWN_TEXT = ["바람", "무릎 빡", "발차기", "손날", "피하기", "주먹", "킥", "발바꾸기"]

results = []
_T0 = time.time()

# AudioBufferSourceNode.start / stop 호출을 바깥에서 기록해 '실제로 즉시 재생 1회 · 예약 0회'를 확인합니다.
AUDIO_HOOK = """
(() => {
  window.__audioLog = { seq: 0, starts: [], stops: [] };
  const OS = AudioBufferSourceNode.prototype.start;
  AudioBufferSourceNode.prototype.start = function () {
    const args = Array.prototype.slice.call(arguments);
    let rec;
    try {
      rec = { id: ++window.__audioLog.seq, argc: args.length,
              when: args.length ? args[0] : null,
              offset: args.length > 1 ? args[1] : null,
              duration: args.length > 2 ? args[2] : null,
              bufDur: this.buffer ? this.buffer.duration : null,
              ct: this.context.currentTime };
    } catch (e) { rec = { id: -1, argc: args.length }; }
    this.__mpId = rec.id;
    window.__audioLog.starts.push(rec);
    return OS.apply(this, args);
  };
  const OSt = AudioBufferSourceNode.prototype.stop;
  AudioBufferSourceNode.prototype.stop = function () {
    const args = Array.prototype.slice.call(arguments);
    try { window.__audioLog.stops.push({ id: this.__mpId, when: args.length ? args[0] : null, ct: this.context.currentTime }); } catch (e) {}
    return OSt.apply(this, args);
  };
})();
"""


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("  ✓ " if cond else "  ✗ ") + name + ("" if cond else "  << " + str(detail)[:800]), flush=True)
    return bool(cond)


def section(t):
    print("\n[%5.1fs] %s\n%s" % (time.time() - _T0, t, "=" * 74), flush=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve():
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=ROOT))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def make_music(path, seconds=TRACK_DUR, bpm=120.0, rate=44100):
    n = int(seconds * rate)
    beat = 60.0 / bpm
    left = [0.0] * n
    right = [0.0] * n
    t = 0.0
    while t < seconds - 0.05:
        i0 = int(t * rate)
        for k in range(int(rate * 0.12)):
            i = i0 + k
            if i >= n:
                break
            env = math.exp(-k / (rate * 0.04))
            v = math.sin(2 * math.pi * (60 + 60 * math.exp(-k / (rate * 0.02))) * k / rate) * 0.5 * env
            left[i] += v
            right[i] += v
        t += beat
    for i in range(n):
        ph = i / rate
        v = math.sin(2 * math.pi * 220 * ph) * 0.06
        left[i] += v
        right[i] += v
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for i in range(n):
            l = max(-1.0, min(1.0, left[i]))
            r = max(-1.0, min(1.0, right[i]))
            frames += struct.pack("<hh", int(l * 30000), int(r * 30000))
        w.writeframes(bytes(frames))
    return path


def no_h_overflow(page):
    return page.evaluate("""() => {
        const d = document.documentElement, b = document.body;
        return Math.max(d.scrollWidth, b.scrollWidth) <= Math.ceil(window.innerWidth) + 1;
    }""")


def sha_local(name):
    return hashlib.sha256(open(os.path.join(ROOT, "audio", name), "rb").read()).hexdigest()


def fetch_bytes(page, url):
    r = page.evaluate("""async (url) => {
        const res = await fetch(url, {cache: 'no-store'});
        const b = new Uint8Array(await res.arrayBuffer());
        let s = '';
        for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
        return { status: res.status, size: b.length, b64: btoa(s), ctype: res.headers.get('content-type') || '' };
    }""", url)
    data = base64.b64decode(r["b64"])
    name = url.rsplit("/", 1)[-1].split("?")[0]
    path = os.path.join(TMP, name)
    with open(path, "wb") as fh:
        fh.write(data)
    return r, path


def upload_and_wait(page, music_path):
    page.set_input_files("#fileInput", music_path)
    page.wait_for_selector("#trackBox:not([hidden])", timeout=60000)
    page.wait_for_function("() => { const t = document.getElementById('bpmHint').textContent || ''; return t && t.indexOf('찾는 중') < 0; }", timeout=90000)
    page.wait_for_timeout(150)
    page.fill("#bpmInput", "120")
    page.dispatch_event("#bpmInput", "change")
    page.wait_for_timeout(200)


def quick_layout(page):
    return page.evaluate("""() => {
        const row = document.querySelector('.quick-row');
        const rr = row.getBoundingClientRect();
        const label = row.querySelector('.quick-label');
        const lr = label.getBoundingClientRect();
        const chips = [...document.querySelectorAll('#quickCues .chip')].map(b => {
            const r = b.getBoundingClientRect();
            const sp = b.querySelector('span'), em = b.querySelector('em');
            const sr = sp.getBoundingClientRect(), er = em ? em.getBoundingClientRect() : null;
            return {
                id: b.dataset.cue, text: sp.textContent.trim(), title: b.title, cls: b.className,
                l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height,
                scrollW: b.scrollWidth, clientW: b.clientWidth,
                spanScrollW: sp.scrollWidth, spanClientW: sp.clientWidth,
                spanR: sr.right, spanB: sr.bottom, emR: er ? er.right : null, emB: er ? er.bottom : null,
                rowScroll: b.scrollWidth - b.clientWidth
            };
        });
        return { rowL: rr.left, rowR: rr.right, rowT: rr.top, rowB: rr.bottom,
                 labelL: lr.left, labelR: lr.right, labelT: lr.top, labelB: lr.bottom,
                 vw: window.innerWidth, vh: window.innerHeight,
                 docOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                 chips };
    }""")


def quick_problems(lay, vw):
    probs = []
    if lay["docOverflow"] > 1:
        probs.append(("docOverflow", lay["docOverflow"]))
    chips = lay["chips"]
    for c in chips:
        if c["l"] < lay["rowL"] - 0.6 or c["r"] > min(lay["rowR"], vw) + 0.6:
            probs.append(("outside-row", c["id"], c["l"], c["r"], lay["rowL"], lay["rowR"], vw))
        if c["spanR"] > c["r"] + 0.6 or (c["emR"] is not None and c["emR"] > c["r"] + 0.6):
            probs.append(("clipped", c["id"]))
        if c["spanScrollW"] > c["spanClientW"] + 1 or c["rowScroll"] > 1:
            probs.append(("scroll-overflow", c["id"], c["spanScrollW"], c["spanClientW"], c["rowScroll"]))
        if c["w"] < 40 or c["h"] < 26:
            probs.append(("too-small", c["id"], c["w"], c["h"]))
    for c in chips:
        if not (c["r"] <= lay["labelL"] + 0.6 or lay["labelR"] <= c["l"] + 0.6 or c["b"] <= lay["labelT"] + 0.6 or lay["labelB"] <= c["t"] + 0.6):
            probs.append(("label-overlap", c["id"]))
    return probs


def palette_layout(page):
    return page.evaluate("""() => {
        const box = document.querySelector('#cuePalette');
        const br = box.getBoundingClientRect();
        const chips = [...box.querySelectorAll('.chip')].map(b => {
            const r = b.getBoundingClientRect();
            const sp = b.querySelector('span');
            const sr = sp ? sp.getBoundingClientRect() : null;
            return {
                id: b.dataset.cue, text: sp ? sp.textContent.trim() : b.textContent.trim(),
                cls: b.className, title: b.title,
                l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height,
                scrollW: b.scrollWidth, clientW: b.clientWidth,
                spanScrollW: sp ? sp.scrollWidth : 0, spanClientW: sp ? sp.clientWidth : 0,
                spanR: sr ? sr.right : null
            };
        });
        return { boxL: br.left, boxR: br.right, boxT: br.top, boxB: br.bottom,
                 vw: window.innerWidth, vh: window.innerHeight,
                 docOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                 chips };
    }""")


def palette_problems(lay, vw):
    probs = []
    if lay["docOverflow"] > 1:
        probs.append(("docOverflow", lay["docOverflow"]))
    chips = lay["chips"]
    for c in chips:
        if c["l"] < lay["boxL"] - 0.8 or c["r"] > min(lay["boxR"], vw) + 0.8:
            probs.append(("chip-outside", c["id"], round(c["l"], 1), round(c["r"], 1), round(lay["boxL"], 1), round(lay["boxR"], 1), vw))
        if c["scrollW"] > c["clientW"] + 1 or c["spanScrollW"] > c["spanClientW"] + 1:
            probs.append(("chip-clipped", c["id"], c["scrollW"], c["clientW"], c["spanScrollW"], c["spanClientW"]))
        if c["spanR"] is not None and c["spanR"] > c["r"] + 0.6:
            probs.append(("span-clipped", c["id"]))
        if c["w"] < 60 or c["h"] < 30:
            probs.append(("too-small", c["id"], round(c["w"], 1), round(c["h"], 1)))
    for i in range(len(chips)):
        for j in range(i + 1, len(chips)):
            a, b = chips[i], chips[j]
            if not (a["r"] <= b["l"] + 0.6 or b["r"] <= a["l"] + 0.6 or a["b"] <= b["t"] + 0.6 or b["b"] <= a["t"] + 0.6):
                probs.append(("chip-overlap", a["id"], b["id"]))
    return probs


def tap_pad_layout(page):
    return page.evaluate("""() => {
        const box = document.getElementById('tapPads');
        const br = box.getBoundingClientRect();
        const pads = [...box.querySelectorAll('.tap-pad')].map(b => {
            const r = b.getBoundingClientRect();
            const cs = getComputedStyle(b);
            let tr = null;
            const tn = [...b.childNodes].find(n => n.nodeType === 3 && n.textContent.trim());
            if (tn) {
                const rg = document.createRange();
                rg.selectNodeContents(tn);
                const rr = rg.getBoundingClientRect();
                tr = { l: rr.left, r: rr.right, t: rr.top, b: rr.bottom };
            }
            return {
                id: b.dataset.tapCue, text: b.textContent.trim(), cls: b.className, title: b.title,
                l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height,
                scrollW: b.scrollWidth, clientW: b.clientWidth, scrollH: b.scrollHeight, clientH: b.clientHeight,
                bg: cs.backgroundColor, bd: cs.borderTopColor, col: cs.color,
                fs: parseFloat(cs.fontSize), tr
            };
        });
        return { boxL: br.left, boxR: br.right, boxT: br.top, boxB: br.bottom,
                 vw: window.innerWidth, vh: window.innerHeight,
                 docOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                 pads };
    }""")


def parse_rgb(s):
    m = re.findall(r"[\d.]+", s or "")
    if len(m) < 3:
        return None
    return tuple(int(round(float(x))) for x in m[:3])


def tap_pad_problems(lay, vw):
    probs = []
    if lay["docOverflow"] > 1:
        probs.append(("docOverflow", lay["docOverflow"]))
    pads = lay["pads"]
    for p in pads:
        if p["l"] < lay["boxL"] - 0.6 or p["r"] > min(lay["boxR"], vw) + 0.6 or p["r"] > vw + 0.6:
            probs.append(("pad-outside", p["id"], round(p["l"], 1), round(p["r"], 1), round(lay["boxL"], 1), round(lay["boxR"], 1), vw))
        if p["scrollW"] > p["clientW"] + 1:
            probs.append(("pad-scroll-x", p["id"], p["scrollW"], p["clientW"]))
        if p["scrollH"] > p["clientH"] + 1:
            probs.append(("pad-scroll-y", p["id"], p["scrollH"], p["clientH"]))
        tr = p["tr"]
        if tr is None:
            probs.append(("no-text", p["id"]))
        else:
            if tr["l"] < p["l"] - 0.6 or tr["r"] > p["r"] + 0.6 or tr["t"] < p["t"] - 0.6 or tr["b"] > p["b"] + 0.6:
                probs.append(("text-outside", p["id"], {k: round(v, 1) for k, v in tr.items()},
                              round(p["l"], 1), round(p["r"], 1), round(p["t"], 1), round(p["b"], 1)))
        if p["w"] < 60 or p["h"] < 44:
            probs.append(("too-small", p["id"], round(p["w"], 1), round(p["h"], 1)))
    for i in range(len(pads)):
        for j in range(i + 1, len(pads)):
            a, b = pads[i], pads[j]
            if not (a["r"] <= b["l"] + 0.6 or b["r"] <= a["l"] + 0.6 or a["b"] <= b["t"] + 0.6 or b["b"] <= a["t"] + 0.6):
                probs.append(("pad-overlap", a["id"], b["id"]))
    return probs


def pin_row_checks(lay, vw):
    """맨 윗줄 2칸(연노랑 3,2,1 GO! · 연보라 겨루기스텝 시작)과 색 구분 점검 — (ok, detail)"""
    pads = lay["pads"]
    if len(pads) < 3:
        return False, "pads<3"
    a, b = pads[0], pads[1]
    rest = pads[2:]
    by = {p["id"]: p for p in pads}
    norm_id = "p01" if "p01" in by else "s01"
    x2_id = "s08" if "s08" in by else None
    cue_bg = parse_rgb(a["bg"])
    start_bg = parse_rgb(b["bg"])
    norm_bg = parse_rgb(by[norm_id]["bg"])
    detail = {
        "vw": vw, "first": [a["id"], a["text"], a["cls"], round(a["t"], 1), round(a["l"], 1), round(a["w"], 1), round(a["h"], 1)],
        "second": [b["id"], b["text"], b["cls"], round(b["t"], 1), round(b["l"], 1), round(b["w"], 1), round(b["h"], 1)],
        "bg": {"cue": cue_bg, "start": start_bg, "norm": norm_bg},
    }
    checks = [
        a["id"] == "st_count" and b["id"] == "st_gyeorugi",
        a["text"] == "📣 구령 (3, 2, 1 GO!)" and b["text"] == "📣 겨루기스텝 시작",
        "pin" in a["cls"].split() and "pin-cue" in a["cls"].split() and "pin" in b["cls"].split() and "pin-start" in b["cls"].split(),
        abs(a["t"] - b["t"]) <= 1.0,                                  # 같은 줄
        abs(a["w"] - b["w"]) <= 1.0,                                  # 두 칸 같은 폭
        a["l"] < b["l"],                                              # 왼쪽이 3,2,1 GO!
        5.0 <= (b["l"] - a["r"]) <= 9.0,                              # 두 칸 사이 7px 간격
        all(p["t"] >= a["b"] - 1.0 for p in rest),                    # 나머지는 아래 줄부터
        all("pin" not in p["cls"].split() for p in rest),             # pin은 맨 윗줄 2개만
        cue_bg is not None and cue_bg[0] >= 240 and cue_bg[1] >= 230 and cue_bg[2] <= 225 and (cue_bg[0] - cue_bg[2]) >= 20,   # 연노랑
        start_bg is not None and start_bg[2] >= 240 and (start_bg[2] - start_bg[1]) >= 18 and start_bg[0] < start_bg[2],      # 연보라
        norm_bg is not None and sum(abs(cue_bg[k] - norm_bg[k]) for k in range(3)) >= 25,
        start_bg is not None and norm_bg is not None and sum(abs(start_bg[k] - norm_bg[k]) for k in range(3)) >= 25,
        sum(abs(cue_bg[k] - start_bg[k]) for k in range(3)) >= 12,
    ]
    if x2_id:
        x2_bg = parse_rgb(by[x2_id]["bg"])
        detail["bg"]["x2"] = x2_bg
        checks.append(x2_bg is not None and sum(abs(start_bg[k] - x2_bg[k]) for k in range(3)) >= 18)
    return all(checks), (checks, detail)


def tdbg(page):
    return page.evaluate("() => window.__musicpick.tapDebug()")


def alog(page):
    return page.evaluate("() => window.__audioLog")


def set_tap_seek(page, val):
    page.evaluate("""(v) => {
        const e = document.getElementById('tapSeek');
        e.value = String(v);
        e.dispatchEvent(new Event('input', {bubbles: true}));
        e.dispatchEvent(new Event('change', {bubbles: true}));
    }""", val)
    page.wait_for_timeout(120)


def main():
    httpd = None if LIVE else serve()
    music = make_music(os.path.join(TMP, "v25-test-120bpm-24s.wav"), TRACK_DUR, 120.0)
    print("대상: %s (%s)" % (BASE, TAG), flush=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--disable-dev-shm-usage"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True)
        ctx.add_init_script(AUDIO_HOOK)
        page = ctx.new_page()
        errors, bad_responses = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" else None)
        page.on("response", lambda r: (bad_responses.append("%s %s" % (r.status, r.url)) if r.status >= 400 else None))

        # ---------------------------------------------------------- 1. 단위 테스트
        if not LIVE:
            section("1. 단위 테스트 (tests/index.html)")
            page.goto(BASE + "/tests/index.html")
            page.wait_for_function("() => window.__testSummary", timeout=90000)
            summary = page.evaluate("() => window.__testSummary")
            check("단위 테스트 %d개 통과" % summary["total"], summary["failed"] == 0,
                  json.dumps(summary["failures"], ensure_ascii=False)[:900])
            check("v25 패드 공통 구령·×2 숨김 단위 테스트 포함 (384개 이상)", summary["total"] >= 384, summary["total"])
            check("테스트 페이지 JS 오류 없음", not errors, errors)
            errors.clear()
        else:
            section("1. 라이브 접속 확인")

        # ---------------------------------------------------------- 2. 버전 · 캐시 · 코드
        section("2. 버전 · 캐시 · 코드 확인 (%s)" % TAG)
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        html = page.evaluate("async () => await (await fetch('index.html?x=' + Date.now())).text()")
        sw_txt = page.evaluate("async () => await (await fetch('sw.js?x=' + Date.now())).text()")
        app_txt = page.evaluate("async () => await (await fetch('js/app.js?x=' + Date.now())).text()")
        core_txt = page.evaluate("async () => await (await fetch('js/core.js?x=' + Date.now())).text()")
        check("index.html Patch 1.0.25", "Patch 1.0.25" in html)
        check("index.html 스크립트 ?v=25", "js/core.js?v=25" in html and "js/app.js?v=25" in html and "js/vendor/lame.min.js?v=25" in html)
        check("sw.js CACHE = musicpick-v25 (ASSETS ?v=25)",
              "const CACHE = 'musicpick-v25'" in sw_txt and "./js/app.js?v=25" in sw_txt and "./js/core.js?v=25" in sw_txt
              and "./js/vendor/lame.min.js?v=25" in sw_txt)
        check("sw.js 프리캐시에 count_1234.wav · start_gyeorugi.wav · step_15/16.mp3 그대로",
              all(("'./audio/%s'" % fn) in sw_txt for fn in ("count_1234.wav", "start_gyeorugi.wav", "step_15.mp3", "step_16.mp3")))
        check("core.js: tapPadCues · uiCuesInGroup(double 제외) 정의",
              "function tapPadCues(mode, group)" in core_txt and "function uiCuesInGroup(mode, group)" in core_txt
              and "c.double !== true" in core_txt and "uiCuesInGroup(mode, group)" in core_txt
              and "tapPadCues: tapPadCues" in core_txt and "uiCuesInGroup: uiCuesInGroup" in core_txt)
        check("core.js: st_count(3,2,1 GO!) · st_gyeorugi(겨루기스텝 시작) 정의 그대로 + ×2 정의 그대로",
              "id: 'st_count'" in core_txt and "id: 'st_gyeorugi'" in core_txt
              and "double: true" in core_txt and "id: 's16', label: '발바꾸기×2'" in core_txt
              and "[STEP_COUNT_CUE, STEP_GYEORUGI_CUE].concat(POOMSAE_CUES, STEP_CUES)" in core_txt)
        check("app.js: renderTapPads → C.tapPadCues · pin-cue/pin-start · 📣 접두",
              "C.tapPadCues(state.mode, state.group)" in app_txt and "pin-cue" in app_txt
              and "pin-start" in app_txt and "📣 " in app_txt and "C.tapPadCues(state.mode, state.group).forEach" in app_txt)
        check("app.js: renderPalette·모두 담기 → C.uiCuesInGroup (×2 버튼 숨김)",
              "function renderPalette()" in app_txt and "var cues = C.uiCuesInGroup(state.mode, state.group);" in app_txt
              and app_txt.count("C.uiCuesInGroup(state.mode, state.group)") >= 2)
        check("index.html CSS: 연노랑 pin-cue(#fff4d6) · 연보라 pin-start(#ece4ff) · 좁은 화면 글씨",
              ".tap-pad.pin-cue{background:#fff4d6" in html and ".tap-pad.pin-start{background:#ece4ff" in html
              and ".tap-pad.pin{font-size:12.5px" in html and ".tap-pad.pin{font-size:11.5px" in html)
        check("기존 기능 흔적 유지: v20 tap-seek/버튼 · v22 vol-mini/data-item-vol/setItemVol · v23 피하기 · v24 겨루기스텝",
              all(k in app_txt for k in ("tapMinus5", "tapPlus5", "tapReplay", "tapTogglePlayback",
                                         "vol-mini", "data-item-vol", "function setItemVol", "function paintVolMini"))
              and "tap-seek" in html and "tapSeek" in html and "vol-mini" in html)

        # ---------------------------------------------------------- 3. 오디오 그대로
        section("3. 오디오 그대로 — 공통 구령 2개 + ×2 포함 스텝 효과음 16개 (HTTP 200 + 로컬 sha256 일치)")
        audio_ok = True
        audio_bad = []
        audio_files = ["count_1234.wav", "start_gyeorugi.wav", "start_step.wav",
                       "step_15.mp3", "step_16.mp3"] + STEP_X2_FILES
        for fn in audio_files:
            r, path = fetch_bytes(page, BASE + "/audio/" + fn)
            sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
            want = sha_local(fn)
            if r["status"] != 200 or sha != want or r["size"] == 0:
                audio_ok = False
                audio_bad.append((fn, r["status"], r["size"], sha[:12], want[:12]))
        check("오디오 %d개 HTTP 200 · 로컬 파일과 sha256 일치 (start_gyeorugi 90,418B · step_08~14/16 포함)" % len(audio_files),
              audio_ok, audio_bad)
        check("×2 음원 8개 모두 남아 있음 (바람×2·무릎×2·발차기×2·손날×2·피하기×2·주먹×2·킥×2·발바꾸기×2)",
              all(os.path.getsize(os.path.join(ROOT, "audio", fn)) > 1000 for fn in STEP_X2_FILES),
              [(fn, os.path.getsize(os.path.join(ROOT, "audio", fn))) for fn in STEP_X2_FILES])

        # ---------------------------------------------------------- 4. 홈
        section("4. 모바일 홈 (390×844)")
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(350)
        check("홈 가로 넘침 없음", no_h_overflow(page))
        patch = page.inner_text("#patchRefresh")
        check("패치 배지 Patch 1.0.25", "Patch 1.0.25" in patch, patch)
        hub_step = page.inner_text("#hubCards .hub-card[data-mode='step']")
        check("홈 스텝 카드: '스텝트레이닝 8' · '음악품새 15' 표기", "스텝트레이닝 8" in hub_step and "음악품새 15" in hub_step, hub_step)
        page.screenshot(path=HOME_SHOT, full_page=True)

        # ---------------------------------------------------------- 5. 스텝트레이닝 탭: ×2 숨김 · 기본 8개
        section("5. 스텝트레이닝 & 음악품새 — ×2 버튼 숨김 · 기본 8개 · 바로 쓰는 구령 2개 (390×844 · 360×780)")
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(300)
        upload_and_wait(page, music)
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(150)

        q1 = quick_layout(page)
        check("음악품새 탭: 바로 쓰는 구령 2개 (st_count → st_gyeorugi) 그대로",
              [c["id"] for c in q1["chips"]] == ["st_count", "st_gyeorugi"]
              and [c["text"] for c in q1["chips"]] == ["📣 구령 (3, 2, 1 GO!)", "📣 겨루기스텝 시작"], q1["chips"])
        probs = quick_problems(q1, 390)
        check("390px: 바로 쓰는 구령 줄 넘침·잘림·겹침 0", not probs, probs)

        poom = page.eval_on_selector_all("#cuePalette .chip", "els => els.map(e => [e.dataset.cue, e.querySelector('span').textContent.trim()])")
        check("음악품새 탭 효과음 버튼 15개 그대로 (p01~p15)",
              len(poom) == 15 and poom[0] == ["p01", "시작 (효과음)"] and poom[-1] == ["p15", "헙! (기합)"], poom)

        # 스텝트레이닝 탭 — ×2 8개 숨김 · 기본 8개만 2열 4줄
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(220)
        pl = palette_layout(page)
        stepc = [[c["id"], c["text"]] for c in pl["chips"]]
        check("스텝트레이닝 효과음 버튼 8개만: 바람·무릎 빡·발차기·손날·피하기·주먹·킥·발바꾸기 (×2 8개 숨김)",
              stepc == [[STEP_SHOWN[i], STEP_SHOWN_TEXT[i]] for i in range(8)], stepc)
        check("×2 버튼이 하나도 없음 (#cuePalette에 ×2/double 없음 · 본문에 '바람×2'·'발바꾸기×2' 없음)",
              all(c["id"] not in STEP_X2_IDS and "×2" not in c["text"] and "×2" not in c["cls"] for c in pl["chips"])
              and "바람×2" not in page.inner_text("#step2") and "발바꾸기×2" not in page.inner_text("#step2"),
              [c["text"] for c in pl["chips"]])
        rows = {}
        for c in pl["chips"]:
            rows.setdefault(round(c["t"] / 4), []).append(c)
        row_list = [rows[k] for k in sorted(rows)]
        check("8개가 2열 × 4줄로 정렬 (줄마다 2개 · 두 칸 폭 같음 · 카드 밖 넘침 없음)",
              len(row_list) == 4 and all(len(r) == 2 for r in row_list)
              and all(abs(r[0]["t"] - r[1]["t"]) <= 1.0 and abs(r[0]["w"] - r[1]["w"]) <= 1.0 and r[0]["l"] < r[1]["l"] for r in row_list),
              [[(c["id"], round(c["t"], 1), round(c["l"], 1), round(c["w"], 1)) for c in r] for r in row_list])
        probs_p = palette_problems(pl, 390)
        check("390px: 스텝트레이닝 버튼 8개 넘침·잘림·겹침 0", not probs_p, probs_p)
        check("스텝트레이닝 탭에서도 바로 쓰는 구령 2개 그대로",
              page.evaluate("() => [...document.querySelectorAll('#quickCues .chip')].map(e => e.dataset.cue)") == ["st_count", "st_gyeorugi"])

        # '이 그룹 모두 담기'도 8개만
        page.click("#addAllBtn")
        page.wait_for_function("() => window.__musicpick.state.items.length === 8", timeout=15000)
        page.wait_for_timeout(180)
        added = page.evaluate("() => ({ ids: window.__musicpick.state.items.map(x => x.cueId), beats: window.__musicpick.state.items.map(x => x.beats) })")
        check("'이 그룹 모두 담기' → ×2 없이 기본 8개만 담김 (s01~s07 · s15)",
              added["ids"] == STEP_SHOWN and all(b is not None for b in added["beats"]), added)
        page.click("#clearList")
        page.wait_for_function("() => window.__musicpick.state.items.length === 0", timeout=8000)
        page.wait_for_timeout(180)
        check("전체 지우기 후 빈 타임라인", page.evaluate("() => window.__musicpick.state.items.length") == 0)

        # 360px 레이아웃
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(280)
        q360 = quick_layout(page)
        probs_q360 = quick_problems(q360, 360)
        check("360px: 바로 쓰는 구령 2개 넘침·잘림·겹침 0", not probs_q360, probs_q360)
        pl360 = palette_layout(page)
        probs_p360 = palette_problems(pl360, 360)
        check("360px: 스텝트레이닝 버튼 8개 넘침·잘림·겹침 0 · 2열 4줄",
              not probs_p360 and len(pl360["chips"]) == 8 and len(set(round(c["t"] / 4) for c in pl360["chips"])) == 4, probs_p360)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(250)

        # ---------------------------------------------------------- 6. 직접 찍기 패드
        section("6. 🎙️ 직접 찍기 패드 — 맨 윗줄 공통 구령 2개 · ×2 숨김 (390×844 · 360×780)")
        page.click("#tapOpen")
        page.wait_for_function("() => !document.getElementById('tapPanel').hidden && document.querySelectorAll('#tapPads .tap-pad').length > 0", timeout=15000)
        page.wait_for_timeout(200)

        # 음악품새 탭으로 전환 (찍기 패널 열린 채로) — 17개 = 공통 구령 2 + 음악품새 15
        page.click("#groupTabs .tab[data-group='poomsae']")
        page.wait_for_function("() => document.querySelectorAll('#tapPads .tap-pad').length === 17", timeout=10000)
        page.wait_for_timeout(250)
        lp = tap_pad_layout(page)
        ids_p = [x["id"] for x in lp["pads"]]
        check("음악품새 탭 패드 17개 = [st_count, st_gyeorugi] + 음악품새 15개(p01~p15)",
              ids_p == ["st_count", "st_gyeorugi"] + ["p%02d" % i for i in range(1, 16)], ids_p)
        check("음악품새 탭 패드에 ×2 없음 · 공통 구령 텍스트 '📣 구령 (3, 2, 1 GO!)' · '📣 겨루기스텝 시작'",
              all("×2" not in x["text"] and not x["cls"].count("x2") for x in lp["pads"])
              and lp["pads"][0]["text"] == "📣 구령 (3, 2, 1 GO!)" and lp["pads"][1]["text"] == "📣 겨루기스텝 시작",
              [lp["pads"][0]["text"], lp["pads"][1]["text"]])
        ok_row, det_row = pin_row_checks(lp, 390)
        check("음악품새 탭(390): 맨 윗줄 두 칸 나란히 · 연노랑/연보라 톤 구분 · 나머지는 아래 줄부터", ok_row, det_row)
        probs_tp = tap_pad_problems(lp, 390)
        check("음악품새 탭(390px): 패드 17개 넘침·잘림·겹침 0", not probs_tp, probs_tp)
        page.evaluate("""() => {
            const tp = document.getElementById('tapPanel');
            const topH = document.querySelector('.top') ? document.querySelector('.top').getBoundingClientRect().height : 64;
            window.scrollTo(0, tp.getBoundingClientRect().top + window.scrollY - topH - 8);
        }""")
        page.wait_for_timeout(280)
        page.screenshot(path=POOM_SHOT)

        # 스텝트레이닝 탭으로 전환 (찍기 패널 열린 채로) — 10개 = 공통 구령 2 + 기본 8 (×2 없음)
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_function("() => document.querySelectorAll('#tapPads .tap-pad').length === 10", timeout=10000)
        page.wait_for_timeout(260)
        ls = tap_pad_layout(page)
        ids_s = [x["id"] for x in ls["pads"]]
        check("스텝트레이닝 탭 패드 10개 = [st_count, st_gyeorugi] + 기본 효과음 8개 (×2 8개 없음)",
              ids_s == ["st_count", "st_gyeorugi"] + STEP_SHOWN, ids_s)
        check("스텝트레이닝 탭 패드 이름: 바람·무릎 빡·발차기·손날·피하기·주먹·킥·발바꾸기",
              [x["text"] for x in ls["pads"][2:]] == STEP_SHOWN_TEXT, [x["text"] for x in ls["pads"][2:]])
        ok_row_s, det_row_s = pin_row_checks(ls, 390)
        check("스텝트레이닝 탭(390): 맨 윗줄 두 칸 나란히 · 연노랑/연보라 톤 구분 · 나머지는 아래 줄부터", ok_row_s, det_row_s)
        probs_ts = tap_pad_problems(ls, 390)
        check("스텝트레이닝 탭(390px): 패드 10개 넘침·잘림·겹침 0", not probs_ts, probs_ts)
        check("패드 그리드 2열: 스텝트레이닝 5줄 모두 2개씩",
              len(set(round(c["t"] / 4) for c in ls["pads"])) == 5
              and all(len(g) == 2 for g in [[c for c in ls["pads"] if round(c["t"] / 4) == k] for k in set(round(c["t"] / 4) for c in ls["pads"])]),
              [(round(c["t"], 1), c["id"]) for c in ls["pads"]])

        # 360×780 — 두 탭 모두
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(300)
        ls360 = tap_pad_layout(page)
        probs_s360 = tap_pad_problems(ls360, 360)
        ok_row_s360, det_s360 = pin_row_checks(ls360, 360)
        check("360px 스텝트레이닝 탭: 패드 10개 넘침·잘림·겹침 0 · 맨 윗줄 두 칸(연노랑/연보라)",
              not probs_s360 and ok_row_s360, (probs_s360, det_s360))
        page.evaluate("""() => {
            const tp = document.getElementById('tapPanel');
            const topH = document.querySelector('.top') ? document.querySelector('.top').getBoundingClientRect().height : 64;
            window.scrollTo(0, tp.getBoundingClientRect().top + window.scrollY - topH - 8);
        }""")
        page.wait_for_timeout(250)
        page.screenshot(path=TAP360_SHOT)
        page.click("#groupTabs .tab[data-group='poomsae']")
        page.wait_for_function("() => document.querySelectorAll('#tapPads .tap-pad').length === 17", timeout=10000)
        page.wait_for_timeout(260)
        lp360 = tap_pad_layout(page)
        probs_p360t = tap_pad_problems(lp360, 360)
        ok_row_p360, det_p360 = pin_row_checks(lp360, 360)
        check("360px 음악품새 탭: 패드 17개 넘침·잘림·겹침 0 · 맨 윗줄 두 칸(연노랑/연보라)",
              not probs_p360t and ok_row_p360, (probs_p360t, det_p360))
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(260)

        # 다시 스텝트레이닝 탭으로
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_function("() => document.querySelectorAll('#tapPads .tap-pad').length === 10", timeout=10000)
        page.wait_for_timeout(220)

        # ---------------------------------------------------------- 7. 패드 탭 → 타임라인
        section("7. 패드 탭 → 타임라인 추가(0.01초) · 즉시 미리듣기 1회 · 이중 재생 0")
        d0 = tdbg(page)
        check("찍기 시작 직후: 노래 재생 중 · 타임라인 비어 예약(sched) 0개",
              d0["active"] is True and d0["playing"] is True and d0["sched"] == [], d0)

        # 일시정지 후 슬라이더 250(≈6.00초)
        page.click("#tapPlay")
        page.wait_for_timeout(140)
        check("⏸ 일시정지 → 버튼 '▶️ 재생' · 상태 '일시정지'",
              page.evaluate("() => !window.__musicpick.tapDebug().playing") and page.inner_text("#tapPlay").strip() == "▶️ 재생"
              and "일시정지" in page.inner_text("#tapStatus"), page.inner_text("#tapStatus"))
        set_tap_seek(page, 250)
        d1 = tdbg(page)
        rel1 = d1["lastRel"]
        check("슬라이더 250 → %.2f초 (≈6.00초, 일시정지 상태 유지)" % rel1,
              d1["playing"] is False and 5.95 <= rel1 <= 6.05
              and rel1 == round(rel1, 2) and page.inner_text("#tapCur").strip() == "0:06.00", d1)
        check("경과 표시 '6.00초'", page.inner_text("#tapElapsed").strip() == "6.00초", page.inner_text("#tapElapsed"))

        n_log = len(tdbg(page)["log"])
        n_start = len(alog(page)["starts"])
        page.click("#tapPads [data-tap-cue='st_count']")
        page.wait_for_function("() => window.__musicpick.state.items.length === 1", timeout=8000)
        page.wait_for_timeout(220)
        a1 = page.evaluate("""() => {
            const M = window.__musicpick, t = M.state.timeline;
            return { items: JSON.parse(JSON.stringify(M.state.items)),
                     tl: t.items.map(x => ({ cueId: x.cueId, start: x.start, fixed: !!x.fixed, beats: x.beats })),
                     cards: [...document.querySelectorAll('#timeline .item')].map(li => ({
                         cue: li.dataset.cue, name: li.querySelector('strong').textContent,
                         time: li.querySelector('.time').textContent,
                         badge: li.querySelector('.fixed-badge') ? li.querySelector('.fixed-badge').textContent.trim() : null,
                         vol: !!li.querySelector('input[data-item-vol]') })),
                     feed: document.getElementById('tapFeed').textContent.trim(),
                     count: document.getElementById('tapCount').textContent.trim(),
                     dur: M.state.durations.st_count,
                     dbg: M.tapDebug() };
        }""")
        it1 = a1["items"][0]
        check("st_count 탭: beats null · atSec %.2f (= 6.00초 그대로, 0.01초 단위)" % it1.get("atSec", -1),
              it1.get("cueId") == "st_count" and it1.get("beats") is None and abs(it1.get("atSec", -99) - rel1) <= 0.001
              and abs(it1["atSec"] * 100 - round(it1["atSec"] * 100)) < 1e-6, it1)
        check("타임라인 카드: '구령 (3, 2, 1 GO!)' · '⏱️ 6.00초 고정' · 시각 0:06.0",
              a1["cards"][0]["name"] == "구령 (3, 2, 1 GO!)" and a1["cards"][0]["badge"] == "⏱️ 6.00초 고정"
              and a1["cards"][0]["time"] == "0:06.0" and a1["tl"][0]["start"] == rel1, a1["cards"])
        check("피드백 '📍 구령 (3, 2, 1 GO!) · 6.00초 찍힘!' · '1개 찍음'",
              a1["feed"] == "📍 구령 (3, 2, 1 GO!) · 6.00초 찍힘!" and a1["count"] == "1개 찍음", (a1["feed"], a1["count"]))
        check("durations.st_count = %.2f초 (>1.5초)" % a1["dur"], a1["dur"] > 1.5)
        new_log = a1["dbg"]["log"][n_log:]
        mon1 = [x for x in new_log if x["kind"] == "monitor" and x["cueId"] == "st_count"]
        sch1 = [x for x in new_log if x["kind"] == "sched"]
        check("즉시 미리듣기(monitor) 정확히 1회 · rel %.2f" % rel1,
              len(mon1) == 1 and abs(mon1[0]["rel"] - rel1) <= 0.001, new_log[-8:])
        check("예약 재생(sched) 0회 → 방금 누른 소리가 겹쳐 두 번 울리지 않음", sch1 == [] and a1["dbg"]["sched"] == [],
              (sch1, a1["dbg"]["sched"]))
        st1 = alog(page)["starts"][n_start:]
        check("실제 오디오 start() 1회 · bufDur %.3f ≈ st_count 소리 길이" % (st1[0]["bufDur"] if st1 else -1),
              len(st1) == 1 and st1[0]["argc"] == 0 and abs(st1[0]["bufDur"] - a1["dur"]) <= 0.02, st1)

        # 슬라이더 333(≈7.99초) → st_gyeorugi 탭
        set_tap_seek(page, 333)
        d2 = tdbg(page)
        rel2 = d2["lastRel"]
        check("슬라이더 333 → %.2f초 (≈7.99초)" % rel2, d2["playing"] is False and 7.90 <= rel2 <= 8.05, d2)
        n_log = len(d2["log"])
        n_start = len(alog(page)["starts"])
        page.click("#tapPads [data-tap-cue='st_gyeorugi']")
        page.wait_for_function("() => window.__musicpick.state.items.length === 2", timeout=8000)
        page.wait_for_timeout(220)
        a2 = page.evaluate("""() => {
            const M = window.__musicpick, t = M.state.timeline;
            return { items: JSON.parse(JSON.stringify(M.state.items)),
                     tl: t.items.map(x => ({ cueId: x.cueId, start: x.start, fixed: !!x.fixed })),
                     cards: [...document.querySelectorAll('#timeline .item')].map(li => ({
                         cue: li.dataset.cue, name: li.querySelector('strong').textContent,
                         badge: li.querySelector('.fixed-badge') ? li.querySelector('.fixed-badge').textContent.trim() : null })),
                     feed: document.getElementById('tapFeed').textContent.trim(),
                     count: document.getElementById('tapCount').textContent.trim(),
                     dur: M.state.durations.st_gyeorugi,
                     dbg: M.tapDebug() };
        }""")
        it2 = a2["items"][1]
        check("st_gyeorugi 탭: beats null · atSec %.2f (= 7.99초 그대로) · 두 번째 카드 '겨루기스텝 시작 멘트'" % it2.get("atSec", -1),
              it2.get("cueId") == "st_gyeorugi" and it2.get("beats") is None and abs(it2.get("atSec", -99) - rel2) <= 0.001
              and a2["cards"][1]["name"] == "겨루기스텝 시작 멘트" and a2["cards"][1]["badge"] == "⏱️ %.2f초 고정" % rel2,
              (it2, a2["cards"]))
        check("피드백 '📍 겨루기스텝 시작 · %.2f초 찍힘!' · '2개 찍음'" % rel2,
              a2["feed"] == "📍 겨루기스텝 시작 · %.2f초 찍힘!" % rel2 and a2["count"] == "2개 찍음", (a2["feed"], a2["count"]))
        check("durations.st_gyeorugi = %.3f초 (2.049 ±0.05)" % a2["dur"], abs(a2["dur"] - GYEORUGI_SEC) <= 0.05, a2["dur"])
        new_log = a2["dbg"]["log"][n_log:]
        mon2 = [x for x in new_log if x["kind"] == "monitor" and x["cueId"] == "st_gyeorugi"]
        sch2 = [x for x in new_log if x["kind"] == "sched"]
        check("즉시 미리듣기(monitor) 정확히 1회 · rel %.2f · sched 0회" % rel2,
              len(mon2) == 1 and abs(mon2[0]["rel"] - rel2) <= 0.001 and sch2 == [], new_log[-8:])
        st2 = alog(page)["starts"][n_start:]
        check("실제 오디오 start() 1회 · bufDur %.3f ≈ st_gyeorugi 소리 길이" % (st2[0]["bufDur"] if st2 else -1),
              len(st2) == 1 and st2[0]["argc"] == 0 and abs(st2[0]["bufDur"] - a2["dur"]) <= 0.02, st2)
        check("타임라인 두 카드 시간순: st_count(%.2f) → st_gyeorugi(%.2f) 모두 고정" % (rel1, rel2),
              [x["cueId"] for x in a2["tl"]] == ["st_count", "st_gyeorugi"]
              and a2["tl"][0]["fixed"] and a2["tl"][1]["fixed"]
              and a2["tl"][0]["start"] <= a2["tl"][1]["start"], a2["tl"])

        # 재생 중에 탭 — 누른 시각 · 즉시 1회 · sched 0
        page.click("#tapPlay")
        page.wait_for_function("() => window.__musicpick.tapDebug().playing", timeout=8000)
        page.wait_for_timeout(300)
        d3 = tdbg(page)
        before_rel = d3["lastRel"]
        n_log = len(d3["log"])
        n_start = len(alog(page)["starts"])
        page.click("#tapPads [data-tap-cue='st_count']")
        page.wait_for_function("() => window.__musicpick.state.items.length === 3", timeout=8000)
        page.wait_for_timeout(200)
        a3 = page.evaluate("""() => {
            const M = window.__musicpick, t = M.state.timeline;
            return { items: JSON.parse(JSON.stringify(M.state.items)),
                     tl: t.items.map(x => ({ cueId: x.cueId, start: x.start, fixed: !!x.fixed })),
                     cards: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent),
                     dbg: M.tapDebug() };
        }""")
        it3 = a3["items"][2]
        check("재생 중 st_count 탭: beats null · atSec %.2f ≈ 누른 시각(%.2f초, ±0.25)" % (it3.get("atSec", -1), before_rel),
              it3.get("cueId") == "st_count" and it3.get("beats") is None and abs(it3.get("atSec", -99) - before_rel) <= 0.25
              and abs(it3["atSec"] * 100 - round(it3["atSec"] * 100)) < 1e-6, (it3, before_rel, a3["dbg"]))
        new_log = a3["dbg"]["log"][n_log:]
        check("재생 중 탭도 monitor 정확히 1회 · 새 sched 0회 (이중 재생 0)",
              len(new_log) == 1 and new_log[0]["kind"] == "monitor" and new_log[0]["cueId"] == "st_count"
              and all(x["kind"] != "sched" for x in new_log), new_log)
        all_log = a3["dbg"]["log"]
        check("전체 로그에서도 st_count sched 0회", all(x["kind"] != "sched" or x["cueId"] != "st_count" for x in all_log),
              [x for x in all_log if x["kind"] == "sched"])
        st3 = alog(page)["starts"][n_start:]
        check("재생 중 탭 실제 오디오 start() 1회(즉시) · 예약 호출 없음",
              len(st3) == 1 and st3[0]["argc"] == 0 and abs(st3[0]["bufDur"] - page.evaluate("() => window.__musicpick.state.durations.st_count")) <= 0.02, st3)
        check("카드 3장: 구령 (3, 2, 1 GO!) · 겨루기스텝 시작 멘트 · 구령 (3, 2, 1 GO!)",
              a3["cards"] == ["구령 (3, 2, 1 GO!)", "겨루기스텝 시작 멘트", "구령 (3, 2, 1 GO!)"], a3["cards"])

        # v20 컨트롤 그대로
        check("v20 컨트롤 유지: '⏸ 일시정지' · '↺ 처음부터' · '⏪ -5초' · '⏩ +5초' · 재생 바 0~1000",
              page.inner_text("#tapPlay").strip() == "⏸ 일시정지" and page.inner_text("#tapReplay").strip() == "↺ 처음부터"
              and page.inner_text("#tapMinus5").strip() == "⏪ -5초" and page.inner_text("#tapPlus5").strip() == "⏩ +5초"
              and page.evaluate("() => [document.getElementById('tapSeek').min, document.getElementById('tapSeek').max].join('~')") == "0~1000")
        before5 = tdbg(page)["lastRel"]
        page.click("#tapMinus5")
        page.wait_for_timeout(200)
        d4 = tdbg(page)
        exp5 = max(0.0, before5 - 5.0)     # lastRel은 0 아래로 내려가지 않음 (songStart 0 기준)
        check("⏪ -5초: %.2f → %.2f초 (≈-5초) · 계속 재생" % (before5, d4["lastRel"]),
              d4["playing"] is True and abs(d4["lastRel"] - exp5) <= 0.7, (before5, d4))
        page.click("#tapReplay")
        page.wait_for_timeout(220)
        d5 = tdbg(page)
        check("↺ 처음부터: %.2f초로 돌아가 재생" % d5["lastRel"], d5["playing"] is True and d5["lastRel"] < 0.8, d5)
        page.click("#tapPlay")
        page.wait_for_timeout(150)
        d6 = tdbg(page)
        check("⏸ 일시정지: 재생 멈춤 · 버튼 '▶️ 재생'", d6["playing"] is False and page.inner_text("#tapPlay").strip() == "▶️ 재생", d6)
        check("찍기 조작 중 JS 오류 없음", not errors, errors[:5])

        # ---------------------------------------------------------- 8. 찍기 완료 · v22~v24 유지 · 미리 듣기
        section("8. 찍기 완료 · v22 카드 음량 · v23/v24 유지 · 미리 듣기")
        page.click("#tapDone")
        page.wait_for_function("() => document.getElementById('tapPanel').hidden", timeout=8000)
        page.wait_for_timeout(220)
        check("⏹ 찍기 완료 → 패널 닫힘 · 버튼 '🎙️ 노래 들으며 직접 찍기' 돌아옴",
              page.evaluate("() => !document.getElementById('tapPanel').hidden") is False
              and page.evaluate("() => !document.getElementById('tapOpen').hidden") is True)
        toast_txt = page.inner_text("#toast")
        check("토스트 '3개 찍었어요 · 바로 ▶ 미리 듣기 / ⬇ 저장'", "3개 찍었어요" in toast_txt, toast_txt)

        cards = page.evaluate("""() => [...document.querySelectorAll('#timeline .item')].map(li => ({
            cue: li.dataset.cue, name: li.querySelector('strong').textContent,
            vol: !!li.querySelector('input[data-item-vol]'),
            rng: li.querySelector('input[data-item-vol]') ? {
                min: li.querySelector('input[data-item-vol]').min,
                max: li.querySelector('input[data-item-vol]').max,
                step: li.querySelector('input[data-item-vol]').step,
                val: li.querySelector('input[data-item-vol]').value } : null,
            pct: li.querySelector('.vol-pct') ? li.querySelector('.vol-pct').textContent : null,
            badge: li.querySelector('.fixed-badge') ? li.querySelector('.fixed-badge').textContent.trim() : null
        }))""")
        check("카드 3장 이름 그대로 · 모두 '⏱️ x.xx초 고정' 배지",
              [c["name"] for c in cards] == ["구령 (3, 2, 1 GO!)", "겨루기스텝 시작 멘트", "구령 (3, 2, 1 GO!)"]
              and all(c["badge"] and c["badge"].startswith("⏱️ ") for c in cards), cards)
        check("v22 카드 인라인 음량 슬라이더 유지: 3장 모두 0~200 step5 · 100%",
              all(c["vol"] and c["rng"] == {"min": "0", "max": "200", "step": "5", "val": "100"} and c["pct"] == "100%" for c in cards), cards)
        check("빠른 구령 2개 · 스텝 버튼 8개(×2 없음) 그대로",
              page.evaluate("() => [...document.querySelectorAll('#quickCues .chip')].map(e => e.dataset.cue)") == ["st_count", "st_gyeorugi"]
              and page.evaluate("() => [...document.querySelectorAll('#cuePalette .chip')].map(e => e.dataset.cue)") == STEP_SHOWN)
        compat_defs = page.evaluate("""() => {
            const C = window.MusicPickCore;
            const out = {};
            for (const id of ['s08','s09','s10','s11','s12','s13','s14','s16']) {
                const c = C.cueById('step', id);
                out[id] = !!c && c.double === true ? c.label : null;
            }
            return { defs: out, ui: C.uiCuesInGroup('step', 'step').map(c => c.id),
                     pads: C.tapPadCues('step', 'step').map(c => c.id) };
        }""")
        check("×2 정의 8개 그대로 살아 있음 (s08~s14·s16) · 화면/패드 목록에는 없음",
              all(compat_defs["defs"].values()) and compat_defs["ui"] == STEP_SHOWN
              and compat_defs["pads"] == ["st_count", "st_gyeorugi"] + STEP_SHOWN, compat_defs)
        check("v24 겨루기스텝 시작 버튼(빠른 구령) · v23 '피하기' 라벨 유지",
              "겨루기스텝 시작" in page.inner_text("#quickCues") and "슉 피하기" not in page.inner_text("#step2")
              and "피하기" in STEP_SHOWN_TEXT)

        # 미리 듣기 — 처음(0초)부터 틀면 찍어 둔 고정 카드 3장이 모두 그 시각에 포함
        page.evaluate("() => { const M = window.__musicpick; M.state.start = 0; M.recompute(); M.playMix(0); }")
        page.wait_for_function("() => window.__musicpick.state.playing && window.__musicpick.lastGraph && window.__musicpick.lastGraph.cues", timeout=8000)
        page.wait_for_timeout(260)
        pm = page.evaluate("""() => {
            const M = window.__musicpick;
            return { playing: !!M.state.playing, cues: M.lastGraph.cues,
                     starts: M.state.timeline.items.map(x => ({ cueId: x.cueId, start: x.start })) };
        }""")
        gy_cue = [c for c in pm["cues"] if c["cueId"] == "st_gyeorugi"]
        sc_cues = [c for c in pm["cues"] if c["cueId"] == "st_count"]
        check("미리 듣기: 찍어 둔 st_gyeorugi 1개 · st_count 2개가 각자의 시각에 그대로 포함",
              pm["playing"] and len(gy_cue) == 1 and abs(gy_cue[0]["at"] - pm["starts"][1]["start"]) < 0.05
              and len(sc_cues) == 2 and abs(sc_cues[0]["at"] - pm["starts"][0]["start"]) < 0.05
              and abs(sc_cues[1]["at"] - pm["starts"][2]["start"]) < 0.05, (pm["cues"], pm["starts"]))
        page.evaluate("() => window.__musicpick.stopMix()")
        page.wait_for_timeout(150)
        check("미리 듣기 정지 후 playing=false", page.evaluate("() => !window.__musicpick.state.playing"))

        # 360px 카드 넘침
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(280)
        card_ov = page.evaluate("""() => [...document.querySelectorAll('#timeline .item')].map(li => ({
            cue: li.dataset.cue, scroll: li.scrollWidth - li.clientWidth }))""")
        check("360px: 타임라인 카드 3장 넘침 0 · 문서 가로 넘침 0",
              len(card_ov) == 3 and all(c["scroll"] <= 1 for c in card_ov) and no_h_overflow(page), card_ov)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(250)

        # ---------------------------------------------------------- 9. 저장 타임라인 호환
        section("9. 저장된 타임라인 호환 — ×2(s08·s16) 포함 저장분 그대로 복원 · 버튼/패드에는 ×2 없음")
        page.evaluate("""() => {
            const data = {
                fmt: 'mp3', kbps: 192,
                modes: {
                    step: { bpm: 120, start: 0, items: [
                        { cueId: 'st_count', beats: null, atSec: 6.00 },
                        { cueId: 'st_gyeorugi', beats: null, atSec: 7.99 },
                        { cueId: 's08', beats: 4 },
                        { cueId: 's16', beats: 8 }
                    ] }
                }
            };
            localStorage.setItem('musicpick:v1', JSON.stringify(data));
        }""")
        page.reload()
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_function("() => { const d = window.__musicpick.state.durations; return d.st_count > 0 && d.st_gyeorugi > 0 && d.s08 > 0 && d.s16 > 0; }", timeout=40000)
        page.wait_for_timeout(250)
        compat = page.evaluate("""() => {
            const M = window.__musicpick, C = window.MusicPickCore;
            return { items: M.state.items.map(x => ({ cueId: x.cueId, beats: x.beats, atSec: x.atSec })),
                     names: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent),
                     badges: [...document.querySelectorAll('#timeline .fixed-badge')].map(e => e.textContent.trim()),
                     pcts: [...document.querySelectorAll('#timeline .vol-pct')].map(e => e.textContent),
                     quick: [...document.querySelectorAll('#quickCues .chip')].map(e => e.dataset.cue),
                     uiStep: C.uiCuesInGroup('step', 'step').map(c => c.id),
                     padsStep: C.tapPadCues('step', 'step').map(c => c.id),
                     durs: { s08: M.state.durations.s08, s16: M.state.durations.s16 } };
        }""")
        check("저장 타임라인 그대로 복원: st_count(6.00 고정) · st_gyeorugi(7.99 고정) · 바람×2(4박) · 발바꾸기×2(8박)",
              compat["items"] == [{"cueId": "st_count", "beats": None, "atSec": 6.0},
                                  {"cueId": "st_gyeorugi", "beats": None, "atSec": 7.99},
                                  {"cueId": "s08", "beats": 4, "atSec": None},
                                  {"cueId": "s16", "beats": 8, "atSec": None}]
              and compat["names"] == ["구령 (3, 2, 1 GO!)", "겨루기스텝 시작 멘트", "바람×2", "발바꾸기×2"], compat)
        check("복원된 ×2 카드도 소리 길이 로딩 · 카드 음량 슬라이더 100% 유지 (4장)",
              compat["durs"]["s08"] > 0.5 and compat["durs"]["s16"] > 0.5 and compat["pcts"] == ["100%"] * 4, compat)
        check("복원 후에도 화면 버튼·패드에는 ×2 없음 (빠른 구령 2 · 스텝 버튼 8 · 패드 10)",
              compat["quick"] == ["st_count", "st_gyeorugi"] and compat["uiStep"] == STEP_SHOWN
              and compat["padsStep"] == ["st_count", "st_gyeorugi"] + STEP_SHOWN, compat)
        check("복원 카드 고정 배지 2개 ('⏱️ 6.00초 고정' · '⏱️ 7.99초 고정')",
              compat["badges"] == ["⏱️ 6.00초 고정", "⏱️ 7.99초 고정"], compat["badges"])

        # ---------------------------------------------------------- 10. 최종 스크린샷 · 데스크톱
        section("10. 최종 스크린샷 — 맨 윗줄 공통 구령 2개 + ×2 빠진 깔끔한 8개 패드 (390×844)")
        upload_and_wait(page, music)
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(150)
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(200)
        page.click("#tapOpen")
        page.wait_for_function("() => !document.getElementById('tapPanel').hidden && document.querySelectorAll('#tapPads .tap-pad').length === 10", timeout=15000)
        page.wait_for_timeout(300)
        page.evaluate("""() => {
            const tp = document.getElementById('tapPanel');
            const topH = document.querySelector('.top') ? document.querySelector('.top').getBoundingClientRect().height : 64;
            window.scrollTo(0, tp.getBoundingClientRect().top + window.scrollY - topH - 8);
        }""")
        page.wait_for_function("() => !document.getElementById('toast').classList.contains('on')", timeout=6000)
        page.wait_for_timeout(320)
        page.screenshot(path=FINAL_SHOT)
        check("최종 스크린샷 저장: %s (%.0fKB)" % (FINAL_SHOT, os.path.getsize(FINAL_SHOT) / 1024),
              os.path.exists(FINAL_SHOT) and os.path.getsize(FINAL_SHOT) > 10000)
        shot = page.evaluate("""() => {
            const pads = [...document.querySelectorAll('#tapPads .tap-pad')];
            const topH = document.querySelector('.top') ? document.querySelector('.top').getBoundingClientRect().bottom : 64;
            const bar = document.querySelector('.sticky') ? document.querySelector('.sticky').getBoundingClientRect().top : window.innerHeight;
            const inView = e => { const r = e.getBoundingClientRect(); return r.top >= topH - 0.5 && r.bottom <= bar + 0.5 && r.left >= 0 && r.right <= window.innerWidth; };
            const p0 = pads[0], p1 = pads[1];
            return {
                ids: pads.map(e => e.dataset.tapCue), texts: pads.map(e => e.textContent.trim()),
                visible: pads.map(inView), allVisible: pads.every(inView),
                pinTopSame: Math.abs(p0.getBoundingClientRect().top - p1.getBoundingClientRect().top) <= 1,
                pinTexts: [p0.textContent.trim(), p1.textContent.trim()],
                overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth
            };
        }""")
        check("최종 화면: 패드 10개 모두 화면 안 · 맨 윗줄 '📣 구령 (3, 2, 1 GO!)' · '📣 겨루기스텝 시작' 나란히 · ×2 없음",
              shot["ids"] == ["st_count", "st_gyeorugi"] + STEP_SHOWN
              and shot["texts"][2:] == STEP_SHOWN_TEXT and shot["allVisible"] and shot["pinTopSame"]
              and shot["pinTexts"] == ["📣 구령 (3, 2, 1 GO!)", "📣 겨루기스텝 시작"]
              and all("×2" not in t for t in shot["texts"]) and shot["overflow"] <= 1, shot)

        page.set_viewport_size({"width": 1280, "height": 800})
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        check("데스크톱(1280×800) 홈 가로 넘침 없음", no_h_overflow(page))
        check("스튜디오·홈 JS 오류 0건", not errors, errors[:5])
        check("실패한 요청 없음", not bad_responses, bad_responses[:5])
        check("전체 JS 오류 0건", not errors, errors[:5])

        browser.close()
    if httpd:
        httpd.shutdown()

    section("결과 (%s)" % TAG)
    passed = sum(1 for _, ok_, _ in results if ok_)
    total_n = len(results)
    print("%d / %d 통과" % (passed, total_n))
    for name, ok_, detail in results:
        if not ok_:
            print("  ✗ " + name + "  << " + str(detail)[:800])
    print("\n스크린샷:")
    for pth in (HOME_SHOT, POOM_SHOT, TAP360_SHOT, FINAL_SHOT):
        if os.path.exists(pth):
            print("  %s  (%.0fKB)" % (pth, os.path.getsize(pth) / 1024))
    sys.exit(0 if passed == total_n else 1)


if __name__ == "__main__":
    main()
