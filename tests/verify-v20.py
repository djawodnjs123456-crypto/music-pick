#!/usr/bin/env python3
"""🎵 뮤직픽 v20 검증 — 찍기 재생 바(seek) · ⏪ -5초 / ▶️ 재생·⏸ 일시정지 / ⏩ +5초
                              + 이미 찍어 둔 효과음도 재생 시 그 시각에 함께 들려주기

1) 단위 테스트(tests/index.html) 전부 통과 + JS 오류 0 (로컬)
2) 홈: Patch 1.0.20 · 가로 넘침 0 · (라이브) sw.js musicpick-v20 · ?v=20
3) 스텝트레이닝 & 음악품새 → 24초 WAV 업로드 → songStart(약 6초, 파형 밀기) 설정
   · 찍기 패널: 0:00.00 ~ 곡 끝(songDur = dur - songStart) 표시 · 슬라이더 · 4버튼
   · 재생 시작 시 이미 담아 둔 효과음(6.0초 st_count · 8.0초 s02)이 그 시각에 예약됨
     (AudioBufferSourceNode.start 호출 시각 실측 + __musicpick.tapDebug().sched)
4) ⏸ 일시정지 → 예약 소리 모두 stop() 취소 · ▶️ 재생 → 현재 위치 이후만 다시 예약
5) ⏩ +5초 / ⏪ -5초: 위치 이동 · 재생 유지/재시작(끊김 없이 재예약) · 새 위치 이후만 예약
6) 슬라이더 드래그(재생 중/일시정지 중/끝난 뒤): 즉시 이동 · 상태 유지/자동 이어재생
7) 패드 탭: 이동한 시각(0.01초)에 담김 · 기존 아이템 유지 · 시간순 정렬
   · 즉시 미리듣기(monitor) 1회만 · 방금 누른 소리는 예약 재생 안 됨(이중 재생 0)
8) 노래 끝(⏹ 노래가 끝났어요) → ⏪ -5초로 되돌려 이어 재생 + 그 위치 이후 효과음 예약·재생
   · 끝난 뒤 슬라이더로 되돌려도 자동으로 이어 재생
9) 390px · 360px: 가로 넘침 0 · 컨트롤이 패널 안에 들어감(잘림 없음)
10) ⏹ 찍기 완료: 패널 닫힘 · 노래/예약 소리 정지 · 타임라인 유지 · WAV 저장 · 다른 모드 회귀 · JS 오류 0

    python3 tests/verify-v20.py            # 로컬(http://127.0.0.1:8853)
    python3 tests/verify-v20.py --live     # 라이브(GitHub Pages)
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
PORT = 8853
BASE = "https://djawodnjs123456-crypto.github.io/music-pick" if LIVE else "http://127.0.0.1:%d" % PORT
SHOTS = os.path.join(WS, "downloads")
os.makedirs(SHOTS, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="musicpick-v20-")
TAG = "live" if LIVE else "local"

TRACK_DUR = 24.0
WAVE_FRAC = 0.25          # 파형을 25%까지 밀어 songStart ≈ 6.0초

results = []
_T0 = time.time()

# AudioBufferSourceNode.start / stop 호출을 바깥에서 기록해 '실제로 예약·취소됐는지'를 확인합니다.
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
    print(("  ✓ " if cond else "  ✗ ") + name + ("" if cond else "  << " + str(detail)[:600]), flush=True)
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


def make_music(path, seconds=24.0, bpm=120.0, rate=44100):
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


def fmt_seek(sec):
    r = round(max(0.0, float(sec)) * 100) / 100.0
    m = int(r // 60)
    s = r - m * 60
    return "%d:%05.2f" % (m, s)


def fmt_sec2(sec):
    r = round(max(0.0, float(sec)) * 100) / 100.0
    if r < 60:
        return "%.2f초" % r
    m = int(r // 60)
    s = r - m * 60
    return "%d:%05.2f" % (m, s)


def no_h_overflow(page):
    return page.evaluate("""() => {
        const d = document.documentElement, b = document.body;
        return Math.max(d.scrollWidth, b.scrollWidth) <= Math.ceil(window.innerWidth) + 1;
    }""")


def tdbg(page):
    return page.evaluate("() => window.__musicpick.tapDebug()")


def alog(page):
    return page.evaluate("() => window.__audioLog")


def main():
    httpd = None if LIVE else serve()
    music = make_music(os.path.join(TMP, "v20-test-120bpm-24s.wav"), TRACK_DUR, 120.0)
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

        # ---------------------------------------------------------- 1. 단위 테스트 / 라이브 버전
        if not LIVE:
            section("1. 단위 테스트 (tests/index.html)")
            page.goto(BASE + "/tests/index.html")
            page.wait_for_function("() => window.__testSummary", timeout=90000)
            summary = page.evaluate("() => window.__testSummary")
            check("단위 테스트 %d개 통과" % summary["total"], summary["failed"] == 0,
                  json.dumps(summary["failures"], ensure_ascii=False)[:900])
            check("단위 테스트 296개 이상 유지", summary["total"] >= 296, summary["total"])
            check("테스트 페이지 JS 오류 없음", not errors, errors)
            errors.clear()
        else:
            section("1. 라이브 버전 확인")
            html = page.evaluate("async () => await (await fetch('%s/index.html?x=' + Date.now())).text()" % BASE)
            sw_txt = page.evaluate("async () => await (await fetch('%s/sw.js?x=' + Date.now())).text()" % BASE)
            js_txt = page.evaluate("async () => await (await fetch('%s/js/app.js?x=' + Date.now())).text()" % BASE)
            check("라이브 index.html 에 Patch 1.0.20", "Patch 1.0.20" in html)
            check("라이브 index.html 스크립트 ?v=20",
                  "js/core.js?v=20" in html and "js/app.js?v=20" in html and "js/vendor/lame.min.js?v=20" in html)
            check("라이브 sw.js CACHE = musicpick-v20 (ASSETS ?v=20)",
                  "const CACHE = 'musicpick-v20'" in sw_txt and "./js/app.js?v=20" in sw_txt)
            check("라이브 index.html 에 v20 재생 바·버튼 포함",
                  all(k in html for k in ('id="tapSeek"', 'id="tapMinus5"', 'id="tapPlus5"', 'id="tapPlay"', 'id="tapDur"')))
            check("라이브 app.js 에 v20 예약·취소(scheduleSongCues·cancelSongCues) 포함",
                  "function scheduleSongCues" in js_txt and "function cancelSongCues" in js_txt)

        # ---------------------------------------------------------- 2. 모바일 홈
        section("2. 모바일 홈 (390×844)")
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(400)
        check("홈 가로 넘침 없음", no_h_overflow(page))
        patch = page.inner_text("#patchRefresh")
        sw_ver = page.evaluate("async () => { const t = await (await fetch('sw.js')).text(); const m = t.match(/CACHE = 'musicpick-v(\\d+)'/); return m ? m[1] : ''; }")
        check("패치 배지가 sw.js 캐시와 같은 버전 (Patch 1.0.%s)" % sw_ver, bool(sw_ver) and ("Patch 1.0.%s" % sw_ver) in patch, patch)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v20-home-%s.png" % TAG), full_page=True)

        # ---------------------------------------------------------- 3. 스튜디오 · 노래 · songStart
        section("3. 스튜디오 — 24초 노래 · songStart(파형 25%% ≈ 6초) · 기존 타임라인 2개")
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(250)
        check("스튜디오 진입 · 직접 찍기 버튼 보임", page.is_visible("#tapOpen") and "노래 들으며 직접 찍기" in page.inner_text("#tapOpen"))
        page.set_input_files("#fileInput", music)
        page.wait_for_selector("#trackBox:not([hidden])", timeout=60000)
        page.wait_for_function("() => { const t = document.getElementById('bpmHint').textContent || ''; return t && t.indexOf('찾는 중') < 0; }", timeout=90000)
        page.wait_for_timeout(200)
        page.fill("#bpmInput", "120")
        page.dispatch_event("#bpmInput", "change")
        page.wait_for_timeout(200)

        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(150)
        page.click("#quickCues .chip[data-cue='st_count']")
        page.click("#cuePalette .chip[data-cue='s02']")
        page.wait_for_function("() => window.__musicpick.state.durations.st_count > 0 && window.__musicpick.state.durations.s02 > 0", timeout=30000)
        page.wait_for_timeout(200)
        tl0 = page.evaluate("""() => { const M = window.__musicpick, t = M.state.timeline;
            return { items: M.state.items.map(i => ({cue: i.cueId, beats: i.beats, atSec: i.atSec})),
                     starts: t.items.map(x => Math.round(x.start * 100) / 100) }; }""")
        check("기존 타임라인 2개: st_count@6.0초 · s02@8.0초",
              tl0["starts"] == [6.0, 8.0] and [i["cue"] for i in tl0["items"]] == ["st_count", "s02"], tl0)

        # 파형을 25% 지점으로 밀어 songStart ≈ 6.0초
        page.evaluate("() => document.getElementById('trackBox').scrollIntoView({block:'center'})")
        page.wait_for_timeout(150)
        wb = page.eval_on_selector("#wave", "e => { const r = e.getBoundingClientRect(); return {x:r.left, y:r.top, w:r.width, h:r.height}; }")
        x0 = wb["x"] + wb["w"] * WAVE_FRAC
        y0 = wb["y"] + wb["h"] / 2
        page.mouse.move(x0 - 20, y0)
        page.mouse.down()
        page.mouse.move(x0 - 5, y0, steps=3)
        page.mouse.move(x0, y0, steps=2)
        page.mouse.up()
        page.wait_for_timeout(250)
        song_start = page.evaluate("() => window.__musicpick.state.songStart")
        song_dur = TRACK_DUR - song_start
        check("파형 밀기 → songStart ≈ %.1f초 (5.6~6.4)" % (TRACK_DUR * WAVE_FRAC),
              5.6 <= song_start <= 6.4, song_start)
        tl1 = page.evaluate("""() => { const t = window.__musicpick.state.timeline;
            return { starts: t.items.map(x => Math.round(x.start * 100) / 100), songDur: Math.round(t.songDur * 100) / 100 }; }""")
        check("타임라인 상대 시각 유지(st_count@6.0·s02@8.0) · songDur = %.2f" % song_dur,
              tl1["starts"] == [6.0, 8.0] and abs(tl1["songDur"] - song_dur) < 0.02, tl1)
        items0 = page.evaluate("() => JSON.parse(JSON.stringify(window.__musicpick.state.items))")
        dur_cues = page.evaluate("() => Object.assign({}, window.__musicpick.state.durations)")

        # ---------------------------------------------------------- 4. 찍기 패널 · 재생 바 · 예약
        section("4. 🎙️ 찍기 패널 — 재생 바(0:00.00 ~ 곡 끝) · 버튼 4개 · 찍어 둔 소리 예약")
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(150)
        page.click("#tapOpen")
        page.wait_for_selector("#tapPanel:not([hidden])")
        ui = page.evaluate("""() => {
            const g = id => document.getElementById(id);
            return {
              replay: g('tapReplay').textContent.trim(), minus5: g('tapMinus5').textContent.trim(),
              plus5: g('tapPlus5').textContent.trim(), playBtn: g('tapPlay').textContent.trim(),
              cur: g('tapCur').textContent.trim(), dur: g('tapDur').textContent.trim(),
              seekMin: g('tapSeek').min, seekMax: g('tapSeek').max,
              seekVal: parseInt(g('tapSeek').value, 10),
              status: g('tapStatus').textContent, elapsed: g('tapElapsed').textContent,
              sliderW: Math.round(g('tapSeek').getBoundingClientRect().width),
              overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth
            };
        }""")
        check("버튼 문구: '↺ 처음부터' · '⏪ -5초' · '⏩ +5초' · 재생 중 '⏸ 일시정지'",
              ui["replay"] == "↺ 처음부터" and ui["minus5"] == "⏪ -5초" and ui["plus5"] == "⏩ +5초" and ui["playBtn"] == "⏸ 일시정지", ui)
        check("재생 바 오른쪽 = 곡 끝(0:%05.2f, songDur %.2f초) · 왼쪽 0:00.xx" % (song_dur, song_dur),
              ui["dur"] == fmt_seek(song_dur) and re.match(r"^0:0\d\.\d\d$", ui["cur"]) is not None, (ui["cur"], ui["dur"], song_dur))
        check("재생 바 슬라이더(0~1000) 보임 · 너비 %dpx" % ui["sliderW"], ui["sliderW"] >= 100 and ui["seekMax"] == "1000", ui)
        check("상태 '노래 재생 중'", "노래 재생 중" in ui["status"], ui["status"])
        e0 = page.inner_text("#tapElapsed")
        page.wait_for_timeout(450)
        e1 = page.inner_text("#tapElapsed")
        check("노래 재생 진행 · 경과 시간 증가 (%s → %s)" % (e0, e1), re.match(r"^\d+\.\d\d초$", e1) is not None and e1 != e0, (e0, e1))
        slider_moved = page.evaluate("() => parseInt(document.getElementById('tapSeek').value, 10)")
        check("슬라이더도 재생 위치를 따라 이동 (value %d > 0)" % slider_moved, slider_moved > 0, slider_moved)

        log1 = alog(page)
        d1 = tdbg(page)
        check("재생 시작 시 타임라인 2개가 그 시각에 예약됨 (st_count 6.0초 · s02 8.0초)",
              [s["cueId"] for s in d1["sched"]] == ["st_count", "s02"] and
              abs(d1["sched"][0]["delay"] - 6.0) < 0.06 and abs(d1["sched"][1]["delay"] - 8.0) < 0.06, d1["sched"])
        sched_starts = [s for s in log1["starts"] if s["argc"] == 1]
        check("실제 예약 호출 2건 (AudioBufferSourceNode.start(when) — 6.06초·8.06초 뒤)",
              len(sched_starts) == 2 and
              abs((sched_starts[0]["when"] - sched_starts[0]["ct"]) - 6.06) < 0.08 and
              abs((sched_starts[1]["when"] - sched_starts[1]["ct"]) - 8.06) < 0.08,
              [(round(s["when"] - s["ct"], 3), round(s["bufDur"], 2)) for s in sched_starts])
        check("예약된 소리 버퍼 = st_count · s02 효과음 길이",
              abs(sched_starts[0]["bufDur"] - dur_cues["st_count"]) < 0.01 and
              abs(sched_starts[1]["bufDur"] - dur_cues["s02"]) < 0.01,
              (sched_starts[0]["bufDur"], dur_cues["st_count"], sched_starts[1]["bufDur"], dur_cues["s02"]))
        song_starts = [s for s in log1["starts"] if s["argc"] >= 2 and s["offset"] is not None]
        check("노래는 songStart(%.2f초)에서 출발 — 상대 시각 오차 없음" % song_start,
              len(song_starts) == 1 and abs(song_starts[0]["offset"] - song_start) < 0.01 and abs(song_starts[0]["bufDur"] - TRACK_DUR) < 0.02,
              [(s["offset"], s["bufDur"]) for s in song_starts])

        # 390 · 360 레이아웃
        for w, h in ((390, 844), (360, 780)):
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(250)
            geo = page.evaluate("""() => {
                const p = document.getElementById('tapPanel').getBoundingClientRect();
                const ids = ['tapDone', 'tapSeek', 'tapCur', 'tapDur', 'tapReplay', 'tapMinus5', 'tapPlay', 'tapPlus5'];
                const bad = [], clipped = [];
                for (const id of ids) {
                    const e = document.getElementById(id), r = e.getBoundingClientRect();
                    if (r.left < p.left - 1 || r.right > p.right + 1) bad.push([id, Math.round(r.left - p.left), Math.round(r.right - p.right)]);
                    if (id !== 'tapSeek' && id !== 'tapCur' && id !== 'tapDur' && e.scrollWidth > e.clientWidth + 1) clipped.push([id, e.scrollWidth, e.clientWidth]);
                }
                return { bad, clipped, overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                         panelW: Math.round(p.width), seekW: Math.round(document.getElementById('tapSeek').getBoundingClientRect().width),
                         cols: (() => { const ps = [...document.querySelectorAll('#tapPads .tap-pad')]; return ps.length > 1 ? Math.round(ps[1].getBoundingClientRect().top) === Math.round(ps[0].getBoundingClientRect().top) : 0; })() };
            }""")
            check("%dpx: 가로 넘침 0 · 재생 바·버튼 잘림 없음 · 패드 2열" % w,
                  geo["overflowX"] <= 1 and not geo["bad"] and not geo["clipped"] and geo["seekW"] >= 90 and geo["cols"] == 1, geo)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)

        # ---------------------------------------------------------- 5. 일시정지 · 예약 취소
        section("5. ⏸ 일시정지 — 예약 소리 모두 취소 · ▶️ 재생 — 현재 위치 이후만 재예약")
        page.click("#tapPlay")
        page.wait_for_timeout(120)
        d2 = tdbg(page)
        check("일시정지: 재생 멈춤 · 버튼 '▶️ 재생' · 상태 '일시정지'",
              d2["playing"] is False and page.inner_text("#tapPlay").strip() == "▶️ 재생" and "일시정지" in page.inner_text("#tapStatus"), d2)
        check("일시정지: 경과 시간 멈춤 (lastRel %.2f)" % d2["lastRel"], 0.3 <= d2["lastRel"] <= 3.0, d2["lastRel"])
        log2 = alog(page)
        stop_ids = set(x["id"] for x in log2["stops"])
        sched1_ids = [s["id"] for s in sched_starts]
        check("일시정지: 예약했던 효과음 2개 모두 stop() 취소 (중복·겹침 방지)",
              len(sched1_ids) == 2 and all(i in stop_ids for i in sched1_ids), (sched1_ids, sorted(stop_ids)))
        n_starts_before = len(log2["starts"])

        # 일시정지 중 ⏩ +5초 → 위치만 이동 (재생 안 함)
        rel_paused = d2["lastRel"]
        page.click("#tapPlus5")
        page.wait_for_timeout(120)
        d3 = tdbg(page)
        exp_plus = min(song_dur, rel_paused + 5.0)
        check("일시정지 중 ⏩ +5초 → 위치 +5초 (%.2f → %.2f), 재생은 그대로 멈춤" % (rel_paused, exp_plus),
              d3["playing"] is False and abs(d3["lastRel"] - exp_plus) < 0.12 and d3["sched"] == [], d3)
        cur_txt = page.inner_text("#tapCur").strip()
        check("바 왼쪽 시각도 이동 위치로 갱신 (%s ≈ %s)" % (cur_txt, fmt_seek(exp_plus)),
              cur_txt == fmt_seek(d3["lastRel"]), (cur_txt, d3["lastRel"]))
        check("일시정지 중 이동은 새 예약 재생 없음", len(alog(page)["starts"]) == n_starts_before, len(alog(page)["starts"]) - n_starts_before)
        page.click("#tapMinus5")
        page.wait_for_timeout(120)
        d4 = tdbg(page)
        check("⏪ -5초 → 원래 위치로 (%.2f)" % rel_paused, d4["playing"] is False and abs(d4["lastRel"] - rel_paused) < 0.12, d4)

        # ▶️ 재생 → 현재 위치(~0.8초) 이후만 재예약
        page.click("#tapPlay")
        page.wait_for_timeout(150)
        d5 = tdbg(page)
        resume_rel = d5["lastRel"]
        check("▶️ 재생: 이어서 재생 시작 (위치 %.2f초, '⏸ 일시정지')" % resume_rel,
              d5["playing"] is True and page.inner_text("#tapPlay").strip() == "⏸ 일시정지" and resume_rel < 3.0, d5)
        check("재개: 현재 위치 이후의 2개만 재예약 (delay ≈ 6.0-%.2f, 8.0-%.2f)" % (resume_rel, resume_rel),
              [s["cueId"] for s in d5["sched"]] == ["st_count", "s02"] and
              abs(d5["sched"][0]["delay"] + resume_rel - 6.0) < 0.35 and abs(d5["sched"][1]["delay"] + resume_rel - 8.0) < 0.35,
              (resume_rel, d5["sched"]))
        new_sched = [s for s in alog(page)["starts"] if s["argc"] == 1][2:]
        check("재개 시 실제 예약 호출 2건 (when-ct ≈ 0.06+delay)",
              len(new_sched) == 2 and
              abs((new_sched[0]["when"] - new_sched[0]["ct"]) - (0.06 + d5["sched"][0]["delay"])) < 0.25 and
              abs((new_sched[1]["when"] - new_sched[1]["ct"]) - (0.06 + d5["sched"][1]["delay"])) < 0.25,
              [(round(s["when"] - s["ct"], 2), s["bufDur"]) for s in new_sched])

        # ---------------------------------------------------------- 6. ⏩ +5초 / ⏪ -5초 (재생 중)
        section("6. 재생 중 ⏩ +5초 / ⏪ -5초 — 그 자리에서 다시 재생 · 새 위치 이후만 예약")
        # +5 했을 때 6초(첫 효과음)와 8초(둘째) 경계를 피해 7초대에 오도록 기다립니다
        page.wait_for_function("() => window.__musicpick.tapDebug().lastRel >= 1.9", timeout=4000)
        before_plus = tdbg(page)
        n_sched_before = len([s for s in alog(page)["starts"] if s["argc"] == 1])
        page.click("#tapPlus5")
        page.wait_for_timeout(180)
        d6 = tdbg(page)
        exp6 = min(song_dur, before_plus["lastRel"] + 5.0)
        check("⏩ +5초: 위치 %.2f → %.2f · 계속 재생" % (before_plus["lastRel"], exp6),
              d6["playing"] is True and abs(d6["lastRel"] - exp6) < 0.55, (before_plus["lastRel"], d6, exp6))
        log6 = alog(page)
        sched6 = [s for s in log6["starts"] if s["argc"] == 1][n_sched_before:]
        anchor6 = d6["lastRel"]
        exp6_items = [it for it in (("st_count", 6.0), ("s02", 8.0)) if it[1] >= anchor6 - 0.35]
        check("새 위치(%.2f) 이후 항목만 재예약 (%s)" % (anchor6, [c for c, _ in exp6_items]),
              [s["cueId"] for s in d6["sched"]] == [c for c, _ in exp6_items] and
              all(0.0 <= anchor6 - (s["rel"] - s["delay"]) <= 0.5 for s in d6["sched"]), d6["sched"])
        check("재예약된 효과음은 AudioBufferSourceNode.start 로 실제 호출됨", len(sched6) == len(exp6_items), (len(sched6), len(exp6_items)))
        stopped_ids6 = set(x["id"] for x in log6["stops"])
        prev_sched_ids = [s["id"] for s in new_sched]
        check("이동 전 예약 소리도 모두 stop() 취소", all(i in stopped_ids6 for i in prev_sched_ids), (prev_sched_ids, sorted(stopped_ids6)))

        # 한 번 더 +5 → 약 11초: 6·8초 효과음은 이미 지나갔으므로 예약 0개
        page.click("#tapPlus5")
        page.wait_for_timeout(160)
        d7 = tdbg(page)
        check("⏩ +5초 한 번 더 → %.2f초 · 지난 효과음(6·8초)은 다시 예약하지 않음(sched 0개)" % d7["lastRel"],
              d7["playing"] is True and d7["lastRel"] > 10.5 and d7["sched"] == [], d7)
        check("재생은 끊기지 않고 계속 ('⏸ 일시정지' 표시)", page.inner_text("#tapPlay").strip() == "⏸ 일시정지" and "노래 재생 중" in page.inner_text("#tapStatus"))

        # ⏪ -5초 → 7초대: 6.0초 st_count 는 지났고 8.0초 s02 만 재예약
        page.click("#tapMinus5")
        page.wait_for_timeout(160)
        d8 = tdbg(page)
        check("⏪ -5초 → %.2f초로 되돌아 재생" % d8["lastRel"], d8["playing"] is True and 5.5 <= d8["lastRel"] <= 8.3, d8)
        sched_rel8 = (d8["sched"][0]["rel"] - d8["sched"][0]["delay"]) if d8["sched"] else (d8["lastRel"] - 0.16)
        exp8 = [c for c, at in (("st_count", 6.0), ("s02", 8.0)) if at >= sched_rel8 - 0.03]
        check("되돌린 위치(%.2f) 이후 항목만 재예약 (%s)" % (sched_rel8, exp8),
              [s["cueId"] for s in d8["sched"]] == exp8, (sched_rel8, d8["sched"]))
        check("예약 항목은 각자의 타임라인 시각에 정확히 (delay + 출발위치 = 항목시각)",
              all(abs((s["rel"] - s["delay"]) - sched_rel8) < 0.01 and s["delay"] >= -0.04 for s in d8["sched"]), d8["sched"])

        # ---------------------------------------------------------- 7. 패드 탭 (이동한 시각 · 이중 재생 0)
        section("7. 패드 탭 — 이동한 시각(0.01초)에 추가 · 기존 유지 · 즉시 미리듣기 1회(이중 재생 0)")
        page.click("#tapMinus5")         # → 약 1초대로 되돌림
        page.wait_for_timeout(180)
        d9 = tdbg(page)
        check("⏪ -5초로 앞부분(%.2f초)으로" % d9["lastRel"], d9["playing"] is True and d9["lastRel"] < 3.5, d9)
        n_before_tap_starts = len(alog(page)["starts"])
        items_before = page.evaluate("() => JSON.parse(JSON.stringify(window.__musicpick.state.items))")
        page.click("#tapPads [data-tap-cue='s03']")
        tap_rel = page.evaluate("() => window.__musicpick.tapDebug().lastRel")
        page.wait_for_timeout(220)
        after = page.evaluate("""() => {
            const M = window.__musicpick, t = M.state.timeline;
            return { items: JSON.parse(JSON.stringify(M.state.items)),
                     tlStarts: t.items.map(x => Math.round(x.start * 100) / 100),
                     tlCues: t.items.map(x => x.cueId),
                     tlFixed: t.items.map(x => !!x.fixed),
                     feed: document.getElementById('tapFeed').textContent.trim(),
                     count: document.getElementById('tapCount').textContent.trim(),
                     badges: [...document.querySelectorAll('#timeline .item .fixed-badge')].map(e => e.textContent.trim()),
                     times: [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent.trim()),
                     dbg: M.tapDebug() };
        }""")
        new_item = after["items"][0] if len(after["items"]) == 3 and after["items"][0].get("cueId") == "s03" else {}
        check("기존 2개 그대로 유지 + 새 효과음 1개 추가 (총 3개 · 시간순으로 맨 앞)",
              after["items"][1:] == items_before and len(after["items"]) == 3 and new_item.get("cueId") == "s03", after["items"])
        check("방금 누른 s03 · beats:null 고정 · atSec %.2f ≈ 누른 시각(%.2f초, 오차 ±0.25)"
              % (new_item.get("atSec", -1), tap_rel),
              new_item.get("cueId") == "s03" and new_item.get("beats") is None and
              abs(new_item.get("atSec", -99) - tap_rel) <= 0.25 and
              abs(round(new_item.get("atSec", 0) * 100) - new_item.get("atSec", 0) * 100) < 1e-6, (new_item, tap_rel))
        check("타임라인 시간순 정렬: s03(%.2f) → st_count(6.0) → s02(8.0)" % new_item.get("atSec", -1),
              after["tlStarts"] == sorted(after["tlStarts"]) and after["tlCues"] == ["s03", "st_count", "s02"] and
              after["tlFixed"] == [True, False, False], (after["tlCues"], after["tlStarts"], after["tlFixed"]))
        check("타임라인에 고정 배지 표시 (%s)" % after["badges"], len(after["badges"]) == 1 and after["badges"][0].startswith("⏱️ "), after["badges"])
        check("피드백 '📍 발차기 · x.xx초 찍힘!' · '1개 찍음'",
              re.match(r"^📍 발차기 · \d+\.\d\d초 찍힘!$", after["feed"]) is not None and after["count"] == "1개 찍음", (after["feed"], after["count"]))
        # 이중 재생 방어: 방금 누른 s03 은 monitor 즉시 재생 1회만, 예약 재생(sched) 없음
        new_log = after["dbg"]["log"]
        monitors_s03 = [x for x in new_log if x["kind"] == "monitor" and x["cueId"] == "s03"]
        sched_s03 = [x for x in new_log if x["kind"] == "sched" and x["cueId"] == "s03"]
        check("방금 누른 s03: 즉시 미리듣기(monitor) 정확히 1회", len(monitors_s03) == 1, new_log[-6:])
        check("방금 누른 s03: 예약 재생(sched)에 없음 → 겹쳐 두 번 울림 없음", sched_s03 == [] and
              "s03" not in [s["cueId"] for s in after["dbg"]["sched"]], (sched_s03, after["dbg"]["sched"]))
        new_starts = alog(page)["starts"][n_before_tap_starts:]
        mon_calls = [s for s in new_starts if s["argc"] == 0]
        sch_calls = [s for s in new_starts if s["argc"] == 1]
        s03_dur = page.evaluate("() => window.__musicpick.state.durations.s03")
        check("실제 오디오 호출: 즉시 재생(start()) 1회 · s03 예약 호출 0회",
              len(mon_calls) == 1 and s03_dur > 0.05 and abs(mon_calls[0]["bufDur"] - s03_dur) < 0.01 and
              not any(abs(s["bufDur"] - s03_dur) < 0.01 for s in sch_calls),
              ([(s["argc"], round(s["bufDur"], 2)) for s in new_starts], s03_dur))

        # 스크린샷 (v20 최종 후보: 재생 바 + 버튼 + 찍은 카드)
        page.evaluate("() => { const p = document.getElementById('tapPanel'); p.scrollIntoView({block:'start'}); window.scrollBy(0, -84); }")
        page.wait_for_timeout(200)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v20-tap-seek-%s.png" % TAG))

        # ---------------------------------------------------------- 8. 슬라이더 드래그 (재생 중 · 일시정지 중)
        section("8. 재생 바 드래그 — 재생 중 이동(바로 재예약) · 일시정지 중 이동")
        sb = page.eval_on_selector("#tapSeek", "e => { const r = e.getBoundingClientRect(); return {x:r.left, y:r.top, w:r.width, h:r.height}; }")
        n_before_drag = len([s for s in alog(page)["starts"] if s["argc"] == 1])
        page.mouse.move(sb["x"] + sb["w"] * 0.05, sb["y"] + sb["h"] / 2)
        page.mouse.down()
        page.mouse.move(sb["x"] + sb["w"] * 0.18, sb["y"] + sb["h"] / 2, steps=4)
        page.mouse.move(sb["x"] + sb["w"] * 0.30, sb["y"] + sb["h"] / 2, steps=4)
        page.mouse.up()
        page.wait_for_timeout(160)
        d10 = tdbg(page)
        seek_val = page.evaluate("() => parseInt(document.getElementById('tapSeek').value, 10)")
        drag_rel = song_dur * seek_val / 1000.0
        check("재생 중 슬라이더 드래그(30%%) → 그 위치(%.2f초)로 이동 · 계속 재생" % drag_rel,
              d10["playing"] is True and abs(drag_rel - song_dur * 0.30) < 0.8 and abs(d10["lastRel"] - drag_rel) <= 0.5,
              (d10, seek_val, drag_rel))
        exp_drag = [c for c, at in (("st_count", 6.0), ("s02", 8.0)) if at >= d10["lastRel"] - 0.45]
        check("드래그 후 새 위치 이후 항목만 재예약 (%s) — 지난 s03(%.2f) 제외" % (exp_drag, new_item.get("atSec", -1)),
              [s["cueId"] for s in d10["sched"]] == exp_drag and "s03" not in [s["cueId"] for s in d10["sched"]], d10["sched"])
        extra = [s for s in alog(page)["starts"] if s["argc"] == 1][n_before_drag:]
        check("드래그 재시작으로 예약 호출이 새로 발생 (이전 예약은 취소됨)", len(extra) == len(exp_drag), len(extra))

        # 일시정지 후 슬라이더 70%로 이동 → 재생 안 함, ▶️ 재생 누르면 그 위치부터
        page.click("#tapPlay")
        page.wait_for_timeout(100)
        n_pause_starts = len(alog(page)["starts"])
        sb2 = page.eval_on_selector("#tapSeek", "e => { const r = e.getBoundingClientRect(); return {x:r.left, y:r.top, w:r.width, h:r.height}; }")
        page.mouse.move(sb2["x"] + sb2["w"] * 0.30, sb2["y"] + sb2["h"] / 2)
        page.mouse.down()
        page.mouse.move(sb2["x"] + sb2["w"] * 0.50, sb2["y"] + sb2["h"] / 2, steps=4)
        page.mouse.move(sb2["x"] + sb2["w"] * 0.70, sb2["y"] + sb2["h"] / 2, steps=4)
        page.mouse.up()
        page.wait_for_timeout(160)
        d11 = tdbg(page)
        seek2 = page.evaluate("() => parseInt(document.getElementById('tapSeek').value, 10)")
        pause_rel = song_dur * seek2 / 1000.0
        check("일시정지 중 슬라이더 70%% → %.2f초로 이동 · 재생은 멈춘 그대로" % pause_rel,
              d11["playing"] is False and abs(d11["lastRel"] - pause_rel) < 0.5, (d11, seek2))
        check("일시정지 중 이동은 소리를 내지 않음", len(alog(page)["starts"]) == n_pause_starts, len(alog(page)["starts"]) - n_pause_starts)
        page.click("#tapPlay")
        page.wait_for_timeout(160)
        d12 = tdbg(page)
        check("▶️ 재생 → 멈춘 위치(%.2f초)부터 이어 재생" % pause_rel,
              d12["playing"] is True and abs(d12["lastRel"] - pause_rel) < 0.6, (d12, pause_rel))
        exp12 = [c for c, at in (("st_count", 6.0), ("s02", 8.0), ("s01", 0)) if at >= d12["lastRel"] - 0.3]
        check("그 위치 이후 항목만 예약 (%s)" % exp12, [s["cueId"] for s in d12["sched"]] == exp12, d12["sched"])

        # ---------------------------------------------------------- 9. 노래 끝 → -5초로 이어 찍기
        section("9. ⏹ 노래가 끝난 뒤 — ⏪ -5초로 되돌려 이어 재생 · 끝 이후 효과음 예약 재생")
        # 바를 92%로 옮겨 끝 1.4초 전으로 (재생 중)
        page.evaluate("""() => {
            const e = document.getElementById('tapSeek');
            e.value = String(Math.round(920));
            e.dispatchEvent(new Event('input', {bubbles: true}));
            e.dispatchEvent(new Event('change', {bubbles: true}));
        }""")
        page.wait_for_timeout(250)
        near_end = tdbg(page)
        check("재생 중 바를 92%%로 → 끝 1.4초 전(%.2f초)으로 이동" % near_end["lastRel"],
              near_end["playing"] is True and near_end["lastRel"] > song_dur - 2.0, near_end)
        # 이 시점에 패드 탭 → 끝부분 효과음 하나 더 (끝난 뒤 -5초에서 예약 재생되는지 확인용)
        page.click("#tapPads [data-tap-cue='s01']")
        page.wait_for_timeout(120)
        late_item = page.evaluate("() => JSON.parse(JSON.stringify(window.__musicpick.state.items.slice(-1)[0]))")
        check("끝부분(%.2f초)에 s01 추가" % late_item.get("atSec", -1),
              late_item.get("cueId") == "s01" and late_item.get("atSec", 0) > song_dur - 2.5, late_item)
        # 노래가 자연히 끝날 때까지 기다림
        page.wait_for_function("() => { const d = window.__musicpick.tapDebug(); return !d.playing && d.lastRel >= d.songDur - 0.05; }", timeout=6000)
        page.wait_for_timeout(120)
        d13 = tdbg(page)
        end_status = page.inner_text("#tapStatus")
        ui13 = page.evaluate("""() => ({ cur: document.getElementById('tapCur').textContent.trim(),
            dur: document.getElementById('tapDur').textContent.trim(),
            val: parseInt(document.getElementById('tapSeek').value, 10),
            play: document.getElementById('tapPlay').textContent.trim() })""")
        check("노래가 끝나면: 상태 '노래가 끝났어요' · 안내에 '-5초' 포함", "노래가 끝났어요" in end_status and "-5초" in end_status, end_status)
        check("끝난 상태: 버튼 '▶️ 재생' · 바 끝(0:%05.2f, value 1000) · lastRel = songDur" % d13["songDur"],
              ui13["play"] == "▶️ 재생" and ui13["cur"] == fmt_seek(d13["songDur"]) and ui13["dur"] == fmt_seek(d13["songDur"]) and ui13["val"] == 1000 and abs(d13["lastRel"] - d13["songDur"]) < 0.02,
              (ui13, d13))
        log13 = alog(page)
        stopped13 = set(x["id"] for x in log13["stops"])
        late_sched = [s["id"] for s in log13["starts"] if s["argc"] == 1][-3:]
        check("노래가 끝나면 남아 있던 예약 소리도 모두 stop() 취소", all(i in stopped13 for i in late_sched), (late_sched, sorted(stopped13)))
        items_before_minus = page.evaluate("() => JSON.parse(JSON.stringify(window.__musicpick.state.items))")
        n_before_minus = len(log13["starts"])
        page.click("#tapMinus5")
        page.wait_for_timeout(180)
        d14 = tdbg(page)
        log14 = alog(page)
        new14 = log14["starts"][n_before_minus:]
        exp14_rel = max(0.0, song_dur - 5.0)
        check("끝난 뒤 ⏪ -5초 → %.2f초로 되돌아 바로 이어서 재생" % exp14_rel,
              d14["playing"] is True and exp14_rel <= d14["lastRel"] <= exp14_rel + 0.45 and page.inner_text("#tapPlay").strip() == "⏸ 일시정지",
              (d14, exp14_rel))
        check("기존에 찍어 둔 타임라인 그대로 유지 (4개, atSec 변화 없음)",
              page.evaluate("() => JSON.parse(JSON.stringify(window.__musicpick.state.items))") == items_before_minus and len(items_before_minus) == 4,
              len(items_before_minus))
        exp14 = [c for c, at in (("st_count", 6.0), ("s02", 8.0), ("s01", late_item.get("atSec", 99))) if at >= d14["lastRel"] - 0.35]
        check("새 위치(%.2f) 이후 효과음만 예약: %s (끝부분 s01@%.2f 포함)" % (d14["lastRel"], exp14, late_item.get("atSec", -1)),
              [s["cueId"] for s in d14["sched"]] == exp14 and "s01" in [s["cueId"] for s in d14["sched"]], d14["sched"])
        sched14_calls = [s for s in new14 if s["argc"] == 1]
        exp_s01_delay = late_item.get("atSec", 0) - d14["lastRel"]
        dur_cues = page.evaluate("() => Object.assign({}, window.__musicpick.state.durations)")
        s01_dur = page.evaluate("() => window.__musicpick.state.durations.s01")
        s01_call = [s for s in sched14_calls if abs(s["bufDur"] - s01_dur) < 0.01]
        check("끝부분 s01 이 %.2f초 뒤로 실제 예약됨 (start(when) 호출 · when-ct ≈ %.2f)" % (exp_s01_delay, 0.06 + exp_s01_delay),
              len(s01_call) == 1 and abs((s01_call[0]["when"] - s01_call[0]["ct"]) - (0.06 + exp_s01_delay)) < 0.4 and
              0.0 <= exp_s01_delay <= 4.5, [(round(s["when"] - s["ct"], 2), round(s["bufDur"], 2)) for s in sched14_calls])
        check("이어 재생 중 AudioBufferSourceNode 도 노래 시작 호출", any(s["argc"] >= 2 and abs(s["offset"] - (song_start + exp14_rel)) < 1.0 for s in new14),
              [(round(s["offset"], 2) if s["offset"] is not None else None) for s in new14 if s["argc"] >= 2])

        # ---------------------------------------------------------- 10. 끝난 뒤 슬라이더로 되돌리기
        section("10. 끝난 뒤 슬라이더를 끌어 되돌리면 그 위치부터 자동으로 이어 재생")
        page.evaluate("""() => {
            const e = document.getElementById('tapSeek');
            e.value = '940';
            e.dispatchEvent(new Event('input', {bubbles: true}));
            e.dispatchEvent(new Event('change', {bubbles: true}));
        }""")
        page.wait_for_function("() => { const d = window.__musicpick.tapDebug(); return !d.playing && d.lastRel >= d.songDur - 0.05; }", timeout=6000)
        page.wait_for_timeout(100)
        check("다시 끝난 상태 확인", tdbg(page)["playing"] is False and "노래가 끝났어요" in page.inner_text("#tapStatus"))
        sb3 = page.eval_on_selector("#tapSeek", "e => { const r = e.getBoundingClientRect(); return {x:r.left, y:r.top, w:r.width, h:r.height}; }")
        page.mouse.move(sb3["x"] + sb3["w"] * 0.40, sb3["y"] + sb3["h"] / 2)
        page.mouse.down()
        page.mouse.move(sb3["x"] + sb3["w"] * 0.42, sb3["y"] + sb3["h"] / 2, steps=2)
        page.mouse.up()
        page.wait_for_timeout(180)
        d15 = tdbg(page)
        seek3 = page.evaluate("() => parseInt(document.getElementById('tapSeek').value, 10)")
        back_rel = song_dur * seek3 / 1000.0
        check("끝난 상태에서 슬라이더를 %.2f초로 → 자동으로 이어 재생 시작" % back_rel,
              d15["playing"] is True and abs(d15["lastRel"] - back_rel) < 0.5 and "노래 재생 중" in page.inner_text("#tapStatus"),
              (d15, seek3, back_rel))
        exp15 = [c for c, at in (("st_count", 6.0), ("s02", 8.0), ("s01", late_item.get("atSec", 99))) if at >= d15["lastRel"] - 0.35]
        check("되돌린 위치 이후 항목 재예약 (%s)" % exp15, [s["cueId"] for s in d15["sched"]] == exp15, d15["sched"])

        # ---------------------------------------------------------- 11. 찍기 완료 · WAV 저장 · 회귀
        section("11. ⏹ 찍기 완료 · 타임라인 유지 · WAV 저장 · 다른 모드 회귀")
        n_before_done = len(alog(page)["starts"])
        page.click("#tapDone")
        page.wait_for_timeout(250)
        done = page.evaluate("""() => { const M = window.__musicpick, t = M.state.timeline;
            return { panelHidden: document.getElementById('tapPanel').hidden, openVisible: !document.getElementById('tapOpen').hidden,
                     debug: M.tapDebug(), toast: document.getElementById('toast').textContent,
                     items: JSON.parse(JSON.stringify(M.state.items)),
                     starts: t.items.map(x => Math.round(x.start * 100) / 100),
                     cues: t.items.map(x => x.cueId),
                     tlCount: document.querySelectorAll('#timeline .item').length }; }""")
        stopped_done = set(x["id"] for x in alog(page)["stops"])
        last_sched_ids = [s["id"] for s in alog(page)["starts"] if s["argc"] == 1][-3:]
        check("찍기 완료 → 패널 닫힘 · 찍기 버튼 다시 보임", done["panelHidden"] is True and done["openVisible"] is True, done)
        check("완료 시 노래·예약 소리 정지 (playing False · stop 취소)",
              done["debug"]["playing"] is False and all(i in stopped_done for i in last_sched_ids), done["debug"])
        check("완료 토스트 '2개 찍었어요' (누른 횟수) · 타임라인 카드 4개 유지",
              "2개 찍었어요" in done["toast"] and done["tlCount"] == 4 and done["starts"] == sorted(done["starts"]), (done["toast"], done["tlCount"], done["starts"]))
        check("찍은 2개(s03·s01) 고정 시간 아이템 그대로 · 시간순 [s03, st_count, s02, s01]",
              [i["cueId"] for i in done["items"]] == ["s03", "st_count", "s02", "s01"] and
              [i.get("atSec") is not None for i in done["items"]] == [True, False, False, True], done["items"])

        # WAV 저장 (현재 타임라인 그대로)
        page.click("#fmtSeg button[data-fmt='wav']")
        page.wait_for_timeout(150)
        with page.expect_download(timeout=90000) as dl_info:
            page.click("#saveBtn")
        dl = dl_info.value
        wav_path = os.path.join(TMP, "v20-test.wav")
        dl.save_as(wav_path)
        with open(wav_path, "rb") as fh:
            head = fh.read(44)
        riff = head[0:4].decode("ascii", "replace")
        data_size = struct.unpack("<I", head[40:44])[0]
        ch = struct.unpack("<H", head[22:24])[0]
        sr = struct.unpack("<I", head[24:28])[0]
        sec = data_size / (sr * ch * 2)
        total = page.evaluate("() => window.__musicpick.state.timeline.total")
        check("WAV 저장 다운로드 (%s) · 길이 %.2f초 ≈ 타임라인 %.2f초" % (dl.suggested_filename, sec, total),
              riff == "RIFF" and dl.suggested_filename.lower().endswith(".wav") and abs(sec - total) < 0.1 and sr == 44100, (riff, sec, total))
        page.click("#fmtSeg button[data-fmt='mp3'][data-kbps='192']")
        page.wait_for_timeout(150)

        page.click("#backBtn")
        page.wait_for_selector("#viewHome:not([hidden])")
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(250)
        check("몸풀기 모드 유지: 기본 순서 18개 · 찍기 버튼 있음",
              page.eval_on_selector_all("#timeline .item", "els => els.length") == 18 and page.is_visible("#tapOpen"))
        page.click("#backBtn")
        page.wait_for_timeout(150)
        page.click("#hubCards .hub-card[data-mode='rope']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(200)
        check("줄넘기 모드 유지: 기본 순서 2개 · 찍기 버튼 있음",
              page.eval_on_selector_all("#timeline .item", "els => els.length") == 2 and page.is_visible("#tapOpen"))
        check("스튜디오 JS 오류 0건", not errors, errors[:5])
        errors.clear()

        # ---------------------------------------------------------- 12. 데스크톱 · 서비스 워커
        section("12. 서비스 워커 · 데스크톱 (1280×800)")
        sw_txt = page.evaluate("async () => await (await fetch('sw.js?x=' + Date.now())).text()")
        check("sw.js CACHE 이름이 musicpick-vN 형식", bool(re.search(r"const CACHE = 'musicpick-v\d+'", sw_txt)))
        page.set_viewport_size({"width": 1280, "height": 800})
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        check("데스크톱 홈 가로 넘침 없음", no_h_overflow(page))
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v20-home-desktop-%s.png" % TAG))
        check("실패한 요청 없음", not bad_responses, bad_responses[:5])

        browser.close()
    if httpd:
        httpd.shutdown()

    section("결과 (%s)" % TAG)
    passed = sum(1 for _, ok_, _ in results if ok_)
    total_n = len(results)
    print("%d / %d 통과" % (passed, total_n))
    for name, ok_, detail in results:
        if not ok_:
            print("  ✗ " + name + "  << " + str(detail)[:600])
    print("\n스크린샷:")
    for f in ("music-pick-v20-home", "music-pick-v20-tap-seek", "music-pick-v20-home-desktop"):
        pth = os.path.join(SHOTS, "%s-%s.png" % (f, TAG))
        if os.path.exists(pth):
            print("  %s  (%.0fKB)" % (pth, os.path.getsize(pth) / 1024))
    sys.exit(0 if passed == total_n else 1)


if __name__ == "__main__":
    main()
