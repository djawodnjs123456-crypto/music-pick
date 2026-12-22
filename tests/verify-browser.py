#!/usr/bin/env python3
"""🎵 뮤직픽 브라우저 검증

1) tests/index.html 단위 테스트 전부 통과
2) 구령 음성 62개 · 앱 파일 · lamejs 로컬 번들 모두 200/정상 확인
3) 모바일(390×844): 홈 카드 3개 · 가로 넘침 0 · 노래 업로드 → BPM 자동 감지
   → 구령 담기/박자 변경/순서 변경/삭제 → 미리 듣기 재생 → MP3 저장 → WAV 저장
4) 데스크톱(1280×800): 2단 + 전체 폭 홈 · 가로 넘침 0
5) 스크린샷 → downloads/music-pick-home.png, downloads/music-pick-studio.png
                  downloads/music-pick-song-start.png (노래 시작 위치 = 후렴부터)

    python3 tests/verify-browser.py
"""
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

PORT = 8848
BASE = "http://127.0.0.1:%d" % PORT
SHOTS = os.path.join(WS, "downloads")
os.makedirs(SHOTS, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="musicpick-")

results = []
_T0 = time.time()


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("  ✓ " if cond else "  ✗ ") + name + ("" if cond else "  << " + str(detail)))
    return bool(cond)


def section(t):
    print("\n[%5.1fs] %s\n%s" % (time.time() - _T0, t, "=" * 74))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve():
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=ROOT))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def make_music(path, seconds=64.0, bpm=120.0, rate=44100):
    """120BPM 킥 + 하이햇 + 낮은 패드가 있는 스테레오 WAV (자동 BPM 감지용)"""
    n = int(seconds * rate)
    beat = 60.0 / bpm
    left = [0.0] * n
    right = [0.0] * n
    seed = 987654321

    def rnd():
        nonlocal seed
        seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
        return seed / 4294967296.0

    # 킥 (매 박)
    t = 0.0
    while t < seconds - 0.05:
        i0 = int(t * rate)
        for k in range(int(rate * 0.16)):
            i = i0 + k
            if i >= n:
                break
            env = math.exp(-k / (rate * 0.045))
            v = math.sin(2 * math.pi * (55 + 70 * math.exp(-k / (rate * 0.02))) * k / rate) * 0.55 * env
            left[i] += v
            right[i] += v
        t += beat

    # 하이햇 (반 박)
    t = beat / 2
    while t < seconds - 0.05:
        i0 = int(t * rate)
        for k in range(int(rate * 0.03)):
            i = i0 + k
            if i >= n:
                break
            env = math.exp(-k / (rate * 0.006))
            v = (rnd() * 2 - 1) * 0.06 * env
            left[i] += v
            right[i] += v * 0.9
        t += beat

    # 낮은 패드 (2마디)
    for i in range(n):
        ph = i / rate
        v = (math.sin(2 * math.pi * 110 * ph) + 0.5 * math.sin(2 * math.pi * 165 * ph)) * 0.05
        env = 0.6 + 0.4 * math.sin(2 * math.pi * ph / 4.0)
        left[i] += v * env * 0.9
        right[i] += v * env

    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for i in range(n):
            l = max(-1.0, min(1.0, left[i]))
            r = max(-1.0, min(1.0, right[i]))
            frames += struct.pack("<hh", int(l * 32000), int(r * 32000))
        w.writeframes(bytes(frames))
    return path


def no_h_overflow(page):
    return page.evaluate("""() => {
        const d = document.documentElement, b = document.body;
        return Math.max(d.scrollWidth, b.scrollWidth) <= Math.ceil(window.innerWidth) + 1;
    }""")


def item_times(page):
    return page.eval_on_selector_all("#timeline .item", "els => els.map(e => e.querySelector('.time').textContent)")


def item_labels(page):
    return page.eval_on_selector_all("#timeline .item", "els => els.map(e => e.querySelector('strong').textContent)")


def add_cue(page, cue_id):
    page.click("#cuePalette .chip[data-cue='%s']" % cue_id)
    page.wait_for_timeout(120)


def open_group(page, gid):
    page.click("#groupTabs .tab[data-group='%s']" % gid)
    page.wait_for_timeout(100)


def cdp_touch(cdp, kind, x=0, y=0, tid=1):
    """CDP로 진짜 터치 이벤트를 보냅니다 (touchStart / touchMove / touchEnd)."""
    if kind == "touchEnd":
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        return
    cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [
        {"x": x, "y": y, "id": tid, "radiusX": 6, "radiusY": 6, "force": 1}
    ]})


def center(page, selector, nth=0):
    box = page.locator(selector).nth(nth).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, box


def grip_point(page, nth=0):
    """카드 위쪽(이름 줄) — 버튼이 아닌 곳을 잡는 좌표."""
    box = page.locator("#timeline .item").nth(nth).bounding_box()
    return box["x"] + 90, box["y"] + 16, box


def main():
    httpd = serve()
    music = make_music(os.path.join(TMP, "test-120bpm.wav"), 64.0, 120.0)
    print("테스트 노래: %.1fMB" % (os.path.getsize(music) / 1024 / 1024))

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--disable-dev-shm-usage"])
        # 한 브라우저에 컨텍스트를 하나만 두고 페이지를 갈아 씁니다.
        # (이 환경에서는 컨텍스트를 두 개 동시에 열면 브라우저가 죽습니다)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})

        # ---------------------------------------------------------- 1. 단위 테스트
        section("1. 단위 테스트 (tests/index.html)")
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(BASE + "/tests/index.html")
        page.wait_for_function("() => window.__testSummary", timeout=90000)
        summary = page.evaluate("() => window.__testSummary")
        check("단위 테스트 %d개 통과" % summary["total"], summary["failed"] == 0,
              json.dumps(summary["failures"], ensure_ascii=False)[:900])
        check("테스트 페이지 JS 오류 없음", not errors, errors)
        page.close()

        # ---------------------------------------------------------- 2. 자산
        section("2. 구령 음성 · 앱 파일 · MP3 인코더")
        page = ctx.new_page()
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards")

        audio_files = page.evaluate("""async () => {
            const mode = window.MusicPickCore;
            const files = [];
            ['warmup','rope'].forEach(m => mode.getMode(m).cues.forEach(c => { if (!files.includes(c.file)) files.push(c.file); }));
            const out = [];
            for (const f of files) {
                const r = await fetch(f);
                const b = await r.arrayBuffer();
                const dv = new DataView(b);
                const riff = String.fromCharCode(dv.getUint8(0), dv.getUint8(1), dv.getUint8(2), dv.getUint8(3));
                out.push({ f, ok: r.ok, size: b.byteLength, riff, sr: dv.getUint32(24, true), bits: dv.getUint16(34, true) });
            }
            return out;
        }""")
        check("구령 음성 %d개 파일 모두 존재" % len(audio_files), all(a["ok"] for a in audio_files),
              [a["f"] for a in audio_files if not a["ok"]])
        check("모두 RIFF/WAV · 22050Hz · 16bit",
              all(a["riff"] == "RIFF" and a["sr"] == 22050 and a["bits"] == 16 for a in audio_files),
              [a for a in audio_files if a["riff"] != "RIFF" or a["sr"] != 22050])
        total_audio = sum(a["size"] for a in audio_files)
        check("음성 전체 용량 3MB 이하 (%.0fKB)" % (total_audio / 1024), total_audio < 3.2 * 1024 * 1024)

        assets = page.evaluate("""async () => {
            const list = ['js/core.js','js/app.js','js/vendor/lame.min.js','manifest.webmanifest','sw.js','install.html','icon-192.png','icon-512.png','audio/count_1234.wav'];
            const out = {};
            for (const f of list) { const r = await fetch(f); out[f] = r.status; }
            return out;
        }""")
        check("앱 파일 모두 200", all(v == 200 for v in assets.values()), assets)
        lame = page.evaluate("() => ({ fn: typeof window.lamejs, enc: !!(window.lamejs && window.lamejs.Mp3Encoder) })")
        check("lamejs 로컬 번들 로드 (CDN 없이)", lame["fn"] == "function" and lame["enc"], lame)

        ver = page.evaluate("""async () => {
            const html = await (await fetch('index.html')).text();
            const sw = await (await fetch('sw.js')).text();
            const m = html.match(/Patch 1\\.0\\.(\\d+)/);
            const c = sw.match(/CACHE = 'musicpick-v(\\d+)'/);
            return { badge: m ? m[1] : '', cache: c ? c[1] : '' };
        }""")
        check("홈 아래 패치 배지가 sw.js 캐시 버전과 같음 (1.0.%s / v%s)" % (ver["badge"], ver["cache"]),
              ver["badge"] == ver["cache"] and ver["cache"].isdigit(), ver)

        man = page.evaluate("""async () => {
            const m = await (await fetch('manifest.webmanifest')).json();
            return { name: m.name, short: m.short_name, display: m.display, icons: m.icons.length, start: m.start_url };
        }""")
        check("manifest 정상", man["short"] == "뮤직픽" and man["icons"] >= 3 and man["display"] == "fullscreen", man)

        sw = page.evaluate("""async () => {
            if (!('serviceWorker' in navigator)) return { sw: false };
            const reg = await navigator.serviceWorker.ready;
            const name = (await (await fetch('sw.js')).text()).match(/CACHE = '(musicpick-v\\d+)'/);
            const target = name ? name[1] : '';
            for (let i = 0; i < 60; i++) {
                const keys = await caches.keys();
                if (keys.includes(target)) {
                    const c = await caches.open(target);
                    const n = (await c.keys()).length;
                    return { sw: !!reg.active, keys, cached: n, name: target };
                }
                await new Promise(r => setTimeout(r, 500));
            }
            return { sw: !!reg.active, keys: await caches.keys(), cached: 0, name: target };
        }""")
        check("서비스 워커 등록·캐시 준비 (%s, %s개)" % (sw.get("name"), sw.get("cached")),
              sw.get("sw") and sw.get("name") in sw.get("keys", []) and sw.get("cached", 0) >= 60, sw)

        # ---------------------------------------------------------- 3. 모바일 홈
        section("3. 모바일 홈 (390×844)")
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards")
        check("홈 가로 넘침 없음", no_h_overflow(page))
        cards = page.eval_on_selector_all("#hubCards .hub-card", "els => els.map(e => ([e.dataset.mode, e.querySelector('.hub-name').textContent]))")
        check("홈 카드 정확히 3개", len(cards) == 3, cards)
        check("카드: 음악 몸풀기 / 음악 줄넘기 / 스텝트레이닝 & 음악품새",
              cards == [["warmup", "음악 몸풀기"], ["rope", "음악 줄넘기"], ["step", "스텝트레이닝 & 음악품새"]], cards)
        body_text = page.inner_text("body")
        check("'+ 새 음악 메뉴 추가' 없음", "새 음악 메뉴" not in body_text)
        check("헤더 '뮤직픽' · '도장 수업 음원 스튜디오'", "뮤직픽" in body_text and "도장 수업 음원 스튜디오" in body_text)
        # 홈은 한눈에: 스크롤 없이 카드 2개 + 오른쪽 아래 패치 배지
        fits = page.evaluate("""() => {
            const b = document.getElementById('patchRefresh');
            const foot = document.querySelector('.foot-bar');
            const cards = Array.from(document.querySelectorAll('#hubCards .hub-card'));
            const last = cards[cards.length - 1].getBoundingClientRect();
            const br = b ? b.getBoundingClientRect() : null;
            const fr = foot ? foot.getBoundingClientRect() : null;
            return {
                visible: !!b && br.width > 0 && br.height > 0 && br.top > last.bottom,
                rightAligned: !!br && !!fr && (br.right > fr.right - 40),
                noScroll: document.documentElement.scrollHeight <= window.innerHeight + 2,
                how: !!document.querySelector('.how'),
                eyebrow: !!document.querySelector('.eyebrow'),
                text: b ? b.textContent.trim() : ''
            };
        }""")
        check("홈: 패치 배지가 카드 아래에 보임 (%s)" % fits["text"],
              fits["visible"] and ("Patch 1.0.%s" % ver["cache"]) in fits["text"], fits)
        check("홈: 배지가 오른쪽 정렬", fits["rightAligned"], fits)
        check("홈: 390×844에서 스크롤 없이 카드·배지 모두 보임", fits["noScroll"], fits)
        check("홈: '이렇게 만들어져요' 설명 카드·상단 배지 없음", not fits["how"] and not fits["eyebrow"], fits)
        check("홈 JS 오류 없음", not errors, errors)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-home.png"), full_page=True)

        # ---------------------------------------------------------- 4. 스튜디오
        section("4. 음악 몸풀기 스튜디오")
        errors.clear()
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        check("스튜디오 진입 · 가로 넘침 없음", no_h_overflow(page))
        check("기본 순서 18개", page.eval_on_selector_all("#timeline .item", "e => e.length") == 18)
        check("1번 시작 멘트 0:06.0", item_times(page)[0] == "0:06.0", item_times(page)[:3])
        check("2번 손목발목 0:10.0 (8박=4초)", item_times(page)[1] == "0:10.0", item_times(page)[:3])
        check("기본 BPM 120", page.input_value("#bpmInput") == "120")
        check("BPM 입력 step=any (소수 박자 허용)", page.get_attribute("#bpmInput", "step") == "any",
              page.get_attribute("#bpmInput", "step"))
        page.fill("#bpmInput", "141.3")
        page.dispatch_event("#bpmInput", "change")
        page.wait_for_timeout(150)
        check("141.3 같은 소수 BPM도 유효", page.evaluate("() => document.getElementById('bpmInput').validity.valid") is True and
              page.input_value("#bpmInput") == "141.3", page.input_value("#bpmInput"))
        page.fill("#bpmInput", "120")
        page.dispatch_event("#bpmInput", "change")
        page.wait_for_timeout(150)
        check("BPM 120으로 되돌림", page.input_value("#bpmInput") == "120")

        # 노래 올리기
        page.set_input_files("#fileInput", music)
        page.wait_for_selector("#trackBox:not([hidden])", timeout=60000)
        page.wait_for_function("() => { const t = document.getElementById('bpmHint').textContent || ''; return t && t.indexOf('찾는 중') < 0; }", timeout=90000)
        hint = page.inner_text("#bpmHint")
        check("BPM 자동 감지 성공", "자동 감지" in hint, hint)
        bpm_val = float(page.input_value("#bpmInput"))
        check("업로드 후 BPM 자동 감지 120 (±2)", abs(bpm_val - 120) <= 2, bpm_val)
        # 이후 시각 검증은 정확한 120으로 고정
        page.fill("#bpmInput", "120")
        page.dispatch_event("#bpmInput", "change")
        page.wait_for_timeout(200)
        check("파형 캔버스 그림", page.evaluate("""() => {
            const c = document.getElementById('wave');
            return c.width > 100 && c.height > 20;
        }"""))
        check("노래 길이 표시", "1분" in page.inner_text("#trackDur"), page.inner_text("#trackDur"))

        # 구령 순서 짜기
        page.click("#clearList")
        page.wait_for_timeout(150)
        check("전체 지우기 → 0개", page.eval_on_selector_all("#timeline .item", "e => e.length") == 0)
        check("빈 상태 안내 보임", page.is_visible("#timelineEmpty"))

        open_group(page, "start"); add_cue(page, "w_start")
        open_group(page, "stand"); add_cue(page, "w01"); add_cue(page, "w02")
        open_group(page, "start"); add_cue(page, "w_end")
        check("구령 4개 담김", page.eval_on_selector_all("#timeline .item", "e => e.length") == 4,
              item_labels(page))
        check("시각 0:06 · 0:10 · 0:18 · 0:26", item_times(page) == ["0:06.0", "0:10.0", "0:18.0", "0:26.0"], item_times(page))
        check("타임라인 count 표시", page.inner_text("#timelineCount") == "4개")

        # 📣 구령(원 투 쓰리 포!) 카운트인 — 탭 위 '바로 쓰는 구령' 줄
        quick = page.eval_on_selector_all("#quickCues .chip", "els => els.map(e => e.textContent)")
        check("바로 쓰는 구령 줄에 카운트인 1개", len(quick) == 1 and "3, 2, 1 GO!" in quick[0], quick)
        check("카운트인은 노란 칩", "kind-cue" in page.eval_on_selector("#quickCues .chip", "e => e.className"))
        tabs_w = page.eval_on_selector_all("#groupTabs .tab", "els => els.map(e => e.textContent)")
        check("탭에는 구령이 끼지 않음 (탭 3개 그대로)", len(tabs_w) == 3 and all("구령" not in t for t in tabs_w), tabs_w)
        check("탭 줄이 화면 안에 다 들어옴", page.evaluate(
            "() => { const t = document.getElementById('groupTabs'); return t.scrollWidth <= t.clientWidth + 1; }"))
        page.click("#quickCues .chip")
        page.wait_for_timeout(200)
        check("카운트인 담기 → 5개", page.eval_on_selector_all("#timeline .item", "e => e.length") == 5, item_labels(page))
        check("카운트인 기본 4박", page.eval_on_selector("#timeline .item:nth-child(5) .beats .on", "e => e.textContent") == "4",
              page.eval_on_selector("#timeline .item:nth-child(5) .beats", "e => e.textContent"))
        check("카운트인 이름 표시", "3, 2, 1 GO!" in item_labels(page)[4], item_labels(page)[4])
        page.click("#timeline .item:nth-child(5) [data-act='del']")
        page.wait_for_timeout(150)
        check("카운트인 빼기 → 4개", page.eval_on_selector_all("#timeline .item", "e => e.length") == 4)

        # ---------------------------------------------------------- 4c. 카드별 📣 구령 토글
        section("4c. 카드별 📣 구령 토글 (타임라인 카드)")
        pills = page.eval_on_selector_all("#timeline .item .count-pill", "els => els.map(e => e.textContent.trim())")
        check("동작 카드에만 구령 버튼 2개 (시작·마무리 제외)", len(pills) == 2, pills)
        check("버튼이 붙은 카드는 동작 구령뿐", page.evaluate("""() => {
            return [...document.querySelectorAll('#timeline .item')]
                .filter(e => e.querySelector('.count-pill')).map(e => e.dataset.cue);
        }""") == ["w01", "w02"])
        check("꺼진 상태는 회색 '📣 구령'", pills == ["📣 구령", "📣 구령"] and
              page.eval_on_selector("#timeline .item:nth-child(2) .count-pill", "e => !e.classList.contains('on')"), pills)
        check("이름과 시각 사이에 놓임", page.evaluate("""() => {
            const top = document.querySelector('#timeline .item:nth-child(2) .item-top');
            const kids = [...top.children];
            return kids[3].classList.contains('count-pill') && top.lastElementChild.classList.contains('time');
        }"""))
        check("버튼이 시각 왼쪽에 겹치지 않게", page.evaluate("""() => {
            const c = document.querySelector('#timeline .item:nth-child(2)');
            const p = c.querySelector('.count-pill').getBoundingClientRect();
            const t = c.querySelector('.time').getBoundingClientRect();
            const r = c.getBoundingClientRect();
            return p.right <= t.left - 1 && t.right <= r.right - 6;
        }"""))

        page.click("#timeline .item:nth-child(2) .count-pill")
        page.wait_for_timeout(350)
        check("누르면 켜짐 — 노란색 + ✓", page.eval_on_selector(
            "#timeline .item:nth-child(2) .count-pill",
            "e => e.classList.contains('on') && e.textContent.indexOf('✓') >= 0"))
        check("켜진 버튼은 aria-pressed=true",
              page.get_attribute("#timeline .item:nth-child(2) .count-pill", "aria-pressed") == "true")
        check("state.items에 countIn=true", page.evaluate("() => window.__musicpick.state.items[1].countIn") is True)
        check("버튼을 눌러도 끌기가 시작되지 않음",
              page.eval_on_selector_all("#timeline .item.dragging, .drag-ghost", "e => e.length") == 0)
        check("localStorage에도 countIn 저장", page.evaluate(
            "() => { const d = JSON.parse(localStorage.getItem('musicpick:v1')); return d.modes.warmup.items[1].countIn === true; }"))

        page.wait_for_function("() => window.__musicpick.state.durations.w_count > 0", timeout=30000)
        calc = page.evaluate("""() => {
            const M = window.__musicpick, tl = M.state.timeline, it = tl.items[1];
            return {
                start: it.start, own: M.state.durations.w01, cdur: M.state.durations.w_count,
                countAt: it.countAt, countEnd: it.countEnd, voiceEnd: it.voiceEnd,
                windowEnd: tl.cueWindows[1].end, tight: !!it.tight
            };
        }""")
        check("구령은 이름이 끝난 뒤 0.12초 (%.2f초)" % calc["countAt"],
              abs(calc["countAt"] - (calc["start"] + calc["own"] + 0.12)) <= 0.001, calc)
        check("구령 길이 = count_1234 음성 (%.2f초)" % calc["cdur"],
              abs((calc["countEnd"] - calc["countAt"]) - calc["cdur"]) <= 0.001, calc)
        check("덕킹 창이 구령 끝까지 늘어남",
              abs(calc["windowEnd"] - (calc["countEnd"] + 0.06)) <= 0.02, calc)
        check("16박 카드에는 넘침 없음", calc["tight"] is False, calc)
        check("카드 시각(박자)은 그대로", item_times(page)[2] == "0:18.0", item_times(page))

        # 좁은 폰에서도 버튼·시각이 다 보이고 가로로 넘치지 않음
        for w in (360, 390):
            page.set_viewport_size({"width": w, "height": 780 if w == 360 else 844})
            page.wait_for_timeout(300)
            check("%dpx 가로 넘침 없음 (구령 버튼 켜짐)" % w, no_h_overflow(page))
            geo = page.evaluate("""() => {
                const c = document.querySelector('#timeline .item:nth-child(2)');
                const p = c.querySelector('.count-pill').getBoundingClientRect();
                const n = c.querySelector('strong').getBoundingClientRect();
                const t = c.querySelector('.time').getBoundingClientRect();
                const btns = c.querySelector('.row-btns').getBoundingClientRect();
                return { pillW: p.width, pillRight: p.right, timeRight: t.right, nameW: n.width,
                         btnsRight: btns.right, cardRight: c.getBoundingClientRect().right };
            }""")
            check("%dpx에서 구령 버튼이 카드 안에 다 보임" % w,
                  geo["pillRight"] <= geo["cardRight"] - 4 and geo["timeRight"] <= geo["cardRight"] - 4
                  and geo["pillW"] >= 40 and geo["nameW"] >= 60, geo)
            check("%dpx에서 ▶↑↓✕ 버튼도 카드 안에 들어옴" % w,
                  geo["btnsRight"] <= geo["cardRight"] - 3, geo)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)

        # 박자를 짧게 줄이면 겹침 경고
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='4']")
        page.wait_for_timeout(300)
        check("4박으로 줄이면 '겹쳐요' 경고", "겹쳐요" in page.inner_text("#tlHint"), page.inner_text("#tlHint"))
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='16']")
        page.wait_for_timeout(300)
        check("16박으로 되돌리면 경고 사라짐", "겹쳐요" not in page.inner_text("#tlHint"), page.inner_text("#tlHint"))

        # 꺼진 카드도 그대로
        check("옆 카드는 꺼진 채 그대로", page.eval_on_selector(
            "#timeline .item:nth-child(3) .count-pill", "e => !e.classList.contains('on')"))

        # 화면 캡처 — 켜진 카드와 꺼진 카드가 같이 보이게 (안내 문구가 사라진 뒤)
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(2900)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-card-cue.png"))

        # (새로 열어도 그대로인지는 아래 6b의 새로 고침 검사에서 함께 확인합니다 —
        #  이 환경에서는 페이지를 두 개 동시에 띄우면 브라우저가 죽습니다)

        # ---------------------------------------------------------- 4d. 파형을 밀어 노래 시작 위치
        section("4d. 파형을 밀어 노래 시작 위치 (꾹 누르면 정밀 조절)")

        check("기본 시작 0:00 표시", page.inner_text("#waveStart") == "시작 0:00", page.inner_text("#waveStart"))
        check("0:00일 땐 리셋 버튼 숨김", not page.is_visible("#resetSongStart"))
        tip = page.inner_text("#waveTip")
        check("파형 안내 문구(밀기·꾹 누르기)", "파형을 밀면" in tip and "정밀" in tip, tip)
        check("파형은 touch-action:none (스크롤과 안 부딪힘)",
              page.eval_on_selector("#wave", "e => getComputedStyle(e).touchAction") == "none",
              page.eval_on_selector("#wave", "e => getComputedStyle(e).touchAction"))
        check("파형 커서가 좌우 조절 모양", "resize" in page.eval_on_selector("#wave", "e => getComputedStyle(e).cursor"),
              page.eval_on_selector("#wave", "e => getComputedStyle(e).cursor"))
        for w in (360, 390):
            page.set_viewport_size({"width": w, "height": 780 if w == 360 else 844})
            page.wait_for_timeout(250)
            check("%dpx 파형 카드 가로 넘침 없음" % w, no_h_overflow(page))
            check("%dpx 파형이 카드 폭에 꽉 참" % w, page.evaluate("""() => {
                const c = document.getElementById('wave'), b = document.getElementById('trackBox');
                return c.getBoundingClientRect().right <= b.getBoundingClientRect().right + 1;
            }"""))
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)

        page.locator("#trackBox").scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        dur = page.evaluate("() => window.__musicpick.state.track.dur")
        base_total = page.evaluate("() => window.__musicpick.state.timeline.total")
        wbox = page.locator("#wave").bounding_box()
        check("파형이 화면 안에 있음", 0 < wbox["y"] < 844 - 20, wbox)
        wy = wbox["y"] + wbox["height"] / 2
        ww = wbox["width"]

        def wave_x(frac):
            return wbox["x"] + ww * frac

        # 그냥 밀기 — 곡 전체 기준으로 빠르게
        page.mouse.move(wave_x(0.25), wy)
        page.mouse.down()
        page.wait_for_timeout(70)
        s25 = page.evaluate("() => window.__musicpick.state.songStart")
        page.mouse.move(wave_x(0.50), wy, steps=8)
        page.wait_for_timeout(70)
        s50 = page.evaluate("() => window.__musicpick.state.songStart")
        page.mouse.up()
        page.wait_for_timeout(350)
        check("누른 자리(.25)로 시작 위치가 잡힘 (%.1f초)" % s25, abs(s25 - dur * 0.25) <= 0.6, (s25, dur))
        check("밀면 곡 전체 기준으로 따라옴 (.50 → %.1f초)" % s50, abs(s50 - dur * 0.50) <= 0.6, (s50, dur))
        after = page.evaluate("""() => ({
            songStart: window.__musicpick.state.songStart,
            total: window.__musicpick.state.timeline.total,
            natural: window.__musicpick.state.timeline.natural,
            songDur: window.__musicpick.state.timeline.songDur,
            cap: document.getElementById('waveStart').textContent,
            tip: document.getElementById('waveTip').textContent,
            reset: !document.getElementById('resetSongStart').hidden,
            stored: JSON.parse(localStorage.getItem('musicpick:v1')).modes.warmup.songStart
        })""")
        check("손을 떼면 시작 위치 확정 (%.1f초)" % after["songStart"],
              abs(after["songStart"] - dur * 0.5) <= 0.6, after)
        check("남은 노래 길이 계산", abs(after["songDur"] - (dur - after["songStart"])) <= 0.1, after)
        check("총 길이가 남은 노래 안으로", abs(after["total"] - min(after["natural"], after["songDur"])) <= 0.06, after)
        check("파형 아래 시작 시각 표시 (%s)" % after["cap"],
              after["cap"].startswith("시작 ") and after["cap"] != "시작 0:00", after["cap"])
        check("리셋 버튼 나타남", after["reset"])
        check("안내에 원곡 시작·완성본 길이", "원곡" in after["tip"] and "완성본" in after["tip"], after["tip"])
        check("모드별 설정에 저장", abs(after["stored"] - after["songStart"]) <= 0.01, after)
        check("잘린 앞부분은 흐리게 그려짐", page.evaluate("""() => {
            const c = document.getElementById('wave'), g = c.getContext('2d');
            const dpr = c.width / c.clientWidth;
            const p = g.getImageData(Math.round(6 * dpr), 2, 1, 1).data;
            return p[0] <= 236;
        }"""))
        check("뒤쪽 파형은 밝은 배경 그대로", page.evaluate("""() => {
            const c = document.getElementById('wave'), g = c.getContext('2d');
            const dpr = c.width / c.clientWidth;
            const p = g.getImageData(Math.round(c.clientWidth * 0.9) * dpr, 2, 1, 1).data;
            return p[0] >= 240;
        }"""))
        handle_px = page.evaluate("""() => {
            const c = document.getElementById('wave'), g = c.getContext('2d');
            const dpr = c.width / c.clientWidth;
            const y = Math.round(11 * dpr);
            const d = g.getImageData(0, y, c.width, 1).data;
            /* 보라색(#6c5ce7) 손잡이 동그라미가 있는 x 찾기 */
            for (let x = 0; x < c.width; x++) {
                const r = d[x * 4], gg = d[x * 4 + 1], b = d[x * 4 + 2];
                if (b > 180 && r < 150 && gg < 130) return x / dpr;
            }
            return -1;
        }""")
        check("보라색 시작 핸들 표시 (%.0fpx)" % handle_px,
              abs(handle_px - (after["songStart"] / dur) * ww) <= 8, (handle_px, after["songStart"], ww))

        # 꾹 누르면 정밀 조절 (±12초 확대 · 0.1초 단위)
        page.mouse.move(wave_x(0.5), wy)
        page.mouse.down()
        page.wait_for_timeout(460)
        prec = page.evaluate("""() => {
            const info = window.__musicpick.waveInfo();
            const badge = document.getElementById('waveBadge');
            return info && Object.assign({ badge: badge.hidden ? '' : badge.textContent,
                                           precision: info.precision, from: info.from, to: info.to,
                                           attrs: document.getElementById('wave').dataset.precision || '' });
        }""")
        check("꾹 누르면 정밀 조절 모드", bool(prec) and prec["precision"] is True and prec["attrs"] == "1", prec)
        check("그 자리 ±12초로 확대 (%.1f~%.1f초)" % (prec["from"], prec["to"]),
              abs((prec["to"] - prec["from"]) - 24) <= 0.2, prec)
        check("🎯 정밀 조절 배지에 0.1초 시각", "정밀 조절" in prec["badge"] and "." in prec["badge"], prec["badge"])
        s_entry = page.evaluate("() => window.__musicpick.state.songStart")
        page.mouse.move(wave_x(0.5) + 20, wy, steps=6)
        page.wait_for_timeout(120)
        p1 = page.evaluate("() => window.__musicpick.state.songStart")
        page.mouse.move(wave_x(0.5) + 40, wy, steps=6)
        page.wait_for_timeout(120)
        p2 = page.evaluate("() => window.__musicpick.state.songStart")
        badge2 = page.inner_text("#waveBadge")
        page.evaluate("""() => { const w = document.getElementById('wave'); window.scrollTo(0, w.getBoundingClientRect().top + window.scrollY - 170); }""")
        page.wait_for_timeout(250)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-precision.png"))
        page.mouse.up()
        page.wait_for_timeout(350)
        coarse_step = 20 / ww * dur                  # 같은 20px를 그냥 밀었을 때
        fine_step = p1 - s_entry
        check("정밀 모드에서는 20px에 %.2f초만 움직임 (그냥 밀면 %.2f초)" % (fine_step, coarse_step),
              abs(fine_step - 20 / ww * (prec["to"] - prec["from"])) <= 0.35 and fine_step < coarse_step * 0.5,
              (fine_step, coarse_step))
        check("0.1초 단위로 딱 떨어짐 (%.1f초)" % p1, abs(p1 * 10 - round(p1 * 10)) < 1e-6, p1)
        check("더 밀면 더 움직임 (%.1f → %.1f초)" % (p1, p2), p2 > p1 + 0.5, (p1, p2))
        check("배지도 지금 시각으로 바뀜 (%s)" % badge2, "정밀 조절" in badge2, badge2)
        done = page.evaluate("""() => ({
            badge: !document.getElementById('waveBadge').hidden,
            precision: document.getElementById('wave').dataset.precision || '',
            info: window.__musicpick.waveInfo(),
            songStart: window.__musicpick.state.songStart,
            cap: document.getElementById('waveStart').textContent
        })""")
        check("손을 떼면 전체 파형 보기로 복귀", done["badge"] is False and done["precision"] == "" and done["info"] is None, done)
        check("정밀 조절 값이 그대로 저장됨", abs(done["songStart"] - p2) <= 0.01, done)

        # 화면을 움직였으니 파형 위치를 다시 잰다
        page.locator("#wave").scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        wbox = page.locator("#wave").bounding_box()
        wy = wbox["y"] + wbox["height"] / 2
        ww = wbox["width"]

        # 터치로도 꾹 누르면 정밀 조절 (휴대폰)
        cdp = page.context.new_cdp_session(page)
        cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1})
        page.wait_for_timeout(150)
        tx, ty = wave_x(0.5), wy
        cdp_touch(cdp, "touchStart", tx, ty)
        page.wait_for_timeout(470)
        touch_prec = page.evaluate("() => ({ p: !!window.__musicpick.waveInfo() && window.__musicpick.waveInfo().precision,"
                                   " badge: !document.getElementById('waveBadge').hidden,"
                                   " ss: window.__musicpick.state.songStart })")
        cdp_touch(cdp, "touchMove", tx + 18, ty)
        page.wait_for_timeout(120)
        touch_moved = page.evaluate("() => window.__musicpick.state.songStart")
        cdp_touch(cdp, "touchEnd")
        page.wait_for_timeout(300)
        check("터치로 꾹 누르면 정밀 조절 + 배지", touch_prec["p"] and touch_prec["badge"], touch_prec)
        check("터치 정밀 이동도 0.1초 단위", abs(touch_moved * 10 - round(touch_moved * 10)) < 1e-6 and
              abs(touch_moved - touch_prec["ss"]) > 0.2, (touch_prec["ss"], touch_moved))
        check("터치로 떼도 전체 보기로 복귀",
              page.evaluate("() => !window.__musicpick.waveInfo() && document.getElementById('waveBadge').hidden"))
        cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": False})
        cdp.detach()
        page.wait_for_timeout(200)

        # 0:00으로 되돌리기
        page.click("#resetSongStart")
        page.wait_for_timeout(400)
        reset = page.evaluate("""() => ({
            songStart: window.__musicpick.state.songStart,
            total: window.__musicpick.state.timeline.total,
            cap: document.getElementById('waveStart').textContent,
            hidden: document.getElementById('resetSongStart').hidden
        })""")
        check("'0:00으로' 누르면 처음부터", reset["songStart"] == 0 and reset["cap"] == "시작 0:00" and reset["hidden"], reset)
        check("총 길이도 원래대로", abs(reset["total"] - base_total) <= 0.06, (reset, base_total))

        # 화면 캡처 — 0:45로 밀어 둔 상태 (앞부분 흐림 + 핸들 + '시작 0:45')
        page.locator("#wave").scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        wbox = page.locator("#wave").bounding_box()
        wy = wbox["y"] + wbox["height"] / 2
        ww = wbox["width"]
        page.mouse.move(wave_x(45.0 / dur), wy)
        page.mouse.down()
        page.wait_for_timeout(80)
        page.mouse.up()
        page.wait_for_timeout(200)
        shot_state = page.evaluate("() => ({ ss: window.__musicpick.state.songStart,"
                                   " cap: document.getElementById('waveStart').textContent })")
        check("캡처용 상태: 시작 %s" % shot_state["cap"],
              abs(shot_state["ss"] - 45) <= 0.4 and shot_state["cap"] == "시작 0:45", shot_state)
        page.evaluate("""() => { const w = document.getElementById('wave');
            window.scrollTo(0, w.getBoundingClientRect().top + window.scrollY - 170); }""")
        page.wait_for_timeout(2800)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-song-start.png"))

        # 이후 검사를 위해 0:00으로 되돌림
        page.evaluate("() => window.__musicpick.state && document.getElementById('resetSongStart').click()")
        page.wait_for_timeout(300)
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(150)

        # 박자 길이 변경
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='4']")
        page.wait_for_timeout(150)
        check("2번을 4박자로 → 3번 시각 0:12.0", item_times(page)[2] == "0:12.0", item_times(page))
        check("2번 행에 4박자 표시", page.eval_on_selector("#timeline .item:nth-child(2) .beats .on", "e => e.textContent") == "4")

        # 순서 변경
        page.click("#timeline .item:nth-child(2) [data-act='down']")
        page.wait_for_timeout(150)
        check("아래로 이동 → 순서 바뀜", item_labels(page)[1] == "깍지끼고 아래로 숙여주기", item_labels(page))
        page.click("#timeline .item:nth-child(3) [data-act='up']")
        page.wait_for_timeout(150)
        check("위로 이동 → 원래 순서", item_labels(page)[1] == "손목발목 돌려주기", item_labels(page))

        # ---------------------------------------------------------- 4b. 길게 눌러 끌어 순서 바꾸기
        section("4b. 길게 눌러 끌어 순서 바꾸기 (마우스 · 터치)")
        check("끌기 안내 문구 보임", page.is_visible("#tlTip"))
        check("⠿ 손잡이 표시", page.eval_on_selector_all("#timeline .grip", "e => e.length") == 4)

        before = item_labels(page)
        states_before = page.evaluate("() => window.__musicpick.state.items.map(i => i.cueId)")
        page.evaluate("() => document.querySelector('#timeline .item').scrollIntoView({block:'center'})")
        page.wait_for_timeout(300)

        # 마우스로 1번 카드 꾹 눌렀다가 2번 카드 아래로 끌기
        x1, y1, b1 = grip_point(page, 0)
        x2, y2, b2 = center(page, "#timeline .item", 1)
        page.mouse.move(x1, y1)
        page.mouse.down()
        page.wait_for_timeout(100)
        check("100ms에는 아직 안 들림 (짧은 누름)", page.eval_on_selector_all("#timeline .item.dragging", "e => e.length") == 0)
        page.wait_for_timeout(240)
        check("길게 누르면 카드가 들림", page.eval_on_selector_all("#timeline .item.dragging", "e => e.length") == 1,
              page.eval_on_selector_all("#timeline .item.dragging", "e => e.length"))
        check("끌리는 카드 그림자", page.eval_on_selector_all(".drag-ghost", "e => e.length") == 1)
        ghost_tr = page.eval_on_selector(".drag-ghost", "e => getComputedStyle(e).transform")
        check("끌리는 카드가 살짝 커짐 (scale 1.02)", "1.02" in ghost_tr.replace(" ", ""), ghost_tr)
        page.mouse.move(x2, b2["y"] + b2["height"] * 0.7, steps=10)
        page.wait_for_timeout(150)
        live = item_labels(page)
        check("끄는 중에 실시간으로 순서가 바뀜", live[0] == before[1] and live[1] == before[0], live)
        page.mouse.up()
        page.wait_for_timeout(250)
        check("놓으면 카드가 제자리", page.eval_on_selector_all(".drag-ghost, #timeline .item.dragging", "e => e.length") == 0)
        after = item_labels(page)
        check("놓은 뒤 순서가 그대로 남음", after[0] == before[1] and after[1] == before[0], after)
        check("state.items 순서도 바뀜", page.evaluate("() => window.__musicpick.state.items.map(i => i.cueId)") ==
              states_before[1:2] + states_before[0:1] + states_before[2:],
              (states_before, page.evaluate("() => window.__musicpick.state.items.map(i => i.cueId)")))
        check("순서 바꾸면 시각도 다시 계산", item_times(page)[0] == "0:06.0" and len(set(item_times(page))) == 4, item_times(page))
        check("끌기 뒤 가로 넘침 없음", no_h_overflow(page))

        # 버튼을 꾹 눌러도 끌기가 시작되지 않음
        page.locator("#timeline .item:nth-child(1) .beats button[data-beats='8']").scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        bx, by, _ = center(page, "#timeline .item:nth-child(1) .beats button[data-beats='8']")
        page.mouse.move(bx, by)
        page.mouse.down()
        page.wait_for_timeout(320)
        check("박자 버튼을 길게 눌러도 안 들림", page.eval_on_selector_all("#timeline .item.dragging", "e => e.length") == 0)
        page.mouse.up()
        page.wait_for_timeout(150)
        check("버튼 누름은 그대로 동작 (8박 적용)",
              page.eval_on_selector("#timeline .item:nth-child(1) .beats .on", "e => e.textContent") == "8",
              page.eval_on_selector("#timeline .item:nth-child(1) .beats", "e => e.textContent"))

        # 터치: 그냥 쓸면 스크롤, 길게 눌렀다 끌면 순서 이동
        cdp = page.context.new_cdp_session(page)
        cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1})
        page.evaluate("() => document.querySelector('#timeline .item').scrollIntoView({block:'center'})")
        page.wait_for_timeout(200)
        tx, ty, tb = grip_point(page, 1)
        y0 = page.evaluate("() => window.scrollY")
        cdp_touch(cdp, "touchStart", tx, ty)
        for k in range(1, 6):
            cdp_touch(cdp, "touchMove", tx, ty + k * 14)
            page.wait_for_timeout(16)
        cdp_touch(cdp, "touchEnd")
        page.wait_for_timeout(300)
        check("바로 쓸면 끌기 안 되고 화면이 스크롤됨",
              page.eval_on_selector_all("#timeline .item.dragging", "e => e.length") == 0 and
              abs(page.evaluate("() => window.scrollY") - y0) > 20,
              (y0, page.evaluate("() => window.scrollY")))

        page.evaluate("() => document.querySelector('#timeline .item').scrollIntoView({block:'center'})")
        page.wait_for_timeout(200)
        tb_before = item_labels(page)
        x1, y1, b1 = grip_point(page, 0)
        x2, y2, b2 = center(page, "#timeline .item", 2)
        cdp_touch(cdp, "touchStart", x1, y1)
        page.wait_for_timeout(330)
        check("터치로 길게 눌러도 카드가 들림", page.eval_on_selector_all("#timeline .item.dragging", "e => e.length") == 1)
        for k in range(1, 11):
            cdp_touch(cdp, "touchMove", x1, y1 + (y2 + b2["height"] * 0.3 - y1) * k / 10)
            page.wait_for_timeout(20)
        page.wait_for_timeout(150)
        check("터치로 끄는 중 순서 바뀜", item_labels(page)[2] == tb_before[0], item_labels(page))
        cdp_touch(cdp, "touchEnd")
        page.wait_for_timeout(300)
        tb_after = item_labels(page)
        check("터치로 놓으면 순서 저장", tb_after[2] == tb_before[0] and tb_after[0] == tb_before[1], (tb_before, tb_after))
        check("터치 끌기 뒤 state 반영",
              page.evaluate("() => window.__musicpick.state.items.map(i => i.cueId)").index("w01") == 2,
              page.evaluate("() => window.__musicpick.state.items.map(i => i.cueId)"))
        check("터치 끌기 뒤 남은 그림자 없음", page.eval_on_selector_all(".drag-ghost, #timeline .item.dragging", "e => e.length") == 0)
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(150)

        # 삭제
        page.wait_for_timeout(700)
        page.click("#timeline .item:nth-child(3) [data-act='del']")
        page.wait_for_timeout(150)
        check("구령 빼기 → 3개", page.eval_on_selector_all("#timeline .item", "e => e.length") == 3)

        # 요약
        check("총 길이 표시", page.inner_text("#sumTotal") != "0:00", page.inner_text("#sumTotal"))
        check("페이드 3초", page.inner_text("#sumFade") == "3초")

        # ---------------------------------------------------------- 5. 미리 듣기
        section("5. 미리 듣기 (덕킹 포함)")
        page.click("#playBtn")
        page.wait_for_timeout(1200)
        t1 = page.inner_text("#prevTime")
        playing = page.evaluate("() => !!window.__musicpick.state.playing")
        check("재생 중 표시", playing)
        check("재생 위치가 0:00보다 진행", t1 != "0:00", t1)
        pos1 = page.evaluate("() => window.__musicpick.state.playOffset")
        page.wait_for_timeout(900)
        pos2 = page.evaluate("() => window.__musicpick.state.playOffset")
        check("재생 위치가 계속 흐름", pos2 > pos1 + 0.3, "%s → %s" % (pos1, pos2))
        check("구령 개수 표시", "3개" in page.inner_text("#playerSub"), page.inner_text("#playerSub"))
        page.set_viewport_size({"width": 390, "height": 2080})
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(450)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-studio.png"))
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(250)
        page.click("#playBtn")
        page.wait_for_timeout(200)
        check("일시정지", page.evaluate("() => !window.__musicpick.state.playing"))

        # seek 이동
        page.evaluate("""() => {
            const s = document.getElementById('seek');
            s.value = 500; s.dispatchEvent(new Event('input', {bubbles:true}));
        }""")
        page.wait_for_timeout(150)
        check("탐색바로 이동", page.inner_text("#prevTime") != "0:00", page.inner_text("#prevTime"))

        # ---------------------------------------------------------- 5b. 실제 믹스 파형 분석
        section("5b. 믹스 결과 분석 (덕킹 · 페이드)")
        mix = page.evaluate("""async () => {
            const M = window.__musicpick;
            const saved = { items: M.state.items.slice(), bpm: M.state.bpm, start: M.state.start, duck: M.state.duck };
            M.state.bpm = 120;
            M.state.start = 6;
            M.state.items = [
                { cueId: 'w_start', beats: 8 },
                { cueId: 'w01', beats: 16 },
                { cueId: 'w02', beats: 16 },
                { cueId: 'w_end', beats: 8 }
            ];
            M.recompute();
            const tl = M.state.timeline;

            const sr = 44100, win = Math.floor(sr * 0.1);
            function lowBand(ch) {
                let sig = Float32Array.from(ch);
                const a = 1 - Math.exp(-2 * Math.PI * 150 / sr);
                for (let pass = 0; pass < 4; pass++) {
                    let y = 0;
                    for (let i = 0; i < sig.length; i++) { y += a * (sig[i] - y); sig[i] = y; }
                }
                return sig;
            }
            function series(sig) {
                const out = [];
                for (let i = 0; i + win <= sig.length; i += win) {
                    let s = 0;
                    for (let k = 0; k < win; k += 4) s += sig[i + k] * sig[i + k];
                    out.push(Math.sqrt(s / (win / 4)));
                }
                return out;
            }
            function mean(arr, a, b) {
                const lo = Math.floor(a * 10), hi = Math.max(lo + 1, Math.floor(b * 10));
                const v = arr.slice(Math.max(0, lo), Math.min(arr.length, hi));
                return v.reduce((x, y) => x + y, 0) / Math.max(1, v.length);
            }
            async function probe(duck) {
                M.state.duck = duck;
                const chans = await M.renderMix();
                const low = series(lowBand(chans[0]));
                const wide = series(chans[0]);
                return { low, wide };
            }

            const A = await probe(0.28);
            const B = await probe(0);          // 구령 때 노래를 완전히 끔 → 목소리만 남아 누설량 측정
            M.state.items = saved.items; M.state.bpm = saved.bpm; M.state.start = saved.start;
            M.state.duck = saved.duck; M.recompute();

            const cue1 = tl.items[1].start, cue2 = tl.items[2].start;
            return {
                before: mean(A.low, cue1 - 1.6, cue1 - 0.5),
                during: mean(A.low, cue1 + 0.3, cue1 + 0.9),
                duringMute: mean(B.low, cue1 + 0.3, cue1 + 0.9),
                beforeWide: mean(A.wide, cue1 - 1.6, cue1 - 0.5),
                duringWide: mean(A.wide, cue1 + 0.3, cue1 + 0.9),
                recovery: mean(A.low, cue1 + 3.0, cue2 - 1.0),
                body: mean(A.low, cue2 + 2.2, cue2 + 3.2),
                tail: mean(A.low, tl.total - 0.6, tl.total - 0.15),
                total: tl.total, items: tl.items.map(i => ({ start: i.start, cueId: i.cueId }))
            };
        }""")
        M_, D_ = mix["before"], mix["during"]
        leak2 = mix["duringMute"] ** 2
        music_during = math.sqrt(max(0.0, D_ * D_ - leak2))
        gain_est = music_during / max(1e-6, M_)
        check("렌더된 음원에서 구령 때 노래가 28%%로 (실측 %.0f%%)" % (gain_est * 100),
              0.16 <= gain_est <= 0.42, "before=%.4f during=%.4f leak=%.4f gain=%.3f" % (M_, D_, mix["duringMute"], gain_est))
        check("구령 목소리는 그 위에 또렷하게 (전 %.3f → 중 %.3f)" % (mix["beforeWide"], mix["duringWide"]),
              mix["duringWide"] > mix["beforeWide"] * 1.2, (mix["beforeWide"], mix["duringWide"]))
        check("구령 뒤 노래 볼륨 회복 (%.3f / 전 %.3f)" % (mix["recovery"], M_), mix["recovery"] > M_ * 0.7, mix["recovery"])
        check("끝이 페이드 아웃 (%.3f → %.3f)" % (mix["body"], mix["tail"]), mix["tail"] < mix["body"] * 0.45,
              "body=%.4f tail=%.4f" % (mix["body"], mix["tail"]))
        check("믹스 전체가 무음이 아님", max(mix["beforeWide"], mix["duringWide"]) > 0.05)

        # ---------------------------------------------------------- 5c. 구령 타이밍
        section("5c. 구령 타이밍 (박자에 0ms로 붙는가)")
        sync = page.evaluate("""async () => {
            const M = window.__musicpick;
            const savedItems = M.state.items.slice();
            const savedBpm = M.state.bpm, savedStart = M.state.start, savedDuck = M.state.duck;
            M.state.bpm = 120; M.state.start = 6; M.state.duck = 0.28;
            M.state.items = [
                { cueId: 'w_start', beats: 8 },
                { cueId: 'w01', beats: 16 },
                { cueId: 'w03', beats: 16 },
                { cueId: 'w_end', beats: 8 }
            ];
            M.recompute();
            const tl = M.state.timeline;

            /* 노래만 무음으로 바꿔 구령 목소리만 렌더 */
            const origBuffer = M.state.track.buffer;
            const dur = M.state.track.dur;
            const sr = 44100;
            const oc = new OfflineAudioContext(2, Math.ceil(dur * sr), sr);
            const silent = oc.createBuffer(2, Math.ceil(dur * sr), sr);
            M.state.track.buffer = silent;
            const chans = await M.renderMix();
            M.state.track.buffer = origBuffer;
            M.state.items = savedItems; M.state.bpm = savedBpm; M.state.start = savedStart;
            M.state.duck = savedDuck; M.recompute();

            const ch = chans[0];
            const win = Math.floor(sr * 0.005);   // 5ms
            function rms(a, b) {
                let s = 0, n = 0;
                for (let i = Math.floor(a * sr); i < Math.min(ch.length, Math.floor(b * sr)); i++) { s += ch[i] * ch[i]; n++; }
                return n ? Math.sqrt(s / n) : 0;
            }
            return tl.items.map(it => ({
                cueId: it.cueId, start: it.start,
                pre: rms(it.start - 0.20, it.start - 0.04),
                at: rms(it.start, it.start + 0.10),
                peak: rms(it.start, it.start + 0.45)
            }));
        }""")
        for row in sync:
            ok_time = row["at"] > max(0.004, row["peak"] * 0.18) and row["pre"] < max(0.002, row["peak"] * 0.12)
            check("구령 '%s' %.2f초에 정확히 시작 (전 %.4f → %.3f)" % (row["cueId"], row["start"], row["pre"], row["at"]),
                  ok_time, row)
        gaps = [round(sync[i + 1]["start"] - sync[i]["start"], 3) for i in range(len(sync) - 1)]
        expect_gaps = [4.0, 8.0, 8.0]   # 시작 8박=4초, 동작 16박=8초
        check("구령 간격이 박자와 일치 (%s)" % expect_gaps, gaps == expect_gaps, gaps)

        # ---------------------------------------------------------- 5d. 카드별 구령이 실제 소리로
        section("5d. 카드별 📣 구령 — 실제 믹스에서 함께 재생 · 덕킹")
        cnt = page.evaluate("""async () => {
            const M = window.__musicpick;
            const saved = { bpm: M.state.bpm, start: M.state.start, duck: M.state.duck };
            M.state.bpm = 120; M.state.start = 6; M.state.duck = 0.28;
            M.state.items = [
                { cueId: 'w_start', beats: 8 },
                { cueId: 'w01', beats: 16, countIn: true },
                { cueId: 'w02', beats: 16 },
                { cueId: 'w_end', beats: 8 }
            ];
            M.recompute();
            const tl = M.state.timeline;
            const it = tl.items[1];
            const own = M.state.durations['w01'], own2 = M.state.durations['w02'];
            const cdur = M.state.durations['w_count'];
            const sr = 44100;

            function lowBand(ch) {
                let sig = Float32Array.from(ch);
                const a = 1 - Math.exp(-2 * Math.PI * 150 / sr);
                for (let pass = 0; pass < 4; pass++) {
                    let y = 0;
                    for (let i = 0; i < sig.length; i++) { y += a * (sig[i] - y); sig[i] = y; }
                }
                return sig;
            }
            function series(sig) {
                const win = Math.floor(sr * 0.1), out = [];
                for (let i = 0; i + win <= sig.length; i += win) {
                    let s = 0;
                    for (let k = 0; k < win; k += 4) s += sig[i + k] * sig[i + k];
                    out.push(Math.sqrt(s / (win / 4)));
                }
                return out;
            }
            function mean(arr, a, b) {
                const lo = Math.floor(a * 10), hi = Math.max(lo + 1, Math.floor(b * 10));
                const v = arr.slice(Math.max(0, lo), Math.min(arr.length, hi));
                return v.reduce((x, y) => x + y, 0) / Math.max(1, v.length);
            }

            const A = await M.renderMix();                       // 실제 노래 + 덕킹(28%)
            M.state.duck = 1;
            const A0 = await M.renderMix();                      // 같은 노래, 덕킹만 끔 (같은 구간 비교용)
            M.state.duck = 0.28;
            const orig = M.state.track.buffer, dur = M.state.track.dur;
            const oc = new OfflineAudioContext(2, Math.ceil(dur * sr), sr);
            M.state.track.buffer = oc.createBuffer(2, Math.ceil(dur * sr), sr);   // 노래만 무음 → 목소리만
            const B = await M.renderMix();
            M.state.track.buffer = orig;
            M.state.bpm = saved.bpm; M.state.start = saved.start; M.state.duck = saved.duck;
            M.recompute();

            const lowA = series(lowBand(A[0]));
            const lowA0 = series(lowBand(A0[0]));
            const lowB = series(lowBand(B[0]));
            const voice = B[0];
            function rms(a, b) {
                let s = 0, n = 0;
                for (let i = Math.floor(a * sr); i < Math.min(voice.length, Math.floor(b * sr)); i++) { s += voice[i] * voice[i]; n++; }
                return n ? Math.sqrt(s / n) : 0;
            }
            const it2 = tl.items[2];
            return {
                start: it.start, countAt: it.countAt, countEnd: it.countEnd, cdur: cdur,
                musicBefore: mean(lowA, it.start - 1.4, it.start - 0.5),
                musicDuringCount: mean(lowA, it.countAt + 0.3, it.countAt + 0.9),
                musicDuringFull: mean(lowA0, it.countAt + 0.3, it.countAt + 0.9),
                leakDuringCount: mean(lowB, it.countAt + 0.3, it.countAt + 0.9),
                voiceAtName: rms(it.start, it.start + 0.4),
                voiceGap: rms(it.start + own + 0.02, it.countAt - 0.02),
                voiceAtCount: rms(it.countAt + 0.15, it.countAt + 0.6),
                voiceAfterCount: rms(it.countEnd + 0.25, it.countEnd + 0.9),
                voiceOffAfter: rms(it2.start + own2 + 0.15, it2.start + own2 + 0.8),
                total: tl.total
            };
        }""")
        leak2 = cnt["leakDuringCount"] ** 2
        gain_cnt = math.sqrt(max(0.0, cnt["musicDuringCount"] ** 2 - leak2)) / max(
            1e-6, math.sqrt(max(0.0, cnt["musicDuringFull"] ** 2 - leak2)))
        check("구령 소리 동안에도 노래가 줄어 있음 (설정 28%% · 실측 %.0f%%, 리미터로 조금 높게)" % (gain_cnt * 100),
              0.20 <= gain_cnt <= 0.55, cnt)
        check("이름과 구령 사이는 조용 (%.4f)" % cnt["voiceGap"],
              cnt["voiceGap"] < max(0.002, cnt["voiceAtName"] * 0.2), cnt)
        check("이름 뒤로 구령 소리가 이어짐 (%.4f)" % cnt["voiceAtCount"],
              cnt["voiceAtCount"] > max(0.004, cnt["voiceAtName"] * 0.3), cnt)
        check("구령이 끝나면 다시 조용 (%.4f)" % cnt["voiceAfterCount"],
              cnt["voiceAfterCount"] < max(0.002, cnt["voiceAtCount"] * 0.25), cnt)
        check("구령을 안 켠 카드에는 구령이 없음 (%.4f)" % cnt["voiceOffAfter"],
              cnt["voiceOffAfter"] < max(0.002, cnt["voiceAtCount"] * 0.25), cnt)
        check("구령 길이가 음성 파일과 같음 (%.2f초)" % cnt["cdur"],
              abs((cnt["countEnd"] - cnt["countAt"]) - cnt["cdur"]) < 0.01, cnt)

        # 카드 하나만 ▶ 미리 듣기 해도 이름 + 구령이 같이 나옴
        page.click("#timeline .item:nth-child(2) [data-act='play']")
        page.wait_for_timeout(800)
        check("카드 ▶ 미리 듣기도 카드별 구령 포함해 재생",
              page.evaluate("() => !!window.__musicpick.state.playing"))
        check("카드 ▶ 재생 중 JS 오류 없음", not errors, errors[:3])
        page.click("#playBtn")
        page.wait_for_timeout(200)
        check("카드 ▶ 미리 듣기 정지", page.evaluate("() => !window.__musicpick.state.playing"))

        # ---------------------------------------------------------- 5e. 노래 시작 위치(트림) 실제 오디오
        section("5e. 노래 시작 위치 — 렌더·미리듣기·길이")
        trim = page.evaluate("""async () => {
            const M = window.__musicpick;
            const s = M.state;
            const saved = { track: s.track, items: s.items.slice(), bpm: s.bpm, start: s.start, duck: s.duck,
                            tail: s.tail, fade: s.fade, songStart: s.songStart };
            const SR = 44100, DUR = 30;
            function buf(fill) {
                const n = Math.ceil(DUR * SR);
                const oc = new OfflineAudioContext(2, n, SR);
                const b = oc.createBuffer(2, n, SR);
                fill(b);
                return b;
            }
            function tone(d, from, len, freq, amp) {
                const i0 = Math.floor(from * SR), i1 = Math.min(d.length, Math.floor((from + len) * SR));
                for (let i = i0; i < i1; i++) d[i] += Math.sin(2 * Math.PI * freq * (i - i0) / SR) * amp;
            }
            function rms(arr, a, b) {
                let sum = 0, n = 0;
                for (let i = Math.floor(a * SR); i < Math.min(arr.length, Math.floor(b * SR)); i++) { sum += arr[i] * arr[i]; n++; }
                return n ? Math.sqrt(sum / n) : 0;
            }
            function setTrack(buffer, name) {
                s.track = { name: name, buffer: buffer, dur: buffer.duration, sr: SR, ch: 2 };
            }

            /* 1) 오른쪽 채널에만 20.0초 마커 → 노래 시작 위치만큼 앞당겨지는지 (구령 목소리는 L=R이라 상쇄) */
            const marker = buf(b => { tone(b.getChannelData(1), 20.0, 0.3, 660, 0.8); });
            setTrack(marker, 'marker');
            s.bpm = 120; s.start = 0; s.duck = 1; s.tail = 1; s.fade = 1;
            s.items = [{ cueId: 'w_start', beats: 16 }, { cueId: 'w01', beats: 16 }];

            async function markerAt(songStart) {
                s.songStart = songStart;
                M.recompute();
                const chans = await M.renderMix();
                const L = chans[0], R = chans[1];
                let peak = 0;
                for (let i = 0; i < L.length; i++) {
                    const v = Math.abs(R[i] - L[i]);
                    if (v > peak) peak = v;
                }
                /* 소리가 '시작하는' 지점 = 처음으로 충분히 커지는 순간 */
                const thr = peak * 0.3;
                let at = -1;
                for (let i = 0; i < L.length; i++) {
                    if (Math.abs(R[i] - L[i]) > thr) { at = i / SR; break; }
                }
                return { at: at, peak: peak, total: s.timeline.total, len: L.length / SR };
            }
            const m15 = await markerAt(15);
            const m187 = await markerAt(18.7);

            /* 2) 0:00이 아니라 0.35초 페이드인으로 시작하는지 (일정한 소리) */
            const flat = buf(b => {
                tone(b.getChannelData(0), 0, DUR, 220, 0.5);
                tone(b.getChannelData(1), 0, DUR, 220, 0.5);
            });
            setTrack(flat, 'flat');
            s.start = 6; s.items = [{ cueId: 'w_start', beats: 16 }, { cueId: 'w01', beats: 16 }];
            s.songStart = 5; M.recompute();
            const fch = await M.renderMix();
            const fade = {
                t0: rms(fch[0], 0.00, 0.05), t15: rms(fch[0], 0.15, 0.20),
                t30: rms(fch[0], 0.30, 0.35), t100: rms(fch[0], 1.00, 1.10),
                total: s.timeline.total
            };

            /* 3) 잘려 나간 앞부분(원곡 0~5초)은 렌더에 들어오지 않는지 */
            const headOnly = buf(b => {
                tone(b.getChannelData(0), 0, 5, 300, 0.6);
                tone(b.getChannelData(1), 0, 5, 300, 0.6);
            });
            setTrack(headOnly, 'head');
            s.start = 6;
            s.songStart = 0; M.recompute();
            const noTrim = rms((await M.renderMix())[0], 0.0, 2.0);
            s.songStart = 5; M.recompute();
            const head = { early: rms((await M.renderMix())[0], 0.0, 2.0), total: s.timeline.total };

            /* 4) 미리듣기와 저장(렌더)이 같은 지점에서 도는지 */
            setTrack(marker, 'marker');
            s.bpm = 120; s.start = 0; s.duck = 1; s.tail = 1; s.fade = 1;
            s.items = [{ cueId: 'w_start', beats: 16 }, { cueId: 'w01', beats: 16 }];
            s.songStart = 15; M.recompute();
            await M.renderMix();
            const gRender = Object.assign({}, M.lastGraph);
            M.playMix(0);
            const gPreview = Object.assign({}, M.lastGraph);
            const playing = !!s.playing;
            M.stopMix();
            M.playMix(3);
            const gSeek = Object.assign({}, M.lastGraph);
            M.stopMix();

            s.track = saved.track; s.items = saved.items; s.bpm = saved.bpm; s.start = saved.start;
            s.duck = saved.duck; s.tail = saved.tail; s.fade = saved.fade; s.songStart = saved.songStart;
            M.recompute();
            return { m15, m187, fade, head, noTrim, gRender, gPreview, gSeek, playing,
                     restored: s.songStart, restoredTotal: s.timeline.total };
        }""")
        check("노래 시작 15초이면 마커가 20-15=5.0초에 (%.2f초)" % trim["m15"]["at"],
              abs(trim["m15"]["at"] - 5.0) <= 0.03, trim["m15"])
        check("노래 시작 18.7초이면 마커가 1.3초에 (%.2f초)" % trim["m187"]["at"],
              abs(trim["m187"]["at"] - 1.3) <= 0.03, trim["m187"])
        check("렌더 길이가 총 길이와 같음 (%.2f / %.2f)" % (trim["m15"]["len"], trim["m15"]["total"]),
              abs(trim["m15"]["len"] - trim["m15"]["total"]) <= 0.02, trim["m15"])
        fd = trim["fade"]
        check("시작이 0.35초 페이드인 — 0초(%.3f) < 중간(%.3f) < 끝(%.3f)" % (fd["t0"], fd["t15"], fd["t100"]),
              fd["t0"] < fd["t15"] < fd["t30"] and fd["t15"] < fd["t100"] * 0.8, fd)
        check("페이드인 시작은 거의 무음 (%.3f)" % fd["t0"], fd["t0"] < fd["t100"] * 0.25, fd)
        check("페이드인 중간은 절반쯤 (%.2f)" % (fd["t15"] / max(1e-9, fd["t100"])),
              0.25 <= fd["t15"] / max(1e-9, fd["t100"]) <= 0.75, fd)
        check("0.35초 뒤에는 원래 크기 (%.3f / %.3f)" % (fd["t30"], fd["t100"]),
              fd["t30"] > fd["t100"] * 0.6, fd)
        check("잘린 앞부분(원곡 0~5초)은 렌더에 없음 (%.3f → %.3f)" % (trim["noTrim"], trim["head"]["early"]),
              trim["noTrim"] > 0.2 and trim["head"]["early"] < 0.02, trim["head"])
        check("미리듣기도 같은 지점(원곡 15초)에서 시작 (%s)" % trim["gPreview"].get("offset"),
              trim["playing"] and abs(trim["gPreview"]["offset"] - trim["gRender"]["offset"]) <= 1e-9
              and abs(trim["gPreview"]["offset"] - 15) <= 0.001, (trim["gRender"], trim["gPreview"]))
        check("미리듣기 길이·페이드인이 저장과 같음",
              abs(trim["gPreview"]["playDur"] - trim["gRender"]["playDur"]) <= 1e-9 and
              trim["gPreview"]["fadeIn"] is True and abs(trim["gPreview"]["fadeInSec"] - 0.35) < 1e-9,
              (trim["gRender"], trim["gPreview"]))
        check("중간(3초)부터 들을 때도 위치를 더해 잡음 (18.0초)",
              abs(trim["gSeek"]["offset"] - 18) <= 0.001, trim["gSeek"])
        check("테스트 뒤 상태 되돌림", abs(trim["restored"] - 0) <= 0.001, trim["restored"])

        # ---------------------------------------------------------- 5f. 노래 볼륨 (v14)
        section("5f. 노래 볼륨 슬라이더 (v14)")

        ui = page.evaluate("""() => {
            const r = document.getElementById('musicRange');
            const duck = document.getElementById('duckRange');
            const set = r.closest('.setting');
            return { exists: !!r, min: r.min, max: r.max, step: r.step, value: r.value,
                     val: document.getElementById('musicVal').textContent,
                     label: set.querySelector('.txt b').textContent.trim(),
                     desc: set.querySelector('.txt small').textContent.trim(),
                     aboveDuck: r.getBoundingClientRect().top < duck.getBoundingClientRect().top };
        }""")
        check("노래 볼륨 슬라이더 (60~180 · step 5 · 기본 100)",
              ui["exists"] and ui["min"] == "60" and ui["max"] == "180" and ui["step"] == "5" and ui["value"] == "100", ui)
        check("이름 '노래 볼륨' · 설명 '배경 음악 전체 크기…'",
              ui["label"] == "노래 볼륨" and "배경 음악 전체 크기" in ui["desc"], ui)
        check("'구령 때 노래 볼륨' 바로 위에 놓임", ui["aboveDuck"], ui)
        check("기본 표시 100%", ui["val"] == "100%", ui["val"])

        for vw in (360, 390):
            page.set_viewport_size({"width": vw, "height": 780 if vw == 360 else 844})
            page.wait_for_timeout(250)
            fitv = page.evaluate("""() => {
                const set = document.getElementById('musicRange').closest('.setting');
                const r = document.getElementById('musicRange').getBoundingClientRect();
                return { overflow: Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth),
                         rowOverflow: Math.max(0, set.scrollWidth - set.clientWidth),
                         right: Math.round(r.right), vw: window.innerWidth, w: Math.round(r.width) };
            }""")
            check("%dpx 노래 볼륨 줄 넘침 0px (슬라이더 %dpx)" % (vw, fitv["w"]),
                  fitv["overflow"] == 0 and fitv["rowOverflow"] == 0 and fitv["right"] <= fitv["vw"] - 8 and fitv["w"] >= 80,
                  fitv)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(250)

        vol = page.evaluate("""async () => {
            const M = window.__musicpick;
            const s = M.state;
            const saved = { track: s.track, items: s.items.slice(), bpm: s.bpm, start: s.start, tail: s.tail,
                            fade: s.fade, duck: s.duck, songStart: s.songStart, musicVol: s.musicVol };
            const SR = 44100, DUR = 12;
            function sine(amp) {
                const oc = new OfflineAudioContext(2, SR * DUR, SR);
                const b = oc.createBuffer(2, SR * DUR, SR);
                for (let c = 0; c < 2; c++) {
                    const d = b.getChannelData(c);
                    for (let i = 0; i < d.length; i++) d[i] = amp * Math.sin(2 * Math.PI * 220 * i / SR);
                }
                return b;
            }
            function stats(chans, a, b) {
                let peak = 0, clipped = 0, sum = 0, n = 0;
                for (const ch of chans) {
                    for (let i = 0; i < ch.length; i++) {
                        const v = Math.abs(ch[i]);
                        if (v > peak) peak = v;
                        if (v >= 0.999) clipped++;
                    }
                }
                const i0 = Math.floor(a * SR), i1 = Math.min(chans[0].length, Math.floor(b * SR));
                for (let i = i0; i < i1; i++) { const v = chans[0][i]; sum += v * v; n++; }
                return { peak: +peak.toFixed(4), clipped, rms: +Math.sqrt(sum / Math.max(1, n)).toFixed(5) };
            }
            /* 구령 1개(0~2.5초대) + 덕킹 끔 → 2.5~7.0초는 노래만, 페이드는 8초부터 */
            s.bpm = 120; s.start = 0; s.tail = 6; s.fade = 2; s.songStart = 0; s.duck = 1;
            s.items = [{ cueId: 'w_start', beats: 8 }];
            M.recompute();
            const win = [2.5, 7.0];

            /* 1) 작은 사인(0.2) — 리미터가 안 걸리는 크기에서 배율만 측정 */
            s.track = { name: 'sine', buffer: sine(0.2), dur: DUR, sr: SR, ch: 2 };
            M.recompute();
            s.musicVol = 1;   const q100 = stats(await M.renderMix(), win[0], win[1]);
            s.musicVol = 1.5; const q150 = stats(await M.renderMix(), win[0], win[1]);
            s.musicVol = 1.8; const q180 = stats(await M.renderMix(), win[0], win[1]);

            /* 2) 큰 사인(0.9) — 180%면 1.46까지 치솟으려는 소리를 리미터가 막는지 */
            s.track.buffer = sine(0.9);
            s.musicVol = 1;   const loud100 = stats(await M.renderMix(), 1, 8);
            s.musicVol = 1.8; const loud180 = stats(await M.renderMix(), 1, 8);

            /* 3) 실제 노래 180% — 찢어짐 0건 */
            s.track = saved.track;
            M.recompute();
            s.musicVol = 1;   const real100 = stats(await M.renderMix(), 0.5, s.timeline.total - 0.2);
            s.musicVol = 1.8; const real180 = stats(await M.renderMix(), 0.5, s.timeline.total - 0.2);

            /* 4) 덕킹 구간도 노래 볼륨에 비례하는지 (musicVol × duckRatio) */
            function lb(ch) {
                const sig = Float32Array.from(ch), a = 1 - Math.exp(-2 * Math.PI * 150 / SR);
                for (let p = 0; p < 4; p++) { let y = 0; for (let i = 0; i < sig.length; i++) { y += a * (sig[i] - y); sig[i] = y; } }
                return sig;
            }
            function rmsAt(sig, a, b) {
                const i0 = Math.floor(a * SR), i1 = Math.min(sig.length, Math.floor(b * SR));
                let sum = 0, n = 0;
                for (let i = i0; i < i1; i += 2) { sum += sig[i] * sig[i]; n++; }
                return Math.sqrt(sum / Math.max(1, n));
            }
            const cue = s.timeline.cueWindows[0];
            const w0 = cue.start + 0.35, w1 = cue.end - 0.15;
            s.duck = 0.28; s.musicVol = 1;
            const duckW100 = rmsAt(lb((await M.renderMix())[0]), w0, w1);
            s.musicVol = 1.5;
            const duckW150 = rmsAt(lb((await M.renderMix())[0]), w0, w1);
            s.duck = 0;                                 // 목소리만 남김 → 누설량
            const leakW = rmsAt(lb((await M.renderMix())[0]), w0, w1);
            const duckM100 = Math.sqrt(Math.max(0, duckW100 * duckW100 - leakW * leakW));
            const duckM150 = Math.sqrt(Math.max(0, duckW150 * duckW150 - leakW * leakW));
            const duck = { w100: duckW100, w150: duckW150, leak: leakW, m100: duckM100, m150: duckM150,
                           ratio: duckM150 / Math.max(1e-9, duckM100), cue: [cue.start, cue.end] };

            s.track = saved.track; s.items = saved.items; s.bpm = saved.bpm; s.start = saved.start;
            s.tail = saved.tail; s.fade = saved.fade; s.duck = saved.duck; s.songStart = saved.songStart;
            s.musicVol = saved.musicVol;
            M.recompute();
            return { q100, q150, q180, loud100, loud180, real100, real180, duck };
        }""")
        r15 = vol["q150"]["rms"] / vol["q100"]["rms"]
        r18 = vol["q180"]["rms"] / vol["q100"]["rms"]
        check("100%% 기준 RMS %.4f → 150%%에서 %.2f배 (%.4f)" % (vol["q100"]["rms"], r15, vol["q150"]["rms"]),
              1.45 <= r15 <= 1.55, vol)
        check("180%%에서 %.2f배" % r18, 1.74 <= r18 <= 1.86, vol)
        check("100/150/180%% 모두 클리핑 0건 (피크 %.2f / %.2f / %.2f)" %
              (vol["q100"]["peak"], vol["q150"]["peak"], vol["q180"]["peak"]),
              vol["q100"]["clipped"] == 0 and vol["q150"]["clipped"] == 0 and vol["q180"]["clipped"] == 0, vol)
        check("큰 소리 180%%도 리미터가 1.0 아래로 막음 (피크 %.3f < 1.0, 클리핑 %d건)" %
              (vol["loud180"]["peak"], vol["loud180"]["clipped"]),
              vol["loud180"]["peak"] < 0.99 and vol["loud180"]["clipped"] == 0 and
              vol["loud180"]["peak"] < vol["loud100"]["peak"] * 1.5, vol)
        check("실제 노래 180%%도 클리핑 0건 (RMS %.3f → %.3f)" % (vol["real100"]["rms"], vol["real180"]["rms"]),
              vol["real180"]["clipped"] == 0 and vol["real180"]["peak"] < 0.999 and
              vol["real180"]["rms"] > vol["real100"]["rms"] * 1.2, vol)
        dk = vol["duck"]
        check("구령 때 줄어든 노래도 150%%에서 1.5배 (%.4f → %.4f, %.2f배)" % (dk["m100"], dk["m150"], dk["ratio"]),
              1.42 <= dk["ratio"] <= 1.58, dk)
        graph = page.evaluate("""async () => {
            const M = window.__musicpick;
            M.state.musicVol = 1.5;
            await M.renderMix();
            const g = Object.assign({}, M.lastGraph);
            M.state.musicVol = 1;
            await M.renderMix();
            return g;
        }""")
        check("리미터 설정 (threshold -1.5 · knee 3 · ratio 12 · attack 0.003 · release 0.08)",
              abs(graph["limiter"]["threshold"] + 1.5) < 1e-6 and abs(graph["limiter"]["knee"] - 3) < 1e-6 and
              abs(graph["limiter"]["ratio"] - 12) < 1e-6 and abs(graph["limiter"]["attack"] - 0.003) < 1e-6 and
              abs(graph["limiter"]["release"] - 0.08) < 1e-6 and abs(graph["musicVol"] - 1.5) < 1e-6, graph)
        check("리미터 뒤 소프트클립 안전장치 (0.85까지 그대로 · 최대 0.99)",
              graph.get("safety", {}).get("knee") == 0.85 and graph.get("safety", {}).get("top") == 0.99, graph)

        # 재생 중에 슬라이더를 움직이면 끊김 없이 바로 커지는지
        page.evaluate("() => window.__musicpick.playMix(0)")
        page.wait_for_timeout(700)
        live0 = page.evaluate("() => ({ playing: !!window.__musicpick.state.playing, gain: window.__musicpick.mixVolume() })")
        check("미리 듣기 시작 · 노래 게인 1.00", live0["playing"] and live0["gain"] is not None and abs(live0["gain"] - 1) < 0.01, live0)
        page.evaluate("() => { const r = document.getElementById('musicRange'); r.value = '150'; r.dispatchEvent(new Event('input', {bubbles:true})); }")
        page.wait_for_timeout(350)
        live1 = page.evaluate("""() => ({ playing: !!window.__musicpick.state.playing,
            gain: window.__musicpick.mixVolume(), v: window.__musicpick.state.musicVol,
            label: document.getElementById('musicVal').textContent,
            sub: document.getElementById('playerSub').textContent,
            pos: window.__musicpick.state.playOffset })""")
        check("재생 중 150%%가 즉시 반영 (게인 %.3f · 재생 계속)" % (live1["gain"] or -1),
              live1["playing"] and abs(live1["gain"] - 1.5) < 0.03 and live1["pos"] > 0.5, live1)
        check("라벨 150% · 재생 정보 '노래 150%'",
              live1["label"] == "150%" and "노래 150%" in live1["sub"], live1)
        page.evaluate("() => { const r = document.getElementById('musicRange'); r.value = '100'; r.dispatchEvent(new Event('input', {bubbles:true})); }")
        page.wait_for_timeout(300)
        live2 = page.evaluate("() => ({ gain: window.__musicpick.mixVolume(), playing: !!window.__musicpick.state.playing })")
        check("100%로 되돌리면 게인도 1.00 · 계속 재생", abs(live2["gain"] - 1) < 0.03 and live2["playing"], live2)
        page.evaluate("() => window.__musicpick.stopMix()")
        page.wait_for_timeout(150)

        # 기기에 저장 → 다시 열어도 유지
        page.evaluate("() => { const r = document.getElementById('musicRange'); r.value = '160'; r.dispatchEvent(new Event('input', {bubbles:true})); }")
        page.wait_for_timeout(250)
        page.reload()
        page.wait_for_selector("#hubCards")
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        try:
            page.wait_for_function("() => document.getElementById('trackName').textContent.length > 0", timeout=20000)
        except Exception:
            pass
        page.wait_for_timeout(250)
        pers = page.evaluate("""() => ({ v: window.__musicpick.state.musicVol,
            label: document.getElementById('musicVal').textContent,
            slider: document.getElementById('musicRange').value,
            stored: JSON.parse(localStorage.getItem('musicpick:v1')).modes.warmup.musicVol })""")
        check("다시 열어도 노래 볼륨 160% 그대로",
              abs(pers["v"] - 1.6) < 1e-6 and pers["slider"] == "160" and pers["label"] == "160%" and
              abs(pers["stored"] - 1.6) < 1e-6, pers)
        check("노래 볼륨 조절 중 JS 오류 없음", not errors, errors[:3])

        # 보고용 캡처 — 노래 볼륨 150% 상태의 '미리 듣기 & 저장' 구역
        page.evaluate("() => { const r = document.getElementById('musicRange'); r.value = '150'; r.dispatchEvent(new Event('input', {bubbles:true})); }")
        page.wait_for_timeout(300)
        page.evaluate("""() => { const s = document.getElementById('step3');
            window.scrollTo(0, s.getBoundingClientRect().top + window.scrollY - 90); }""")
        page.wait_for_timeout(1200)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-volume-local.png"))
        check("노래 볼륨 캡처 저장 (music-pick-volume-local.png)",
              os.path.exists(os.path.join(SHOTS, "music-pick-volume-local.png")))
        page.evaluate("() => { const r = document.getElementById('musicRange'); r.value = '100'; r.dispatchEvent(new Event('input', {bubbles:true})); }")
        page.wait_for_timeout(200)

        # ---------------------------------------------------------- 6. 저장 (MP3 · WAV)
        section("6. 저장 — MP3 기본 · 이름 변경 · WAV")
        check("기본 저장 이름", page.input_value("#fileName").startswith("뮤직픽_음악몸풀기_"), page.input_value("#fileName"))
        check("기본 형식 MP3 고음질(192)", "on" in (page.get_attribute("#fmtSeg button[data-kbps='192']", "class") or ""))
        page.fill("#fileName", "테스트:음원/1")
        page.wait_for_timeout(150)
        check("파일 이름 미리보기 정리", page.inner_text("#fileNote") == "테스트 음원 1.mp3", page.inner_text("#fileNote"))
        check("MP3 저장 버튼 라벨", "MP3" in page.inner_text("#saveLabel"), page.inner_text("#saveLabel"))

        t0 = time.time()
        with page.expect_download(timeout=120000) as dl:
            page.click("#saveBtn")
        mp3 = dl.value
        dt = time.time() - t0
        mp3_path = os.path.join(TMP, "out.mp3")
        mp3.save_as(mp3_path)
        size = os.path.getsize(mp3_path)
        check("MP3 다운로드 완료 (%.1f초, %.0fKB)" % (dt, size / 1024), size > 60 * 1024, size)
        check("MP3 파일 이름 규칙", mp3.suggested_filename == "테스트 음원 1.mp3", mp3.suggested_filename)
        with open(mp3_path, "rb") as f:
            head = f.read(4)
        is_mp3 = head[:2] == b"\xff\xfb" or head[:3] == b"ID3" or head[:2] == b"\xff\xf3" or head[:2] == b"\xff\xfa"
        check("MP3 헤더 정상", is_mp3, head)
        # ffmpeg로 실제 MP3를 디코딩해 길이·채널 확인
        try:
            import imageio_ffmpeg
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ffmpeg_exe = "ffmpeg"
        probe = subprocess.run([ffmpeg_exe, "-hide_banner", "-i", mp3_path], capture_output=True, text=True)
        info = probe.stderr
        import re as _re
        dm = _re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", info)
        mp3_sec = (int(dm.group(1)) * 3600 + int(dm.group(2)) * 60 + float(dm.group(3))) if dm else -1
        timeline_total = page.evaluate("() => window.__musicpick.state.timeline.total")
        check("MP3 실제 길이 %.2f초 = 화면 총 길이 %.2f초" % (mp3_sec, timeline_total), abs(mp3_sec - timeline_total) < 0.4,
              (mp3_sec, timeline_total))
        check("MP3 44.1kHz 스테레오", "44100 Hz, stereo" in info, [l for l in info.splitlines() if "Audio:" in l])

        expect_kb = 192 * 1000 / 8 * page.evaluate("() => window.__musicpick.state.timeline.total")
        check("MP3 용량이 192kbps·길이와 맞음 (%.0fKB ≈ %.0fKB)" % (size / 1024, expect_kb / 1024),
              0.75 * expect_kb < size < 1.25 * expect_kb, (size, expect_kb))
        page.wait_for_timeout(300)
        check("저장 완료 안내", "저장했어요" in page.inner_text("#saveProgress") or "저장했어요" in page.inner_text("#toast"),
              page.inner_text("#toast"))

        # WAV
        page.click("#fmtSeg button[data-fmt='wav']")
        page.fill("#fileName", "테스트 음원 wav.mp3")
        page.wait_for_timeout(100)
        check("형식 바꾸면 확장자 표시 .wav", page.inner_text("#fileExt") == ".wav")
        with page.expect_download(timeout=120000) as dl2:
            page.click("#saveBtn")
        wav = dl2.value
        wav_path = os.path.join(TMP, "out.wav")
        wav.save_as(wav_path)
        with open(wav_path, "rb") as f:
            wh = f.read(12)
        with wave.open(wav_path) as w:
            wav_sec, wav_ch, wav_sr = w.getnframes() / w.getframerate(), w.getnchannels(), w.getframerate()
        check("WAV 다운로드 · 이름 규칙", wav.suggested_filename == "테스트 음원 wav.wav", wav.suggested_filename)
        check("WAV 헤더 RIFF/WAVE", wh[:4] == b"RIFF" and wh[8:12] == b"WAVE", wh)
        check("WAV 44.1kHz 스테레오 · 길이 %.1f초" % wav_sec, wav_sr == 44100 and wav_ch == 2 and 12 < wav_sec < 60,
              (wav_sr, wav_ch, wav_sec))
        check("WAV 길이 = 화면 총 길이", abs(wav_sec - page.evaluate("() => window.__musicpick.state.timeline.total")) < 1.0,
              (wav_sec, page.evaluate("() => window.__musicpick.state.timeline.total")))

        # 모드 전환 후에도 노래 유지
        page.click("#backBtn")
        page.wait_for_selector("#viewHome:not([hidden])")
        page.click("#hubCards .hub-card[data-mode='rope']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(300)
        check("줄넘기 스튜디오 · 초급 18", page.eval_on_selector_all("#cuePalette .chip", "e => e.length") == 18,
              page.eval_on_selector_all("#cuePalette .chip", "e => e.length"))
        check("줄넘기에도 바로 쓰는 구령 보임", page.is_visible("#quickCues .chip") and
              "3, 2, 1 GO!" in page.inner_text("#quickCues"), page.inner_text("#quickCues"))
        tabs_r = page.eval_on_selector_all("#groupTabs .tab", "els => els.map(e => e.textContent)")
        check("줄넘기 탭 4개 · 탭 줄 넘침 없음", len(tabs_r) == 4 and page.evaluate(
            "() => { const t = document.getElementById('groupTabs'); return t.scrollWidth <= t.clientWidth + 1; }"), tabs_r)
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(250)
        check("360px에서도 줄넘기 탭이 다 보임", page.evaluate(
            "() => { const t = document.getElementById('groupTabs'); return t.scrollWidth <= t.clientWidth + 1; }"),
              page.evaluate("() => { const t = document.getElementById('groupTabs'); return [t.scrollWidth, t.clientWidth]; }"))
        check("360px 가로 넘침 없음", no_h_overflow(page))
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        check("기본 순서 시작+마무리 2개", page.eval_on_selector_all("#timeline .item", "e => e.length") == 2)
        page.click("#addAllBtn")
        page.wait_for_timeout(300)
        check("초급 18개 모두 담기 → 20개", page.eval_on_selector_all("#timeline .item", "e => e.length") == 20,
              page.eval_on_selector_all("#timeline .item", "e => e.length"))
        check("'모아뛰기' 첫 초급 구령 담김", "모아뛰기" in item_labels(page), item_labels(page)[:4])

        # ---------------------------------------------------------- 6a. '스텝 시작' 구령 (v13)
        section("6a. 음악 줄넘기 '스텝 시작' 구령 (v13)")
        open_group(page, "start")
        chips = page.eval_on_selector_all(
            "#cuePalette .chip", "els => els.map(e => [e.dataset.cue, e.querySelector('span').textContent.trim()])")
        check("시작 탭에 시작 · 스텝 시작 · 마무리 3개", [c[0] for c in chips] == ["r_start", "r_step_start", "r_end"], chips)
        check("칩 이름: 시작 / 스텝 시작 / 마무리",
              [c[1] for c in chips] == ["시작", "스텝 시작", "마무리"], chips)
        check("'스텝 시작' 칩은 시작 색(kind-start)",
              "kind-start" in (page.get_attribute("#cuePalette .chip[data-cue='r_step_start']", "class") or ""))
        check("'스텝 시작' 칩 설명(툴팁)은 읽을 문장",
              page.get_attribute("#cuePalette .chip[data-cue='r_step_start']", "title") == "스텝 트레이닝을 시작하겠습니다",
              page.get_attribute("#cuePalette .chip[data-cue='r_step_start']", "title"))

        page.click("#clearList")
        page.wait_for_timeout(200)
        add_cue(page, "r_step_start")
        check("'스텝 시작' 누르면 타임라인 1개", page.eval_on_selector_all("#timeline .item", "e => e.length") == 1,
              item_labels(page))
        check("카드 이름 '스텝 시작 멘트'", item_labels(page)[0] == "스텝 시작 멘트", item_labels(page))
        check("담은 안내도 '스텝 시작'", "스텝 시작" in page.inner_text("#toast"), page.inner_text("#toast"))
        check("기본 8박 · 첫 시각 0:06.0", page.eval_on_selector(
            "#timeline .item:nth-child(1) .beats .on", "e => e.textContent") == "8" and item_times(page)[0] == "0:06.0",
              (page.eval_on_selector("#timeline .item:nth-child(1) .beats", "e => e.textContent"), item_times(page)))
        check("시작·마무리 카드에는 📣 구령 버튼 없음",
              page.eval_on_selector_all("#timeline .item .count-pill", "e => e.length") == 0)

        page.wait_for_function("() => window.__musicpick.state.durations.r_step_start > 0", timeout=30000)
        step_audio = page.evaluate("""async () => {
            const b = await (await fetch('audio/start_step.wav')).arrayBuffer();
            const ac = new (window.AudioContext || window.webkitAudioContext)();
            const buf = await ac.decodeAudioData(b.slice(0));
            const ch = buf.getChannelData(0);
            let peak = 0, sum = 0; const stride = 8;
            for (let i = 0; i < ch.length; i += stride) { const v = Math.abs(ch[i]); if (v > peak) peak = v; sum += v * v; }
            const rms = Math.sqrt(sum / Math.ceil(ch.length / stride));
            const head = Math.abs(ch[Math.floor(buf.sampleRate * 0.02)]);
            const dur = window.__musicpick.state.durations.r_step_start;
            await ac.close();
            return { sec: buf.duration, appSec: dur, rate: buf.sampleRate, peak, rms, head };
        }""")
        check("앱이 '스텝 시작' 음성을 읽음 (%.2f초)" % step_audio["appSec"],
              abs(step_audio["appSec"] - step_audio["sec"]) <= 0.01, step_audio)
        check("음성 길이 1.8초대 (원본 22050Hz는 2번 검사에서 확인)", 1.6 <= step_audio["sec"] <= 2.2, step_audio)
        check("실제로 소리가 남 (피크 %.2f · RMS %.3f)" % (step_audio["peak"], step_audio["rms"]),
              step_audio["peak"] > 0.8 and step_audio["rms"] > 0.1, step_audio)
        check("앞 무음 없이 바로 시작", step_audio["head"] > 0.002, step_audio["head"])

        # '시작' 과 '스텝 시작' 을 나란히 담으면 각자 다른 소리로
        add_cue(page, "r_start")
        both = page.evaluate("""() => ({
            items: window.__musicpick.state.items.map(i => i.cueId),
            labels: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent),
            a: window.__musicpick.state.durations.r_start,
            b: window.__musicpick.state.durations.r_step_start,
            times: [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent)
        })""")
        check("두 시작 멘트가 구분됨 (스텝 시작 멘트 / 시작 멘트)",
              both["labels"] == ["스텝 시작 멘트", "시작 멘트"], both["labels"])
        check("서로 다른 음성 파일 (%.2f초 / %.2f초)" % (both["b"], both["a"]),
              abs(both["a"] - 1.889) <= 0.02 and abs(both["b"] - 1.844) <= 0.02, both)
        check("두 번째 시각이 첫 음성만큼 밀림 (%s)" % both["times"], both["times"][1] != both["times"][0], both["times"])
        for w in (360, 390):
            page.set_viewport_size({"width": w, "height": 780 if w == 360 else 844})
            page.wait_for_timeout(250)
            check("%dpx 시작 탭 칩이 카드 안에 다 들어감" % w, no_h_overflow(page) and page.evaluate(
                "() => { const p = document.getElementById('cuePalette'); return p.scrollWidth <= p.clientWidth + 1; }"))
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(250)

        # 화면 캡처 — 시작 탭의 '스텝 시작' 칩 + 타임라인의 '스텝 시작 멘트' 카드
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(2800)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-step-start.png"))
        check("스텝 시작 캡처 저장", os.path.exists(os.path.join(SHOTS, "music-pick-step-start.png")))

        page.click("#backBtn")
        page.wait_for_timeout(200)
        check("스튜디오 JS 오류 없음", not errors, errors[:3])

        # ---------------------------------------------------------- 6b. 노래 기억 (IndexedDB)
        section("6b. 노래 기억 — 나우/앱을 꺼도 그대로")
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(400)
        check("모드 전환 뒤에도 노래 유지", page.is_visible("#trackBox"), page.inner_text("#trackName"))
        page.fill("#bpmInput", "128")
        page.dispatch_event("#bpmInput", "change")
        page.wait_for_timeout(200)

        rec = page.evaluate("""() => new Promise(res => {
            const r = indexedDB.open('musicpick_db', 1);
            r.onsuccess = () => {
                const db = r.result;
                const tx = db.transaction('tracks', 'readonly');
                const g = tx.objectStore('tracks').get('warmup');
                g.onsuccess = () => {
                    const v = g.result;
                    res(v ? { mode: v.mode, name: v.name, type: v.type, bytes: v.bytes.byteLength, savedAt: v.savedAt } : null);
                };
            };
            r.onerror = () => res(null);
        })""")
        check("IndexedDB musicpick_db/tracks에 warmup 노래 저장",
              bool(rec) and rec.get("mode") == "warmup" and rec.get("bytes", 0) > 100000, rec)
        check("저장한 파일 이름이 그대로", bool(rec) and rec.get("name") == os.path.basename(music), rec)

        # 노래 시작 위치도 앱을 껐다 켜도 그대로
        page.locator("#wave").scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        wb = page.locator("#wave").bounding_box()
        page.mouse.move(wb["x"] + wb["width"] * 0.375, wb["y"] + wb["height"] / 2)
        page.mouse.down()
        page.wait_for_timeout(80)
        page.mouse.up()
        page.wait_for_timeout(350)
        ss_before = page.evaluate("() => window.__musicpick.state.songStart")
        check("새로 고침 전 시작 위치 잡음 (%.1f초)" % ss_before, ss_before > 20, ss_before)

        page.reload()
        page.wait_for_selector("#hubCards")
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        try:
            page.wait_for_function("() => document.getElementById('trackName').textContent.length > 0", timeout=20000)
        except Exception:
            pass
        check("새로 고침 뒤 노래 자동 복원", page.is_visible("#trackBox") and page.inner_text("#trackName") != "",
              page.inner_text("#trackName"))
        check("복원된 노래 길이·형식 표시", "1분" in page.inner_text("#trackDur"), page.inner_text("#trackDur"))
        check("복원된 노래 파형 그림", page.evaluate("() => { const c = document.getElementById('wave'); return c.width > 100 && c.height > 20; }"))
        check("복원해도 저장해 둔 BPM 128 유지", page.input_value("#bpmInput") == "128", page.input_value("#bpmInput"))
        check("복원할 땐 박자 다시 찾지 않음", "찾는 중" not in page.inner_text("#bpmHint"), page.inner_text("#bpmHint"))
        restored = page.evaluate("""() => ({ ss: window.__musicpick.state.songStart,
            cap: document.getElementById('waveStart').textContent,
            stored: JSON.parse(localStorage.getItem('musicpick:v1')).modes.warmup.songStart })""")
        check("새로 고침 뒤에도 노래 시작 위치 그대로 (%.1f초)" % restored["ss"],
              abs(restored["ss"] - ss_before) <= 0.6 and abs(restored["stored"] - ss_before) <= 0.6, restored)
        check("파형 아래 표시도 그대로 (%s)" % restored["cap"],
              restored["cap"] == "시작 " + page.evaluate("() => window.MusicPickCore.fmtClock(%f)" % ss_before), restored)
        check("복원 후 재생 버튼 살아있음", page.evaluate("() => !document.getElementById('playBtn').disabled"))
        check("새로 고침 뒤에도 카드별 📣 구령이 켜져 있음", page.eval_on_selector(
            "#timeline .item:nth-child(2) .count-pill", "e => e.classList.contains('on')"),
              page.eval_on_selector_all("#timeline .item .count-pill", "els => els.map(e => e.textContent)"))
        rec_rope = page.evaluate("""() => new Promise(res => {
            const r = indexedDB.open('musicpick_db', 1);
            r.onsuccess = () => {
                const db = r.result;
                const g = db.transaction('tracks', 'readonly').objectStore('tracks').get('rope');
                g.onsuccess = () => res(g.result ? g.result.name : null);
            };
            r.onerror = () => res('err');
        })""")
        check("올리지 않은 모드(줄넘기)는 빈칸", rec_rope is None, rec_rope)

        # 바꾸기 → 새 파일로 교체되고 저장도 갱신
        music2 = make_music(os.path.join(TMP, "test-120bpm-short.wav"), 24.0, 120.0)
        page.set_input_files("#fileInput", music2)
        page.wait_for_timeout(1500)
        check("다른 파일로 바꾸면 이름 교체", page.inner_text("#trackName") == os.path.basename(music2), page.inner_text("#trackName"))
        check("새 곡을 올리면 노래 시작 위치는 0:00으로", page.evaluate("() => window.__musicpick.state.songStart") == 0 and
              page.inner_text("#waveStart") == "시작 0:00", page.inner_text("#waveStart"))
        rec2 = page.evaluate("""() => new Promise(res => {
            const r = indexedDB.open('musicpick_db', 1);
            r.onsuccess = () => {
                const db = r.result;
                const g = db.transaction('tracks', 'readonly').objectStore('tracks').get('warmup');
                g.onsuccess = () => res(g.result ? { name: g.result.name, bytes: g.result.bytes.byteLength } : null);
            };
            r.onerror = () => res(null);
        })""")
        check("바꾸면 IndexedDB도 덮어쓰기", bool(rec2) and rec2.get("name") == os.path.basename(music2), rec2)
        page.click("#backBtn")
        page.wait_for_selector("#viewHome:not([hidden])")
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(400)
        check("바꾼 노래도 유지", page.inner_text("#trackName") == os.path.basename(music2), page.inner_text("#trackName"))
        page.click("#backBtn")
        page.wait_for_timeout(200)
        check("노래 기억 테스트 중 JS 오류 없음", not errors, errors[:3])

        # ---------------------------------------------------------- 7. 데스크톱
        section("7. 데스크톱 (1280×800)")
        page.set_viewport_size({"width": 1280, "height": 800})
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards")
        check("데스크톱 가로 넘침 없음", no_h_overflow(page))
        boxes = page.eval_on_selector_all("#hubCards .hub-card", "els => els.map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width)]; })")
        check("데스크톱 홈 3카드: 몸풀기·줄넘기 한 줄 + 스텝트레이닝 전체 폭",
              len(boxes) == 3 and boxes[0][1] == boxes[1][1] and boxes[0][0] != boxes[1][0]
              and boxes[2][1] > boxes[0][1] and boxes[2][2] >= boxes[0][2] + boxes[1][2], boxes)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-desktop-home.png"))
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        check("데스크톱 스튜디오 넘침 없음", no_h_overflow(page))
        page.screenshot(path=os.path.join(SHOTS, "music-pick-desktop-studio.png"))

        # ---------------------------------------------------------- 8. 설치 페이지
        section("8. 설치 페이지")
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(BASE + "/install.html")
        page.wait_for_selector(".steps li")
        check("설치 안내 3단계", page.eval_on_selector_all(".steps li", "e => e.length") == 3)
        check("설치 페이지 넘침 없음", no_h_overflow(page))
        page.screenshot(path=os.path.join(SHOTS, "music-pick-install.png"), full_page=True)
        page.close()

        browser.close()
    httpd.shutdown()

    section("결과")
    passed = sum(1 for _, ok_, _ in results if ok_)
    total = len(results)
    print("%d / %d 통과" % (passed, total))
    for name, ok_, detail in results:
        if not ok_:
            print("  ✗ " + name + "  << " + str(detail))
    print("\n스크린샷:")
    for f in ("music-pick-home.png", "music-pick-studio.png", "music-pick-card-cue.png",
              "music-pick-song-start.png", "music-pick-precision.png", "music-pick-step-start.png",
              "music-pick-desktop-home.png", "music-pick-desktop-studio.png", "music-pick-install.png"):
        pth = os.path.join(SHOTS, f)
        if os.path.exists(pth):
            print("  %s  (%.0fKB)" % (pth, os.path.getsize(pth) / 1024))
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
