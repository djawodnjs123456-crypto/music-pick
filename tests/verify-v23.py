#!/usr/bin/env python3
"""🎵 뮤직픽 v23 검증 — '슉 피하기' → '피하기' 효과음 교체 (시안 1 휘익_날렵한바람)

1) (로컬) 단위 테스트(tests/index.html) 전부 통과 + JS 오류 0
2) 버전/캐시: Patch 1.0.23 · ?v=23 · sw.js musicpick-v23
   core.js 라벨: s05 '피하기' / s12 '피하기×2', id(s05·s12) 유지 · '슉 피하기' 문자열 없음
3) 오디오 (HTTP 200 + ffmpeg 실측)
   · step_05.mp3 = 시안 1 원본 그대로 (6,730B · 0.341초 · 44.1kHz stereo 128k · 평균 −15.3 dB · sha256 일치)
   · step_12.mp3 = 같은 소리를 0.95초 뒤에 한 번 더(2연타) · 21,776B · 1.291초 · 평균 −19.4 dB · 피크 <0.99 · 클리핑 0
   · 나머지 step_*.mp3(특히 v21 바람·바람×2)와 poomsae_*.mp3 27개는 v22와 hash 동일 (손대지 않음)
4) 홈(390×844): Patch 1.0.23 배지 · 가로 넘침 0
5) 스텝트레이닝 & 음악품새(390·360):
   · 효과음 버튼 14개에 '피하기'·'피하기×2' 표시, '슉 피하기' 없음
   · 🎙️ 직접 찍기 패드에도 '피하기'·'피하기×2' 표시
   · 타임라인 카드에 '피하기'·'피하기×2' 표시
   · v22 카드 인라인 음량 슬라이더(0~200% step5 기본 100%) 정상 유지 · 겹침·넘침 0
6) 저장된 타임라인 호환: cueId s05·s12 그대로 불러와 새 라벨('피하기'·'피하기×2')로 표시
7) 데스크톱(1280×800) 홈 · 실패한 요청 0 · JS 오류 0

    python3 tests/verify-v23.py            # 로컬(http://127.0.0.1:8859)
    python3 tests/verify-v23.py --live     # 라이브(GitHub Pages)
"""
import base64
import functools
import hashlib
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
PORT = 8859
BASE = "https://djawodnjs123456-crypto.github.io/music-pick" if LIVE else "http://127.0.0.1:%d" % PORT
SHOTS = os.path.join(WS, "downloads")
os.makedirs(SHOTS, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="musicpick-v23-")
TAG = "live" if LIVE else "local"
FINAL_SHOT = os.path.join(SHOTS, "music-pick-v23-dodge-%s.png" % TAG)

TRACK_DUR = 24.0

# 사용자가 고른 시안 1 원본 · 새로 만든 피하기×2 · v22까지의 변경 없는 오디오 hash
SRC_SHA = "1fed8e3766d20d0ac1104bdcdf498ad72a84df6814ee5952df30a81da0bbafad"
STEP05_SHA = SRC_SHA
STEP12_SHA = "b231e2e62b9ded6d55145836f1bb3351d0313a71b27e235ab73c71741107aba7"
UNCHANGED = {
    "step_01.mp3": "012e82094ed1e0bb38c0f217b318ed21440d811f81c7e0cc3eb9cf011831b1b3",
    "step_02.mp3": "3a26f47a0570dedb92ddf795664e7bf1a863cc3b9f6ff847b3ea6ec829d6cca3",
    "step_03.mp3": "3b63ff28c6a9ba121422f9df02d18e916330b82dc96f9dde506b54facd47535e",
    "step_04.mp3": "d7bf78be323e3b83aadfa490ad3cb6581df5404adc490cf45fec341ffeecca49",
    "step_06.mp3": "6e6e0c4134d4c9d53fdc5eaf2f952f590c8ad7feb52ab1f0cf809b2e33c62694",
    "step_07.mp3": "785976be86df4bd94bc0e705a1bb0523025eaf4b1be4a0d66184f2fd77b94f9b",
    "step_08.mp3": "fcdcca54986948f867521e913b814bc7353092aa16af68cc1f767ad87297cadf",
    "step_09.mp3": "96b282dc249bbf0e20206ad9b792c01e9f31c3c80adaebc231e960b85b6ee1aa",
    "step_10.mp3": "281b55f442a4a6534a11c14ea9f537543e44caaa32e7e63b4b5052ab964c8ea5",
    "step_11.mp3": "e36b7b79d4c135d2abcd6860c9770c919a2c832624c9fb9559420072dd746ddc",
    "step_13.mp3": "200a03e34256110fc59b7c25c707803b140ac28d2d781806c217aee2caa34ab4",
    "step_14.mp3": "c8c87f47c130b8acbff68d06b42eb8e766fb91cf475c1410854f93cc80a62feb",
    "poomsae_01.mp3": "bcf27f04b3a75469eb593d41c59af2f0ce142670ea95c6cd25ba3951c7c4a4ab",
    "poomsae_02.mp3": "45abdc0df220a37880fa9f03b18573060c1435dde859f2ae3e5b28f7cbc8ccfa",
    "poomsae_03.mp3": "f244c226c69d0c2fb760f6dd4d0d4bf899688d9522c159d7a7a79e0c3a3fcc27",
    "poomsae_04.mp3": "b46b4d107bbb0d5fe436a5c889f79d00fbbce93f26b30a290eaf59e6e57a78ac",
    "poomsae_05.mp3": "1f4c44e6f48efb14c3746bff0fbbbc4709a44dd7ce5615abec19428819c0a16d",
    "poomsae_06.mp3": "3b3c791da3fef6e7473cfe93a4395c9a9f0389ddcab2de345852d2c63a84d4d7",
    "poomsae_07.mp3": "245da6c6e0020be44d28fbd361c8c5cb9984c58e743a3fd01ea0eacf1d1e7202",
    "poomsae_08.mp3": "285b617a4c2f2b0f96d84739e4cee8f90854d274d1708cd3f2bec87a242a63fb",
    "poomsae_09.mp3": "bbf0b5f23068b99905d922bb6fd0c2636fc42d3a56652dc57ee92875dfe390f0",
    "poomsae_10.mp3": "cf0b495b5fc195753c7e10b873178a1e4e53439f53eb7c7fb612f637500b1933",
    "poomsae_11.mp3": "df31a4cf4b7f2ecc57f52340ecf164a37c075341bb2b4940b61573eea1339e6a",
    "poomsae_12.mp3": "e8a41ca91007d75d649b15f6e564164266e3c536275ab3f8614a7da1823dd534",
    "poomsae_13.mp3": "5f5006f244b8d80090a5e76ef657feb9c7ba7dd0847cf6831b1e0b2f3fbd2395",
    "poomsae_14.mp3": "8c25c595332c001d536db6b28d96b6c695b7e429cfa0d40f2f5c8967996df98f",
    "poomsae_15.mp3": "cbff05c47183c4ee1d65be8afd3e106ed3bac20f3a6da2c7b6bfcae191842d6f",
}

results = []
_T0 = time.time()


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


def audio_stats(path, gap_check=False):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "2", "-ar", "44100", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype="<f4").reshape(-1, 2).astype(np.float64)
    peak = float(np.max(np.abs(a)))
    rms = float(np.sqrt(np.mean(a * a)))
    clipped = int(np.sum(np.abs(a) >= 0.999))
    dur = len(a) / 44100.0
    out = {"dur": round(dur, 3), "peak": round(peak, 4), "peak_db": round(20 * math.log10(max(peak, 1e-9)), 2),
           "rms": round(rms, 5), "mean_db": round(20 * math.log10(max(rms, 1e-9)), 2), "clipped": clipped}
    if gap_check:
        fr = int(0.01 * 44100)
        n = len(a) // fr
        env = [float(np.sqrt(np.mean(a[i * fr:(i + 1) * fr] ** 2))) for i in range(n)]
        active = [i * 0.01 for i in range(n) if env[i] > 0.01]
        runs = []
        for t in active:
            if not runs or t - runs[-1][-1] > 0.05:
                runs.append([t])
            else:
                runs[-1].append(t)
        onsets = [round(r[0], 2) for r in runs]
        out["onsets"] = onsets
        out["gap"] = round(onsets[1] - onsets[0], 2) if len(onsets) >= 2 else None
        out["active_first"] = active[0] if active else None
        out["active_last"] = active[-1] if active else None
    return out


def probe_stream(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_name,sample_rate,channels,bit_rate",
                        "-of", "json", path], capture_output=True, check=True, text=True)
    return json.loads(r.stdout)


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


def card_layout(page):
    return page.evaluate("""() => {
        const cards = [...document.querySelectorAll('#timeline .item')];
        return cards.map((card, idx) => {
            const cr = card.getBoundingClientRect();
            const top = card.querySelector('.item-top');
            const tr = top.getBoundingClientRect();
            const strong = top.querySelector('strong');
            const vol = top.querySelector('.vol-mini');
            const rng = top.querySelector('input[data-item-vol]');
            const pct = top.querySelector('.vol-pct');
            const time = top.querySelector('.time');
            const box = e => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height, cy: (r.top + r.bottom) / 2 }; };
            const sr = box(strong), vr = vol ? box(vol) : null, rr = rng ? box(rng) : null, pr = pct ? box(pct) : null, tir = box(time);
            return {
                idx, cue: card.dataset.cue, name: strong.textContent, cardR: cr.right,
                topH: tr.height, topScroll: top.scrollWidth, topClient: top.clientWidth,
                cardScroll: card.scrollWidth, cardClient: card.clientWidth,
                nameR: sr.r, nameCy: sr.cy, timeL: tir.l, timeR: tir.r, timeCy: tir.cy,
                volL: vr ? vr.l : null, volR: vr ? vr.r : null, volT: vr ? vr.t : null, volB: vr ? vr.b : null, volCy: vr ? vr.cy : null,
                rngW: rr ? rr.w : null, pctW: pr ? pr.w : null,
                pctScroll: pct ? pct.scrollWidth : null, pctClient: pct ? pct.clientWidth : null,
                pctText: pct ? pct.textContent : null, rngVal: rng ? rng.value : null,
                rngAttrs: rng ? { min: rng.min, max: rng.max, step: rng.step, p: rng.style.getPropertyValue('--p'), label: rng.getAttribute('aria-label') } : null,
                changed: vol ? vol.classList.contains('changed') : null,
                volCount: top.querySelectorAll('.vol-mini').length
            };
        });
    }""")


def main():
    httpd = None if LIVE else serve()
    music = make_music(os.path.join(TMP, "v23-test-120bpm-24s.wav"), TRACK_DUR, 120.0)
    print("대상: %s (%s)" % (BASE, TAG), flush=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--disable-dev-shm-usage"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True)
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
            check("v23 피하기 라벨 단위 테스트 포함 (339개 이상)", summary["total"] >= 339, summary["total"])
            check("테스트 페이지 JS 오류 없음", not errors, errors)
            errors.clear()
        else:
            section("1. 라이브 접속 확인")

        # ---------------------------------------------------------- 2. 버전 · 캐시 · 라벨
        section("2. 버전 · 캐시 · 라벨 확인 (%s)" % TAG)
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        html = page.evaluate("async () => await (await fetch('index.html?x=' + Date.now())).text()")
        sw_txt = page.evaluate("async () => await (await fetch('sw.js?x=' + Date.now())).text()")
        app_txt = page.evaluate("async () => await (await fetch('js/app.js?x=' + Date.now())).text()")
        core_txt = page.evaluate("async () => await (await fetch('js/core.js?x=' + Date.now())).text()")
        check("index.html Patch 1.0.23", "Patch 1.0.23" in html)
        check("index.html 스크립트 ?v=23", "js/core.js?v=23" in html and "js/app.js?v=23" in html and "js/vendor/lame.min.js?v=23" in html)
        check("sw.js CACHE = musicpick-v23 (ASSETS ?v=23)",
              "const CACHE = 'musicpick-v23'" in sw_txt and "./js/app.js?v=23" in sw_txt and "./js/core.js?v=23" in sw_txt
              and "./js/vendor/lame.min.js?v=23" in sw_txt)
        check("index.html에 '슉 피하기' 없음", "슉 피하기" not in html)
        check("app.js에 '슉 피하기' 없음 · v22 카드 슬라이더 코드 유지",
              "슉 피하기" not in app_txt and all(k in app_txt for k in ('vol-mini', 'data-item-vol', 'function setItemVol', 'function paintVolMini', 'item.vol')))
        check("core.js 라벨: s05 피하기 / s12 피하기×2 · say · '슉 피하기' 없음",
              "id: 's05', label: '피하기', say: '피하기', file: 'audio/step_05.mp3'" in core_txt and
              "id: 's12', label: '피하기×2', say: '피하기 두 번', file: 'audio/step_12.mp3'" in core_txt and
              "슉 피하기" not in core_txt)

        # ---------------------------------------------------------- 3. 오디오
        section("3. 피하기·피하기×2 오디오 교체 + 나머지 효과음 유지 (HTTP 200 + ffmpeg 실측)")
        aud = {}
        for fn in ("step_05.mp3", "step_08.mp3", "step_12.mp3"):
            r, path = fetch_bytes(page, BASE + "/audio/" + fn)
            st = audio_stats(path, gap_check=(fn == "step_12.mp3"))
            st["status"] = r["status"]
            st["size"] = r["size"]
            st["sha256"] = hashlib.sha256(open(path, "rb").read()).hexdigest()
            pr = probe_stream(path)
            st["streams"] = pr.get("streams")
            aud[fn] = st
            print("    %s: HTTP %s · %d bytes · sha %s · dur %.3fs · 평균 %.1f dB · 최대 %.1f dB · 클리핑 %d건" %
                  (fn, r["status"], r["size"], st["sha256"][:12], st["dur"], st["mean_db"], st["peak_db"], st["clipped"]), flush=True)
        a5, a8, a12 = aud["step_05.mp3"], aud["step_08.mp3"], aud["step_12.mp3"]
        s5 = a5["streams"][0] if a5["streams"] else {}
        s12 = a12["streams"][0] if a12["streams"] else {}
        check("step_05.mp3(피하기): HTTP 200 · 6,730B · 시안 1 원본과 sha256 일치",
              a5["status"] == 200 and a5["size"] == 6730 and a5["sha256"] == STEP05_SHA, a5)
        check("step_05.mp3 형식: 44.1kHz · stereo · 128k MP3 · 0.341초 · 평균 -15.3 dB",
              s5.get("codec_name") == "mp3" and s5.get("sample_rate") == "44100" and s5.get("channels") == 2
              and str(s5.get("bit_rate")) == "128000" and abs(a5["dur"] - 0.341) < 0.01
              and -16.0 <= a5["mean_db"] <= -14.5, (s5, a5))
        check("step_12.mp3(피하기×2): HTTP 200 · 21,776B · 새 2연타 sha256 · 0.95초 간격 2회 (onsets %s · gap %s)" %
              (a12.get("onsets"), a12.get("gap")),
              a12["status"] == 200 and a12["size"] == 21776 and a12["sha256"] == STEP12_SHA
              and a12.get("onsets") and len(a12["onsets"]) == 2 and abs(a12["gap"] - 0.95) <= 0.02, a12)
        check("step_12.mp3 형식: 44.1kHz · stereo · 128k · 1.291초 · 평균 -19.4 dB · 피크 %.3f < 0.99" % a12["peak"],
              s12.get("codec_name") == "mp3" and s12.get("sample_rate") == "44100" and s12.get("channels") == 2
              and str(s12.get("bit_rate")) == "128000" and abs(a12["dur"] - 1.291) < 0.01
              and -20.2 <= a12["mean_db"] <= -18.5 and a12["peak"] < 0.99, (s12, a12))
        check("step_12.mp3 클리핑 0건 (|x|≥0.999: %d)" % a12["clipped"], a12["clipped"] == 0, a12)
        check("step_08.mp3(바람×2, v21 증폭) 그대로: 21,776B · sha256 일치 · 평균 -12.5 dB",
              a8["status"] == 200 and a8["size"] == 21776 and a8["sha256"] == UNCHANGED["step_08.mp3"]
              and -13.3 <= a8["mean_db"] <= -11.8, a8)

        # 나머지 27개 효과음 hash 그대로 (손대지 않음)
        changed = []
        for fn, want in UNCHANGED.items():
            r, path = fetch_bytes(page, BASE + "/audio/" + fn)
            got = hashlib.sha256(open(path, "rb").read()).hexdigest()
            if r["status"] != 200 or got != want:
                changed.append((fn, r["status"], got[:12]))
        check("나머지 효과음 27개(step 12개 + poomsae 15개) 모두 v22와 hash 동일 — 바람(step_01)·바람×2(step_08) 포함",
              not changed, changed[:5])
        r1, p1 = fetch_bytes(page, BASE + "/audio/step_01.mp3")
        a1 = audio_stats(p1)
        check("step_01.mp3(바람, v21 증폭) 그대로: 평균 %.1f dB · 클리핑 %d건" % (a1["mean_db"], a1["clipped"]),
              -10.8 <= a1["mean_db"] <= -9.5 and a1["clipped"] == 0, a1)

        # ---------------------------------------------------------- 4. 홈
        section("4. 모바일 홈 (390×844)")
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(350)
        check("홈 가로 넘침 없음", no_h_overflow(page))
        patch = page.inner_text("#patchRefresh")
        check("패치 배지 Patch 1.0.23", "Patch 1.0.23" in patch, patch)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v23-home-%s.png" % TAG), full_page=True)

        # ---------------------------------------------------------- 5. 스텝 모드 UI
        section("5. 스텝트레이닝 & 음악품새 — 버튼 · 찍기 패드 · 타임라인 카드에 '피하기'")
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(300)
        upload_and_wait(page, music)
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(150)
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(150)

        stepc = page.eval_on_selector_all("#cuePalette .chip", "els => els.map(e => [e.dataset.cue, e.querySelector('span').textContent.trim()])")
        check("스텝트레이닝 효과음 버튼 14개 (유지)", len(stepc) == 14, len(stepc))
        check("버튼 이름: … [s05] 피하기 · [s12] 피하기×2 … · '슉 피하기' 없음",
              stepc == [["s01", "바람"], ["s08", "바람×2"], ["s02", "무릎 빡"], ["s09", "무릎×2"],
                        ["s03", "발차기"], ["s10", "발차기×2"], ["s04", "손날"], ["s11", "손날×2"],
                        ["s05", "피하기"], ["s12", "피하기×2"], ["s06", "주먹"], ["s13", "주먹×2"],
                        ["s07", "킥"], ["s14", "킥×2"]], stepc)

        # 효과음 버튼으로 담기
        page.click("#cuePalette .chip[data-cue='s05']")
        page.click("#cuePalette .chip[data-cue='s12']")
        page.wait_for_function("() => window.__musicpick.state.durations.s05 > 0 && window.__musicpick.state.durations.s12 > 0", timeout=40000)
        page.wait_for_timeout(200)

        # 🎙️ 직접 찍기 패드
        page.click("#tapOpen")
        page.wait_for_function("() => !document.getElementById('tapPanel').hidden && document.querySelectorAll('#tapPads .tap-pad').length > 0", timeout=15000)
        page.wait_for_timeout(200)
        pads = page.eval_on_selector_all("#tapPads .tap-pad", "els => els.map(e => [e.dataset.tapCue, e.textContent.trim(), e.className])")
        check("직접 찍기 패드 14개: s05 '피하기' · s12 '피하기×2'(x2) · '슉 피하기' 없음",
              len(pads) == 14 and ["s05", "피하기", "tap-pad"] in pads and
              any(p[0] == "s12" and p[1] == "피하기×2" and "x2" in p[2] for p in pads) and
              not any("슉" in p[1] for p in pads), pads)
        page.locator("#tapPads .tap-pad[data-tap-cue='s05']").dispatch_event("pointerdown")
        page.wait_for_timeout(120)
        page.locator("#tapPads .tap-pad[data-tap-cue='s12']").dispatch_event("pointerdown")
        page.wait_for_timeout(200)
        feed = page.inner_text("#tapFeed")
        check("찍기 피드백: '📍 피하기' · '📍 피하기×2' 표시", "피하기" in feed and "피하기×2" in feed and "슉" not in feed, feed)
        page.click("#tapDone")
        page.wait_for_timeout(200)

        cards = page.evaluate("""() => [...document.querySelectorAll('#timeline .item')].map(li => ({
            cue: li.dataset.cue, name: li.querySelector('strong').textContent,
            vol: !!li.querySelector('input[data-item-vol]'), pct: li.querySelector('.vol-pct') ? li.querySelector('.vol-pct').textContent : null
        }))""")
        check("타임라인 카드 4장: 버튼 2장 + 찍기 2장 모두 '피하기'·'피하기×2' 표시",
              len(cards) == 4 and [c["name"] for c in cards] == ["피하기", "피하기×2", "피하기", "피하기×2"]
              and [c["cue"] for c in cards] == ["s05", "s12", "s05", "s12"], cards)
        body_text = page.inner_text("body")
        check("화면 어디에도 '슉 피하기' 없음", "슉 피하기" not in body_text)
        check("v22 카드 인라인 음량 슬라이더 유지: 카드 4장 모두 슬라이더 · 기본 100%",
              all(c["vol"] and c["pct"] == "100%" for c in cards), cards)

        for vw, vh in ((390, 844), (360, 780)):
            page.set_viewport_size({"width": vw, "height": vh})
            page.wait_for_timeout(300)
            lay = card_layout(page)
            overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
            bad_attr = [c for c in lay if c["rngAttrs"]["min"] != "0" or c["rngAttrs"]["max"] != "200" or c["rngAttrs"]["step"] != "5"
                        or c["rngVal"] != "100" or c["pctText"] != "100%" or c["rngAttrs"]["p"] != "50%"
                        or "음량" not in (c["rngAttrs"]["label"] or "")]
            bad_order = [c for c in lay if c["volCount"] != 1]
            bad_overlap = []
            for c in lay:
                if not (c["nameR"] <= c["volL"] + 0.6 and c["volR"] <= c["timeL"] + 0.6 and c["timeR"] <= c["cardR"] - 6):
                    bad_overlap.append((c["idx"], c["nameR"], c["volL"], c["volR"], c["timeL"], c["timeR"], c["cardR"]))
            bad_line = []
            for c in lay:
                cys = [c["nameCy"], c["volCy"], c["timeCy"]]
                if max(cys) - min(cys) > 6 or c["topH"] > 30:
                    bad_line.append((c["idx"], cys, c["topH"]))
            bad_overflow = [c for c in lay if c["topScroll"] > c["topClient"] + 1 or c["cardScroll"] > c["cardClient"] + 1 or c["pctScroll"] > c["pctClient"] + 1]
            check("%dpx: 카드 4장 슬라이더 0~200 step5 기본 100%% · 이름↔슬라이더↔시각 겹침 0 · 한 줄 · 넘침 0" % vw,
                  overflow <= 1 and not bad_attr and not bad_order and not bad_overlap and not bad_line and not bad_overflow,
                  (overflow, bad_attr[:1], bad_overlap[:1], bad_line[:1], bad_overflow[:1]))
            check("%dpx: 슬라이더 최소 폭 %dpx" % (vw, min(c["rngW"] for c in lay)),
                  min(c["rngW"] for c in lay) >= 36, [c["rngW"] for c in lay])
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)

        # ---------------------------------------------------------- 6. 저장된 타임라인 호환
        section("6. 저장된 타임라인 호환 — cueId s05·s12 그대로 불러오기")
        page.evaluate("""() => {
            const data = {
                fmt: 'mp3', kbps: 192,
                modes: {
                    step: { bpm: 120, start: 0, items: [{ cueId: 's05', beats: 8 }, { cueId: 's12', beats: 8 }] }
                }
            };
            localStorage.setItem('musicpick:v1', JSON.stringify(data));
        }""")
        page.reload()
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(400)
        compat = page.evaluate("""() => {
            const M = window.__musicpick;
            return { cues: M.state.items.map(x => x.cueId),
                     names: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent),
                     body: document.body.innerText };
        }""")
        check("저장 타임라인(s05·s12) 그대로 복원 · 새 라벨 '피하기'·'피하기×2' 표시 · '슉 피하기' 없음",
              compat["cues"] == ["s05", "s12"] and compat["names"] == ["피하기", "피하기×2"] and "슉 피하기" not in compat["body"], compat["names"])
        check("복원된 카드에도 v22 음량 슬라이더 2개 · 100%",
              page.evaluate("() => [...document.querySelectorAll('#timeline .vol-pct')].map(e => e.textContent)") == ["100%", "100%"])

        # ---------------------------------------------------------- 7. 최종 스크린샷 · 데스크톱
        section("7. 최종 스크린샷 — 스텝트레이닝 '피하기' 버튼·카드 (390×844)")
        page.evaluate("""() => {
            const head = document.querySelector('.tl-head') || document.querySelector('#timeline');
            window.scrollTo(0, head.getBoundingClientRect().top + window.scrollY - 74);
        }""")
        page.wait_for_timeout(300)
        page.screenshot(path=FINAL_SHOT)
        check("최종 스크린샷 저장: %s (%.0fKB)" % (FINAL_SHOT, os.path.getsize(FINAL_SHOT) / 1024),
              os.path.exists(FINAL_SHOT) and os.path.getsize(FINAL_SHOT) > 10000)
        shot_state = page.evaluate("""() => ({
            names: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent),
            overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
            inView: document.querySelector('#timeline .item').getBoundingClientRect().top >= 0 &&
                    document.querySelector('#timeline .item').getBoundingClientRect().bottom <= window.innerHeight
        })""")
        check("최종 화면: 타임라인 카드 '피하기'·'피하기×2' 보임 · 넘침 0",
              shot_state["names"] == ["피하기", "피하기×2"] and shot_state["overflow"] <= 1 and shot_state["inView"], shot_state)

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
    for f in ("music-pick-v23-home-%s.png" % TAG, "music-pick-v23-dodge-%s.png" % TAG):
        pth = os.path.join(SHOTS, f)
        if os.path.exists(pth):
            print("  %s  (%.0fKB)" % (pth, os.path.getsize(pth) / 1024))
    sys.exit(0 if passed == total_n else 1)


if __name__ == "__main__":
    main()
