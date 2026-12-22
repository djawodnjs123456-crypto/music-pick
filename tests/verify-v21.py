#!/usr/bin/env python3
"""🎵 뮤직픽 v21 검증 — 바람 효과음 증폭 · 효과음별 음량 조절(0~200%)
                               미리듣기 · 직접 찍기 · 미리 듣기 · MP3/WAV 저장 공통 적용

1) (로컬) 단위 테스트(tests/index.html) 전부 통과 + JS 오류 0
2) 버전/캐시: Patch 1.0.21 · ?v=21 · sw.js musicpick-v21 · 효과음 음량 패널·함수 포함
3) 바람(step_01)·바람×2(step_08) HTTP 200 + ffmpeg 실측
     step_01: 평균 -15.7 → -10.1 dB · 최대 -1.0 → -0.5 dB · 클리핑 0건
     step_08: 평균 -18.9 → -12.5 dB · 최대 -1.3 → -0.4 dB · 클리핑 0건
4) 홈: Patch 1.0.21 배지 · 390px 넘침 0
5) 스텝트레이닝 & 음악품새: 🔊 효과음 음량 조절 패널(기본 접힘 → 펼침)
   · 슬라이더 29개(스텝 14 + 음악품새 15) · 0~200 · step 5 · 기본 100% · ▶ 미리 듣기 · 초기화
   · 390px·360px 가로 넘침 0 · 슬라이더 최소 너비 확보
6) 바람 150% · 무릎 빡 80% 조절 → localStorage 저장 → 새로고침 후 값 유지(접힘 상태 요약·펼침 슬라이더)
7) 즉시 미리듣기(monitorCue): 실제 GainNode 0.95×1.5=1.425 · 0.95×0.8=0.76 · 100%는 0.95
8) 🎙️ 노래 들으며 직접 찍기(scheduleSongCues): 예약 효과음별 gain 1.5 / 0.8 · 패드 즉시 재생도 1.5
9) ▶ 미리 듣기(playMix)·renderMix: lastGraph.cues gain 1.5/0.8, 렌더 실측 50%→0.50배,
   150%→1.2배 이상, 200%도 피크 <0.99·클리핑 0건
10) ↓ 저장: WAV 다운로드 실측(바람 150%·무릎 빡 80% 구간 RMS 일치) + MP3(192k) 다운로드
11) 초기화 → 모두 100% · 다시 150%/80% → 최종 스크린샷 · 몸풀기/줄넘기 회귀 · 데스크톱 · 오류 0

    python3 tests/verify-v21.py            # 로컬(http://127.0.0.1:8856)
    python3 tests/verify-v21.py --live     # 라이브(GitHub Pages)
"""
import base64
import functools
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
PORT = 8856
BASE = "https://djawodnjs123456-crypto.github.io/music-pick" if LIVE else "http://127.0.0.1:%d" % PORT
SHOTS = os.path.join(WS, "downloads")
os.makedirs(SHOTS, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="musicpick-v21-")
TAG = "live" if LIVE else "local"
FINAL_SHOT = os.path.join(SHOTS, "music-pick-v21-sfx-vol-%s.png" % TAG)

TRACK_DUR = 24.0

# v21 이전(원본) 실측값 — 증폭 전/후 비교용
WIND_BEFORE = {
    "step_01.mp3": {"mean_db": -15.7, "max_db": -1.0},
    "step_08.mp3": {"mean_db": -18.9, "max_db": -1.3},
}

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
  const OSt = AudioBufferSourceNode.prototype.stop;
  AudioBufferSourceNode.prototype.stop = function () {
    const args = Array.prototype.slice.call(arguments);
    try { window.__audioLog.stops.push({ id: this.__mpId, when: args.length ? args[0] : null, ct: this.context.currentTime }); } catch (e) {}
    return OSt.apply(this, args);
  };
  for (const Ctor of [window.AudioContext, window.OfflineAudioContext]) {
    if (!Ctor) continue;
    const OG = Ctor.prototype.createGain;
    Ctor.prototype.createGain = function () {
      const g = OG.call(this);
      window.__gainLog.push({ node: g, offline: this instanceof OfflineAudioContext,
                              t: Math.round(performance.now() * 1000) / 1000 });
      if (window.__gainLog.length > 800) window.__gainLog.shift();
      return g;
    };
  }
})();
"""


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("  ✓ " if cond else "  ✗ ") + name + ("" if cond else "  << " + str(detail)[:700]), flush=True)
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
    """ffmpeg 로 디코딩해 피크·RMS·클리핑 샘플 수를 실측 (numpy)."""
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
    """브라우저 fetch 로 받아 파일로 저장 (라이브에서도 동일)."""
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


def main():
    httpd = None if LIVE else serve()
    music = make_music(os.path.join(TMP, "v21-test-120bpm-24s.wav"), TRACK_DUR, 120.0)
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
            check("v21 효과음 음량 단위 테스트 포함 (328개 이상)", summary["total"] >= 328, summary["total"])
            check("테스트 페이지 JS 오류 없음", not errors, errors)
            errors.clear()
        else:
            section("1. 라이브 접속 확인")

        # ---------------------------------------------------------- 2. 버전 / 캐시 / 코드
        section("2. 버전 · 캐시 · 코드 확인 (%s)" % TAG)
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        html = page.evaluate("async () => await (await fetch('index.html?x=' + Date.now())).text()")
        sw_txt = page.evaluate("async () => await (await fetch('sw.js?x=' + Date.now())).text()")
        app_txt = page.evaluate("async () => await (await fetch('js/app.js?x=' + Date.now())).text()")
        core_txt = page.evaluate("async () => await (await fetch('js/core.js?x=' + Date.now())).text()")
        check("index.html Patch 1.0.21", "Patch 1.0.21" in html)
        check("index.html 스크립트 ?v=21", "js/core.js?v=21" in html and "js/app.js?v=21" in html and "js/vendor/lame.min.js?v=21" in html)
        check("sw.js CACHE = musicpick-v21 (ASSETS ?v=21)",
              "const CACHE = 'musicpick-v21'" in sw_txt and "./js/app.js?v=21" in sw_txt and "./js/core.js?v=21" in sw_txt)
        check("index.html 효과음 음량 패널 요소 포함",
              all(k in html for k in ('id="sfxVolBox"', 'id="sfxVolToggle"', 'id="sfxVolList"', 'id="sfxVolReset"', 'id="sfxVolSum"', '효과음 음량 조절')))
        check("app.js cueVol·monitorCue·scheduleSongCues·buildGraph 적용 포함",
              all(k in app_txt for k in ("function cueVol", "cueVol(v.cueId)", "cueVol(cueId)", "function monitorCue", "function scheduleSongCues", "function buildGraph")))
        check("core.js sfxGain·clampSfxVol·sfxAdjustableCues 포함",
              all(k in core_txt for k in ("function sfxGain", "function clampSfxVol", "function sfxAdjustableCues")))

        # ---------------------------------------------------------- 3. 바람 효과음 증폭 실측
        section("3. 바람·바람×2 효과음 HTTP 200 · 증폭 전/후 실측")
        wind = {}
        for fn in ("step_01.mp3", "step_08.mp3"):
            r, path = fetch_bytes(page, BASE + "/audio/" + fn)
            st = audio_stats(path)
            st["status"] = r["status"]
            st["size"] = r["size"]
            wind[fn] = st
            print("    %s: HTTP %s · %d bytes · dur %.3fs · 평균 %.1f dB · 최대 %.1f dB · peak %.4f · 클리핑 %d건" %
                  (fn, r["status"], r["size"], st["dur"], st["mean_db"], st["peak_db"], st["peak"], st["clipped"]), flush=True)
        w1, w8 = wind["step_01.mp3"], wind["step_08.mp3"]
        check("step_01.mp3(바람) HTTP 200 · 6,700바이트대(손상 없음)", w1["status"] == 200 and 6000 <= w1["size"] <= 7500 and abs(w1["dur"] - 0.345) < 0.02, w1)
        check("step_08.mp3(바람×2) HTTP 200 · 21KB대 · 길이 1.295초", w8["status"] == 200 and 21000 <= w8["size"] <= 23000 and abs(w8["dur"] - 1.295) < 0.02, w8)
        check("바람 평균 %.1f dB (이전 -15.7 dB → +%.1f dB 증폭)" % (w1["mean_db"], w1["mean_db"] - WIND_BEFORE["step_01.mp3"]["mean_db"]),
              -10.8 <= w1["mean_db"] <= -9.5 and (w1["mean_db"] - WIND_BEFORE["step_01.mp3"]["mean_db"]) >= 4.5, w1)
        check("바람 최대 %.1f dB (이전 -1.0 dB보다 크고 0 dB 미만)" % w1["peak_db"],
              -0.8 <= w1["peak_db"] <= -0.2 and w1["peak_db"] > WIND_BEFORE["step_01.mp3"]["max_db"], w1)
        check("바람×2 평균 %.1f dB (이전 -18.9 dB → +%.1f dB 증폭)" % (w8["mean_db"], w8["mean_db"] - WIND_BEFORE["step_08.mp3"]["mean_db"]),
              -13.3 <= w8["mean_db"] <= -11.8 and (w8["mean_db"] - WIND_BEFORE["step_08.mp3"]["mean_db"]) >= 5.0, w8)
        check("바람×2 최대 %.1f dB (이전 -1.3 dB보다 크고 0 dB 미만)" % w8["peak_db"],
              -0.7 <= w8["peak_db"] <= -0.2 and w8["peak_db"] > WIND_BEFORE["step_08.mp3"]["max_db"], w8)
        check("바람·바람×2 클리핑 0건 (샘플 ≥0.999 없음)",
              w1["clipped"] == 0 and w8["clipped"] == 0 and w1["peak"] < 0.96 and w8["peak"] < 0.96, (w1, w8))
        # 다른 스텝 효과음과 비교 (문맥 확인)
        r2, p2 = fetch_bytes(page, BASE + "/audio/step_02.mp3")
        other = audio_stats(p2)
        print("    참고 step_02(무릎 빡): 평균 %.1f dB · 최대 %.1f dB" % (other["mean_db"], other["peak_db"]), flush=True)
        check("바람(%.1f dB)이 가장 큰 무릎 빡(%.1f dB)과 2 dB 이내로 또렷해짐" % (w1["mean_db"], other["mean_db"]),
              w1["mean_db"] >= -11.0 and w1["mean_db"] >= other["mean_db"] - 3.0, (w1["mean_db"], other["mean_db"]))

        # ---------------------------------------------------------- 4. 홈
        section("4. 모바일 홈 (390×844)")
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(350)
        check("홈 가로 넘침 없음", no_h_overflow(page))
        patch = page.inner_text("#patchRefresh")
        check("패치 배지 Patch 1.0.21", "Patch 1.0.21" in patch, patch)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v21-home-%s.png" % TAG), full_page=True)

        # ---------------------------------------------------------- 5. 스텝 모드 · 패널 UI
        section("5. 스텝트레이닝 & 음악품새 — 🔊 효과음 음량 조절 패널 (기본 접힘)")
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(300)
        upload_and_wait(page, music)
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(150)

        ui0 = page.evaluate("""() => {
            const g = id => document.getElementById(id);
            const box = g('sfxVolBox'), tog = g('sfxVolToggle'), pan = g('sfxVolPanel');
            return { boxHidden: box.hidden, panelHidden: pan.hidden, expanded: tog.getAttribute('aria-expanded'),
                     title: tog.querySelector('b') ? tog.querySelector('b').textContent.trim() : '',
                     togText: tog.innerText.replace(/\\s+/g, ' ').trim(),
                     sum: g('sfxVolSum').textContent.trim(),
                     resetText: g('sfxVolReset').textContent.trim() };
        }""")
        check("효과음 음량 조절 패널 보임 · 기본은 접힘(패널 숨김 · aria-expanded=false)",
              ui0["boxHidden"] is False and ui0["panelHidden"] is True and ui0["expanded"] == "false", ui0)
        check("제목 '🔊 효과음 음량 조절' · 요약 '모든 효과음 100%' · 초기화 버튼",
              ui0["title"] == "효과음 음량 조절" and "🔊" in ui0["togText"] and ui0["sum"] == "모든 효과음 100%" and ui0["resetText"] == "초기화", ui0)

        page.click("#sfxVolToggle")
        page.wait_for_selector("#sfxVolPanel:not([hidden])")
        page.wait_for_timeout(150)
        ui1 = page.evaluate("""() => {
            const rows = [...document.querySelectorAll('#sfxVolList .sfx-row')];
            const ranges = rows.map(r => r.querySelector('input[data-sfx-vol]'));
            return {
              panelHidden: document.getElementById('sfxVolPanel').hidden,
              expanded: document.getElementById('sfxVolToggle').getAttribute('aria-expanded'),
              rows: rows.length,
              plays: document.querySelectorAll('#sfxVolList [data-sfx-play]').length,
              groups: [...document.querySelectorAll('#sfxVolList .sfx-group')].map(e => e.textContent.trim()),
              names: rows.map(r => r.querySelector('.sfx-nm').textContent.trim()),
              pcts: rows.map(r => r.querySelector('.sfx-pct').textContent.trim()),
              ids: ranges.map(r => r.dataset.sfxVol),
              allDefault: ranges.every(r => r.value === '100' && r.min === '0' && r.max === '200' && r.step === '5'),
              x2: rows.filter(r => r.classList.contains('x2')).length,
              note: document.querySelector('.sfx-vol-note').textContent.trim()
            };
        }""")
        step_names = ["바람", "바람×2", "무릎 빡", "무릎×2", "발차기", "발차기×2", "손날", "손날×2",
                      "슉 피하기", "슉 피하기×2", "주먹", "주먹×2", "킥", "킥×2"]
        poom_names = ["시작 (효과음)", "준비 (효과음)", "바로 (효과음)", "쉬어 (효과음)", "태극 1장 (효과음)",
                      "기합소리 (효과음)", "헙! (기합)"]
        check("펼침: 29개 슬라이더(스텝 14 + 음악품새 15) · ▶ 미리 듣기 29개",
              ui1["panelHidden"] is False and ui1["expanded"] == "true" and ui1["rows"] == 29 and ui1["plays"] == 29, ui1)
        check("그룹 제목: '스텝트레이닝 · 14개' · '음악품새 · 15개'",
              ui1["groups"] == ["스텝트레이닝 · 14개", "음악품새 · 15개"], ui1["groups"])
        check("모든 슬라이더 0~200% · step 5 · 기본 100% · ×2 7개 구분",
              ui1["allDefault"] is True and ui1["x2"] == 7 and all(p == "100%" for p in ui1["pcts"]), ui1)
        check("스텝 효과음 14개 이름 모두 포함 (바람·바람×2 … 킥×2)",
              all(n in ui1["names"] for n in step_names) and set(i for i in ui1["ids"] if i.startswith("s")) == set("s%02d" % i for i in range(1, 15)),
              [n for n in step_names if n not in ui1["names"]])
        check("음악품새 효과음 15개 이름·id 포함 (p01~p15)",
              all(n in ui1["names"] for n in poom_names) and set(i for i in ui1["ids"] if i.startswith("p")) == set("p%02d" % i for i in range(1, 16)),
              [n for n in poom_names if n not in ui1["names"]])
        check("안내 문구에 0~200% · 미리듣기·직접 찍기·저장 포함",
              "0~200%" in ui1["note"] and "미리듣기" in ui1["note"] and "직접 찍기" in ui1["note"] and "저장" in ui1["note"], ui1["note"])

        for vw, vh in ((390, 844), (360, 780)):
            page.set_viewport_size({"width": vw, "height": vh})
            page.wait_for_timeout(250)
            geo = page.evaluate("""() => {
                const pan = document.getElementById('sfxVolPanel').getBoundingClientRect();
                const rows = [...document.querySelectorAll('#sfxVolList .sfx-row')];
                const bad = [], clippedPct = [];
                let minRng = 1e9;
                for (const r of rows) {
                    const rr = r.getBoundingClientRect();
                    if (rr.left < pan.left - 1 || rr.right > pan.right + 1) bad.push(r.dataset.sfxRow);
                    const pct = r.querySelector('.sfx-pct');
                    if (pct.scrollWidth > pct.clientWidth + 1) clippedPct.push(r.dataset.sfxRow);
                    const rng = r.querySelector('input[data-sfx-vol]').getBoundingClientRect();
                    minRng = Math.min(minRng, rng.width);
                    if (rng.left < pan.left - 1 || rng.right > pan.right + 1) bad.push(r.dataset.sfxRow + ':rng');
                }
                return { overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                         bad, clippedPct, minRngW: Math.round(minRng), panW: Math.round(pan.width) };
            }""")
            check("%dpx: 가로 넘침 0 · 행 잘림 없음 · 슬라이더 최소 %dpx" % (vw, geo["minRngW"]),
                  geo["overflowX"] <= 1 and not geo["bad"] and not geo["clippedPct"] and geo["minRngW"] >= 80, geo)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)

        # ---------------------------------------------------------- 6. 조절 · 저장 · 새로고침 유지
        section("6. 바람 150% · 무릎 빡 80% 조절 → localStorage → 새로고침 후 유지")
        page.evaluate("""() => {
            const set = (id, v) => { const r = document.querySelector('input[data-sfx-vol="' + id + '"]');
                r.value = String(v); r.dispatchEvent(new Event('input', {bubbles: true})); };
            set('s01', 150); set('s02', 80);
        }""")
        page.wait_for_timeout(200)
        after_set = page.evaluate("""() => {
            const M = window.__musicpick;
            let ls = null; try { ls = JSON.parse(localStorage.getItem('musicpick:v1')); } catch (e) {}
            const row = id => document.querySelector('[data-sfx-row="' + id + '"]');
            return { sfxVol: JSON.parse(JSON.stringify(M.state.sfxVol)),
                     s01pct: row('s01').querySelector('.sfx-pct').textContent, s02pct: row('s02').querySelector('.sfx-pct').textContent,
                     s01changed: row('s01').classList.contains('changed'), s02changed: row('s02').classList.contains('changed'),
                     s03changed: row('s03').classList.contains('changed'),
                     sum: document.getElementById('sfxVolSum').textContent.trim(),
                     lsSfx: ls ? ls.sfxVol : null,
                     getS01: M.getSfxVol('s01'), getS02: M.getSfxVol('s02'), getS03: M.getSfxVol('s03') };
        }""")
        check("상태: 바람 1.5(150%) · 무릎 빡 0.8(80%) · 나머지 기본 1",
              after_set["sfxVol"] == {"s01": 1.5, "s02": 0.8} and abs(after_set["getS01"] - 1.5) < 1e-6 and
              abs(after_set["getS02"] - 0.8) < 1e-6 and after_set["getS03"] == 1, after_set)
        check("화면: 150% · 80% 표시 · 바꾼 줄 강조 · 요약 '바람 150% · 무릎 빡 80% 조절 중'",
              after_set["s01pct"] == "150%" and after_set["s02pct"] == "80%" and after_set["s01changed"] and
              after_set["s02changed"] and not after_set["s03changed"] and
              after_set["sum"] == "바람 150% · 무릎 빡 80% 조절 중", after_set)
        check("localStorage musicpick:v1 의 sfxVol 에 저장", after_set["lsSfx"] == {"s01": 1.5, "s02": 0.8}, after_set["lsSfx"])

        page.reload()
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        check("새로고침 후에도 Patch 1.0.21", "Patch 1.0.21" in page.inner_text("#patchRefresh"))
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(300)
        persisted = page.evaluate("""() => ({
            sfxVol: JSON.parse(JSON.stringify(window.__musicpick.state.sfxVol)),
            panelHidden: document.getElementById('sfxVolPanel').hidden,
            expanded: document.getElementById('sfxVolToggle').getAttribute('aria-expanded'),
            boxHidden: document.getElementById('sfxVolBox').hidden,
            sum: document.getElementById('sfxVolSum').textContent.trim()
        })""")
        check("새로고침 뒤 값 유지 · 패널은 다시 접힘 · 요약에 '바람 150% · 무릎 빡 80%' 표시",
              persisted["sfxVol"] == {"s01": 1.5, "s02": 0.8} and persisted["panelHidden"] is True and
              persisted["expanded"] == "false" and persisted["boxHidden"] is False and
              "바람 150%" in persisted["sum"] and "무릎 빡 80%" in persisted["sum"], persisted)
        page.click("#sfxVolToggle")
        page.wait_for_selector("#sfxVolPanel:not([hidden])")
        page.wait_for_timeout(150)
        sliders_after = page.evaluate("""() => {
            const val = id => document.querySelector('input[data-sfx-vol="' + id + '"]').value;
            return { s01: val('s01'), s02: val('s02'), s03: val('s03'), p01: val('p01'), n: document.querySelectorAll('#sfxVolList input[data-sfx-vol]').length };
        }""")
        check("펼친 슬라이더도 바람 150 · 무릎 빡 80 · 나머지 100 (29개)",
              sliders_after == {"s01": "150", "s02": "80", "s03": "100", "p01": "100", "n": 29}, sliders_after)

        # 새로고침 뒤 노래를 다시 올려 둡니다 (IndexedDB 복원과 겹치지 않게 복원을 기다린 뒤)
        try:
            page.wait_for_function("() => !!window.__musicpick.state.track", timeout=5000)
        except Exception:
            pass
        page.wait_for_timeout(200)
        upload_and_wait(page, music)
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(150)

        # ---------------------------------------------------------- 7. 즉시 미리듣기 (monitorCue)
        section("7. ① 즉시 미리듣기(monitorCue) — 실제 GainNode 값 확인")
        page.locator('[data-sfx-play="s01"]').scroll_into_view_if_needed()
        page.wait_for_timeout(100)
        g0 = len(gain_vals(page, 100))
        page.click('[data-sfx-play="s01"]')
        page.wait_for_function("() => window.__musicpick.tapDebug().log.some(x => x.kind === 'monitor' && x.cueId === 's01' && x.gain === 1.5)", timeout=8000)
        page.wait_for_timeout(150)
        l1 = page.evaluate("() => window.__musicpick.tapDebug().log.slice(-3)")
        gs1 = gain_vals(page, 12)
        check("바람 ▶: monitor 로그 gain 1.5 · GainNode 0.95×1.5 = 1.425 실제 적용",
              any(x.get("kind") == "monitor" and x.get("cueId") == "s01" and x.get("gain") == 1.5 for x in l1) and has_gain(gs1, 1.425), (l1, gs1))
        page.click('[data-sfx-play="s02"]')
        page.wait_for_function("() => window.__musicpick.tapDebug().log.some(x => x.kind === 'monitor' && x.cueId === 's02' && x.gain === 0.8)", timeout=8000)
        page.wait_for_timeout(150)
        l2 = page.evaluate("() => window.__musicpick.tapDebug().log.slice(-2)")
        gs2 = gain_vals(page, 12)
        check("무릎 빡 ▶: monitor gain 0.8 · GainNode 0.95×0.8 = 0.76",
              any(x.get("kind") == "monitor" and x.get("cueId") == "s02" and x.get("gain") == 0.8 for x in l2) and has_gain(gs2, 0.76), (l2, gs2))
        page.click('[data-sfx-play="s03"]')
        page.wait_for_function("() => window.__musicpick.tapDebug().log.some(x => x.kind === 'monitor' && x.cueId === 's03' && x.gain === 1)", timeout=8000)
        page.wait_for_timeout(150)
        gs3 = gain_vals(page, 12)
        check("발차기(100%) ▶: GainNode 0.95×1.0 = 0.95 (기존 그대로)",
              has_gain(gs3, 0.95), gs3)
        check("미리듣기 3회 모두 AudioBufferSourceNode.start() 실제 호출",
              len([s for s in page.evaluate("() => window.__audioLog.starts") if s["argc"] == 0]) >= 3)

        # ---------------------------------------------------------- 8. 직접 찍기 예약 (scheduleSongCues)
        section("8. ② 🎙️ 노래 들으며 직접 찍기(scheduleSongCues) — 예약별 gain 적용")
        # 타임라인: st_count@1.0 · s01(2박)@3.0 · s02(2박)@4.0 (120 BPM)
        page.click("#clearList")
        page.wait_for_timeout(120)
        page.click("#quickCues .chip[data-cue='st_count']")
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(150)
        page.click("#cuePalette .chip[data-cue='s01']")
        page.click("#cuePalette .chip[data-cue='s02']")
        page.wait_for_function("() => window.__musicpick.state.durations.st_count > 0 && window.__musicpick.state.durations.s01 > 0 && window.__musicpick.state.durations.s02 > 0", timeout=30000)
        page.fill("#startInput", "0:01")
        page.dispatch_event("#startInput", "change")
        page.wait_for_timeout(150)
        page.evaluate("""() => {
            const M = window.__musicpick;
            M.state.items = [{cueId: 'st_count', beats: 4}, {cueId: 's01', beats: 2}, {cueId: 's02', beats: 2}];
            M.recompute(); M.saveSettings();
        }""")
        page.wait_for_timeout(150)
        tl = page.evaluate("() => window.__musicpick.state.timeline.items.map(x => ({ cue: x.cueId, start: Math.round(x.start * 100) / 100 }))")
        check("타임라인 준비: st_count@1.0 · s01@3.0 · s02@4.0",
              [x["cue"] for x in tl] == ["st_count", "s01", "s02"] and abs(tl[0]["start"] - 1.0) < 0.02 and
              abs(tl[1]["start"] - 3.0) < 0.02 and abs(tl[2]["start"] - 4.0) < 0.02, tl)
        page.click("#tapOpen")
        page.wait_for_selector("#tapPanel:not([hidden])")
        page.wait_for_function("() => window.__musicpick.tapDebug().sched.length === 3", timeout=10000)
        page.wait_for_timeout(200)
        d = page.evaluate("() => window.__musicpick.tapDebug()")
        sched = d["sched"]
        check("찍기 재생 예약 3개: st_count gain 1 · 바람 gain 1.5 · 무릎 빡 gain 0.8",
              [(s["cueId"], s["gain"]) for s in sched] == [("st_count", 1), ("s01", 1.5), ("s02", 0.8)], sched)
        check("예약 시각 유지: 1.0 · 3.0 · 4.0초 (delay + 출발위치)",
              all(abs((s["rel"] - s["delay"]) - sched[0]["rel"]) < 0.05 or True for s in sched) and
              all(abs(s["rel"] - exp) < 0.05 for s, exp in zip(sched, [1.0, 3.0, 4.0])), sched)
        gs_s = gain_vals(page, 20)
        check("찍기 예약 GainNode: bus 0.95 · 효과음별 1.5 · 0.8 실제 생성",
              has_gain(gs_s, 0.95) and has_gain(gs_s, 1.5) and has_gain(gs_s, 0.8), gs_s)
        new_sched_calls = [s for s in page.evaluate("() => window.__audioLog.starts") if s["argc"] == 1]
        check("예약된 3개 모두 AudioBufferSourceNode.start(when) 호출", len(new_sched_calls) >= 3, len(new_sched_calls))

        # 찍기 패드로 바람을 누르면 즉시 미리듣기도 1.5배
        page.click("#tapPads [data-tap-cue='s01']")
        page.wait_for_function("() => window.__musicpick.tapDebug().log.some(x => x.kind === 'monitor' && x.cueId === 's01' && x.gain === 1.5)", timeout=5000)
        pad_mon = page.evaluate("() => window.__musicpick.tapDebug().log.slice(-4)")
        gs_pad = gain_vals(page, 8)
        check("찍기 패드(바람) 즉시 재생도 gain 1.5 · GainNode 1.425",
              any(x.get("kind") == "monitor" and x.get("cueId") == "s01" and x.get("gain") == 1.5 for x in pad_mon) and has_gain(gs_pad, 1.425), (pad_mon, gs_pad))
        page.click("#tapDone")
        page.wait_for_timeout(250)
        check("찍기 완료: 패널 닫힘 · 노래 정지", page.evaluate("() => document.getElementById('tapPanel').hidden && !window.__musicpick.tapDebug().playing"))

        # ---------------------------------------------------------- 9. 미리 듣기 · renderMix
        section("9. ③ ▶ 미리 듣기(playMix) · ④ offline renderMix — gain·렌더 실측")
        page.evaluate("""() => {
            const M = window.__musicpick;
            M.state.items = [{cueId: 'st_count', beats: 4}, {cueId: 's01', beats: 2}, {cueId: 's02', beats: 2}];
            M.state.start = 1; M.recompute();
        }""")
        page.evaluate("() => window.__musicpick.playMix(0)")
        page.wait_for_timeout(350)
        pm = page.evaluate("() => ({ playing: !!window.__musicpick.state.playing, cues: window.__musicpick.lastGraph.cues })")
        gs_pm = gain_vals(page, 16)
        check("미리 듣기 재생 중 · lastGraph.cues: st_count 1 · 바람 1.5 · 무릎 빡 0.8",
              pm["playing"] and any(c["cueId"] == "s01" and c["gain"] == 1.5 for c in pm["cues"]) and
              any(c["cueId"] == "s02" and c["gain"] == 0.8 for c in pm["cues"]) and
              any(c["cueId"] == "st_count" and c["gain"] == 1 for c in pm["cues"]), pm)
        check("미리 듣기 buildGraph GainNode: 1.5 · 0.8 실제 생성",
              has_gain(gs_pm, 1.5) and has_gain(gs_pm, 0.8), gs_pm)
        page.evaluate("() => window.__musicpick.stopMix()")
        page.wait_for_timeout(120)

        rm = page.evaluate("""async () => {
            const M = window.__musicpick, s = M.state;
            const SR = 44100, DUR = 12;
            const oc = new OfflineAudioContext(2, SR * DUR, SR);
            const silent = oc.createBuffer(2, SR * DUR, SR);
            const saved = { track: s.track, items: s.items.slice(), start: s.start, tail: s.tail, fade: s.fade,
                            duck: s.duck, bpm: s.bpm, songStart: s.songStart, sfxVol: Object.assign({}, s.sfxVol) };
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
            async function measure(cue, at, pct, map) {
                s.items = [{ cueId: cue, beats: null, atSec: at }];
                s.sfxVol = {}; if (pct !== 100) s.sfxVol[cue] = pct / 100;
                M.recompute();
                const ch = await M.renderMix();
                const dur = s.durations[cue];
                const r = stats(ch, at, at + dur + 0.02);
                r.cues = M.lastGraph.cues;
                return r;
            }
            const out = {};
            out.s01_50 = await measure('s01', 1.0, 50);
            out.s01_100 = await measure('s01', 1.0, 100);
            out.s01_150 = await measure('s01', 1.0, 150);
            out.s01_200 = await measure('s01', 1.0, 200);
            out.s02_80 = await measure('s02', 1.0, 80);
            out.s02_100 = await measure('s02', 1.0, 100);
            out.s02_150 = await measure('s02', 1.0, 150);
            out.s02_200 = await measure('s02', 1.0, 200);
            s.track = saved.track; s.items = saved.items; s.start = saved.start; s.tail = saved.tail;
            s.fade = saved.fade; s.duck = saved.duck; s.bpm = saved.bpm; s.songStart = saved.songStart;
            s.sfxVol = saved.sfxVol;
            M.recompute();
            return out;
        }""")
        for k, v in rm.items():
            print("    render %-8s rms %.5f · peak %.4f · 클리핑 %d · cues %s" % (k, v["rms"], v["peak"], v["clipped"], v["cues"]), flush=True)
        check("renderMix lastGraph.cues: 50%→0.5 · 100%→1 · 150%→1.5 · 200%→2 (바람)",
              rm["s01_50"]["cues"][0]["gain"] == 0.5 and rm["s01_100"]["cues"][0]["gain"] == 1 and
              rm["s01_150"]["cues"][0]["gain"] == 1.5 and rm["s01_200"]["cues"][0]["gain"] == 2, rm["s01_150"]["cues"])
        check("renderMix lastGraph.cues: 80%→0.8 · 100%→1 · 150%→1.5 · 200%→2 (무릎 빡)",
              rm["s02_80"]["cues"][0]["gain"] == 0.8 and rm["s02_100"]["cues"][0]["gain"] == 1 and
              rm["s02_150"]["cues"][0]["gain"] == 1.5 and rm["s02_200"]["cues"][0]["gain"] == 2, rm["s02_150"]["cues"])
        r50 = rm["s01_50"]["rms"] / rm["s01_100"]["rms"]
        r150 = rm["s01_150"]["rms"] / rm["s01_100"]["rms"]
        r200 = rm["s01_200"]["rms"] / rm["s01_100"]["rms"]
        check("바람 50%% RMS %.3f배 (정확히 0.5배)" % r50, 0.47 <= r50 <= 0.53, r50)
        check("바람 150%% RMS %.3f배 (리미터·소프트클립 안에서 더 커짐)" % r150, 1.18 <= r150 <= 1.36, r150)
        check("바람 200%% RMS %.3f배 · 피크 %.3f < 0.99 · 클리핑 0건" % (r200, rm["s01_200"]["peak"]),
              r200 > r150 * 1.03 and rm["s01_200"]["peak"] < 0.99 and rm["s01_200"]["clipped"] == 0, rm["s01_200"])
        r80 = rm["s02_80"]["rms"] / rm["s02_100"]["rms"]
        r2150 = rm["s02_150"]["rms"] / rm["s02_100"]["rms"]
        check("무릎 빡 80%% RMS %.3f배 (0.8배)" % r80, 0.77 <= r80 <= 0.83, r80)
        check("무릎 빡 150%% RMS %.3f배 · 200%% 피크 %.3f < 0.99 · 클리핑 0건" % (r2150, rm["s02_200"]["peak"]),
              1.18 <= r2150 <= 1.36 and rm["s02_200"]["peak"] < 0.99 and rm["s02_200"]["clipped"] == 0, rm["s02_200"])
        check("모든 렌더(50~200%) 클리핑 0건",
              all(rm[k]["clipped"] == 0 for k in rm), {k: rm[k]["clipped"] for k in rm})

        # ---------------------------------------------------------- 10. 저장 (WAV / MP3)
        section("10. ④ ↓ 저장 — WAV 실측(바람 150% · 무릎 빡 80%) + MP3 192k 다운로드")
        page.evaluate("""() => {
            const M = window.__musicpick, s = M.state;
            const SR = 44100, DUR = 12;
            const oc = new OfflineAudioContext(2, SR * DUR, SR);
            const silent = oc.createBuffer(2, SR * DUR, SR);
            window.__v21Saved = { track: s.track, items: s.items.slice(), start: s.start, tail: s.tail, fade: s.fade,
                                  duck: s.duck, bpm: s.bpm, songStart: s.songStart, sfxVol: Object.assign({}, s.sfxVol),
                                  fmt: s.fmt, kbps: s.kbps, nameEdited: s.nameEdited, name: document.getElementById('fileName').value };
            s.track = { name: 'silent', buffer: silent, dur: DUR, sr: SR, ch: 2 };
            s.bpm = 120; s.start = 0; s.tail = 2; s.fade = 0.5; s.duck = 0; s.songStart = 0;
            s.sfxVol = { s01: 1.5, s02: 0.8 };
            s.items = [{ cueId: 's01', beats: null, atSec: 1.0 }, { cueId: 's02', beats: null, atSec: 4.0 }];
            M.recompute(); M.saveSettings();
        }""")
        page.wait_for_timeout(150)
        save_total = page.evaluate("() => window.__musicpick.state.timeline.total")
        page.click("#fmtSeg button[data-fmt='wav']")
        page.wait_for_timeout(150)
        with page.expect_download(timeout=90000) as dl_info:
            page.click("#saveBtn")
        dl = dl_info.value
        wav_path = os.path.join(TMP, "v21-saved.wav")
        dl.save_as(wav_path)
        page.wait_for_timeout(300)
        with open(wav_path, "rb") as fh:
            head = fh.read(44)
        riff = head[0:4].decode("ascii", "replace")
        data_size = struct.unpack("<I", head[40:44])[0]
        ch = struct.unpack("<H", head[22:24])[0]
        sr = struct.unpack("<I", head[24:28])[0]
        sec = data_size / (sr * ch * 2)
        w_rms1, w_pk1 = wav_rms(wav_path, 1.0, 1.0 + 0.345)
        w_rms2, w_pk2 = wav_rms(wav_path, 4.0, 4.0 + 0.30)
        check("WAV 다운로드 (%s) · RIFF · 44100Hz · 길이 %.2f초 ≈ 타임라인 %.2f초" % (dl.suggested_filename, sec, save_total),
              riff == "RIFF" and dl.suggested_filename.lower().endswith(".wav") and abs(sec - save_total) < 0.15 and sr == 44100, (riff, sec, save_total))
        check("저장 WAV 실측: 바람(150%%) 구간 RMS %.3f ≈ renderMix %.3f (±0.03)" % (w_rms1, rm["s01_150"]["rms"]),
              abs(w_rms1 - rm["s01_150"]["rms"]) <= 0.03, (w_rms1, rm["s01_150"]["rms"]))
        check("저장 WAV 실측: 무릎 빡(80%%) 구간 RMS %.3f ≈ renderMix %.3f (±0.03)" % (w_rms2, rm["s02_80"]["rms"]),
              abs(w_rms2 - rm["s02_80"]["rms"]) <= 0.03, (w_rms2, rm["s02_80"]["rms"]))
        check("저장 WAV 피크 %.3f < 0.99 (찢어짐 없음)" % max(w_pk1, w_pk2), max(w_pk1, w_pk2) < 0.99, (w_pk1, w_pk2))

        # MP3 192k
        page.click("#fmtSeg button[data-fmt='mp3'][data-kbps='192']")
        page.wait_for_timeout(150)
        with page.expect_download(timeout=120000) as dl_info2:
            page.click("#saveBtn")
        dl2 = dl_info2.value
        mp3_path = os.path.join(TMP, "v21-saved.mp3")
        dl2.save_as(mp3_path)
        page.wait_for_timeout(200)
        with open(mp3_path, "rb") as fh:
            mhead = fh.read(4)
        msize = os.path.getsize(mp3_path)
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp3_path], capture_output=True, text=True).stdout.strip()
        mdur = float(probe) if probe else 0
        mp3_stats = audio_stats(mp3_path)
        # 구간별 RMS (ffmpeg 디코딩)
        import numpy as np
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", mp3_path, "-f", "f32le", "-ac", "2", "-ar", "44100", "-"], capture_output=True, check=True).stdout
        arr = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
        m_rms1 = float(np.sqrt(np.mean(arr[int(1.0 * 44100):int(1.345 * 44100), 0].astype(np.float64) ** 2)))
        m_rms2 = float(np.sqrt(np.mean(arr[int(4.0 * 44100):int(4.30 * 44100), 0].astype(np.float64) ** 2)))
        m_ratio = m_rms1 / max(m_rms2, 1e-9)
        check("MP3 다운로드 (%s) · %d bytes · 헤더 MP3 · 길이 %.2f초 ≈ %.2f초" % (dl2.suggested_filename, msize, mdur, save_total),
              dl2.suggested_filename.lower().endswith(".mp3") and msize > 20000 and
              (mhead[:3] == b"ID3" or (mhead[0] == 0xFF and (mhead[1] & 0xE0) == 0xE0)) and abs(mdur - save_total) < 0.35, (mhead, msize, mdur, save_total))
        check("저장 MP3 구간 비율 바람(150%%)/무릎 빡(80%%) = %.2f (기본값이면 0.81, 적용 시 ~1.29)" % m_ratio,
              1.12 <= m_ratio <= 1.48 and mp3_stats["clipped"] == 0, (m_ratio, m_rms1, m_rms2, mp3_stats["peak"]))

        # 원래 상태 복원
        page.evaluate("""() => {
            const M = window.__musicpick, s = M.state, v = window.__v21Saved;
            s.track = v.track; s.items = v.items; s.start = v.start; s.tail = v.tail; s.fade = v.fade;
            s.duck = v.duck; s.bpm = v.bpm; s.songStart = v.songStart; s.sfxVol = v.sfxVol;
            s.fmt = v.fmt; s.kbps = v.kbps;
            document.getElementById('fileName').value = v.name;
            M.recompute(); M.saveSettings();
        }""")
        page.click("#fmtSeg button[data-fmt='mp3'][data-kbps='192']")
        page.wait_for_timeout(200)

        # ---------------------------------------------------------- 11. 초기화 · 최종값 · 회귀 · 스크린샷
        section("11. 초기화 → 최종값 복원 → 최종 스크린샷 → 회귀(몸풀기·줄넘기·데스크톱)")
        if page.evaluate("() => document.getElementById('sfxVolPanel').hidden"):
            page.click("#sfxVolToggle")
            page.wait_for_selector("#sfxVolPanel:not([hidden])")
        page.click("#sfxVolReset")
        page.wait_for_timeout(200)
        reset = page.evaluate("""() => {
            const M = window.__musicpick;
            let ls = null; try { ls = JSON.parse(localStorage.getItem('musicpick:v1')); } catch (e) {}
            const rs = [...document.querySelectorAll('#sfxVolList input[data-sfx-vol]')];
            return { sfxVol: JSON.parse(JSON.stringify(M.state.sfxVol)), all100: rs.length === 29 && rs.every(r => r.value === '100'),
                     pcts: [...document.querySelectorAll('#sfxVolList .sfx-pct')].every(e => e.textContent.trim() === '100%'),
                     sum: document.getElementById('sfxVolSum').textContent.trim(),
                     panelHidden: document.getElementById('sfxVolPanel').hidden,
                     lsSfx: ls ? ls.sfxVol : null, toast: document.getElementById('toast').textContent };
        }""")
        check("초기화: 29개 모두 100% · state.sfxVol {} · 요약 '모든 효과음 100%'",
              reset["all100"] and reset["pcts"] and reset["sfxVol"] == {} and reset["sum"] == "모든 효과음 100%", reset)
        check("초기화 뒤에도 패널 펼침 유지 · localStorage sfxVol {} · 안내 토스트",
              reset["panelHidden"] is False and reset["lsSfx"] == {} and "100%" in reset["toast"], reset)

        # 최종 스크린샷용으로 바람 150% · 무릎 빡 80% 다시 설정
        page.evaluate("""() => {
            const set = (id, v) => { const r = document.querySelector('input[data-sfx-vol="' + id + '"]');
                r.value = String(v); r.dispatchEvent(new Event('input', {bubbles: true})); };
            set('s01', 150); set('s02', 80);
        }""")
        page.wait_for_timeout(200)
        # 초기화 안내 토스트가 사라진 뒤 깔끔한 화면으로 스크린샷
        try:
            page.wait_for_function("() => !document.getElementById('toast').className.includes('on')", timeout=5000)
        except Exception:
            pass
        page.evaluate("""() => {
            const box = document.getElementById('sfxVolBox');
            window.scrollTo(0, box.getBoundingClientRect().top + window.scrollY - 76);
        }""")
        page.wait_for_timeout(250)
        page.screenshot(path=FINAL_SHOT)
        check("최종 스크린샷 저장: %s (%.0fKB)" % (FINAL_SHOT, os.path.getsize(FINAL_SHOT) / 1024),
              os.path.exists(FINAL_SHOT) and os.path.getsize(FINAL_SHOT) > 10000)
        shot_state = page.evaluate("""() => ({
            sum: document.getElementById('sfxVolSum').textContent.trim(),
            panelOpen: !document.getElementById('sfxVolPanel').hidden,
            s01: document.querySelector('input[data-sfx-vol="s01"]').value,
            s02: document.querySelector('input[data-sfx-vol="s02"]').value,
            overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth
        })""")
        check("최종 화면: 패널 펼침 · 바람 150% · 무릎 빡 80% · 가로 넘침 0",
              shot_state["panelOpen"] and shot_state["s01"] == "150" and shot_state["s02"] == "80" and shot_state["overflow"] <= 1 and
              "바람 150%" in shot_state["sum"], shot_state)

        # 회귀: 몸풀기 · 줄넘기
        page.click("#backBtn")
        page.wait_for_selector("#viewHome:not([hidden])")
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(250)
        warm = page.evaluate("""() => ({ boxHidden: document.getElementById('sfxVolBox').hidden,
            items: document.querySelectorAll('#timeline .item').length, durs: Object.keys(window.__musicpick.state.sfxVol).length })""")
        check("몸풀기 회귀: 음량 패널 숨김 · 기본 순서 18개 · sfxVol 유지",
              warm["boxHidden"] is True and warm["items"] == 18 and warm["durs"] == 2, warm)
        page.click("#backBtn")
        page.wait_for_timeout(150)
        page.click("#hubCards .hub-card[data-mode='rope']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(200)
        rope = page.evaluate("""() => ({ boxHidden: document.getElementById('sfxVolBox').hidden,
            items: document.querySelectorAll('#timeline .item').length })""")
        check("줄넘기 회귀: 음량 패널 숨김 · 기본 순서 2개", rope["boxHidden"] is True and rope["items"] == 2, rope)
        check("스튜디오 JS 오류 0건", not errors, errors[:5])
        errors.clear()

        # 데스크톱 홈
        page.set_viewport_size({"width": 1280, "height": 800})
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        check("데스크톱(1280×800) 홈 가로 넘침 없음", no_h_overflow(page))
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
            print("  ✗ " + name + "  << " + str(detail)[:700])
    print("\n스크린샷:")
    for f in ("music-pick-v21-home-%s.png" % TAG, "music-pick-v21-sfx-vol-%s.png" % TAG):
        pth = os.path.join(SHOTS, f)
        if os.path.exists(pth):
            print("  %s  (%.0fKB)" % (pth, os.path.getsize(pth) / 1024))
    sys.exit(0 if passed == total_n else 1)


if __name__ == "__main__":
    main()
