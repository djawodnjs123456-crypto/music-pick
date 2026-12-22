#!/usr/bin/env python3
"""🎵 뮤직픽 v19 검증 — 박자 토글 해제(고정 시간) + 🎙️ 노래 들으며 직접 찍기

1) tests/index.html 단위 테스트(v19 고정 시간·시간순 정렬·fmtSec2 등 포함) 전부 통과
2) 모바일(390×844) 홈: Patch 1.0.19 · 가로 넘침 0
3) 스텝트레이닝 탭: 박자 버튼 한 번 더 누르면 해제 → beats:null · atSec 고정
   · 카드에 ⏱️ 8.00초 고정 배지 · -0.1초/+0.1초 미세 조절 · 다음 박자 카드 재계산
   · 박자 버튼을 다시 누르면 박자 모드로 복귀
4) 390px · 360px: 고정 카드(박자 6버튼 + 배지 + 미세조절 + 카드 버튼)가 카드 밖으로 넘치지 않음
5) 🎙️ 노래 들으며 직접 찍기: 패드 14개(무릎 빡·발차기·바람 등) · 노래 재생 중 탭 →
   beats:null, atSec 고정 아이템 · 📍 피드백 · ⏹ 찍기 완료 → 시간순 정렬 · 미리 듣기/저장 활성
6) 오프라인 렌더: 고정 아이템이 atSec(3.00초)에 정확히 믹싱 · WAV 저장 다운로드
7) 서비스 워커: musicpick-v19 · 기존 모드 유지
8) 데스크톱(1280×800) 가로 넘침 0

    python3 tests/verify-v19.py            # 로컬(http://127.0.0.1:8852)
    python3 tests/verify-v19.py --live     # 라이브(GitHub Pages)
"""
import functools
import http.server
import json
import math
import os
import re
import socketserver
import struct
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
PORT = 8852
BASE = "https://djawodnjs123456-crypto.github.io/music-pick" if LIVE else "http://127.0.0.1:%d" % PORT
SHOTS = os.path.join(WS, "downloads")
os.makedirs(SHOTS, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="musicpick-v19-")
TAG = "live" if LIVE else "local"

results = []
_T0 = time.time()


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("  ✓ " if cond else "  ✗ ") + name + ("" if cond else "  << " + str(detail)), flush=True)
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


def make_music(path, seconds=40.0, bpm=120.0, rate=44100):
    """노래 업로드·BPM 감지·믹스 렌더용 스테레오 WAV"""
    n = int(seconds * rate)
    beat = 60.0 / bpm
    left = [0.0] * n
    right = [0.0] * n
    seed = 424242

    def rnd():
        nonlocal seed
        seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
        return seed / 4294967296.0

    t = 0.0
    while t < seconds - 0.05:
        i0 = int(t * rate)
        for k in range(int(rate * 0.15)):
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


def main():
    httpd = None if LIVE else serve()
    music = make_music(os.path.join(TMP, "v19-test-120bpm.wav"), 40.0, 120.0)
    print("대상: %s (%s)" % (BASE, TAG), flush=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--disable-dev-shm-usage"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True)
        page = ctx.new_page()
        errors, bad_responses, fetched = [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" else None)
        page.on("response", lambda r: (bad_responses.append("%s %s" % (r.status, r.url)) if r.status >= 400 else None))
        page.on("request", lambda r: fetched.append(r.url))

        # ---------------------------------------------------------- 1. 단위 테스트 / 라이브 버전
        if not LIVE:
            section("1. 단위 테스트 (tests/index.html)")
            page.goto(BASE + "/tests/index.html")
            page.wait_for_function("() => window.__testSummary", timeout=90000)
            summary = page.evaluate("() => window.__testSummary")
            check("단위 테스트 %d개 통과" % summary["total"], summary["failed"] == 0,
                  json.dumps(summary["failures"], ensure_ascii=False)[:900])
            check("v19 단위 테스트 포함 (296개 이상)", summary["total"] >= 296, summary["total"])
            check("테스트 페이지 JS 오류 없음", not errors, errors)
            errors.clear()
        else:
            section("1. 라이브 버전 확인")
            html = page.evaluate("async () => await (await fetch('%s/index.html?x=' + Date.now())).text()" % BASE)
            sw_txt = page.evaluate("async () => await (await fetch('%s/sw.js?x=' + Date.now())).text()" % BASE)
            check("라이브 index.html 에 Patch 1.0.19", "Patch 1.0.19" in html)
            check("라이브 index.html 스크립트 ?v=19", "js/core.js?v=19" in html and "js/app.js?v=19" in html)
            check("라이브 sw.js CACHE = musicpick-v19", "const CACHE = 'musicpick-v19'" in sw_txt)
            check("라이브 index.html 에 직접 찍기·고정 UI 포함",
                  "tapOpen" in html and "tapPads" in html and "fixed-badge" in html)
            check("라이브 core.js 에 고정 시간(computeTimeline) 포함",
                  page.evaluate("async () => (await (await fetch('%s/js/core.js?x=' + Date.now())).text()).includes('isFixedItem')" % BASE))

        # ---------------------------------------------------------- 2. 모바일 홈
        section("2. 모바일 홈 (390×844)")
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(400)
        check("홈 가로 넘침 없음", no_h_overflow(page))
        patch = page.inner_text("#patchRefresh")
        sw_ver = page.evaluate("async () => { const t = await (await fetch('sw.js')).text(); const m = t.match(/CACHE = 'musicpick-v(\\d+)'/); return m ? m[1] : ''; }")
        check("패치 배지가 sw.js 캐시와 같은 버전 (Patch 1.0.%s)" % sw_ver, bool(sw_ver) and ("Patch 1.0.%s" % sw_ver) in patch, patch)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v19-home-%s.png" % TAG), full_page=True)

        # ---------------------------------------------------------- 3. 스튜디오 · 박자 토글 해제
        section("3. 스튜디오 — 박자 버튼 한 번 더 누르면 해제(고정 시간) 규칙")
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(300)
        check("스튜디오 진입 · 빈 타임라인",
              page.evaluate("() => window.__musicpick.state.items.length") == 0)
        check("직접 찍기 버튼 보임 (#tapOpen)",
              page.is_visible("#tapOpen") and "노래 들으며 직접 찍기" in page.inner_text("#tapOpen"),
              page.inner_text("#tapOpen") if page.is_visible("#tapOpen") else "hidden")
        check("찍기 패널은 처음엔 닫혀 있음", page.is_hidden("#tapPanel"))

        # 노래 업로드
        page.set_input_files("#fileInput", music)
        page.wait_for_selector("#trackBox:not([hidden])", timeout=60000)
        page.wait_for_function("() => { const t = document.getElementById('bpmHint').textContent || ''; return t && t.indexOf('찾는 중') < 0; }", timeout=90000)
        page.wait_for_timeout(200)
        page.fill("#bpmInput", "120")
        page.dispatch_event("#bpmInput", "change")
        page.wait_for_timeout(200)

        # 스텝트레이닝 탭으로 전환 → 효과음 담기 (st_count, 무릎 빡, 바로! 음성, st_count)
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(150)
        page.click("#quickCues .chip[data-cue='st_count']")
        page.wait_for_function("() => window.__musicpick.state.durations.st_count > 0", timeout=30000)
        page.click("#cuePalette .chip[data-cue='s02']")
        page.wait_for_function("() => window.__musicpick.state.durations.s02 > 0", timeout=30000)
        page.click("#groupTabs .tab[data-group='poomsae']")
        page.wait_for_timeout(150)
        page.click("#cuePalette .chip[data-cue='p07']")
        page.wait_for_function("() => window.__musicpick.state.durations.p07 > 0", timeout=30000)
        page.click("#quickCues .chip[data-cue='st_count']")
        page.wait_for_timeout(350)

        st = page.evaluate("""() => {
            const M = window.__musicpick, t = M.state.timeline;
            return { items: M.state.items.map(i => ({cue: i.cueId, beats: i.beats, atSec: i.atSec})),
                     starts: t.items.map(x => Math.round(x.start * 100) / 100),
                     times: [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent),
                     dur: M.state.durations };
        }""")
        check("4개 담김: st_count → s02 → p07 → st_count (박자 4·16·16·4)",
              [x["cue"] for x in st["items"]] == ["st_count", "s02", "p07", "st_count"] and
              [x["beats"] for x in st["items"]] == [4, 16, 16, 4] and
              all(x["atSec"] is None for x in st["items"]), st["items"])
        check("기준 시각 0:06.0 · 0:08.0 · 0:16.0 · 0:24.0",
              st["times"] == ["0:06.0", "0:08.0", "0:16.0", "0:24.0"], st["times"])

        # 카드 2(무릎 빡, 16박)의 선택된 '16' 버튼을 한 번 더 누름 → 해제 → 8.00초 고정
        sel2 = page.eval_on_selector("#timeline .item:nth-child(2) .beats .on", "e => e.textContent")
        check("카드 2 선택된 박자 버튼은 16", sel2 == "16", sel2)
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='16']")
        page.wait_for_timeout(250)
        fx = page.evaluate("""() => {
            const M = window.__musicpick, t = M.state.timeline;
            const li = document.querySelector('#timeline .item:nth-child(2)');
            return {
                item: M.state.items[1],
                rec: t.items[1],
                starts: t.items.map(x => Math.round(x.start * 100) / 100),
                times: [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent),
                onBtns: [...li.querySelectorAll('.beats button.on')].map(b => b.textContent),
                isFixedClass: li.querySelector('.beats').classList.contains('is-fixed'),
                badge: li.querySelector('.fixed-badge') ? li.querySelector('.fixed-badge').textContent : null,
                nudges: [...li.querySelectorAll('.nudge')].map(b => b.textContent),
                beatsBtns: li.querySelectorAll('.beats button').length,
                toast: document.getElementById('toast').textContent
            };
        }""")
        check("박자 해제 → state.items[1] 은 beats:null · atSec 8",
              fx["item"]["beats"] is None and abs(fx["item"].get("atSec", -1) - 8.0) < 0.001, fx["item"])
        check("타임라인 rec 도 fixed:true · start 8.00초",
              fx["rec"].get("fixed") is True and abs(fx["rec"]["start"] - 8.0) < 0.001 and fx["rec"]["beats"] is None, fx["rec"])
        check("고정 카드: 박자 버튼 6개 모두 비활성(.on 없음) · is-fixed 표시",
              fx["beatsBtns"] == 6 and fx["onBtns"] == [] and fx["isFixedClass"] is True, fx)
        check("고정 배지 '⏱️ 8.00초 고정'", fx["badge"] == "⏱️ 8.00초 고정", fx["badge"])
        check("미세 조절 버튼 '-0.1초' · '+0.1초'", fx["nudges"] == ["-0.1초", "+0.1초"], fx["nudges"])
        check("다음 박자 카드들은 고정 소리 끝(8.30초) 이후로 재계산 (0:06.0→0:08.0→0:08.3→0:16.3)",
              fx["times"] == ["0:06.0", "0:08.0", "0:08.3", "0:16.3"] and
              fx["starts"] == [6.0, 8.0, 8.3, 16.3], (fx["times"], fx["starts"]))
        check("박자 해제 토스트 안내", "8.00초" in fx["toast"] and "고정" in fx["toast"], fx["toast"])
        page.evaluate("() => document.getElementById('timeline').scrollIntoView({block:'center'})")
        page.wait_for_timeout(200)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v19-fixed-%s.png" % TAG))

        # +0.1초 → 8.10초
        page.click("#timeline .item:nth-child(2) [data-act='nudge'][data-d='0.1']")
        page.wait_for_timeout(200)
        n1 = page.evaluate("""() => { const M = window.__musicpick, t = M.state.timeline;
            const li = document.querySelector('#timeline .item:nth-child(2)');
            return { atSec: M.state.items[1].atSec, start: t.items[1].start, next: Math.round(t.items[2].start * 100) / 100,
                     badge: li.querySelector('.fixed-badge').textContent, times: [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent) }; }""")
        check("+0.1초 → 8.10초 고정 · 다음 카드 8.40초", abs(n1["atSec"] - 8.1) < 0.001 and abs(n1["start"] - 8.1) < 0.001 and abs(n1["next"] - 8.4) < 0.001, n1)
        check("+0.1초 배지 '⏱️ 8.10초 고정'", n1["badge"] == "⏱️ 8.10초 고정", n1["badge"])
        # -0.1초 두 번 → 7.90초
        page.click("#timeline .item:nth-child(2) [data-act='nudge'][data-d='-0.1']")
        page.wait_for_timeout(150)
        page.click("#timeline .item:nth-child(2) [data-act='nudge'][data-d='-0.1']")
        page.wait_for_timeout(200)
        n2 = page.evaluate("""() => { const M = window.__musicpick, t = M.state.timeline;
            const li = document.querySelector('#timeline .item:nth-child(2)');
            return { atSec: M.state.items[1].atSec, start: t.items[1].start, next: Math.round(t.items[2].start * 100) / 100,
                     badge: li.querySelector('.fixed-badge').textContent, times: [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent) }; }""")
        check("-0.1초 두 번 → 7.90초 고정 · 다음 카드 8.20초", abs(n2["atSec"] - 7.9) < 0.001 and abs(n2["start"] - 7.9) < 0.001 and abs(n2["next"] - 8.2) < 0.001, n2)
        check("-0.1초 배지 '⏱️ 7.90초 고정'", n2["badge"] == "⏱️ 7.90초 고정", n2["badge"])
        # -0.1초를 0 아래로 → 0 고정 (음수 방지) 확인은 7.90에서 여러 번은 넘침이라 생략
        # 타임라인에 해제한 카드가 4번째들 사이 순서 맞음
        check("고정 카드 후에도 4개 순서 유지",
              page.evaluate("() => window.__musicpick.state.items.map(i => i.cueId)") == ["st_count", "s02", "p07", "st_count"])

        # 박자 버튼을 다시 누르면 박자 기반으로 복귀
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='4']")
        page.wait_for_timeout(250)
        back = page.evaluate("""() => { const M = window.__musicpick, t = M.state.timeline;
            const li = document.querySelector('#timeline .item:nth-child(2)');
            return { item: M.state.items[1], rec: t.items[1], times: [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent),
                     onBtn: li.querySelector('.beats .on') ? li.querySelector('.beats .on').textContent : null,
                     badge: li.querySelector('.fixed-badge'), fixedClass: li.querySelector('.beats').classList.contains('is-fixed'),
                     starts: t.items.map(x => Math.round(x.start * 100) / 100) }; }""")
        check("박자 버튼(4)을 다시 누르면 박자 모드로 복귀 (atSec 제거 · beats 4)",
              back["item"]["beats"] == 4 and back["item"].get("atSec") is None and back["rec"].get("fixed") is not True, back["item"])
        check("복귀 후 0:06.0→0:08.0→0:10.0→0:18.0 · 선택 표시 4 · 배지 사라짐",
              back["times"] == ["0:06.0", "0:08.0", "0:10.0", "0:18.0"] and back["onBtn"] == "4" and
              back["badge"] is None and back["fixedClass"] is False, back)
        # 다시 해제 → 8.00초 고정 (토글 왕복)
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='4']")
        page.wait_for_timeout(200)
        check("다시 누르면 또 해제 → 8.00초 고정",
              page.evaluate("() => { const i = window.__musicpick.state.items[1]; return i.beats === null && Math.abs(i.atSec - 8) < 0.001; }"))
        # 원래대로 16박 복귀
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='16']")
        page.wait_for_timeout(200)

        # ---------------------------------------------------------- 4. 고정 카드 레이아웃 (390 · 360)
        section("4. 고정 카드 레이아웃 — 390px · 360px 넘침 없음")
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='16']")
        page.wait_for_timeout(200)
        for w, h in ((390, 844), (360, 780)):
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(250)
            geo = page.evaluate("""() => {
                const li = document.querySelector('#timeline .item:nth-child(2)');
                const ir = li.getBoundingClientRect();
                const els = [...li.querySelectorAll('.beats, .beats button, .fixed-badge, .nudge, .row-btns, .mini')];
                const bad = [];
                for (const e of els) {
                    const r = e.getBoundingClientRect();
                    if (r.width > 0 && (r.left < ir.left - 1 || r.right > ir.right + 1)) bad.push([e.className, Math.round(r.left - ir.left), Math.round(r.right - ir.right)]);
                }
                return { overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                         liW: Math.round(ir.width), liH: Math.round(ir.height), bad,
                         badge: li.querySelector('.fixed-badge').textContent,
                         botScroll: li.querySelector('.item-bot').scrollWidth - li.querySelector('.item-bot').clientWidth };
            }""")
            check("%dpx: 가로 넘침 0 · 고정 카드 요소들이 카드 안에 있음" % w,
                  geo["overflowX"] <= 1 and not geo["bad"] and geo["botScroll"] <= 1, geo)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v19-fixed-360-check-%s.png" % TAG))
        # 16박 복귀해서 기준 상태로
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='16']")
        page.wait_for_timeout(200)
        check("16박 복귀 → 기준 0:06.0 · 0:08.0 · 0:16.0 · 0:24.0",
              page.evaluate("() => [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent)") == ["0:06.0", "0:08.0", "0:16.0", "0:24.0"])
        # 16박 버튼 클릭으로는 해제가 아니다 (이미 16박 선택 상태에서 다시 클릭한 것이므로 해제됨!) → 복구
        # (위에서 16박을 눌러 이미 해제됐을 수 있으니 상태 점검 후 박자 모드로 되돌림)
        if page.evaluate("() => window.__musicpick.state.items[1].beats") is None:
            page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='16']")
            page.wait_for_timeout(200)

        # ---------------------------------------------------------- 5. 🎙️ 노래 들으며 직접 찍기
        section("5. 🎙️ 노래 들으며 직접 찍기 (실시간 탭 입력)")
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(200)
        before = page.evaluate("() => ({ n: window.__musicpick.state.items.length, ids: window.__musicpick.state.items.map(i => i.cueId) })")
        check("찍기 전 타임라인 4개", before["n"] == 4, before)

        page.click("#tapOpen")
        page.wait_for_selector("#tapPanel:not([hidden])")
        page.wait_for_timeout(300)
        panel = page.evaluate("""() => {
            const pads = [...document.querySelectorAll('#tapPads .tap-pad')];
            return { openHidden: document.getElementById('tapOpen').hidden,
                     panelHidden: document.getElementById('tapPanel').hidden,
                     pads: pads.map(p => [p.dataset.tapCue, p.textContent.trim()]),
                     padH: pads.length ? Math.round(pads[0].getBoundingClientRect().height) : 0,
                     padW: pads.length ? Math.round(pads[0].getBoundingClientRect().width) : 0,
                     cols: pads.length >= 2 ? (pads[1].getBoundingClientRect().top === pads[0].getBoundingClientRect().top ? 2 : 1) : 0,
                     status: document.getElementById('tapStatus').textContent,
                     tip: document.getElementById('tapTip') ? document.getElementById('tapTip').textContent : document.querySelector('.tap-tip').textContent,
                     feed: document.getElementById('tapFeed').textContent,
                     count: document.getElementById('tapCount').textContent,
                     overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth };
        }""")
        check("찍기 버튼 누르면 패널 열림 · 찍기 버튼 숨김", panel["openHidden"] is True and panel["panelHidden"] is False, panel)
        check("현재 탭(스텝트레이닝) 패드 14개 · 무릎 빡 · 발차기 · 바람 포함",
              len(panel["pads"]) == 14 and ["s02", "무릎 빡"] in panel["pads"] and ["s03", "발차기"] in panel["pads"] and ["s01", "바람"] in panel["pads"],
              panel["pads"])
        check("패드는 큼직(높이 54px 이상) 2열 배치", panel["padH"] >= 54 and panel["cols"] == 2, panel)
        check("노래 재생 상태 표시", "노래 재생 중" in panel["status"], panel["status"])
        check("패널 열 때 가로 넘침 없음", panel["overflowX"] <= 1, panel["overflowX"])
        check("찍기 전 피드백은 안내 문구", "아직 찍은 게 없어요" in panel["feed"] and panel["count"] == "0개 찍음", panel)

        # 노래가 실제로 흐르는지 (elapsed 증가 · songPlay ❚❚)
        e0 = page.inner_text("#tapElapsed")
        page.wait_for_timeout(450)
        e1 = page.inner_text("#tapElapsed")
        check("노래 재생 시작 · 경과 시간이 흐름 (%s → %s)" % (e0, e1),
              re.match(r"^\d+\.\d\d초$", e0) and re.match(r"^\d+\.\d\d초$", e1) and e1 != e0, (e0, e1))
        check("원곡 미리듣기 버튼이 재생 중 표시(❚❚)", page.inner_text("#songPlay") == "❚❚", page.inner_text("#songPlay"))

        # 탭: 무릎 빡 → (0.45초) → 발차기 → (0.32초) → 바람
        page.click("#tapPads [data-tap-cue='s02']")
        page.wait_for_timeout(450)
        page.click("#tapPads [data-tap-cue='s03']")
        page.wait_for_timeout(320)
        page.click("#tapPads [data-tap-cue='s01']")
        page.wait_for_timeout(150)
        after_taps = page.evaluate("""() => {
            const M = window.__musicpick, t = M.state.timeline;
            const fixedItems = M.state.items.map((it, i) => ({ it, rec: t.items[i] })).filter(x => x.rec.fixed);
            return { n: M.state.items.length,
                     fixed: fixedItems.map(x => ({ cue: x.it.cueId, atSec: x.it.atSec, beats: x.it.beats, start: x.rec.start, voiceEnd: x.rec.voiceEnd })),
                     order: M.state.items.map(i => i.cueId),
                     starts: t.items.map(x => Math.round(x.start * 100) / 100),
                     feed: document.getElementById('tapFeed').textContent,
                     count: document.getElementById('tapCount').textContent,
                     timelineFixed: [...document.querySelectorAll('#timeline .item')].filter(li => li.querySelector('.fixed-badge')).map(li => li.querySelector('.fixed-badge').textContent),
                     overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth };
        }""")
        check("탭 3번 → 타임라인 4개 + 3개 = 7개", after_taps["n"] == 7, after_taps["n"])
        check("찍은 3개는 beats:null · atSec 고정 시간 아이템",
              len(after_taps["fixed"]) == 3 and all(f["beats"] is None and isinstance(f["atSec"], (int, float)) for f in after_taps["fixed"]),
              after_taps["fixed"])
        check("찍은 순서: 무릎 빡 → 발차기 → 바람", [f["cue"] for f in after_taps["fixed"]] == ["s02", "s03", "s01"], after_taps["fixed"])
        f = after_taps["fixed"]
        d12 = f[1]["atSec"] - f[0]["atSec"]
        d23 = f[2]["atSec"] - f[1]["atSec"]
        check("탭 간격이 실제 시간과 맞음 (0.45초·0.32초 간격, 오차 ±0.2초)",
              0.25 <= d12 <= 0.65 and 0.12 <= d23 <= 0.52, (d12, d23))
        check("atSec 이 0.01초 단위로 반올림됨",
              all(abs(round(x["atSec"] * 100) - x["atSec"] * 100) < 1e-6 for x in f), [x["atSec"] for x in f])
        check("타임라인은 시간순 정렬 (찍은 3개가 맨 앞 0.x초)",
              after_taps["order"] == ["s02", "s03", "s01", "st_count", "s02", "p07", "st_count"] and
              after_taps["starts"][:3] == [round(x["atSec"], 2) for x in f] and
              after_taps["starts"] == sorted(after_taps["starts"]), (after_taps["order"], after_taps["starts"]))
        check("피드백 '📍 바람 · x.xx초 찍힘!'", re.match(r"^📍 바람 · \d+\.\d\d초 찍힘!$", after_taps["feed"]) is not None, after_taps["feed"])
        check("찍은 개수 '3개 찍음'", after_taps["count"] == "3개 찍음", after_taps["count"])
        check("타임라인 카드 3개에 고정 배지 표시 (%s)" % after_taps["timelineFixed"],
              len(after_taps["timelineFixed"]) == 3 and all(b.startswith("⏱️ ") and b.endswith(" 고정") for b in after_taps["timelineFixed"]),
              after_taps["timelineFixed"])
        check("찍는 중 가로 넘침 없음", after_taps["overflowX"] <= 1, after_taps["overflowX"])
        page.evaluate("() => { const p = document.getElementById('tapPanel'); p.scrollIntoView({block:'start'}); window.scrollBy(0, -84); }")
        page.wait_for_timeout(200)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v19-tap-%s.png" % TAG))
        check("모든 효과음이 디코딩되어 길이를 앎 (s01·s02·s03)",
              page.evaluate("() => ['s01','s02','s03'].every(k => window.__musicpick.state.durations[k] > 0.1)"))

        # ⏹ 찍기 완료
        page.click("#tapDone")
        page.wait_for_timeout(300)
        done = page.evaluate("""() => {
            const M = window.__musicpick;
            return { panelHidden: document.getElementById('tapPanel').hidden,
                     openVisible: !document.getElementById('tapOpen').hidden,
                     songBtn: document.getElementById('songPlay').textContent,
                     toast: document.getElementById('toast').textContent,
                     order: M.state.items.map(i => i.cueId),
                     fixed: M.state.items.filter(i => i.beats == null).map(i => ({ cue: i.cueId, atSec: i.atSec })),
                     active: M.tapState().active,
                     playDisabled: document.getElementById('playBtn').disabled,
                     saveDisabled: document.getElementById('saveBtn').disabled,
                     stickyPlayDisabled: document.getElementById('stickyPlay').disabled,
                     starts: M.state.timeline.items.map(x => Math.round(x.start * 100) / 100),
                     total: Math.round(M.state.timeline.total * 100) / 100 };
        }""")
        check("찍기 완료 → 패널 닫힘 · 찍기 버튼 다시 보임", done["panelHidden"] is True and done["openVisible"] is True, done)
        check("노래 멈춤 (재생 버튼 ▶)", done["songBtn"] == "▶", done["songBtn"])
        check("찍기 상태 종료 · 완료 토스트 '3개 찍었어요'", done["active"] is False and "3개 찍었어요" in done["toast"], done["toast"])
        check("완료 후 7개 시간순 유지 · 찍은 3개 atSec 그대로",
              done["order"] == ["s02", "s03", "s01", "st_count", "s02", "p07", "st_count"] and
              [x["atSec"] for x in done["fixed"]] == [x["atSec"] for x in f], (done["order"], done["fixed"]))
        check("미리 듣기·저장 버튼 활성", not done["playDisabled"] and not done["saveDisabled"] and not done["stickyPlayDisabled"], done)
        # 찍은 고정 카드가 가장 처음 카드 → 그 카드의 ▶ 버튼으로 미리 듣기 가능
        page.click("#timeline .item:nth-child(1) [data-act='play']")
        page.wait_for_timeout(350)
        check("찍은 카드 ▶ → 미리 듣기 재생 시작",
              page.evaluate("() => !!window.__musicpick.state.playing"), page.evaluate("() => window.__musicpick.state.playing"))
        page.click("#playBtn")
        page.wait_for_timeout(150)
        check("미리 듣기 정지", page.evaluate("() => !window.__musicpick.state.playing"))
        check("스튜디오 JS 오류 없음", not errors, errors[:5])
        errors.clear()

        # ---------------------------------------------------------- 6. 오프라인 렌더(고정 아이템 atSec) · WAV 저장
        section("6. 오프라인 렌더 — 고정 아이템이 atSec에 정확히 믹싱 · WAV 저장")
        mixres = page.evaluate("""async () => {
            const M = window.__musicpick, C = window.MusicPickCore;
            const saved = {
                items: JSON.parse(JSON.stringify(M.state.items)),
                track: M.state.track, bpm: M.state.bpm, start: M.state.start, songStart: M.state.songStart,
                tail: M.state.tail, fade: M.state.fade, duck: M.state.duck, musicVol: M.state.musicVol,
                fmt: M.state.fmt, kbps: M.state.kbps
            };
            const AC = new (window.AudioContext || window.webkitAudioContext)();
            const silent = AC.createBuffer(1, 44100 * 30, 44100);
            M.state.track = { name: 'silence', buffer: silent, dur: 30, sr: 44100, ch: 1 };
            M.state.bpm = 120; M.state.start = 6; M.state.songStart = 0;
            M.state.tail = 3; M.state.fade = 3; M.state.duck = 0.28; M.state.musicVol = 1;
            M.state.items = [{ cueId: 's02', beats: null, atSec: 3.00 }];
            M.recompute();
            const tl = M.state.timeline;
            const chans = await M.renderMix();
            const d = chans[0], sr = 44100;
            function peak(a, b) {
                let p = 0;
                for (let i = Math.max(0, Math.floor(a * sr)); i < Math.min(d.length, Math.floor(b * sr)); i++) {
                    const v = Math.abs(d[i]); if (v > p) p = v;
                }
                return p;
            }
            let onset = -1;
            for (let i = 0; i < d.length; i++) { if (Math.abs(d[i]) > 1e-5) { onset = i / sr; break; } }
            let loudOnset = -1;
            for (let i = 0; i < d.length; i++) { if (Math.abs(d[i]) > 0.01) { loudOnset = i / sr; break; } }
            let end = -1;
            for (let i = d.length - 1; i >= 0; i--) { if (Math.abs(d[i]) > 0.001) { end = i / sr; break; } }
            window.__v19saved = saved;
            return { total: tl.total, anchor: tl.anchor, start: tl.items[0].start,
                     renderedSec: d.length / sr, onset, loudOnset, end,
                     beforePeak: peak(0, 2.95), atPeak: peak(3.0, 3.35), afterPeak: peak(4.0, 9.0),
                     tailPeak: peak(3.35, 3.6) };
        }""")
        check("고정 3.00초 아이템 타임라인: start 3.00 · voiceEnd 3.30 · 총 길이 9.30초",
              abs(mixres["start"] - 3.0) < 1e-6 and abs(mixres["total"] - 9.3) < 0.01, mixres)
        check("렌더 길이 ≈ 9.30초", abs(mixres["renderedSec"] - 9.3) < 0.05, mixres["renderedSec"])
        check("고정 시각 전(0~2.95초)은 무음", mixres["beforePeak"] < 1e-4, mixres["beforePeak"])
        check("고정 시각 3.00초에 정확히 소리 시작 (첫 소리 샘플 %.4f초, 오차 ±0.01초)" % mixres["onset"],
              abs(mixres["onset"] - 3.0) <= 0.01, mixres["onset"])
        check("효과음 자체의 부드러운 어택 뒤(%.3f초) 본음이 올라옴" % mixres["loudOnset"],
              3.0 <= mixres["loudOnset"] <= 3.1, mixres["loudOnset"])
        check("3.00~3.35초에 효과음이 실제로 믹싱됨 (피크 > 0.05)", mixres["atPeak"] > 0.05, mixres["atPeak"])
        check("효과음(무릎 빡 ≈0.30초) 뒤에는 다시 무음", mixres["afterPeak"] < 0.001 and mixres["tailPeak"] < 0.001, mixres)

        # WAV 저장 다운로드 (테스트 상태 그대로 = 9.3초 고정 아이템 1개)
        page.click("#fmtSeg button[data-fmt='wav']")
        page.wait_for_timeout(150)
        with page.expect_download(timeout=60000) as dl_info:
            page.click("#saveBtn")
        dl = dl_info.value
        wav_path = os.path.join(TMP, "v19-fixed-test.wav")
        dl.save_as(wav_path)
        size = os.path.getsize(wav_path)
        with open(wav_path, "rb") as fh:
            head = fh.read(44)
        riff = head[0:4].decode("ascii", "replace")
        data_size = struct.unpack("<I", head[40:44])[0]
        ch = struct.unpack("<H", head[22:24])[0]
        sr = struct.unpack("<I", head[24:28])[0]
        sec = data_size / (sr * ch * 2)
        check("고정 아이템 상태로 WAV 저장 다운로드 (%s)" % dl.suggested_filename,
              riff == "RIFF" and dl.suggested_filename.lower().endswith(".wav"), (riff, dl.suggested_filename))
        check("WAV 실제 길이 %.2f초 ≈ 9.30초 · 44.1kHz · 모노" % sec,
              abs(sec - 9.3) < 0.05 and sr == 44100 and ch == 1, (sec, sr, ch, size))

        # 원래 상태 복원 (저장된 노래·타임라인·형식)
        page.evaluate("""() => {
            const M = window.__musicpick, s = window.__v19saved;
            M.state.items = s.items; M.state.track = s.track; M.state.bpm = s.bpm; M.state.start = s.start;
            M.state.songStart = s.songStart; M.state.tail = s.tail; M.state.fade = s.fade;
            M.state.duck = s.duck; M.state.musicVol = s.musicVol;
            delete window.__v19saved;
            M.recompute();
        }""")
        page.click("#fmtSeg button[data-fmt='mp3'][data-kbps='192']")
        page.wait_for_timeout(200)
        check("원래 타임라인 복원 (7개)",
              page.evaluate("() => window.__musicpick.state.items.length") == 7)

        # ---------------------------------------------------------- 7. 서비스 워커 · 기존 모드
        section("7. 서비스 워커 · 기존 모드 유지")
        sw_txt = page.evaluate("async () => await (await fetch('sw.js?x=' + Date.now())).text()")
        check("sw.js CACHE 이름이 musicpick-vN 형식", bool(re.search(r"const CACHE = 'musicpick-v\d+'", sw_txt)))
        bg = sw_txt[sw_txt.find("const BG_AUDIO"):]
        bg = bg[:bg.find("];") + 2] if "const BG_AUDIO" in sw_txt else ""
        check("BG_AUDIO 프리캐시에 poomsae/step mp3 없음", bool(bg) and "poomsae_" not in bg and "step_" not in bg, bg[:120])
        page.click("#backBtn")
        page.wait_for_selector("#viewHome:not([hidden])")
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(250)
        check("몸풀기: 자동 순서 18개 유지 · 찍기 버튼 있음",
              page.eval_on_selector_all("#timeline .item", "els => els.length") == 18 and page.is_visible("#tapOpen"))
        page.click("#groupTabs .tab[data-group='stand']")
        page.wait_for_timeout(120)
        # 몸풀기 카드에서도 박자 토글 해제 동작 확인
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='16']")
        page.wait_for_timeout(200)
        warm_fixed = page.evaluate("""() => { const M = window.__musicpick;
            const i = M.state.items[1]; const li = document.querySelector('#timeline .item:nth-child(2)');
            return { beats: i.beats, atSec: i.atSec, badge: li.querySelector('.fixed-badge') ? li.querySelector('.fixed-badge').textContent : null }; }""")
        check("몸풀기 카드도 박자 해제 → 10.00초 고정 (시작 6 + 시작멘트 8박 4초)",
              warm_fixed["beats"] is None and abs(warm_fixed["atSec"] - 10.0) < 0.001 and warm_fixed["badge"] == "⏱️ 10.00초 고정", warm_fixed)
        # 원복 (새로고침 없이 상태 저장 방지용으로 16박 복귀)
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='16']")
        page.wait_for_timeout(150)
        page.click("#backBtn")
        page.wait_for_timeout(150)
        page.click("#hubCards .hub-card[data-mode='rope']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(200)
        check("줄넘기: 기본 순서 2개 유지 · 찍기 버튼 있음",
              page.eval_on_selector_all("#timeline .item", "els => els.length") == 2 and page.is_visible("#tapOpen"))
        check("기존 모드 JS 오류 없음", not errors, errors[:5])
        errors.clear()

        # ---------------------------------------------------------- 8. 데스크톱
        section("8. 데스크톱 (1280×800)")
        page.set_viewport_size({"width": 1280, "height": 800})
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        check("데스크톱 홈 가로 넘침 없음", no_h_overflow(page))
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v19-home-desktop-%s.png" % TAG))

        check("실패한 요청 없음", not bad_responses, bad_responses[:5])
        browser.close()
    if httpd:
        httpd.shutdown()

    section("결과 (%s)" % TAG)
    passed = sum(1 for _, ok_, _ in results if ok_)
    total = len(results)
    print("%d / %d 통과" % (passed, total))
    for name, ok_, detail in results:
        if not ok_:
            print("  ✗ " + name + "  << " + str(detail))
    print("\n스크린샷:")
    for f in ("music-pick-v19-home", "music-pick-v19-fixed", "music-pick-v19-tap",
              "music-pick-v19-fixed-360-check", "music-pick-v19-home-desktop"):
        pth = os.path.join(SHOTS, "%s-%s.png" % (f, TAG))
        if os.path.exists(pth):
            print("  %s  (%.0fKB)" % (pth, os.path.getsize(pth) / 1024))
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
