#!/usr/bin/env python3
"""🎵 뮤직픽 v24 검증 — '겨루기스텝 시작' 바로 쓰는 구령 버튼 + 발바꾸기·발바꾸기×2 효과음

1) (로컬) 단위 테스트(tests/index.html) 전부 통과 + JS 오류 0
2) 버전/캐시: Patch 1.0.24 · ?v=24 · sw.js musicpick-v24
   sw.js BG_AUDIO에 ./audio/start_gyeorugi.wav · ./audio/step_15.mp3 · ./audio/step_16.mp3 포함
   core.js: st_gyeorugi '겨루기스텝 시작' · say '음악 겨루기스텝을 시작하겠습니다' ·
   file audio/start_gyeorugi.wav · group quick · kind start · pin true
   core.js: s15 발바꾸기 · s16 발바꾸기×2(double) · audio/step_15.mp3 · audio/step_16.mp3
   기존 r_step_start('스텝 시작', start_step.wav) 유지
3) 오디오 (HTTP 200 + ffmpeg/wave 실측)
   · start_gyeorugi.wav: 22050Hz 모노 16bit WAV · 2.049초 · 90,418B · onset 0ms ·
     피크 -0.5 dBFS · 평균 -11.9 dB (start_step.wav와 같은 1번 목소리 파이프라인)
   · step_15.mp3(발바꾸기): 시안 2 '날렵한휙' 원본 복사 · 5,476B · 0.276초 · 44.1kHz stereo 128k · 평균 -9.7 dB
   · step_16.mp3(발바꾸기×2): 0.95초 뒤 2연타 합성 · 20,523B · 1.226초 · 평균 -14.5 dB · 피크 -1.4 dB · 클리핑 0
   · start_step.wav(v13) · start_warmup.wav · start_rope.wav · step_05/step_12 그대로 (sha256 일치)
4) 홈(390×844): Patch 1.0.24 배지 · 가로 넘침 0
5) 스텝트레이닝 & 음악품새 (390×844 · 360×780):
   · 탭 위 '바로 쓰는 구령' 줄에 2개: 📣 구령 (3, 2, 1 GO!) → 📣 겨루기스텝 시작
   · 두 탭(음악품새·스텝트레이닝) 모두 같은 2개 · 넘침·잘림·겹침 0
   · 스텝트레이닝 버튼 16개(발바꾸기 s15 · 발바꾸기×2 s16 포함) · 직접 찍기 패드 16개에도 표시
   · 겨루기스텝 시작·발바꾸기·발바꾸기×2 클릭 → 타임라인 카드 4장 추가 · 기본 박자 · durations
   · v22 카드 인라인 음량 슬라이더(0~200% step5 기본 100%) 유지
   · v23 피하기·피하기×2 효과음 그대로 · '슉 피하기' 없음
6) 미리 듣기(playMix): 겨루기스텝 시작 카드 ▶ → lastGraph.cues에 st_gyeorugi 포함 · 재생 중 · 정지
7) 저장된 타임라인 호환: cueId st_gyeorugi·s15·s16·st_count 그대로 불러오기
8) 최종 스크린샷 downloads/music-pick-v24-gyeorugi-<local|live>.png (+cards·tap) · 데스크톱(1280×800) · 실패 요청 0 · JS 오류 0

    python3 tests/verify-v24.py            # 로컬(http://127.0.0.1:8860)
    python3 tests/verify-v24.py --live     # 라이브(GitHub Pages)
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
PORT = 8860
BASE = "https://djawodnjs123456-crypto.github.io/music-pick" if LIVE else "http://127.0.0.1:%d" % PORT
SHOTS = os.path.join(WS, "downloads")
os.makedirs(SHOTS, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="musicpick-v24-")
TAG = "live" if LIVE else "local"
FINAL_SHOT = os.path.join(SHOTS, "music-pick-v24-gyeorugi-%s.png" % TAG)
CARD_SHOT = os.path.join(SHOTS, "music-pick-v24-gyeorugi-%s-cards.png" % TAG)
TAP_SHOT = os.path.join(SHOTS, "music-pick-v24-gyeorugi-%s-tap.png" % TAG)
HOME_SHOT = os.path.join(SHOTS, "music-pick-v24-home-%s.png" % TAG)

TRACK_DUR = 24.0

GYEORUGI_SHA = "be2082609a63864060770105b1570feb9351b2c5ce91b17e0069b913efe6bbb7"
GYEORUGI_SIZE = 90418
GYEORUGI_SEC = 2.049
# v24 발바꾸기(시안 2 날렵한휙 원본 복사) · 발바꾸기×2(0.95초 2연타 합성)
STEP15_SHA = "70cb35dd633baa07d30d75e186785527e4cbed5cf76191a80e343abeb3efc81c"
STEP15_SIZE = 5476
STEP15_SEC = 0.276
STEP16_SHA = "66a02247dcc17d621edc8b89bdb0a6b448430e2ed82168cf0ae48392826cfd76"
STEP16_SIZE = 20523
STEP16_SEC = 1.226
UNCHANGED_WAV = {
    "start_step.wav": "f245c566801daaa5c62430716fd38b62dff5ac6ad113cfb89429b24046c631d8",
    "start_warmup.wav": "d452948fa8590df7390e2b2db5868db6a90969c7669b7c192cb687be02b2f396",
    "start_rope.wav": "f73adc4e11c7de2c917fe6b1ffaf69ed2138643ef05c6d03323a7e8492d58868",
}
UNCHANGED_MP3 = {
    "step_05.mp3": "1fed8e3766d20d0ac1104bdcdf498ad72a84df6814ee5952df30a81da0bbafad",
    "step_12.mp3": "b231e2e62b9ded6d55145836f1bb3351d0313a71b27e235ab73c71741107aba7",
    "count_1234.wav": None,  # 해시는 아래에서 존재만 확인하고 값은 로컬 파일에서 가져옴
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


def audio_stats(path, native=False, gap_check=False):
    import numpy as np
    if native:
        # 모노 WAV는 그대로(22050Hz mono) 재서 잰다 — ffmpeg -ac 2 업믹스는 채널당 -3dB 팬 법이 붙는다
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", "22050", "-"],
                             capture_output=True, check=True).stdout
        a = np.frombuffer(raw, dtype="<f4").astype(np.float64)
        peak = float(np.max(np.abs(a)))
        rms = float(np.sqrt(np.mean(a * a)))
        clipped = int(np.sum(np.abs(a) >= 0.999))
        return {"dur": round(len(a) / 22050.0, 3), "peak": round(peak, 4),
                "peak_db": round(20 * math.log10(max(peak, 1e-9)), 2),
                "mean_db": round(20 * math.log10(max(rms, 1e-9)), 2),
                "clipped": clipped}
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "2", "-ar", "44100", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype="<f4").reshape(-1, 2).astype(np.float64)
    peak = float(np.max(np.abs(a)))
    rms = float(np.sqrt(np.mean(a * a)))
    clipped = int(np.sum(np.abs(a) >= 0.999))
    dur = len(a) / 44100.0
    out = {"dur": round(dur, 3), "peak": round(peak, 4),
           "peak_db": round(20 * math.log10(max(peak, 1e-9)), 2),
           "mean_db": round(20 * math.log10(max(rms, 1e-9)), 2),
           "clipped": clipped}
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
    return out


def wav_meta(path):
    with wave.open(path, "rb") as w:
        p = w.getparams()
        n = w.getnframes()
        raw = w.readframes(n)
    s = struct.unpack("<%dh" % n, raw)
    peak = max(max(s), -min(s))
    onset = next((i for i, v in enumerate(s[:4096]) if abs(v) > 300), None)
    return {"ch": p.nchannels, "sw": p.sampwidth, "sr": p.framerate, "frames": n,
            "sec": round(n / float(p.framerate), 3), "peak_dbfs": round(20 * math.log10(max(peak, 1) / 32768.0), 2),
            "onset_ms": None if onset is None else round(onset / p.framerate * 1000.0, 1)}


def probe_stream(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration,size:stream=codec_name,sample_rate,channels,bit_rate",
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


def audio_ok(lay, vw):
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
    # 칩끼리 겹침 없음
    for i in range(len(chips)):
        for j in range(i + 1, len(chips)):
            a, b = chips[i], chips[j]
            if not (a["r"] <= b["l"] + 0.6 or b["r"] <= a["l"] + 0.6 or a["b"] <= b["t"] + 0.6 or b["b"] <= a["t"] + 0.6):
                probs.append(("chip-overlap", a["id"], b["id"]))
    # 라벨과 칩 겹침 없음
    for c in chips:
        if not (c["r"] <= lay["labelL"] + 0.6 or lay["labelR"] <= c["l"] + 0.6 or c["b"] <= lay["labelT"] + 0.6 or lay["labelB"] <= c["t"] + 0.6):
            probs.append(("label-overlap", c["id"]))
    return probs


def main():
    httpd = None if LIVE else serve()
    music = make_music(os.path.join(TMP, "v24-test-120bpm-24s.wav"), TRACK_DUR, 120.0)
    count_sha = hashlib.sha256(open(os.path.join(ROOT, "audio", "count_1234.wav"), "rb").read()).hexdigest()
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
            check("v24 겨루기스텝 시작·발바꾸기 단위 테스트 포함 (356개 이상)", summary["total"] >= 356, summary["total"])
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
        check("index.html Patch 1.0.24", "Patch 1.0.24" in html)
        check("index.html 스크립트 ?v=24", "js/core.js?v=24" in html and "js/app.js?v=24" in html and "js/vendor/lame.min.js?v=24" in html)
        check("sw.js CACHE = musicpick-v24 (ASSETS ?v=24)",
              "const CACHE = 'musicpick-v24'" in sw_txt and "./js/app.js?v=24" in sw_txt and "./js/core.js?v=24" in sw_txt
              and "./js/vendor/lame.min.js?v=24" in sw_txt)
        check("sw.js BG_AUDIO 프리캐시에 ./audio/start_gyeorugi.wav · ./audio/step_15.mp3 · ./audio/step_16.mp3 포함",
              "'./audio/start_gyeorugi.wav'" in sw_txt and "'./audio/step_15.mp3'" in sw_txt
              and "'./audio/step_16.mp3'" in sw_txt)
        check("core.js: st_gyeorugi 정의 (label·say·file·group quick·kind start·pin)",
              "'st_gyeorugi'" in core_txt and "label: '겨루기스텝 시작'" in core_txt
              and "say: '음악 겨루기스텝을 시작하겠습니다'" in core_txt
              and "file: 'audio/start_gyeorugi.wav'" in core_txt
              and "group: 'quick', kind: 'start', pin: true" in core_txt)
        check("core.js: s15 발바꾸기 / s16 발바꾸기×2 정의 (say·file·double)",
              "id: 's15', label: '발바꾸기', say: '발바꾸기', file: 'audio/step_15.mp3', group: 'step'" in core_txt
              and "id: 's16', label: '발바꾸기×2', say: '발바꾸기 두 번', file: 'audio/step_16.mp3', group: 'step', double: true" in core_txt)
        check("core.js: 기존 r_step_start('스텝 시작'·start_step.wav) 유지",
              "id: 'r_step_start', label: '스텝 시작', say: '스텝 트레이닝을 시작하겠습니다', file: 'audio/start_step.wav'" in core_txt)
        check("core.js: 스텝 모드 cues = [3,2,1 GO!, 겨루기스텝 시작] + 효과음 31개(스텝 16 + 음악품새 15)",
              "[STEP_COUNT_CUE, STEP_GYEORUGI_CUE].concat(POOMSAE_CUES, STEP_CUES)" in core_txt)
        check("app.js 카드 슬라이더(v22) 코드 유지 · 피하기(v23) 라벨 유지",
              all(k in app_txt for k in ("vol-mini", "data-item-vol", "function setItemVol", "function paintVolMini", "item.vol")))

        # ---------------------------------------------------------- 3. 오디오
        section("3. 겨루기스텝 시작 음원 + 기존 구령 음원 유지 (HTTP 200 + wave/ffmpeg 실측)")
        r, path = fetch_bytes(page, BASE + "/audio/start_gyeorugi.wav")
        st = audio_stats(path, native=True)
        meta = wav_meta(path)
        pr = probe_stream(path)
        stream = pr.get("streams", [{}])[0]
        sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
        print("    start_gyeorugi.wav: HTTP %s · %d bytes · sha %s · %.3fs · %s %sHz %sch · peak %.2f dBFS · 평균 %.1f dB · onset %sms" %
              (r["status"], r["size"], sha[:12], meta["sec"], stream.get("codec_name"), stream.get("sample_rate"),
               stream.get("channels"), meta["peak_dbfs"], st["mean_db"], meta["onset_ms"]), flush=True)
        check("start_gyeorugi.wav HTTP 200 · 90,418B · sha256 일치",
              r["status"] == 200 and r["size"] == GYEORUGI_SIZE and sha == GYEORUGI_SHA, (r["status"], r["size"], sha))
        check("형식: 22050Hz · 모노 · 16bit WAV (start_step.wav와 동일)",
              stream.get("codec_name") == "pcm_s16le" and stream.get("sample_rate") == "22050"
              and stream.get("channels") == 1 and meta["sw"] == 2, (stream, meta))
        check("길이 %.3f초 (2.05초 ±0.02) · 앞 무음 0ms (onset %sms)" % (meta["sec"], meta["onset_ms"]),
              abs(meta["sec"] - GYEORUGI_SEC) <= 0.02 and meta["onset_ms"] is not None and meta["onset_ms"] <= 20, meta)
        check("음량: 피크 %.2f dBFS(-0.5) · 평균 %.1f dB (-12.5~-11.0, start_step -11.9와 같은 톤) · 클리핑 %d건" %
              (meta["peak_dbfs"], st["mean_db"], st["clipped"]),
              abs(meta["peak_dbfs"] + 0.5) <= 0.05 and -12.5 <= st["mean_db"] <= -11.0 and st["clipped"] == 0, (meta, st))

        r2, path2 = fetch_bytes(page, BASE + "/audio/start_step.wav")
        m2 = wav_meta(path2)
        sha2 = hashlib.sha256(open(path2, "rb").read()).hexdigest()
        r3, path3 = fetch_bytes(page, BASE + "/audio/count_1234.wav")
        sha3 = hashlib.sha256(open(path3, "rb").read()).hexdigest()
        check("기존 start_step.wav 그대로: 81,374B · 1.844초 · sha256 일치",
              r2["status"] == 200 and r2["size"] == 81374 and sha2 == UNCHANGED_WAV["start_step.wav"]
              and abs(m2["sec"] - 1.844) <= 0.01, (r2["status"], r2["size"], sha2[:12], m2))
        check("count_1234.wav(3, 2, 1 GO!) 그대로: HTTP 200 · sha256 일치",
              r3["status"] == 200 and sha3 == count_sha, (r3["status"], sha3[:12]))
        changed = []
        for fn, want in (("start_warmup.wav", UNCHANGED_WAV["start_warmup.wav"]), ("start_rope.wav", UNCHANGED_WAV["start_rope.wav"])):
            rr, pp = fetch_bytes(page, BASE + "/audio/" + fn)
            gg = hashlib.sha256(open(pp, "rb").read()).hexdigest()
            if rr["status"] != 200 or gg != want:
                changed.append((fn, rr["status"], gg[:12]))
        check("start_warmup.wav · start_rope.wav 그대로 (sha256 일치)", not changed, changed)
        changed = []
        for fn, want in (("step_05.mp3", UNCHANGED_MP3["step_05.mp3"]), ("step_12.mp3", UNCHANGED_MP3["step_12.mp3"])):
            rr, pp = fetch_bytes(page, BASE + "/audio/" + fn)
            gg = hashlib.sha256(open(pp, "rb").read()).hexdigest()
            if rr["status"] != 200 or gg != want:
                changed.append((fn, rr["status"], gg[:12]))
        check("v23 피하기(step_05.mp3) · 피하기×2(step_12.mp3) 그대로 (sha256 일치)", not changed, changed)

        # v24 발바꾸기 · 발바꾸기×2
        r15, p15 = fetch_bytes(page, BASE + "/audio/step_15.mp3")
        a15 = audio_stats(p15)
        s15 = (probe_stream(p15).get("streams") or [{}])[0]
        sha15 = hashlib.sha256(open(p15, "rb").read()).hexdigest()
        r16, p16 = fetch_bytes(page, BASE + "/audio/step_16.mp3")
        a16 = audio_stats(p16, gap_check=True)
        s16 = (probe_stream(p16).get("streams") or [{}])[0]
        sha16 = hashlib.sha256(open(p16, "rb").read()).hexdigest()
        print("    step_15.mp3: HTTP %s · %d bytes · sha %s · %.3fs · %s %sHz %sch %sbps · 평균 %.1f dB · 피크 %.2f dB · 클리핑 %d" %
              (r15["status"], r15["size"], sha15[:12], a15["dur"], s15.get("codec_name"), s15.get("sample_rate"),
               s15.get("channels"), s15.get("bit_rate"), a15["mean_db"], a15["peak_db"], a15["clipped"]), flush=True)
        print("    step_16.mp3: HTTP %s · %d bytes · sha %s · %.3fs · %s %sHz %sch %sbps · 평균 %.1f dB · 피크 %.2f dB · 클리핑 %d · onsets %s · gap %s" %
              (r16["status"], r16["size"], sha16[:12], a16["dur"], s16.get("codec_name"), s16.get("sample_rate"),
               s16.get("channels"), s16.get("bit_rate"), a16["mean_db"], a16["peak_db"], a16["clipped"],
               a16.get("onsets"), a16.get("gap")), flush=True)
        check("step_15.mp3(발바꾸기): HTTP 200 · 5,476B · 시안 2 원본 그대로 (sha256 일치) · 44.1kHz stereo 128k",
              r15["status"] == 200 and r15["size"] == STEP15_SIZE and sha15 == STEP15_SHA
              and s15.get("codec_name") == "mp3" and s15.get("sample_rate") == "44100" and s15.get("channels") == 2
              and str(s15.get("bit_rate")) == "128000" and abs(a15["dur"] - STEP15_SEC) <= 0.01, (r15, sha15, s15, a15))
        check("step_15.mp3 음량: 평균 %.1f dB(-9.7 ±0.6) · 피크 %.3f" % (a15["mean_db"], a15["peak"]),
              -10.4 <= a15["mean_db"] <= -9.0 and a15["peak"] <= 1.02, a15)
        check("step_16.mp3(발바꾸기×2): HTTP 200 · 20,523B · 새 2연타 sha256 · 1.226초 · 44.1kHz stereo 128k",
              r16["status"] == 200 and r16["size"] == STEP16_SIZE and sha16 == STEP16_SHA
              and s16.get("codec_name") == "mp3" and s16.get("sample_rate") == "44100" and s16.get("channels") == 2
              and str(s16.get("bit_rate")) == "128000" and abs(a16["dur"] - STEP16_SEC) <= 0.01, (r16, sha16, s16, a16))
        check("step_16.mp3: 0.95초 간격 2연타 (onsets %s · gap %s) · 클리핑 0건 · 피크 %.3f < 0.99 · 평균 %.1f dB" %
              (a16.get("onsets"), a16.get("gap"), a16["peak"], a16["mean_db"]),
              a16.get("onsets") and len(a16["onsets"]) == 2 and abs(a16["gap"] - 0.95) <= 0.02
              and a16["clipped"] == 0 and a16["peak"] < 0.99 and -15.2 <= a16["mean_db"] <= -13.8, a16)

        # ---------------------------------------------------------- 4. 홈
        section("4. 모바일 홈 (390×844)")
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(350)
        check("홈 가로 넘침 없음", no_h_overflow(page))
        patch = page.inner_text("#patchRefresh")
        check("패치 배지 Patch 1.0.24", "Patch 1.0.24" in patch, patch)
        page.screenshot(path=HOME_SHOT, full_page=True)

        # ---------------------------------------------------------- 5. 스텝 모드 UI
        section("5. 스텝트레이닝 & 음악품새 — 탭 위 '바로 쓰는 구령' 2개 + 클릭 → 타임라인")
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(300)
        upload_and_wait(page, music)
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(150)

        # 음악품새 탭(기본)에서 바로 쓰는 구령 2개
        q1 = quick_layout(page)
        check("음악품새 탭: 바로 쓰는 구령 2개 (st_count → st_gyeorugi 순서)",
              [c["id"] for c in q1["chips"]] == ["st_count", "st_gyeorugi"], q1["chips"])
        check("칩 문구: '📣 구령 (3, 2, 1 GO!)' · '📣 겨루기스텝 시작'",
              [c["text"] for c in q1["chips"]] == ["📣 구령 (3, 2, 1 GO!)", "📣 겨루기스텝 시작"], [c["text"] for c in q1["chips"]])
        check("겨루기스텝 칩 title = '음악 겨루기스텝을 시작하겠습니다' · kind-start 스타일",
              q1["chips"][1]["title"] == "음악 겨루기스텝을 시작하겠습니다" and "kind-start" in q1["chips"][1]["cls"],
              (q1["chips"][1]["title"], q1["chips"][1]["cls"]))
        probs = audio_ok(q1, 390)
        check("390px: 바로 쓰는 구령 줄 넘침·잘림·겹침 0", not probs, probs)

        # 스텝트레이닝 탭으로 전환해도 같은 2개
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(200)
        q2 = quick_layout(page)
        check("스텝트레이닝 탭: 바로 쓰는 구령 2개 그대로 (st_count → st_gyeorugi)",
              [c["id"] for c in q2["chips"]] == ["st_count", "st_gyeorugi"], [c["id"] for c in q2["chips"]])
        probs2 = audio_ok(q2, 390)
        check("390px(스텝트레이닝 탭): 바로 쓰는 구령 줄 넘침·잘림·겹침 0", not probs2, probs2)

        # v23 피하기·피하기×2 그대로 + v24 발바꾸기·발바꾸기×2 추가
        stepc = page.eval_on_selector_all("#cuePalette .chip", "els => els.map(e => [e.dataset.cue, e.querySelector('span').textContent.trim()])")
        check("스텝트레이닝 효과음 버튼 16개 · 피하기(s05)·피하기×2(s12) 그대로 · 발바꾸기(s15)·발바꾸기×2(s16) 추가",
              stepc == [["s01", "바람"], ["s08", "바람×2"], ["s02", "무릎 빡"], ["s09", "무릎×2"],
                        ["s03", "발차기"], ["s10", "발차기×2"], ["s04", "손날"], ["s11", "손날×2"],
                        ["s05", "피하기"], ["s12", "피하기×2"], ["s06", "주먹"], ["s13", "주먹×2"],
                        ["s07", "킥"], ["s14", "킥×2"], ["s15", "발바꾸기"], ["s16", "발바꾸기×2"]], stepc)
        check("화면에 '슉 피하기' 없음", "슉 피하기" not in page.inner_text("body"))

        # 3, 2, 1 GO! 클릭 → 타임라인
        page.click("#quickCues .chip[data-cue='st_count']")
        page.wait_for_function("() => window.__musicpick.state.durations.st_count > 0", timeout=40000)
        page.wait_for_timeout(200)

        # 겨루기스텝 시작 클릭 → 타임라인
        page.click("#quickCues .chip[data-cue='st_gyeorugi']")
        page.wait_for_function("() => window.__musicpick.state.durations.st_gyeorugi > 0", timeout=40000)
        page.wait_for_timeout(250)

        tl = page.evaluate("""() => {
            const M = window.__musicpick, s = M.state, t = s.timeline;
            return {
                items: s.items.map(x => ({ cueId: x.cueId, beats: x.beats, atSec: x.atSec })),
                tlItems: t.items.map(x => ({ cueId: x.cueId, start: x.start, voiceEnd: x.voiceEnd, beats: x.beats })),
                dur: { count: s.durations.st_count, gy: s.durations.st_gyeorugi },
                start: s.start, bpm: s.bpm,
                names: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent),
                cards: [...document.querySelectorAll('#timeline .item')].map(li => ({
                    cue: li.dataset.cue, name: li.querySelector('strong').textContent,
                    vol: !!li.querySelector('input[data-item-vol]'),
                    rng: li.querySelector('input[data-item-vol]') ? {
                        min: li.querySelector('input[data-item-vol]').min,
                        max: li.querySelector('input[data-item-vol]').max,
                        step: li.querySelector('input[data-item-vol]').step,
                        val: li.querySelector('input[data-item-vol]').value } : null,
                    pct: li.querySelector('.vol-pct') ? li.querySelector('.vol-pct').textContent : null
                }))
            };
        }""")
        check("타임라인에 2장 추가: st_count(4박) → st_gyeorugi(8박)",
              [it["cueId"] for it in tl["items"]] == ["st_count", "st_gyeorugi"]
              and tl["items"][0]["beats"] == 4 and tl["items"][1]["beats"] == 8
              and tl["items"][0]["atSec"] is None and tl["items"][1]["atSec"] is None,
              tl["items"])
        check("카드 이름: '구령 (3, 2, 1 GO!)' · '겨루기스텝 시작 멘트'",
              tl["names"] == ["구령 (3, 2, 1 GO!)", "겨루기스텝 시작 멘트"], tl["names"])
        check("durations.st_gyeorugi = %.3f초 (2.049 ±0.05) · st_count = %.3f초" % (tl["dur"]["gy"], tl["dur"]["count"]),
              abs(tl["dur"]["gy"] - GYEORUGI_SEC) <= 0.05 and tl["dur"]["count"] > 1.5, tl["dur"])
        t0, t1 = tl["tlItems"][0], tl["tlItems"][1]
        check("시각: st_count 시작 %.2f초 → 겨루기스텝 시작 %.2f초 (= 시작 + 4박 2초) · 소리 끝 = 시작 + %.3f초" %
              (t0["start"], t1["start"], tl["dur"]["gy"]),
              abs(t0["start"] - tl["start"]) < 0.02 and abs(t1["start"] - (tl["start"] + 2.0)) < 0.02
              and abs(t1["voiceEnd"] - (t1["start"] + tl["dur"]["gy"])) < 0.05, tl["tlItems"])
        check("v22 카드 인라인 음량 슬라이더 유지: 2장 모두 0~200 step5 · 100%",
              all(c["vol"] and c["rng"] == {"min": "0", "max": "200", "step": "5", "val": "100"} and c["pct"] == "100%" for c in tl["cards"]),
              tl["cards"])

        # 발바꾸기 · 발바꾸기×2 클릭 → 타임라인 + 직접 찍기 패드
        page.click("#cuePalette .chip[data-cue='s15']")
        page.wait_for_function("() => window.__musicpick.state.durations.s15 > 0", timeout=40000)
        page.click("#cuePalette .chip[data-cue='s16']")
        page.wait_for_function("() => window.__musicpick.state.durations.s16 > 0", timeout=40000)
        page.wait_for_timeout(250)
        fx = page.evaluate("""() => {
            const M = window.__musicpick, s = M.state, t = s.timeline;
            return {
                items: s.items.map(x => x.cueId),
                names: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent),
                dur: { s15: s.durations.s15, s16: s.durations.s16 },
                lastTwo: t.items.slice(-2).map(x => ({ cueId: x.cueId, start: x.start, voiceEnd: x.voiceEnd })),
                cards: [...document.querySelectorAll('#timeline .item')].map(li => ({
                    cue: li.dataset.cue, name: li.querySelector('strong').textContent,
                    vol: !!li.querySelector('input[data-item-vol]'),
                    pct: li.querySelector('.vol-pct') ? li.querySelector('.vol-pct').textContent : null }))
            };
        }""")
        check("발바꾸기·발바꾸기×2 클릭 → 타임라인 카드 '발바꾸기'·'발바꾸기×2' 추가 (s15 → s16)",
              fx["items"] == ["st_count", "st_gyeorugi", "s15", "s16"]
              and fx["names"] == ["구령 (3, 2, 1 GO!)", "겨루기스텝 시작 멘트", "발바꾸기", "발바꾸기×2"], fx)
        check("durations: s15 = %.3f초(0.276 ±0.03) · s16 = %.3f초(1.226 ±0.03)" % (fx["dur"]["s15"], fx["dur"]["s16"]),
              abs(fx["dur"]["s15"] - STEP15_SEC) <= 0.03 and abs(fx["dur"]["s16"] - STEP16_SEC) <= 0.03, fx["dur"])
        check("발바꾸기×2 카드 소리 끝 = 시작 + %.3f초" % fx["dur"]["s16"],
              abs(fx["lastTwo"][1]["voiceEnd"] - (fx["lastTwo"][1]["start"] + fx["dur"]["s16"])) < 0.05, fx["lastTwo"])
        check("v22 카드 인라인 음량 슬라이더 유지: 카드 4장 모두 100%",
              len(fx["cards"]) == 4 and all(c["vol"] and c["pct"] == "100%" for c in fx["cards"]), fx["cards"])

        # 🎙️ 직접 찍기 패드에도 발바꾸기·발바꾸기×2 표시
        page.click("#tapOpen")
        page.wait_for_function("() => !document.getElementById('tapPanel').hidden && document.querySelectorAll('#tapPads .tap-pad').length > 0", timeout=15000)
        page.wait_for_timeout(200)
        pads = page.eval_on_selector_all("#tapPads .tap-pad", "els => els.map(e => [e.dataset.tapCue, e.textContent.trim(), e.className])")
        check("직접 찍기 패드 16개: s15 '발바꾸기' · s16 '발바꾸기×2'(x2) 표시",
              len(pads) == 16 and ["s15", "발바꾸기", "tap-pad"] in pads
              and any(p[0] == "s16" and p[1] == "발바꾸기×2" and "x2" in p[2] for p in pads), pads)
        page.evaluate("""() => {
            const tp = document.getElementById('tapPanel');
            const topH = document.querySelector('.top') ? document.querySelector('.top').getBoundingClientRect().height : 64;
            window.scrollTo(0, tp.getBoundingClientRect().top + window.scrollY - topH - 8);
        }""")
        page.wait_for_timeout(300)
        page.screenshot(path=TAP_SHOT)
        tap_state = page.evaluate("""() => {
            const pads = [...document.querySelectorAll('#tapPads .tap-pad')];
            const p15 = pads.find(e => e.dataset.tapCue === 's15'), p16 = pads.find(e => e.dataset.tapCue === 's16');
            const topH = document.querySelector('.top') ? document.querySelector('.top').getBoundingClientRect().bottom : 64;
            const vis = e => { if (!e) return false; const r = e.getBoundingClientRect(); return r.top >= topH - 0.5 && r.bottom <= window.innerHeight && r.left >= 0 && r.right <= window.innerWidth; };
            return { n: pads.length, v15: vis(p15), v16: vis(p16), t15: p15 ? p15.textContent.trim() : null, t16: p16 ? p16.textContent.trim() : null };
        }""")
        check("찍기 패드 스크린샷: 발바꾸기·발바꾸기×2 패드가 화면 안에 보임",
              tap_state["n"] == 16 and tap_state["v15"] and tap_state["v16"] and tap_state["t15"] == "발바꾸기"
              and tap_state["t16"] == "발바꾸기×2", tap_state)
        page.click("#tapDone")
        page.wait_for_timeout(250)
        check("찍기 패드 확인 후 타임라인 카드 4장 그대로 (탭 없음)",
              page.evaluate("() => window.__musicpick.state.items.map(x => x.cueId)") == ["st_count", "st_gyeorugi", "s15", "s16"])

        # 360px 레이아웃 + 타임라인 카드
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(300)
        q3 = quick_layout(page)
        probs3 = audio_ok(q3, 360)
        check("360px: 바로 쓰는 구령 2개 넘침·잘림·겹침 0", not probs3 and [c["id"] for c in q3["chips"]] == ["st_count", "st_gyeorugi"], probs3)
        card_ov = page.evaluate("""() => [...document.querySelectorAll('#timeline .item')].map(li => ({
            cue: li.dataset.cue, scroll: li.scrollWidth - li.clientWidth, top: li.scrollWidth > 0,
            name: li.querySelector('strong').textContent }))""")
        check("360px: 타임라인 카드 4장 넘침 0",
              len(card_ov) == 4 and all(c["scroll"] <= 1 for c in card_ov), card_ov)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(250)

        # ---------------------------------------------------------- 6. 미리 듣기
        section("6. 미리 듣기(playMix) — 겨루기스텝 시작 카드 ▶")
        page.evaluate("() => { const M = window.__musicpick; M.state.start = 0; M.recompute(); }")
        page.wait_for_timeout(200)
        gy_idx = page.evaluate("() => window.__musicpick.state.items.findIndex(x => x.cueId === 'st_gyeorugi')")
        page.click("#timeline .item[data-i='%d'] [data-act='play']" % gy_idx)
        page.wait_for_function("() => window.__musicpick.state.playing && window.__musicpick.lastGraph && window.__musicpick.lastGraph.cues", timeout=8000)
        page.wait_for_timeout(300)
        pm = page.evaluate("""() => {
            const M = window.__musicpick;
            return { playing: !!M.state.playing, cues: M.lastGraph.cues,
                     title: document.getElementById('playerTitle').textContent,
                     sticky: document.getElementById('stickyPlay').textContent,
                     gyStart: M.state.timeline.items.find(x => x.cueId === 'st_gyeorugi').start };
        }""")
        gy_cue = [c for c in pm["cues"] if c["cueId"] == "st_gyeorugi"]
        check("▶ 겨루기스텝 시작 카드: 재생 중 · lastGraph.cues에 st_gyeorugi 1개 · at %.2f초(=카드 시각) · gain 1" % pm["gyStart"],
              pm["playing"] and len(gy_cue) == 1 and abs(gy_cue[0].get("at", -999) - pm["gyStart"]) < 0.05
              and gy_cue[0].get("gain") == 1, (pm["playing"], gy_cue, pm["gyStart"]))
        check("미리 듣기 UI: 플레이어 '재생 중…' · 버튼 '❚❚ 미리 듣기 중'",
              "재생" in pm["title"] and "미리 듣기 중" in pm["sticky"], (pm["title"], pm["sticky"]))
        page.wait_for_timeout(300)
        page.evaluate("() => window.__musicpick.stopMix()")
        page.wait_for_timeout(150)
        check("미리 듣기 정지 후 playing=false",
              page.evaluate("() => !window.__musicpick.state.playing"))
        check("미리 듣기 중 JS 오류 없음", not errors, errors[:5])

        # ---------------------------------------------------------- 7. 저장된 타임라인 호환
        section("7. 저장된 타임라인 호환 — cueId st_gyeorugi·s15·s16·st_count 그대로 불러오기")
        page.evaluate("""() => {
            const data = {
                fmt: 'mp3', kbps: 192,
                modes: {
                    step: { bpm: 120, start: 0, items: [{ cueId: 'st_gyeorugi', beats: 8 }, { cueId: 's15', beats: 8 }, { cueId: 's16', beats: 8 }, { cueId: 'st_count', beats: 4 }] }
                }
            };
            localStorage.setItem('musicpick:v1', JSON.stringify(data));
        }""")
        page.reload()
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_function("() => window.__musicpick.state.durations.st_gyeorugi > 0 && window.__musicpick.state.durations.st_count > 0 && window.__musicpick.state.durations.s15 > 0 && window.__musicpick.state.durations.s16 > 0", timeout=40000)
        page.wait_for_timeout(250)
        compat = page.evaluate("""() => {
            const M = window.__musicpick;
            return { cues: M.state.items.map(x => x.cueId),
                     names: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent),
                     pcts: [...document.querySelectorAll('#timeline .vol-pct')].map(e => e.textContent),
                     quick: [...document.querySelectorAll('#quickCues .chip')].map(e => e.dataset.cue) };
        }""")
        check("저장 타임라인(st_gyeorugi·s15·s16·st_count) 그대로 복원 · 카드 이름 표시",
              compat["cues"] == ["st_gyeorugi", "s15", "s16", "st_count"]
              and compat["names"] == ["겨루기스텝 시작 멘트", "발바꾸기", "발바꾸기×2", "구령 (3, 2, 1 GO!)"], compat)
        check("복원 후에도 바로 쓰는 구령 2개 · 카드 음량 슬라이더 100% 유지 (4장)",
              compat["quick"] == ["st_count", "st_gyeorugi"] and compat["pcts"] == ["100%"] * 4, compat)

        # ---------------------------------------------------------- 8. 최종 스크린샷 · 데스크톱
        section("8. 최종 스크린샷 — 바로 쓰는 구령 2개 + 발바꾸기·발바꾸기×2 버튼 (390×844)")
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(250)
        page.evaluate("""() => {
            const head = document.querySelector('.quick-row') || document.querySelector('#step2');
            const topH = document.querySelector('.top') ? document.querySelector('.top').getBoundingClientRect().height : 64;
            window.scrollTo(0, head.getBoundingClientRect().top + window.scrollY - topH - 10);
        }""")
        page.wait_for_function("() => !document.getElementById('toast').classList.contains('on')", timeout=6000)
        page.wait_for_timeout(300)
        page.screenshot(path=FINAL_SHOT)
        check("최종 스크린샷 저장: %s (%.0fKB)" % (FINAL_SHOT, os.path.getsize(FINAL_SHOT) / 1024),
              os.path.exists(FINAL_SHOT) and os.path.getsize(FINAL_SHOT) > 10000)
        shot_state = page.evaluate("""() => {
            const chips = [...document.querySelectorAll('#quickCues .chip')];
            const items = [...document.querySelectorAll('#timeline .item')];
            const qr = document.querySelector('.quick-row').getBoundingClientRect();
            const topH = document.querySelector('.top') ? document.querySelector('.top').getBoundingClientRect().bottom : 64;
            const bar = document.querySelector('.sticky') ? document.querySelector('.sticky').getBoundingClientRect().top : window.innerHeight;
            const pal = [...document.querySelectorAll('#cuePalette .chip')];
            const c15 = pal.find(e => e.dataset.cue === 's15'), c16 = pal.find(e => e.dataset.cue === 's16');
            const visIn = e => { if (!e) return false; const r = e.getBoundingClientRect(); return r.top >= topH - 0.5 && r.bottom <= bar + 0.5 && r.left >= 0 && r.right <= window.innerWidth; };
            return {
                chips: chips.length,
                chipsVisible: chips.every(c => { const r = c.getBoundingClientRect(); return r.top >= topH - 0.5 && r.bottom <= window.innerHeight && r.left >= 0 && r.right <= window.innerWidth; }),
                names: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent),
                quickInView: qr.top >= topH - 0.5 && qr.bottom <= window.innerHeight,
                palN: pal.length,
                s15Visible: visIn(c15), s16Visible: visIn(c16),
                s15Text: c15 ? c15.querySelector('span').textContent.trim() : null,
                s16Text: c16 ? c16.querySelector('span').textContent.trim() : null,
                overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth
            };
        }""")
        check("최종 화면: 바로 쓰는 구령 2개 + 스텝트레이닝 버튼 16개(feat. 발바꾸기·발바꾸기×2)가 화면 안에 보임 · 넘침 0",
              shot_state["chips"] == 2 and shot_state["chipsVisible"] and shot_state["quickInView"]
              and shot_state["palN"] == 16 and shot_state["s15Visible"] and shot_state["s16Visible"]
              and shot_state["s15Text"] == "발바꾸기" and shot_state["s16Text"] == "발바꾸기×2"
              and shot_state["names"] == ["겨루기스텝 시작 멘트", "발바꾸기", "발바꾸기×2", "구령 (3, 2, 1 GO!)"]
              and shot_state["overflow"] <= 1, shot_state)

        # 타임라인 카드만 클로즈업한 보조 스크린샷
        page.evaluate("""() => {
            const head = document.querySelector('.tl-head') || document.querySelector('#timeline');
            window.scrollTo(0, head.getBoundingClientRect().top + window.scrollY - 74);
        }""")
        page.wait_for_timeout(300)
        page.screenshot(path=CARD_SHOT)
        card_state = page.evaluate("""() => {
            const cards = [...document.querySelectorAll('#timeline .item')];
            const topH = document.querySelector('.top') ? document.querySelector('.top').getBoundingClientRect().bottom : 64;
            const bar = document.querySelector('.sticky') ? document.querySelector('.sticky').getBoundingClientRect().top : window.innerHeight;
            return {
                names: cards.map(li => li.querySelector('strong').textContent),
                cues: cards.map(li => li.dataset.cue),
                inView: cards.every(li => { const r = li.getBoundingClientRect(); return r.top >= topH - 0.5 && r.bottom <= bar + 0.5; }),
                overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth
            };
        }""")
        check("카드 스크린샷: 타임라인 카드 4장('겨루기스텝 시작 멘트'·'발바꾸기'·'발바꾸기×2'·'구령 (3, 2, 1 GO!)')이 화면 안에 온전히 보임",
              card_state["cues"] == ["st_gyeorugi", "s15", "s16", "st_count"]
              and card_state["names"] == ["겨루기스텝 시작 멘트", "발바꾸기", "발바꾸기×2", "구령 (3, 2, 1 GO!)"]
              and card_state["inView"] and card_state["overflow"] <= 1, card_state)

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
    for pth in (HOME_SHOT, FINAL_SHOT, CARD_SHOT, TAP_SHOT):
        if os.path.exists(pth):
            print("  %s  (%.0fKB)" % (pth, os.path.getsize(pth) / 1024))
    sys.exit(0 if passed == total_n else 1)


if __name__ == "__main__":
    main()
