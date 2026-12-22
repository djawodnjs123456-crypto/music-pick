#!/usr/bin/env python3
"""🎵 뮤직픽 v22 검증 — 타임라인 카드 인라인 미니 음량 슬라이더 (0~200%)

1) (로컬) 단위 테스트(tests/index.html) 전부 통과 + JS 오류 0
2) 버전/캐시: Patch 1.0.22 · ?v=22 · sw.js musicpick-v22
   v21의 29줄 🔊 효과음 음량 조절 패널(HTML/CSS/JS) 완전 삭제 확인
3) 바람(step_01)·바람×2(step_08) 효과음은 v21 증폭 그대로 (HTTP 200 + ffmpeg 실측)
4) 홈: Patch 1.0.22 배지 · 넘침 0
5) 스텝트레이닝 & 음악품새: 카드 윗줄 [번호][이름][🔊 슬라이더 100%][시각]
   · 390×844 · 360×780 에서 겹침·줄바꿈·가로 넘침 없음 (긴 이름 '태극 3장~금강 준비 (음성)' 포함)
   · 슬라이더 0~200 · step 5 · 기본 100% · 기본은 은은한 색, 바꾼 카드는 주황 강조
6) 카드 1번 150% · 카드 2번 70% 조절 → 서로 독립 · localStorage item.vol 저장
   → 새로고침 후 유지(노래도 IndexedDB에서 그대로 복원)
   → 슬라이더 조작이 카드 끌기 정렬과 충돌하지 않음(stopPropagation + 350ms 눌러도 들리지 않음)
7) 4곳 공통 반영
   ① 카드 ▶ 미리듣기(playMix) · 바로 듣기(monitorCue)
   ② 🎙️ 노래 들으며 직접 찍기(scheduleSongCues) 예약 gain 1.5 / 0.7 / 1
   ③ ▶ 미리 듣기(playMix) lastGraph.cues · ④ renderMix 실측 RMS (150%·70% 독립)
8) ↓ 저장: WAV 다운로드 실측(같은 바람 카드 150%·70% 구간 RMS 일치) + MP3 192k
9) v21 저장값(localStorage sfxVol) → 카드 item.vol 자동 이전 · 타임라인·노래 유지
10) 회귀: 몸풀기·줄넘기 카드(슬라이더 없음 · 이름 잘림/넘침 없음 · 구령 버튼) · 데스크톱 · 오류 0

    python3 tests/verify-v22.py            # 로컬(http://127.0.0.1:8858)
    python3 tests/verify-v22.py --live     # 라이브(GitHub Pages)
"""
import base64
import functools
import http.server
import json
import math
import os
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
PORT = 8858
BASE = "https://djawodnjs123456-crypto.github.io/music-pick" if LIVE else "http://127.0.0.1:%d" % PORT
SHOTS = os.path.join(WS, "downloads")
os.makedirs(SHOTS, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="musicpick-v22-")
TAG = "live" if LIVE else "local"
FINAL_SHOT = os.path.join(SHOTS, "music-pick-v22-inline-vol-%s.png" % TAG)

TRACK_DUR = 24.0

results = []
_T0 = time.time()

# AudioBufferSourceNode.start/stop + GainNode 생성 기록 (실제 적용된 gain 검증용)
AUDIO_HOOK = """
(() => {
  window.__audioLog = { seq: 0, starts: [], stops: [] };
  window.__gainLog = [];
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
  for (const Ctor of [window.AudioContext, window.OfflineAudioContext]) {
    if (!Ctor) continue;
    const OG = Ctor.prototype.createGain;
    Ctor.prototype.createGain = function () {
      const g = OG.call(this);
      window.__gainLog.push({ node: g, offline: this instanceof OfflineAudioContext,
                              t: Math.round(performance.now() * 1000) / 1000 });
      if (window.__gainLog.length > 1200) window.__gainLog.shift();
      return g;
    };
  }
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


def audio_stats(path):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "2", "-ar", "44100", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype="<f4").reshape(-1, 2).astype(np.float64)
    peak = float(np.max(np.abs(a)))
    rms = float(np.sqrt(np.mean(a * a)))
    clipped = int(np.sum(np.abs(a) >= 0.999))
    dur = len(a) / 44100.0
    return {"dur": round(dur, 3), "peak": round(peak, 4), "peak_db": round(20 * math.log10(max(peak, 1e-9)), 2),
            "rms": round(rms, 5), "mean_db": round(20 * math.log10(max(rms, 1e-9)), 2), "clipped": clipped}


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


def gain_vals(page, tail=40):
    return page.evaluate("(n) => window.__gainLog.slice(-n).map(r => ({ v: Math.round(r.node.gain.value * 10000) / 10000, offline: r.offline }))", tail)


def has_gain(gains, target, trap=0.002):
    return any(abs(g["v"] - target) <= trap for g in gains)


def wav_rms(path, a, b, ch=0, sr=44100):
    import numpy as np
    with wave.open(path, "rb") as w:
        nch = w.getnchannels()
        assert w.getframerate() == sr and w.getsampwidth() == 2
        frames = w.readframes(w.getnframes())
    arr = np.frombuffer(frames, dtype="<i2").astype(np.float64).reshape(-1, nch) / 32767.0
    i0 = int(a * sr)
    i1 = min(len(arr), int(b * sr))
    seg = arr[i0:i1, ch]
    return float(np.sqrt(np.mean(seg * seg))), float(np.max(np.abs(seg)))


def upload_and_wait(page, music_path):
    page.set_input_files("#fileInput", music_path)
    page.wait_for_selector("#trackBox:not([hidden])", timeout=60000)
    page.wait_for_function("() => { const t = document.getElementById('bpmHint').textContent || ''; return t && t.indexOf('찾는 중') < 0; }", timeout=90000)
    page.wait_for_timeout(150)
    page.fill("#bpmInput", "120")
    page.dispatch_event("#bpmInput", "change")
    page.wait_for_timeout(200)


def card_layout(page):
    return page.evaluate("""() => {
        const cards = [...document.querySelectorAll('#timeline .item')];
        return cards.map((card, idx) => {
            const cr = card.getBoundingClientRect();
            const top = card.querySelector('.item-top');
            const tr = top.getBoundingClientRect();
            const kids = [...top.children];
            const strong = top.querySelector('strong');
            const vol = top.querySelector('.vol-mini');
            const rng = top.querySelector('input[data-item-vol]');
            const pct = top.querySelector('.vol-pct');
            const time = top.querySelector('.time');
            const box = e => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height, cy: (r.top + r.bottom) / 2 }; };
            const sr = box(strong), vr = vol ? box(vol) : null, rr = rng ? box(rng) : null, pr = pct ? box(pct) : null, tir = box(time);
            return {
                idx, cue: card.dataset.cue, cardW: cr.width, cardL: cr.left, cardR: cr.right,
                topH: tr.height, topScroll: top.scrollWidth, topClient: top.clientWidth,
                cardScroll: card.scrollWidth, cardClient: card.clientWidth,
                order: kids.map(k => k.classList.contains('grip') ? 'grip' : k.classList.contains('idx') ? 'idx' :
                    k.tagName === 'STRONG' ? 'name' : k.classList.contains('vol-mini') ? 'vol' : k.classList.contains('time') ? 'time' : 'other'),
                name: strong.textContent, nameW: sr.w, nameClient: strong.clientWidth, nameScroll: strong.scrollWidth,
                nameR: sr.r, nameCy: sr.cy, timeL: tir.l, timeR: tir.r, timeCy: tir.cy,
                volL: vr ? vr.l : null, volR: vr ? vr.r : null, volT: vr ? vr.t : null, volB: vr ? vr.b : null, volCy: vr ? vr.cy : null,
                rngW: rr ? rr.w : null, rngH: rr ? rr.h : null, pctW: pr ? pr.w : null,
                pctClient: pct ? pct.clientWidth : null, pctScroll: pct ? pct.scrollWidth : null,
                pctText: pct ? pct.textContent : null, rngVal: rng ? rng.value : null,
                rngAttrs: rng ? { min: rng.min, max: rng.max, step: rng.step, p: rng.style.getPropertyValue('--p'), label: rng.getAttribute('aria-label') } : null,
                changed: vol ? vol.classList.contains('changed') : null,
                volCount: top.querySelectorAll('.vol-mini').length
            };
        });
    }""")


def main():
    httpd = None if LIVE else serve()
    music = make_music(os.path.join(TMP, "v22-test-120bpm-24s.wav"), TRACK_DUR, 120.0)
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
            check("v22 카드별 음량 단위 테스트 포함 (337개 이상)", summary["total"] >= 337, summary["total"])
            check("테스트 페이지 JS 오류 없음", not errors, errors)
            errors.clear()
        else:
            section("1. 라이브 접속 확인")

        # ---------------------------------------------------------- 2. 버전 / 캐시 / 코드 + 패널 삭제
        section("2. 버전 · 캐시 · v21 패널 삭제 확인 (%s)" % TAG)
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        html = page.evaluate("async () => await (await fetch('index.html?x=' + Date.now())).text()")
        sw_txt = page.evaluate("async () => await (await fetch('sw.js?x=' + Date.now())).text()")
        app_txt = page.evaluate("async () => await (await fetch('js/app.js?x=' + Date.now())).text()")
        core_txt = page.evaluate("async () => await (await fetch('js/core.js?x=' + Date.now())).text()")
        check("index.html Patch 1.0.22", "Patch 1.0.22" in html)
        check("index.html 스크립트 ?v=22", "js/core.js?v=22" in html and "js/app.js?v=22" in html and "js/vendor/lame.min.js?v=22" in html)
        check("sw.js CACHE = musicpick-v22 (ASSETS ?v=22)",
              "const CACHE = 'musicpick-v22'" in sw_txt and "./js/app.js?v=22" in sw_txt and "./js/core.js?v=22" in sw_txt
              and "./js/vendor/lame.min.js?v=22" in sw_txt)
        check("index.html에 v21 효과음 음량 패널 요소·CSS 완전 삭제",
              all(k not in html for k in ('sfxVolBox', 'sfxVolToggle', 'sfxVolList', 'sfxVolReset', 'sfxVolSum',
                                          '효과음 음량 조절', 'sfx-vol', 'sfx-row', 'input[data-sfx-vol]')))
        check("app.js에 v21 패널 함수·요소 참조 삭제",
              all(k not in app_txt for k in ('renderSfxVolList', 'updateSfxVolSummary', 'sfxVolChanged', 'setSfxVol', 'cueVol(',
                                             'sfxVolToggle', 'sfxVolList', 'sfxVolPanel', 'sfxVolBox', 'state.sfxVol =')))
        check("app.js에 v22 카드 슬라이더 코드 포함",
              all(k in app_txt for k in ('vol-mini', 'data-item-vol', 'function setItemVol', 'function paintVolMini',
                                         'item-vol', 'has-vol', 'cardVol(', 'item.vol')))
        check("core.js에 itemVol·타임라인 rec.vol 포함",
              "function itemVol" in core_txt and "itemVol: itemVol" in core_txt and "vol: itemVol(it)" in core_txt)

        # ---------------------------------------------------------- 3. 바람 효과음 원본 유지 확인
        section("3. 바람·바람×2 효과음 v21 증폭 그대로 유지 (HTTP 200 + ffmpeg 실측)")
        wind = {}
        for fn in ("step_01.mp3", "step_08.mp3"):
            r, path = fetch_bytes(page, BASE + "/audio/" + fn)
            st = audio_stats(path)
            st["status"] = r["status"]
            st["size"] = r["size"]
            wind[fn] = st
            print("    %s: HTTP %s · %d bytes · dur %.3fs · 평균 %.1f dB · 최대 %.1f dB · 클리핑 %d건" %
                  (fn, r["status"], r["size"], st["dur"], st["mean_db"], st["peak_db"], st["clipped"]), flush=True)
        w1, w8 = wind["step_01.mp3"], wind["step_08.mp3"]
        check("step_01.mp3(바람) 그대로: 6,700바이트대 · 0.345초 · 평균 -10.1 dB · 최대 -0.5 dB",
              w1["status"] == 200 and 6000 <= w1["size"] <= 7500 and abs(w1["dur"] - 0.345) < 0.02 and
              -10.8 <= w1["mean_db"] <= -9.5 and -0.8 <= w1["peak_db"] <= -0.2, w1)
        check("step_08.mp3(바람×2) 그대로: 21KB대 · 1.295초 · 평균 -12.5 dB · 최대 -0.4 dB",
              w8["status"] == 200 and 21000 <= w8["size"] <= 23000 and abs(w8["dur"] - 1.295) < 0.02 and
              -13.3 <= w8["mean_db"] <= -11.8 and -0.7 <= w8["peak_db"] <= -0.2, w8)
        check("바람·바람×2 클리핑 0건 (손상 없음)", w1["clipped"] == 0 and w8["clipped"] == 0, (w1, w8))

        # ---------------------------------------------------------- 4. 홈
        section("4. 모바일 홈 (390×844)")
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(350)
        check("홈 가로 넘침 없음", no_h_overflow(page))
        patch = page.inner_text("#patchRefresh")
        check("패치 배지 Patch 1.0.22", "Patch 1.0.22" in patch, patch)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v22-home-%s.png" % TAG), full_page=True)

        # ---------------------------------------------------------- 5. 스텝 모드 · 카드 슬라이더 UI/배치
        section("5. 스텝트레이닝 & 음악품새 — 카드 윗줄 인라인 음량 슬라이더 (390·360)")
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(300)
        upload_and_wait(page, music)
        body_text = page.inner_text("body")
        check("v21 '🔊 효과음 음량 조절' 패널이 화면에서도 사라짐 (텍스트·요소 없음)",
              "효과음 음량 조절" not in body_text and page.evaluate("() => !document.getElementById('sfxVolBox') && !document.getElementById('sfxVolToggle')"))
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(150)

        # 카드 5장: 바람·바람·바람·무릎 빡·태극 3장~금강 준비 (긴 이름)
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(120)
        for _ in range(3):
            page.click("#cuePalette .chip[data-cue='s01']")
        page.click("#cuePalette .chip[data-cue='s02']")
        page.click("#groupTabs .tab[data-group='poomsae']")
        page.wait_for_timeout(120)
        page.click("#cuePalette .chip[data-cue='p13']")
        page.wait_for_function("() => window.__musicpick.state.durations.s01 > 0 && window.__musicpick.state.durations.s02 > 0 && window.__musicpick.state.durations.p13 > 0", timeout=40000)
        page.wait_for_timeout(250)
        check("타임라인 카드 5장 (s01×3 · s02 · p13)",
              page.evaluate("() => window.__musicpick.state.items.map(x => x.cueId)") == ["s01", "s01", "s01", "s02", "p13"],
              page.evaluate("() => window.__musicpick.state.items.map(x => x.cueId)"))

        for vw, vh in ((390, 844), (360, 780)):
            page.set_viewport_size({"width": vw, "height": vh})
            page.wait_for_timeout(300)
            lay = card_layout(page)
            overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
            bad_order = [c for c in lay if c["order"] != ["grip", "idx", "name", "vol", "time"] or c["volCount"] != 1]
            bad_attr = [c for c in lay if c["rngAttrs"]["min"] != "0" or c["rngAttrs"]["max"] != "200" or c["rngAttrs"]["step"] != "5"
                        or c["rngVal"] != "100" or c["pctText"] != "100%" or c["rngAttrs"]["p"] != "50%"
                        or "음량" not in (c["rngAttrs"]["label"] or "")]
            bad_changed = [c for c in lay if c["changed"]]
            bad_overlap = []
            for c in lay:
                if not (c["nameR"] <= c["volL"] + 0.6 and c["volR"] <= c["timeL"] + 0.6 and c["timeR"] <= c["cardR"] - 6):
                    bad_overlap.append((c["idx"], c["nameR"], c["volL"], c["volR"], c["timeL"], c["timeR"], c["cardR"]))
            bad_line = []
            for c in lay:
                cys = [c["nameCy"], c["volCy"], c["timeCy"]]
                if max(cys) - min(cys) > 6 or c["topH"] > 30 or c["volT"] < c["volB"] - 26:
                    bad_line.append((c["idx"], cys, c["topH"]))
            bad_overflow = [c for c in lay if c["topScroll"] > c["topClient"] + 1 or c["cardScroll"] > c["cardClient"] + 1 or c["pctScroll"] > c["pctClient"] + 1]
            min_rng = min(c["rngW"] for c in lay)
            min_name = min(c["nameClient"] for c in lay)
            check("%dpx: 카드 5장 모두 [⠿][번호][이름][🔊 슬라이더 100%%][시각] 순서 · 0~200 step5 기본 100%% · 기본은 changed 아님" %
                  vw, not bad_order and not bad_attr and not bad_changed, (bad_order[:1], bad_attr[:1], bad_changed[:1]))
            check("%dpx: 이름↔슬라이더↔시각 겹침 0 · 줄바꿈 없이 한 줄(윗줄 높이 %d~%dpx) · 가로 넘침 0" %
                  (vw, min(c["topH"] for c in lay), max(c["topH"] for c in lay)),
                  overflow <= 1 and not bad_overlap and not bad_line and not bad_overflow,
                  (overflow, bad_overlap[:1], bad_line[:1], bad_overflow[:1]))
            check("%dpx: 슬라이더 최소 폭 %dpx · 이름 최소 %dpx (긴 이름 포함) · 페이지 넘침 %d" %
                  (vw, min_rng, min_name, overflow), min_rng >= 36 and min_name >= 60, (min_rng, min_name))
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)

        # ---------------------------------------------------------- 6. 조절 · 저장 · 새로고침 유지 · 드래그 충돌
        section("6. 카드 1번 150% · 카드 2번 70% 조절 → 저장 → 새로고침 유지 → 드래그 충돌 없음")
        page.evaluate("""() => {
            const set = (i, v) => {
                const r = document.querySelector('#timeline .item[data-i="' + i + '"] input[data-item-vol]');
                r.value = String(v);
                r.dispatchEvent(new Event('input', {bubbles: true}));
                r.dispatchEvent(new Event('change', {bubbles: true}));
            };
            set(0, 150); set(1, 70);
        }""")
        page.wait_for_timeout(200)
        after_set = page.evaluate("""() => {
            const M = window.__musicpick;
            let ls = null; try { ls = JSON.parse(localStorage.getItem('musicpick:v1')); } catch (e) {}
            const info = (i) => {
                const li = document.querySelector('#timeline .item[data-i="' + i + '"]');
                const wrap = li.querySelector('.vol-mini'), rng = li.querySelector('input[data-item-vol]'),
                      pct = li.querySelector('.vol-pct'), col = getComputedStyle(pct).color, thumb = getComputedStyle(rng).getPropertyValue('--vol-thumb');
                return { vol: M.state.items[i].vol, recVol: M.state.timeline.items[i].vol, val: rng.value, pct: pct.textContent,
                         changed: wrap.classList.contains('changed'), p: rng.style.getPropertyValue('--p'), color: col, thumb: thumb.trim() };
            };
            return { vol: M.state.items.map(x => x.vol === undefined ? null : x.vol), get: [M.getItemVol(0), M.getItemVol(1), M.getItemVol(2)],
                     a: info(0), b: info(1), c: info(2), d: info(3),
                     lsItems: ls && ls.modes && ls.modes.step ? ls.modes.step.items : null,
                     lsHasSfx: ls ? Object.prototype.hasOwnProperty.call(ls, 'sfxVol') : null };
        }""")
        check("상태: 카드1 item.vol 1.5(150%) · 카드2 0.7(70%) · 카드3·4는 기본 1 (독립)",
              after_set["vol"][:4] == [1.5, 0.7, None, None] and abs(after_set["get"][0] - 1.5) < 1e-6 and
              abs(after_set["get"][1] - 0.7) < 1e-6 and abs(after_set["get"][2] - 1) < 1e-6 and
              abs(after_set["a"]["recVol"] - 1.5) < 1e-6 and abs(after_set["b"]["recVol"] - 0.7) < 1e-6, after_set)
        check("화면: 150% · 70% 표시 · 바꾼 카드만 주황 강조(changed) · 기본 100%는 은은한 회색",
              after_set["a"]["pct"] == "150%" and after_set["b"]["pct"] == "70%" and after_set["c"]["pct"] == "100%" and
              after_set["a"]["changed"] and after_set["b"]["changed"] and not after_set["c"]["changed"] and
              after_set["a"]["p"] == "75%" and after_set["b"]["p"] == "35%" and after_set["a"]["color"] != after_set["c"]["color"], after_set)
        check("localStorage: modes.step.items[0].vol 1.5 · [1].vol 0.7 · sfxVol 키 없음",
              after_set["lsItems"] and after_set["lsItems"][0].get("vol") == 1.5 and after_set["lsItems"][1].get("vol") == 0.7 and
              after_set["lsItems"][2].get("vol") is None and after_set["lsHasSfx"] is False, (after_set["lsItems"], after_set["lsHasSfx"]))

        # 슬라이더 조작이 카드 끌기를 깨우지 않는지 (stopPropagation + 실제 350ms 누름)
        prop = page.evaluate("""() => {
            const tl = document.getElementById('timeline');
            const r = document.querySelector('#timeline .item[data-i="0"] input[data-item-vol]');
            const seen = {};
            const mk = (t) => { const f = () => { seen[t] = (seen[t] || 0) + 1; }; tl.addEventListener(t, f);
                r.dispatchEvent(new MouseEvent(t, {bubbles: true, cancelable: true, button: 0}));
                r.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, cancelable: true, button: 0}));
                tl.removeEventListener(t, f); };
            mk('mousedown'); mk('click'); mk('touchstart');
            return seen;
        }""")
        check("슬라이더의 mousedown·click·touchstart 는 타임라인(끌기)으로 전파되지 않음",
              all(v == 0 for v in prop.values()), prop)
        box = page.locator('#timeline .item[data-i="0"] input[data-item-vol]').bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        page.wait_for_timeout(360)
        dnd_now = page.evaluate("() => ({ ghost: document.querySelectorAll('.drag-ghost').length, dragging: document.querySelectorAll('.item.dragging').length })")
        page.mouse.up()
        page.wait_for_timeout(120)
        check("슬라이더를 350ms 눌러도 카드가 들리지 않음 (drag-ghost 0 · dragging 0)", dnd_now["ghost"] == 0 and dnd_now["dragging"] == 0, dnd_now)
        # 마우스 누름이 슬라이더 값을 바꿨다면 150%로 되돌려 둡니다
        cur0 = page.evaluate("() => window.__musicpick.state.items[0].vol")
        if abs((cur0 or 1) - 1.5) > 1e-6:
            page.evaluate("""() => { const r = document.querySelector('#timeline .item[data-i="0"] input[data-item-vol]');
                r.value = '150'; r.dispatchEvent(new Event('input', {bubbles: true})); }""")
            page.wait_for_timeout(120)

        # 새로고침 → 타임라인·노래·음량 유지
        page.reload()
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        check("새로고침 후에도 Patch 1.0.22", "Patch 1.0.22" in page.inner_text("#patchRefresh"))
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(300)
        try:
            page.wait_for_function("() => !!window.__musicpick.state.track", timeout=6000)
        except Exception:
            pass
        page.wait_for_function("() => window.__musicpick.state.durations.s01 > 0 && window.__musicpick.state.durations.s02 > 0 && window.__musicpick.state.durations.p13 > 0", timeout=40000)
        page.wait_for_timeout(200)
        persisted = page.evaluate("""() => {
            const M = window.__musicpick;
            const val = i => document.querySelector('#timeline .item[data-i="' + i + '"] input[data-item-vol]').value;
            const pct = i => document.querySelector('#timeline .item[data-i="' + i + '"] .vol-pct').textContent;
            return { items: M.state.items.map(x => x.cueId), vols: M.state.items.map(x => x.vol === undefined ? null : x.vol),
                     v0: val(0), v1: val(1), v2: val(2), p0: pct(0), p1: pct(1),
                     track: !!M.state.track, trackDur: M.state.track ? M.state.track.dur : 0,
                     count: document.querySelectorAll('#timeline .item').length,
                     noPanel: !document.getElementById('sfxVolBox') };
        }""")
        check("새로고침 뒤 타임라인 5장·노래(IndexedDB) 그대로 복원",
              persisted["count"] == 5 and persisted["items"] == ["s01", "s01", "s01", "s02", "p13"] and
              persisted["track"] and abs(persisted["trackDur"] - TRACK_DUR) < 0.5, persisted)
        check("새로고침 뒤 슬라이더도 카드1 150% · 카드2 70% · 카드3 100% 유지",
              persisted["v0"] == "150" and persisted["v1"] == "70" and persisted["v2"] == "100" and
              persisted["p0"] == "150%" and persisted["p1"] == "70%" and persisted["vols"][:3] == [1.5, 0.7, None], persisted)

        # ---------------------------------------------------------- 7. ① 바로 듣기 · 카드 ▶ 미리듣기
        section("7. ① 바로 듣기(monitorCue) · 카드 ▶ 미리듣기(playMix) — 실제 GainNode 값")
        if not persisted["track"]:
            upload_and_wait(page, music)
        page.evaluate("() => window.__gainLog.length = 0")
        page.evaluate("() => window.__musicpick.monitorCue('s01', 1.5)")
        page.wait_for_function("() => window.__musicpick.tapDebug().log.some(x => x.kind === 'monitor' && x.cueId === 's01' && x.gain === 1.5)", timeout=8000)
        page.wait_for_timeout(120)
        g1 = gain_vals(page, 12)
        page.evaluate("() => window.__musicpick.monitorCue('s01', 0.7)")
        page.wait_for_function("() => window.__musicpick.tapDebug().log.some(x => x.kind === 'monitor' && x.cueId === 's01' && x.gain === 0.7)", timeout=8000)
        page.wait_for_timeout(120)
        g2 = gain_vals(page, 12)
        page.evaluate("() => window.__musicpick.monitorCue('s01')")
        page.wait_for_function("() => window.__musicpick.tapDebug().log.some(x => x.kind === 'monitor' && x.cueId === 's01' && x.gain === 1)", timeout=8000)
        page.wait_for_timeout(120)
        g3 = gain_vals(page, 12)
        check("monitorCue(150%): GainNode 0.95×1.5 = 1.425 실제 적용 · 로그 gain 1.5", has_gain(g1, 1.425), g1)
        check("monitorCue(70%): GainNode 0.95×0.7 = 0.665 실제 적용 · 로그 gain 0.7", has_gain(g2, 0.665), g2)
        check("monitorCue(기본 100%): GainNode 0.95×1.0 = 0.95", has_gain(g3, 0.95), g3)

        page.evaluate("() => window.__gainLog.length = 0")
        page.click("#timeline .item[data-i='0'] [data-act='play']")
        page.wait_for_function("() => window.__musicpick.state.playing && window.__musicpick.lastGraph && window.__musicpick.lastGraph.cues", timeout=8000)
        page.wait_for_timeout(250)
        card_play = page.evaluate("""() => {
            const M = window.__musicpick;
            return { cues: M.lastGraph.cues, s01: M.lastGraph.cues.filter(c => c.cueId === 's01').map(c => c.gain) };
        }""")
        gs_play = gain_vals(page, 30)
        check("카드 1 ▶ 미리듣기: lastGraph.cues 의 바람 gain [1.5, 0.7, 1] (같은 효과음도 카드마다 독립)",
              card_play["s01"][:3] == [1.5, 0.7, 1], card_play)
        check("카드 1 ▶ buildGraph GainNode: 1.5 · 0.7 · 1 실제 생성", has_gain(gs_play, 1.5) and has_gain(gs_play, 0.7) and has_gain(gs_play, 1), gs_play)
        page.evaluate("() => window.__musicpick.stopMix()")
        page.wait_for_timeout(120)

        page.evaluate("() => window.__gainLog.length = 0")
        page.click("#timeline .item[data-i='1'] [data-act='play']")
        page.wait_for_function("() => window.__musicpick.state.playing && window.__musicpick.lastGraph && window.__musicpick.lastGraph.cues", timeout=8000)
        page.wait_for_timeout(250)
        card_play2 = page.evaluate("""() => window.__musicpick.lastGraph.cues.filter(c => c.cueId === 's01').map(c => c.gain)""")
        check("카드 2 ▶ 미리듣기: 그 카드(0.7)부터 [0.7, 1] — 앞 카드(1.5)는 빠짐", card_play2 == [0.7, 1], card_play2)
        page.evaluate("() => window.__musicpick.stopMix()")
        page.wait_for_timeout(120)

        # ---------------------------------------------------------- 8. ② 직접 찍기 예약
        section("8. ② 🎙️ 노래 들으며 직접 찍기(scheduleSongCues) — 카드별 예약 gain")
        page.evaluate("() => { window.__gainLog.length = 0; window.__v22Items = JSON.parse(JSON.stringify(window.__musicpick.state.items)); }")
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(150)
        page.click("#tapOpen")
        page.wait_for_selector("#tapPanel:not([hidden])")
        page.wait_for_function("() => window.__musicpick.tapDebug().sched.length >= 5", timeout=10000)
        page.wait_for_timeout(200)
        d = page.evaluate("() => window.__musicpick.tapDebug()")
        sched = d["sched"]
        s01_gains = [s["gain"] for s in sched if s["cueId"] == "s01"]
        others = [(s["cueId"], s["gain"]) for s in sched if s["cueId"] != "s01"]
        check("찍기 예약: 바람 카드 3개 gain [1.5, 0.7, 1] · 무릎 빡 1 · 태극 3장~금강 준비 1",
              s01_gains == [1.5, 0.7, 1] and others and all(g == 1 for _, g in others) and
              ("s02", 1) in others and ("p13", 1) in others, sched)
        gs_sched = gain_vals(page, 30)
        check("찍기 예약 GainNode: bus 0.95 · 카드별 1.5 · 0.7 · 1 실제 생성",
              has_gain(gs_sched, 0.95) and has_gain(gs_sched, 1.5) and has_gain(gs_sched, 0.7) and has_gain(gs_sched, 1), gs_sched)
        page.click("#tapPads [data-tap-cue='s01']")
        page.wait_for_function("() => window.__musicpick.tapDebug().log.some(x => x.kind === 'monitor' && x.cueId === 's01' && x.gain === 1)", timeout=5000)
        page.wait_for_timeout(120)
        tap_g = gain_vals(page, 8)
        check("찍기 패드(새 카드) 즉시 재생은 기본 100% gain 1 · GainNode 0.95",
              has_gain(tap_g, 0.95) and page.evaluate("() => window.__musicpick.state.items[window.__musicpick.state.items.length - 1].vol === undefined"))
        page.click("#tapDone")
        page.wait_for_timeout(250)
        check("찍기 완료: 패널 닫힘 · 노래 정지", page.evaluate("() => document.getElementById('tapPanel').hidden && !window.__musicpick.tapDebug().playing"))
        # 새로 찍힌 카드(기본 100%)를 빼고 원래 5장(음량 포함)으로 되돌림
        page.evaluate("""() => { const M = window.__musicpick; M.state.items = JSON.parse(JSON.stringify(window.__v22Items)); M.recompute(); M.saveSettings(); }""")
        page.wait_for_timeout(150)
        check("찍기 취소 뒤 원래 카드 5장·음량(1.5·0.7) 그대로",
              page.evaluate("() => window.__musicpick.state.items.map(x => x.vol === undefined ? null : x.vol)")[:4] == [1.5, 0.7, None, None])

        # ---------------------------------------------------------- 9. ③ 미리 듣기 · ④ renderMix 실측
        section("9. ③ ▶ 미리 듣기(playMix) · ④ renderMix — 카드별 gain·렌더 실측")
        page.evaluate("() => window.__musicpick.playMix(0)")
        page.wait_for_timeout(350)
        pm = page.evaluate("() => ({ playing: !!window.__musicpick.state.playing, cues: window.__musicpick.lastGraph.cues })")
        pm_s01 = [c["gain"] for c in pm["cues"] if c["cueId"] == "s01"]
        check("▶ 미리 듣기 lastGraph.cues: 바람 [1.5, 0.7, 1] · 무릎 빡 1 · 긴 이름 1",
              pm["playing"] and pm_s01[:3] == [1.5, 0.7, 1] and
              any(c["cueId"] == "s02" and c["gain"] == 1 for c in pm["cues"]) and
              any(c["cueId"] == "p13" and c["gain"] == 1 for c in pm["cues"]), pm["cues"])
        page.evaluate("() => window.__musicpick.stopMix()")
        page.wait_for_timeout(120)

        rm = page.evaluate("""async () => {
            const M = window.__musicpick, s = M.state;
            const SR = 44100, DUR = 12;
            const oc = new OfflineAudioContext(2, SR * DUR, SR);
            const silent = oc.createBuffer(2, SR * DUR, SR);
            const saved = { track: s.track, items: s.items.slice(), start: s.start, tail: s.tail, fade: s.fade,
                            duck: s.duck, bpm: s.bpm, songStart: s.songStart };
            s.track = { name: 'silent', buffer: silent, dur: DUR, sr: SR, ch: 2 };
            s.bpm = 120; s.start = 0; s.tail = 2; s.fade = 0.5; s.duck = 0; s.songStart = 0;
            function stats(chans, a, b) {
                let peak = 0, clipped = 0, sum = 0, n = 0;
                const i0 = Math.floor(a * SR), i1 = Math.min(chans[0].length, Math.floor(b * SR));
                for (const ch of chans) for (let i = 0; i < ch.length; i++) {
                    const v = Math.abs(ch[i]); if (v > peak) peak = v; if (v >= 0.999) clipped++;
                }
                for (let i = i0; i < i1; i++) { const v = chans[0][i]; sum += v * v; n++; }
                return { peak: +peak.toFixed(4), clipped, rms: +Math.sqrt(sum / Math.max(1, n)).toFixed(5) };
            }
            async function measure(items, spans) {
                s.items = items; M.recompute();
                const ch = await M.renderMix();
                const out = { cues: M.lastGraph.cues.slice() };
                for (const [k, a, b] of spans) out[k] = stats(ch, a, b);
                return out;
            }
            const d1 = s.durations.s01;
            const out = {};
            for (const pct of [50, 70, 100, 150, 200]) {
                const vol = pct / 100;
                out['s01_' + pct] = await measure([{ cueId: 's01', beats: null, atSec: 1.0, vol: vol }], [['seg', 1.0, 1.0 + d1 + 0.02]]);
            }
            for (const pct of [70, 100, 150, 200]) {
                out['s02_' + pct] = await measure([{ cueId: 's02', beats: null, atSec: 1.0, vol: pct / 100 }], [['seg', 1.0, 1.0 + s.durations.s02 + 0.02]]);
            }
            // 같은 바람 카드 2개를 서로 다른 음량(150% · 70%)으로 한 렌더에
            out.two = await measure([{ cueId: 's01', beats: null, atSec: 1.0, vol: 1.5 }, { cueId: 's01', beats: null, atSec: 4.0, vol: 0.7 }],
                                    [['a', 1.0, 1.0 + d1 + 0.02], ['b', 4.0, 4.0 + d1 + 0.02]]);
            s.track = saved.track; s.items = saved.items; s.start = saved.start; s.tail = saved.tail;
            s.fade = saved.fade; s.duck = saved.duck; s.bpm = saved.bpm; s.songStart = saved.songStart;
            M.recompute();
            return out;
        }""")
        for k in ("s01_50", "s01_70", "s01_100", "s01_150", "s01_200", "s02_70", "s02_100", "s02_150", "s02_200", "two"):
            v = rm[k]
            if k == "two":
                print("    render %-8s a(150%%) rms %.5f · b(70%%) rms %.5f · peak %.4f · clipped %d · cues %s" %
                      (k, v["a"]["rms"], v["b"]["rms"], v["a"]["peak"], v["a"]["clipped"], v["cues"]), flush=True)
            else:
                print("    render %-8s rms %.5f · peak %.4f · 클리핑 %d · cues %s" % (k, v["seg"]["rms"], v["seg"]["peak"], v["seg"]["clipped"], v["cues"]), flush=True)
        check("renderMix lastGraph.cues: 바람 50%→0.5 · 70%→0.7 · 100%→1 · 150%→1.5 · 200%→2",
              [rm["s01_%d" % p]["cues"][0]["gain"] for p in (50, 70, 100, 150, 200)] == [0.5, 0.7, 1, 1.5, 2],
              [rm["s01_%d" % p]["cues"][0]["gain"] for p in (50, 70, 100, 150, 200)])
        check("renderMix lastGraph.cues: 무릎 빡 70%→0.7 · 100%→1 · 150%→1.5 · 200%→2",
              [rm["s02_%d" % p]["cues"][0]["gain"] for p in (70, 100, 150, 200)] == [0.7, 1, 1.5, 2],
              [rm["s02_%d" % p]["cues"][0]["gain"] for p in (70, 100, 150, 200)])
        r50 = rm["s01_50"]["seg"]["rms"] / rm["s01_100"]["seg"]["rms"]
        r70 = rm["s01_70"]["seg"]["rms"] / rm["s01_100"]["seg"]["rms"]
        r150 = rm["s01_150"]["seg"]["rms"] / rm["s01_100"]["seg"]["rms"]
        r200 = rm["s01_200"]["seg"]["rms"] / rm["s01_100"]["seg"]["rms"]
        check("바람 50%% RMS %.3f배 정확히 0.5배 · 70%% RMS %.3f배 ≈ 0.7배" % (r50, r70), 0.47 <= r50 <= 0.53 and 0.66 <= r70 <= 0.74, (r50, r70))
        check("바람 150%% RMS %.3f배 (더 커짐) · 200%% RMS %.3f배 · 피크 %.3f<0.99 · 클리핑 0" %
              (r150, r200, rm["s01_200"]["seg"]["peak"]),
              1.18 <= r150 <= 1.36 and r200 > r150 * 1.03 and rm["s01_200"]["seg"]["peak"] < 0.99 and
              rm["s01_200"]["seg"]["clipped"] == 0, (r150, r200, rm["s01_200"]))
        r2770 = rm["s02_70"]["seg"]["rms"] / rm["s02_100"]["seg"]["rms"]
        r2150 = rm["s02_150"]["seg"]["rms"] / rm["s02_100"]["seg"]["rms"]
        check("무릎 빡 70%% RMS %.3f배 (0.7배) · 150%% RMS %.3f배 · 200%% 피크 %.3f<0.99 · 클리핑 0" %
              (r2770, r2150, rm["s02_200"]["seg"]["peak"]),
              0.66 <= r2770 <= 0.74 and 1.18 <= r2150 <= 1.36 and rm["s02_200"]["seg"]["peak"] < 0.99 and rm["s02_200"]["seg"]["clipped"] == 0,
              (r2770, r2150, rm["s02_200"]))
        check("같은 렌더에 바람 150%%·70%% 두 카드: cues [1.5, 0.7] · 두 구간 RMS %.5f / %.5f (서로 다름)" %
              (rm["two"]["a"]["rms"], rm["two"]["b"]["rms"]),
              [c["gain"] for c in rm["two"]["cues"]] == [1.5, 0.7] and rm["two"]["a"]["rms"] > rm["two"]["b"]["rms"] * 1.4 and
              abs(rm["two"]["a"]["rms"] - rm["s01_150"]["seg"]["rms"]) <= 0.03 and
              abs(rm["two"]["b"]["rms"] - rm["s01_70"]["seg"]["rms"]) <= 0.03, rm["two"])
        check("모든 렌더(50~200%) 클리핑 0건",
              all(rm[k]["seg"]["clipped"] == 0 for k in rm if k != "two") and rm["two"]["a"]["clipped"] == 0 and rm["two"]["b"]["clipped"] == 0,
              {k: rm[k]["seg"]["clipped"] for k in rm if k != "two"})

        # ---------------------------------------------------------- 10. ④ 저장 (WAV / MP3)
        section("10. ④ ↓ 저장 — WAV 실측(바람 150%·70% 두 카드) + MP3 192k 다운로드")
        page.evaluate("""() => {
            const M = window.__musicpick, s = M.state;
            const SR = 44100, DUR = 12;
            const oc = new OfflineAudioContext(2, SR * DUR, SR);
            const silent = oc.createBuffer(2, SR * DUR, SR);
            window.__v22Saved = { track: s.track, items: s.items.slice(), start: s.start, tail: s.tail, fade: s.fade,
                                  duck: s.duck, bpm: s.bpm, songStart: s.songStart, fmt: s.fmt, kbps: s.kbps,
                                  name: document.getElementById('fileName').value };
            s.track = { name: 'silent', buffer: silent, dur: DUR, sr: SR, ch: 2 };
            s.bpm = 120; s.start = 0; s.tail = 2; s.fade = 0.5; s.duck = 0; s.songStart = 0;
            s.items = [{ cueId: 's01', beats: null, atSec: 1.0, vol: 1.5 }, { cueId: 's01', beats: null, atSec: 4.0, vol: 0.7 }];
            M.recompute(); M.saveSettings();
        }""")
        page.wait_for_timeout(200)
        save_ui = page.evaluate("""() => [...document.querySelectorAll('#timeline .item')].map(c => c.querySelector('.vol-pct').textContent)""")
        check("저장 직전 타임라인 카드 표시도 150% · 70%", save_ui == ["150%", "70%"], save_ui)
        save_total = page.evaluate("() => window.__musicpick.state.timeline.total")
        page.click("#fmtSeg button[data-fmt='wav']")
        page.wait_for_timeout(150)
        with page.expect_download(timeout=90000) as dl_info:
            page.click("#saveBtn")
        dl = dl_info.value
        wav_path = os.path.join(TMP, "v22-saved.wav")
        dl.save_as(wav_path)
        page.wait_for_timeout(300)
        with open(wav_path, "rb") as fh:
            head = fh.read(44)
        riff = head[0:4].decode("ascii", "replace")
        data_size = struct.unpack("<I", head[40:44])[0]
        ch = struct.unpack("<H", head[22:24])[0]
        sr = struct.unpack("<I", head[24:28])[0]
        sec = data_size / (sr * ch * 2)
        d1 = page.evaluate("() => window.__musicpick.state.durations.s01")
        w_rms1, w_pk1 = wav_rms(wav_path, 1.0, 1.0 + d1 + 0.02)
        w_rms2, w_pk2 = wav_rms(wav_path, 4.0, 4.0 + d1 + 0.02)
        check("WAV 다운로드 (%s) · RIFF · 44100Hz · 길이 %.2f초 ≈ 타임라인 %.2f초" %
              (dl.suggested_filename, sec, save_total),
              riff == "RIFF" and dl.suggested_filename.lower().endswith(".wav") and abs(sec - save_total) < 0.15 and sr == 44100,
              (riff, sec, save_total))
        check("저장 WAV 실측: 카드1(150%%) 구간 RMS %.4f ≈ renderMix %.4f (±0.03)" % (w_rms1, rm["s01_150"]["seg"]["rms"]),
              abs(w_rms1 - rm["s01_150"]["seg"]["rms"]) <= 0.03, (w_rms1, rm["s01_150"]["seg"]["rms"]))
        check("저장 WAV 실측: 카드2(70%%) 구간 RMS %.4f ≈ renderMix %.4f (±0.03) · 카드1의 %.2f배" %
              (w_rms2, rm["s01_70"]["seg"]["rms"], w_rms1 / max(w_rms2, 1e-9)),
              abs(w_rms2 - rm["s01_70"]["seg"]["rms"]) <= 0.03 and 1.5 <= (w_rms1 / max(w_rms2, 1e-9)) <= 2.3,
              (w_rms2, rm["s01_70"]["seg"]["rms"], w_rms1 / max(w_rms2, 1e-9)))
        check("저장 WAV 피크 %.3f < 0.99 (찢어짐 없음)" % max(w_pk1, w_pk2), max(w_pk1, w_pk2) < 0.99, (w_pk1, w_pk2))

        page.click("#fmtSeg button[data-fmt='mp3'][data-kbps='192']")
        page.wait_for_timeout(150)
        with page.expect_download(timeout=120000) as dl_info2:
            page.click("#saveBtn")
        dl2 = dl_info2.value
        mp3_path = os.path.join(TMP, "v22-saved.mp3")
        dl2.save_as(mp3_path)
        page.wait_for_timeout(200)
        with open(mp3_path, "rb") as fh:
            mhead = fh.read(4)
        msize = os.path.getsize(mp3_path)
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp3_path], capture_output=True, text=True).stdout.strip()
        mdur = float(probe) if probe else 0
        mp3_stats = audio_stats(mp3_path)
        import numpy as np
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", mp3_path, "-f", "f32le", "-ac", "2", "-ar", "44100", "-"], capture_output=True, check=True).stdout
        arr = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
        m_rms1 = float(np.sqrt(np.mean(arr[int(1.0 * 44100):int((1.0 + d1) * 44100), 0].astype(np.float64) ** 2)))
        m_rms2 = float(np.sqrt(np.mean(arr[int(4.0 * 44100):int((4.0 + d1) * 44100), 0].astype(np.float64) ** 2)))
        m_ratio = m_rms1 / max(m_rms2, 1e-9)
        check("MP3 다운로드 (%s) · %d bytes · 헤더 MP3 · 길이 %.2f초 ≈ %.2f초" %
              (dl2.suggested_filename, msize, mdur, save_total),
              dl2.suggested_filename.lower().endswith(".mp3") and msize > 20000 and
              (mhead[:3] == b"ID3" or (mhead[0] == 0xFF and (mhead[1] & 0xE0) == 0xE0)) and abs(mdur - save_total) < 0.35,
              (mhead, msize, mdur, save_total))
        check("저장 MP3 구간 비율 카드1(150%%)/카드2(70%%) = %.2f (독립 반영) · 클리핑 %d" % (m_ratio, mp3_stats["clipped"]),
              1.45 <= m_ratio <= 2.35 and mp3_stats["clipped"] == 0, (m_ratio, m_rms1, m_rms2, mp3_stats["peak"]))

        # 원래 상태 복원
        page.evaluate("""() => {
            const M = window.__musicpick, s = M.state, v = window.__v22Saved;
            s.track = v.track; s.items = v.items; s.start = v.start; s.tail = v.tail; s.fade = v.fade;
            s.duck = v.duck; s.bpm = v.bpm; s.songStart = v.songStart; s.fmt = v.fmt; s.kbps = v.kbps;
            document.getElementById('fileName').value = v.name;
            M.recompute(); M.saveSettings();
        }""")
        page.click("#fmtSeg button[data-fmt='mp3'][data-kbps='192']")
        page.wait_for_timeout(200)

        # ---------------------------------------------------------- 11. v21 저장값 이전 · 기존 타임라인/노래 유지
        section("11. v21 localStorage(sfxVol) → 카드 item.vol 자동 이전 · 기존 타임라인·노래 유지")
        page.evaluate("""() => {
            const data = {
                fmt: 'mp3', kbps: 192, sfxVol: { s01: 1.5, s02: 0.8 },
                modes: {
                    warmup: { items: [{ cueId: 'w01', beats: 16 }, { cueId: 'w02', beats: 16 }] },
                    step: { bpm: 120, start: 0, items: [{ cueId: 's01', beats: 4 }, { cueId: 's02', beats: 4 }] }
                }
            };
            localStorage.setItem('musicpick:v1', JSON.stringify(data));
        }""")
        page.reload()
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(250)
        try:
            page.wait_for_function("() => !!window.__musicpick.state.track", timeout=6000)
        except Exception:
            pass
        mig = page.evaluate("""() => {
            const M = window.__musicpick;
            const val = i => document.querySelector('#timeline .item[data-i="' + i + '"] input[data-item-vol]').value;
            const pct = i => document.querySelector('#timeline .item[data-i="' + i + '"] .vol-pct').textContent;
            let ls = null; try { ls = JSON.parse(localStorage.getItem('musicpick:v1')); } catch (e) {}
            return { items: M.state.items.map(x => ({ cue: x.cueId, vol: x.vol === undefined ? null : x.vol })),
                     v0: val(0), v1: val(1), p0: pct(0), p1: pct(1),
                     track: !!M.state.track,
                     lsItems: ls && ls.modes && ls.modes.step ? ls.modes.step.items : null,
                     lsSfx: ls ? Object.prototype.hasOwnProperty.call(ls, 'sfxVol') : null,
                     lsWarm: ls && ls.modes && ls.modes.warmup ? ls.modes.warmup.items.map(x => x.cueId) : null };
        }""")
        check("v21 sfxVol(s01 1.5 · s02 0.8) → 카드0 150% · 카드1 80% 슬라이더로 이전",
              mig["items"] == [{"cue": "s01", "vol": 1.5}, {"cue": "s02", "vol": 0.8}] and
              mig["v0"] == "150" and mig["v1"] == "80" and mig["p0"] == "150%" and mig["p1"] == "80%", mig)
        check("이전 뒤 localStorage: step items에 vol 저장 · sfxVol 제거 · warmup 타임라인 그대로",
              mig["lsItems"] and mig["lsItems"][0].get("vol") == 1.5 and mig["lsItems"][1].get("vol") == 0.8 and
              mig["lsSfx"] is False and mig["lsWarm"] == ["w01", "w02"], mig)
        check("이전 뒤에도 올려 둔 노래(IndexedDB) 유지", mig["track"] is True, mig)

        # ---------------------------------------------------------- 12. 회귀: 몸풀기·줄넘기·데스크톱
        section("12. 회귀 — 몸풀기·줄넘기(슬라이더 없음 · 구령 버튼 그대로) · 데스크톱")
        page.click("#backBtn")
        page.wait_for_selector("#viewHome:not([hidden])")
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(250)
        warm = page.evaluate("""() => ({
            items: document.querySelectorAll('#timeline .item').length,
            vols: document.querySelectorAll('#timeline .vol-mini').length,
            pills: [...document.querySelectorAll('#timeline .count-pill')].map(e => e.textContent.trim()),
            labels: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent)
        })""")
        check("몸풀기: 저장된 카드 2장 유지 · 슬라이더 없음(효과음 모드 전용) · 구령 버튼 그대로",
              warm["items"] == 2 and warm["vols"] == 0 and warm["pills"] == ["📣 구령", "📣 구령"] and
              warm["labels"] == ["손목발목 돌려주기", "깍지끼고 아래로 숙여주기"], warm)
        page.click("#timeline .item:nth-child(1) .count-pill")
        page.wait_for_timeout(200)
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(250)
        wgeo = page.evaluate("""() => {
            const c = document.querySelector('#timeline .item:nth-child(1)');
            const n = c.querySelector('strong').getBoundingClientRect();
            const p = c.querySelector('.count-pill').getBoundingClientRect();
            const t = c.querySelector('.time').getBoundingClientRect();
            const r = c.getBoundingClientRect();
            return { nameW: n.width, pillW: p.width, pillRight: p.right, timeRight: t.right, cardRight: r.right,
                     overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                     topOverflow: c.querySelector('.item-top').scrollWidth - c.querySelector('.item-top').clientWidth };
        }""")
        check("몸풀기 360px: 구령 버튼 켜짐 · 이름 %.0fpx(≥60) · 넘침 0" % wgeo["nameW"],
              wgeo["nameW"] >= 60 and wgeo["pillW"] >= 40 and wgeo["pillRight"] <= wgeo["cardRight"] - 4 and
              wgeo["timeRight"] <= wgeo["cardRight"] - 4 and wgeo["overflow"] <= 1 and wgeo["topOverflow"] <= 1, wgeo)
        page.click("#timeline .item:nth-child(1) .count-pill")  # 원상 복구
        page.set_viewport_size({"width": 390, "height": 844})
        page.click("#backBtn")
        page.wait_for_timeout(150)
        page.click("#hubCards .hub-card[data-mode='rope']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(200)
        rope = page.evaluate("""() => ({ items: document.querySelectorAll('#timeline .item').length,
            vols: document.querySelectorAll('#timeline .vol-mini').length,
            overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth })""")
        check("줄넘기 회귀: 기본 순서 2개 · 슬라이더 없음 · 넘침 0", rope["items"] == 2 and rope["vols"] == 0 and rope["overflow"] <= 1, rope)
        check("스튜디오 JS 오류 0건", not errors, errors[:5])
        errors.clear()

        # ---------------------------------------------------------- 13. 최종 스크린샷 (스텝 모드, 카드 1 150% · 카드 2 70%)
        section("13. 최종 스크린샷 — 스텝트레이닝 & 음악품새 카드 인라인 음량 슬라이더")
        page.click("#backBtn")
        page.wait_for_selector("#viewHome:not([hidden])")
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(250)
        page.evaluate("""() => {
            const M = window.__musicpick, s = M.state;
            s.start = 6; s.bpm = 120;
            s.items = [
                { cueId: 's01', beats: 4, vol: 1.5 },
                { cueId: 's01', beats: 4, vol: 0.7 },
                { cueId: 's01', beats: 4 },
                { cueId: 's02', beats: 4 }
            ];
            M.recompute(); M.saveSettings();
        }""")
        page.wait_for_function("() => window.__musicpick.state.durations.s01 > 0 && window.__musicpick.state.durations.s02 > 0", timeout=30000)
        page.wait_for_timeout(200)
        try:
            page.wait_for_function("() => !document.getElementById('toast').className.includes('on')", timeout=5000)
        except Exception:
            pass
        page.set_viewport_size({"width": 390, "height": 844})
        page.evaluate("""() => {
            const head = document.querySelector('.tl-head');
            window.scrollTo(0, head.getBoundingClientRect().top + window.scrollY - 74);
        }""")
        page.wait_for_timeout(300)
        page.screenshot(path=FINAL_SHOT)
        check("최종 스크린샷 저장: %s (%.0fKB)" % (FINAL_SHOT, os.path.getsize(FINAL_SHOT) / 1024),
              os.path.exists(FINAL_SHOT) and os.path.getsize(FINAL_SHOT) > 10000)
        shot_state = page.evaluate("""() => ({
            pcts: [...document.querySelectorAll('#timeline .vol-pct')].map(e => e.textContent),
            changed: [...document.querySelectorAll('#timeline .vol-mini')].map(e => e.classList.contains('changed')),
            overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
            inView: document.querySelector('#timeline .item').getBoundingClientRect().top >= 0 &&
                    document.querySelector('#timeline .item').getBoundingClientRect().bottom <= window.innerHeight
        })""")
        check("최종 화면: 카드1 150% · 카드2 70% · 카드3 100% · 카드4 100% · 넘침 0 · 타임라인 보임",
              shot_state["pcts"] == ["150%", "70%", "100%", "100%"] and shot_state["changed"] == [True, True, False, False] and
              shot_state["overflow"] <= 1 and shot_state["inView"], shot_state)

        # 데스크톱
        page.set_viewport_size({"width": 1280, "height": 800})
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        check("데스크톱(1280×800) 홈 가로 넘침 없음", no_h_overflow(page))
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
    for f in ("music-pick-v22-home-%s.png" % TAG, "music-pick-v22-inline-vol-%s.png" % TAG):
        pth = os.path.join(SHOTS, f)
        if os.path.exists(pth):
            print("  %s  (%.0fKB)" % (pth, os.path.getsize(pth) / 1024))
    sys.exit(0 if passed == total_n else 1)


if __name__ == "__main__":
    main()
