#!/usr/bin/env python3
"""🎵 뮤직픽 v18 검증 — 스텝트레이닝 ×2 효과음 7개(무릎×2 등) + 타임라인 1·2박

1) tests/index.html 단위 테스트(v18 박자 1·2박 · ×2 14개 테스트 포함) 전부 통과
2) 모바일(390×844) 홈: 3번째 카드 '효과음 29개' · '스텝트레이닝 14' · Patch 1.0.19 · 가로 넘침 0
3) 스텝트레이닝 탭: 효과음 버튼 14개(1개 │ ×2 두 칸 짝 정렬) · 이름 {바람,무릎 빡,발차기,손날,슉 피하기,주먹,킥}×2
4) 타임라인 카드 박자 버튼 1·2·4·8·16·32 (390·360px에서 카드 밖으로 넘치지 않음)
   → 1박·2박으로 줄이면 다음 카드 시각이 0.5초·1초씩 당겨짐 · 무릎×2는 1박 칸보다 길어도 끝까지 재생
5) 효과음 29개 디코딩·앞 무음·뒤 무음 확인 · ×2 7개는 두 번(약 0.95초 간격) 소리 남 · 피크 ≤ 0.99 · count_1234 200
6) 미리 듣기 · 오프라인 렌더 · MP3 저장 다운로드
7) 서비스 워커: musicpick-v18 · 효과음 mp3는 BG_AUDIO 프리캐시에 없음
8) 기존 모드(몸풀기·줄넘기) 유지 · 데스크톱(1280×800) 3카드

    python3 tests/verify-v18.py            # 로컬(http://127.0.0.1:8851)
    python3 tests/verify-v18.py --live     # 라이브(GitHub Pages)
"""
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
PORT = 8851
BASE = "https://djawodnjs123456-crypto.github.io/music-pick" if LIVE else "http://127.0.0.1:%d" % PORT
SHOTS = os.path.join(WS, "downloads")
os.makedirs(SHOTS, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="musicpick-v18-")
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
    music = make_music(os.path.join(TMP, "v18-test-120bpm.wav"), 40.0, 120.0)
    print("대상: %s (%s)" % (BASE, TAG), flush=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required", "--disable-dev-shm-usage"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        errors, bad_responses, fetched = [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" else None)
        page.on("response", lambda r: (bad_responses.append("%s %s" % (r.status, r.url)) if r.status >= 400 else None))
        page.on("request", lambda r: fetched.append(r.url))

        # ---------------------------------------------------------- 1. 단위 테스트
        if not LIVE:
            section("1. 단위 테스트 (tests/index.html)")
            page.goto(BASE + "/tests/index.html")
            page.wait_for_function("() => window.__testSummary", timeout=90000)
            summary = page.evaluate("() => window.__testSummary")
            check("단위 테스트 %d개 통과" % summary["total"], summary["failed"] == 0,
                  json.dumps(summary["failures"], ensure_ascii=False)[:900])
            check("테스트 페이지 JS 오류 없음", not errors, errors)
            errors.clear()
        else:
            section("1. 라이브 버전 확인")
            html = page.evaluate("async () => await (await fetch('%s/index.html?x=' + Date.now())).text()" % BASE)
            sw_txt = page.evaluate("async () => await (await fetch('%s/sw.js?x=' + Date.now())).text()" % BASE)
            check("라이브 index.html 에 Patch 1.0.18", "Patch 1.0.18" in html)
            check("라이브 index.html 스크립트 ?v=18", "js/core.js?v=18" in html and "js/app.js?v=18" in html)
            check("라이브 sw.js CACHE = musicpick-v18", "const CACHE = 'musicpick-v18'" in sw_txt)
            bg = sw_txt[sw_txt.find("const BG_AUDIO"):sw_txt.find("const BG_AUDIO") + sw_txt[sw_txt.find("const BG_AUDIO"):].find("];") + 2] if "const BG_AUDIO" in sw_txt else ""
            check("라이브 sw.js BG_AUDIO 프리캐시에 poomsae/step 없음 (count_1234.wav는 있음)",
                  bool(bg) and "poomsae_" not in bg and "step_" not in bg and "audio/count_1234.wav" in bg, bg[:200])

        # ---------------------------------------------------------- 2. 모바일 홈
        section("2. 모바일 홈 (390×844) — 3카드 배치")
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(400)
        check("홈 가로 넘침 없음", no_h_overflow(page))
        cards = page.eval_on_selector_all(
            "#hubCards .hub-card",
            "els => els.map(e => ({mode: e.dataset.mode, name: e.querySelector('.hub-name').textContent, sub: e.querySelector('.hub-sub').textContent}))")
        check("홈 카드 3개", len(cards) == 3, cards)
        check("카드 순서: 음악 몸풀기 → 음악 줄넘기 → 스텝트레이닝 & 음악품새",
              [c["mode"] for c in cards] == ["warmup", "rope", "step"] and
              [c["name"] for c in cards] == ["음악 몸풀기", "음악 줄넘기", "스텝트레이닝 & 음악품새"], cards)
        step_card_text = page.inner_text("#hubCards .hub-card[data-mode='step']")
        check("스텝 카드: 효과음 29개 · 스텝트레이닝 14 · 음악품새 15",
              "효과음 29개" in step_card_text and "스텝트레이닝 14" in step_card_text and "음악품새 15" in step_card_text, step_card_text)
        mboxes = page.eval_on_selector_all(
            "#hubCards .hub-card",
            "els => els.map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })")
        check("모바일: 3번째 카드가 맨 아래 전체 폭",
              len(mboxes) == 3 and mboxes[2][1] > mboxes[1][1] and mboxes[2][2] == mboxes[0][2], mboxes)
        patch = page.inner_text("#patchRefresh")
        sw_ver = page.evaluate("async () => { const t = await (await fetch('sw.js')).text(); const m = t.match(/CACHE = 'musicpick-v(\\d+)'/); return m ? m[1] : ''; }")
        check("패치 배지가 sw.js 캐시와 같은 버전 (Patch 1.0.%s)" % sw_ver, bool(sw_ver) and ("Patch 1.0.%s" % sw_ver) in patch, patch)
        scroll_h = page.evaluate("() => ({ sh: document.documentElement.scrollHeight, ih: window.innerHeight })")
        check("390×844에서 홈 3카드·배지가 한 화면에 보임", scroll_h["sh"] <= scroll_h["ih"] + 2, scroll_h)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v18-home-%s.png" % TAG), full_page=True)

        # ---------------------------------------------------------- 3. 스튜디오 진입
        section("3. 스튜디오 — 음악품새 ↔ 스텝트레이닝 탭 · 바로 쓰는 3, 2, 1 GO!")
        page.click("#hubCards .hub-card[data-mode='step']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(350)
        check("스튜디오 가로 넘침 없음", no_h_overflow(page))
        check("제목: 스텝트레이닝 & 음악품새",
              page.inner_text("#studioTitle") == "스텝트레이닝 & 음악품새", page.inner_text("#studioTitle"))
        tabs = page.eval_on_selector_all("#groupTabs .tab", "els => els.map(e => [e.dataset.group, e.textContent.trim(), e.classList.contains('on')])")
        check("탭 2개: 🥋 음악품새 · ⚡ 스텝트레이닝 (기본 음악품새)",
              tabs == [["poomsae", "🥋 음악품새", True], ["step", "⚡ 스텝트레이닝", False]], tabs)
        check("진입 직후 타임라인 비어 있음", page.eval_on_selector_all("#timeline .item", "els => els.length") == 0)
        check("빈 타임라인 안내 문구", "아직 담긴 효과음이 없어요" in page.inner_text("#timelineEmpty"), page.inner_text("#timelineEmpty"))
        check("자동 구령 없음 (state.items = [])", page.evaluate("() => window.__musicpick.state.items.length") == 0)

        # v18: 탭 위 '바로 쓰는 구령' 줄에 3, 2, 1 GO! 가 늘 보임
        quick = page.eval_on_selector_all("#quickCues .chip",
                                          "els => els.map(e => ({cue: e.dataset.cue, text: e.textContent, cls: e.className, title: e.title}))")
        check("바로 쓰는 구령 줄에 3, 2, 1 GO! 1개", len(quick) == 1 and "3, 2, 1 GO!" in quick[0]["text"], quick)
        check("스텝 구령 칩: data-cue=st_count · 노란 kind-cue · title 3, 2, 1 GO!",
              len(quick) == 1 and quick[0]["cue"] == "st_count" and "kind-cue" in quick[0]["cls"] and quick[0]["title"] == "3, 2, 1 GO!", quick)
        check("바로 쓰는 구령 줄이 보임", page.is_visible("#quickCues"))
        check("탭 그룹에 구령이 끼지 않음 (탭 2개 그대로)", len(tabs) == 2 and all("구령" not in t[1] for t in tabs), tabs)

        poom = page.eval_on_selector_all("#cuePalette .chip", "els => els.map(e => [e.dataset.cue, e.querySelector('span').textContent.trim()])")
        check("음악품새 효과음 버튼 15개", len(poom) == 15, len(poom))
        plabels = [x[1] for x in poom]
        check("효과음·음성 이름이 구분됨",
              all(any(lbl == n for lbl in plabels) for n in ["시작 (효과음)", "시작! (음성)", "준비 (효과음)", "준비! (음성)",
                                                              "바로 (효과음)", "바로! (음성)", "쉬어 (효과음)", "쉬어! (음성)"]),
              plabels)
        check("음악품새 탭 제목", page.inner_text("#paletteTitle") == "음악품새 효과음", page.inner_text("#paletteTitle"))
        check("스텝 2 제목도 '효과음 순서 짜기'", page.inner_text("#step2Title") == "효과음 순서 짜기", page.inner_text("#step2Title"))
        # 좁은 폰(360px)에서도 바로 쓰는 구령 줄·탭이 넘치지 않음
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(250)
        check("360px 가로 넘침 없음 (스텝 스튜디오)", no_h_overflow(page))
        qgeo = page.evaluate("""() => {
            const q = document.querySelector('#quickCues .chip');
            const row = q ? q.closest('.quick-row') : null;
            const r = q ? q.getBoundingClientRect() : null;
            return { visible: !!q && r.width > 0 && r.height > 0, left: r ? r.left : -1, right: r ? r.right : -1,
                     vw: window.innerWidth, rowH: row ? row.getBoundingClientRect().height : 0 };
        }""")
        check("360px에서 3, 2, 1 GO! 버튼이 화면 안에 다 보임",
              qgeo["visible"] and qgeo["left"] >= 0 and qgeo["right"] <= qgeo["vw"], qgeo)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.wait_for_timeout(250)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v18-poomsae-%s.png" % TAG))

        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(200)
        stepc = page.eval_on_selector_all("#cuePalette .chip", "els => els.map(e => [e.dataset.cue, e.querySelector('span').textContent.trim()])")
        check("스텝트레이닝 효과음 버튼 14개 (1개 7 + ×2 7)", len(stepc) == 14, len(stepc))
        check("스텝트레이닝 14개 순서·이름: 바람·바람×2·무릎 빡·무릎×2 … 킥·킥×2",
              stepc == [["s01", "바람"], ["s08", "바람×2"], ["s02", "무릎 빡"], ["s09", "무릎×2"],
                        ["s03", "발차기"], ["s10", "발차기×2"], ["s04", "손날"], ["s11", "손날×2"],
                        ["s05", "슉 피하기"], ["s12", "슉 피하기×2"], ["s06", "주먹"], ["s13", "주먹×2"],
                        ["s07", "킥"], ["s14", "킥×2"]], stepc)
        # 1개짜리 │ ×2 두 칸 짝 정렬: 같은 줄에 나란히, 두 칸 폭이 같고 카드 밖 넘침 없음
        pairgeo = page.evaluate("""() => {
            const box = document.getElementById('cuePalette');
            const chips = [...box.querySelectorAll('.chip')];
            const cs = getComputedStyle(box);
            const rects = chips.map(c => { const r = c.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.right)]; });
            return { display: cs.display, cols: cs.gridTemplateColumns.split(' ').length,
                     pairsAligned: rects.every((r, i) => i % 2 === 0 ? (rects[i+1] && rects[i+1][1] === r[1] && rects[i+1][0] > r[0]) : true),
                     x2cls: chips.filter(c => c.classList.contains('x2')).length, rects };
        }""")
        check("스텝 효과음 판: 2칸 짝 정렬 (1개짜리 │ ×2 같은 줄)",
              pairgeo["display"] == "grid" and pairgeo["cols"] == 2 and pairgeo["pairsAligned"], pairgeo)
        check("×2 칩 7개에만 x2 표시", pairgeo["x2cls"] == 7, pairgeo["x2cls"])
        page.evaluate("() => document.getElementById('cuePalette').scrollIntoView({block:'center'})")
        page.wait_for_timeout(150)
        if TAG == "live":
            page.screenshot(path=os.path.join(SHOTS, "music-pick-v18-step-live.png"))
        check("옛 효과음(찍기·기모으기·TIME'S UP 등) 사라짐",
              not any(k in " ".join(x[1] for x in stepc) for k in ["찍기", "기모으기", "TIME", "포트리스", "모기", "술래잡기"]), stepc)
        check("탭 제목: 스텝트레이닝 효과음", page.inner_text("#paletteTitle") == "스텝트레이닝 효과음", page.inner_text("#paletteTitle"))
        quick_step = page.eval_on_selector_all("#quickCues .chip", "els => els.map(e => ({cue: e.dataset.cue, text: e.textContent}))")
        check("스텝트레이닝 탭으로 바꿔도 3, 2, 1 GO! 버튼 그대로 보임",
              page.is_visible("#quickCues") and len(quick_step) == 1 and "3, 2, 1 GO!" in quick_step[0]["text"] and quick_step[0]["cue"] == "st_count", quick_step)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v18-step-%s.png" % TAG))

        # ---------------------------------------------------------- 4. 노래 업로드 → 자동 채움 없음
        section("4. 노래 올리기 — 자동 구령 없음 확인")
        page.set_input_files("#fileInput", music)
        page.wait_for_selector("#trackBox:not([hidden])", timeout=60000)
        page.wait_for_function("() => { const t = document.getElementById('bpmHint').textContent || ''; return t && t.indexOf('찾는 중') < 0; }", timeout=90000)
        page.wait_for_timeout(300)
        check("노래 업로드 성공", page.inner_text("#trackName") == os.path.basename(music), page.inner_text("#trackName"))
        check("노래를 올려도 타임라인은 그대로 빈 상태",
              page.evaluate("() => window.__musicpick.state.items.length") == 0 and
              page.eval_on_selector_all("#timeline .item", "els => els.length") == 0)
        check("저장·미리 듣기 버튼 아직 잠김",
              page.is_disabled("#saveBtn") and page.is_disabled("#stickyPlay") and page.is_disabled("#stickySave"))
        check("스텝 모드는 BPM 자동 감지 동작", "자동 감지" in page.inner_text("#bpmHint"), page.inner_text("#bpmHint"))
        # 이후 시각 검증은 정확한 120으로 고정
        page.fill("#bpmInput", "120")
        page.dispatch_event("#bpmInput", "change")
        page.wait_for_timeout(200)

        # ---------------------------------------------------------- 5. 두 탭에서 3,2,1 GO! · 효과음 담기
        section("5. 양쪽 탭에서 3, 2, 1 GO! 담기 · 두 묶음 섞기")
        check("서비스 워커 프리캐시에 효과음 mp3 없음", page.evaluate("""async () => {
            if (!('caches' in window)) return true;
            const keys = await caches.keys();
            for (const k of keys) {
                const reqs = await (await caches.open(k)).keys();
                if (reqs.some(r => /audio\\/(poomsae|step)_\\d+\\.mp3/.test(r.url))) return false;
            }
            return true;
        }"""))
        # (1) 스텝트레이닝 탭에서 3, 2, 1 GO! 클릭
        page.click("#quickCues .chip[data-cue='st_count']")
        page.wait_for_timeout(500)
        check("스텝트레이닝 탭에서 3, 2, 1 GO! 담김",
              page.evaluate("() => window.__musicpick.state.items.map(i => i.cueId)") == ["st_count"],
              page.evaluate("() => window.__musicpick.state.items"))
        page.wait_for_function("() => window.__musicpick.state.durations.st_count > 0", timeout=30000)
        # (2) 스텝 효과음 '무릎 빡' 담기
        page.click("#cuePalette .chip[data-cue='s02']")
        page.wait_for_timeout(500)
        # (3) 음악품새 탭으로 전환 → 버튼 그대로 → '바로! (음성)'과 3, 2, 1 GO! 담기
        page.click("#groupTabs .tab[data-group='poomsae']")
        page.wait_for_timeout(180)
        quick_poom = page.eval_on_selector_all("#quickCues .chip", "els => els.map(e => ({cue: e.dataset.cue, text: e.textContent}))")
        check("음악품새 탭으로 바꿔도 3, 2, 1 GO! 버튼 그대로 보임",
              page.is_visible("#quickCues") and len(quick_poom) == 1 and "3, 2, 1 GO!" in quick_poom[0]["text"], quick_poom)
        page.click("#cuePalette .chip[data-cue='p07']")
        page.wait_for_timeout(400)
        page.click("#quickCues .chip[data-cue='st_count']")
        page.wait_for_timeout(600)

        st = page.evaluate("""() => ({
            items: window.__musicpick.state.items.map(i => i.cueId),
            beats: window.__musicpick.state.items.map(i => i.beats),
            labels: [...document.querySelectorAll('#timeline .item strong')].map(e => e.textContent),
            times: [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent),
            durations: window.__musicpick.state.durations,
            countPills: document.querySelectorAll('#timeline .count-pill').length,
            anyCountIn: window.__musicpick.state.items.some(i => i.countIn),
            sumCues: document.getElementById('sumCues').textContent,
            sumCuesLabel: document.getElementById('sumCuesLabel').textContent,
            tl: (() => { const t = window.__musicpick.state.timeline; return {
                total: t.total, countItems: t.items.filter(x => x.cueId === 'st_count').map(x => ({start: x.start, voiceEnd: x.voiceEnd, dur: x.voiceDur, countAt: x.countAt}))
            }; })()
        })""")
        check("두 탭에서 담은 4개: st_count → s02 → p07 → st_count",
              st["items"] == ["st_count", "s02", "p07", "st_count"], st["items"])
        check("타임라인 이름: 구령 (3, 2, 1 GO!) · 무릎 빡 · 바로! (음성) · 구령 (3, 2, 1 GO!)",
              st["labels"] == ["구령 (3, 2, 1 GO!)", "무릎 빡", "바로! (음성)", "구령 (3, 2, 1 GO!)"], st["labels"])
        check("3, 2, 1 GO! 카드는 기본 4박", st["beats"][0] == 4 and st["beats"][3] == 4, st["beats"])
        check("세 소리 모두 디코딩됨 (길이 > 0)",
              all(st["durations"].get(k, 0) > 0.1 for k in ("st_count", "s02", "p07")), st["durations"])
        check("3, 2, 1 GO! 음성 길이 ≈1.81초 (count_1234.wav)", abs(st["durations"]["st_count"] - 1.8076) < 0.05, st["durations"].get("st_count"))
        check("효과음 길이: 무릎 빡 ≈0.30초 · 바로! ≈0.36초 (앞 무음 트림 반영)",
              abs(st["durations"]["s02"] - 0.30) < 0.08 and abs(st["durations"]["p07"] - 0.36) < 0.08,
              {k: st["durations"].get(k) for k in ("s02", "p07")})
        check("카드별 원투쓰리포 구령 토글 없음", st["countPills"] == 0 and not st["anyCountIn"], st["countPills"])
        ci = st["tl"]["countItems"]
        check("타임라인에 3, 2, 1 GO! 두 번 반영 (0:06.0 · 0:24.0)",
              len(ci) == 2 and abs(ci[0]["start"] - 6.0) < 0.01 and abs(ci[1]["start"] - 24.0) < 0.01, ci)
        check("3, 2, 1 GO! 카드 소리 끝 = 시작 + 1.81초 · 카드별 countIn 없음",
              abs(ci[0]["voiceEnd"] - (ci[0]["start"] + 1.8076)) < 0.02 and all(x["countAt"] is None for x in ci), ci)
        check("타임라인 시각이 순서대로 밀림 (0:06.0 → 0:08.0 → 0:16.0 → 0:24.0)",
              st["times"] == ["0:06.0", "0:08.0", "0:16.0", "0:24.0"], st["times"])
        check("요약 '효과음' 4개 표시", st["sumCuesLabel"] == "효과음" and st["sumCues"] == "4개", st)
        check("미리 듣기·저장 버튼 활성화",
              not page.is_disabled("#playBtn") and not page.is_disabled("#saveBtn") and not page.is_disabled("#stickyPlay"))
        check("count_1234.wav · step_02.mp3 · poomsae_07.mp3 요청되어 200으로 받아짐",
              any("audio/count_1234.wav" in u for u in fetched) and any("audio/step_02.mp3" in u for u in fetched) and
              any("audio/poomsae_07.mp3" in u for u in fetched), [u for u in fetched if "audio/" in u][-8:])
        check("받아진 효과음 mp3는 서비스 워커 런타임 캐시에 있음", page.evaluate("""async () => {
            if (!('serviceWorker' in navigator)) return true;
            if (!navigator.serviceWorker.controller) return true;
            const keys = await caches.keys();
            for (const k of keys) {
                const c = await caches.open(k);
                const hit = await c.match('audio/step_02.mp3');
                if (hit) return true;
            }
            return false;
        }"""))
        page.evaluate("() => document.getElementById('timeline').scrollIntoView({block:'center'})")
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v18-timeline-%s.png" % TAG))

        # ---------------------------------------------------------- 5a. 박자 1·2·4·8·16·32 · ×2 담기
        section("5a. 타임라인 카드 박자 1·2·4·8·16·32 · 무릎×2")
        bset = page.eval_on_selector_all("#timeline .item",
            "els => els.map(e => [...e.querySelectorAll('.beats button')].map(b => b.textContent))")
        check("4개 카드 모두 박자 버튼 6개: 1·2·4·8·16·32",
              len(bset) == 4 and all(row == ["1", "2", "4", "8", "16", "32"] for row in bset), bset)
        bfit = page.evaluate("""() => {
            const out = [];
            for (const it of document.querySelectorAll('#timeline .item')) {
                const ir = it.getBoundingClientRect();
                const br = it.querySelector('.beats').getBoundingClientRect();
                const rb = it.querySelector('.row-btns').getBoundingClientRect();
                out.push({ w: Math.round(ir.width), beatsR: Math.round(br.right - ir.right), rowL: Math.round(rb.left - br.right),
                           rowOverflow: Math.round(rb.right - ir.right), overlap: rb.left < br.right });
            }
            return out;
        }""")
        check("390px: 박자 6버튼이 카드 안에 다 들어감 (버튼줄과 겹침·넘침 없음)",
              all(f["beatsR"] <= 0 and f["rowOverflow"] <= 0 and not f["overlap"] for f in bfit), bfit)
        # 2번 카드(무릎 빡)를 1박 → 2박 → 다시 16박
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='1']")
        page.wait_for_timeout(200)
        t1 = page.evaluate("() => [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent)")
        check("무릎 빡을 1박(0.5초)으로 → 다음 카드가 0:08.5로 당겨짐", t1 == ["0:06.0", "0:08.0", "0:08.5", "0:16.5"], t1)
        check("1박 버튼이 선택 표시", page.eval_on_selector("#timeline .item:nth-child(2) .beats .on", "e => e.textContent") == "1")
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='2']")
        page.wait_for_timeout(200)
        t2 = page.evaluate("() => [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent)")
        check("2박(1초)으로 → 다음 카드가 0:09.0", t2 == ["0:06.0", "0:08.0", "0:09.0", "0:17.0"], t2)
        page.click("#timeline .item:nth-child(2) [data-act='beats'][data-beats='16']")
        page.wait_for_timeout(200)
        t3 = page.evaluate("() => [...document.querySelectorAll('#timeline .item .time')].map(e => e.textContent)")
        check("16박으로 되돌리면 0:16.0으로 복귀", t3 == ["0:06.0", "0:08.0", "0:16.0", "0:24.0"], t3)
        # 360px에서도 6버튼이 카드 안에
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(250)
        bfit360 = page.evaluate("""() => {
            const out = [];
            for (const it of document.querySelectorAll('#timeline .item')) {
                const ir = it.getBoundingClientRect();
                const br = it.querySelector('.beats').getBoundingClientRect();
                const rb = it.querySelector('.row-btns').getBoundingClientRect();
                out.push({ beatsR: Math.round(br.right - ir.right), rowOverflow: Math.round(rb.right - ir.right), overlap: rb.left < br.right,
                           ow: document.documentElement.scrollWidth - document.documentElement.clientWidth });
            }
            return out;
        }""")
        check("360px: 박자 6버튼 카드 안에 다 들어감 · 가로 넘침 0",
              all(f["beatsR"] <= 0 and f["rowOverflow"] <= 0 and not f["overlap"] and f["ow"] <= 1 for f in bfit360), bfit360)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        # ×2 효과음 '무릎×2' 담기 → 1박으로 줄여도 소리 길이만큼 총 길이에 반영
        page.evaluate("() => document.getElementById('step2').scrollIntoView({block:'start'})")
        page.click("#groupTabs .tab[data-group='step']")
        page.wait_for_timeout(150)
        check("스텝탭에 '무릎×2' 버튼 있음", page.eval_on_selector("#cuePalette .chip[data-cue='s09'] span", "e => e.textContent.trim()") == "무릎×2")
        page.click("#cuePalette .chip[data-cue='s09']")
        page.wait_for_function("() => window.__musicpick.state.durations.s09 > 0", timeout=30000)
        page.wait_for_timeout(300)
        x2info = page.evaluate("""() => {
            const M = window.__musicpick;
            const it = document.querySelector('#timeline .item:last-child');
            const name = it.querySelector('strong').textContent;
            const idx = M.state.items.length - 1;
            const before = { start: M.state.timeline.items[idx].start, voiceEnd: M.state.timeline.items[idx].voiceEnd, dur: M.state.durations.s09 };
            it.querySelector("[data-act='beats'][data-beats='1']").click();
            const tl = M.state.timeline;
            const after = { beats: M.state.items[idx].beats, start: tl.items[idx].start, voiceEnd: tl.items[idx].voiceEnd,
                            programEnd: tl.programEnd, total: tl.total };
            return { name, before, after };
        }""")
        check("'무릎×2' 카드 이름 · 길이 ≈1.25초", x2info["name"] == "무릎×2" and 1.2 <= x2info["before"]["dur"] <= 1.3,
              x2info)
        check("'무릎×2'를 1박(0.5초)으로 줄여도 1.25초 소리가 총 길이(programEnd)에 반영",
              x2info["after"]["beats"] == 1 and abs(x2info["after"]["programEnd"] - x2info["after"]["voiceEnd"]) < 0.02
              and x2info["after"]["voiceEnd"] > x2info["after"]["start"] + 1.2, x2info)
        page.click("#timeline .item:last-child [data-act='del']")
        page.wait_for_timeout(250)
        check("무릎×2 빼고 원래 4개 카드로 복귀",
              page.evaluate("() => window.__musicpick.state.items.map(i => i.cueId)") == ["st_count", "s02", "p07", "st_count"])
        page.click("#groupTabs .tab[data-group='poomsae']")
        page.wait_for_timeout(120)

        # ---------------------------------------------------------- 5b. 효과음 29개 + count_1234 오디오 분석
        section("5b. 효과음 29개 · count_1234.wav 디코딩 확인")
        aud = page.evaluate("""async () => {
            const files = [];
            for (let i = 1; i <= 15; i++) files.push('poomsae_' + String(i).padStart(2, '0'));
            for (let i = 1; i <= 14; i++) files.push('step_' + String(i).padStart(2, '0'));
            const AC = new (window.AudioContext || window.webkitAudioContext)();
            const out = [];
            for (const name of files) {
                const res = await fetch('audio/' + name + '.mp3');
                if (!res.ok) { out.push({ name, ok: false, status: res.status }); continue; }
                const audio = await AC.decodeAudioData(await res.arrayBuffer());
                const sr = audio.sampleRate, len = audio.length, ch = audio.numberOfChannels;
                const data = audio.getChannelData(0);
                let peak = 0;
                for (let i = 0; i < len; i++) { const v = Math.abs(data[i]); if (v > peak) peak = v; }
                const win = Math.max(1, Math.floor(sr * 0.005));
                const nf = Math.floor(len / win);
                const env = new Float32Array(nf);
                let onset = -1, last = -1;
                for (let f = 0; f < nf; f++) {
                    let m = 0; const base = f * win;
                    for (let i = 0; i < win; i++) { const v = Math.abs(data[base + i]); if (v > m) m = v; }
                    env[f] = m;
                    if (onset < 0 && m > peak * 0.01) onset = f * 5;
                    if (m > peak * 0.0056) last = (f + 1) * 5;
                }
                const runs = []; let st = -1;
                for (let f = 0; f < nf; f++) {
                    const hit = env[f] > peak * 0.2512;
                    if (hit && st < 0) st = f;
                    if (!hit && st >= 0) { runs.push([st * 5, f * 5]); st = -1; }
                }
                if (st >= 0) runs.push([st * 5, nf * 5]);
                out.push({ name, ok: true, sec: audio.duration, ch, sr, peak, onset, last, runs });
            }
            let count = null;
            const resC = await fetch('audio/count_1234.wav');
            if (resC.ok) {
                const ac = await AC.decodeAudioData(await resC.arrayBuffer());
                count = { ok: true, status: resC.status, sec: ac.duration, sr: ac.sampleRate, ch: ac.numberOfChannels };
            } else {
                count = { ok: false, status: resC.status };
            }
            try { AC.close(); } catch (e) {}
            return { files: out, count };
        }""")
        cnt_wav = aud["count"]
        aud = aud["files"]
        bad = [a for a in aud if not a.get("ok")]
        check("효과음 29개 모두 200 · 디코딩 성공", len(aud) == 29 and not bad, bad)
        ok_aud = [a for a in aud if a.get("ok")]
        step_aud = [a for a in ok_aud if a["name"].startswith("step_")]
        poom_aud = [a for a in ok_aud if a["name"].startswith("poomsae_")]
        check("스텝트레이닝 14개(1개 7 + ×2 7) · 음악품새 15개", len(step_aud) == 14 and len(poom_aud) == 15,
              [a["name"] for a in ok_aud])
        check("×2 7개 피크 ≤ 0.99 (디코딩 기준 · 클리핑 없음)",
              all(a["peak"] <= 0.99 for a in ok_aud if a["name"] in ("step_08", "step_09", "step_10", "step_11", "step_12", "step_13", "step_14")),
              [(a["name"], round(a["peak"], 3)) for a in ok_aud if a["name"].startswith("step_") and a["peak"] > 0.99])
        check("모두 44.1kHz로 디코딩", all(a["sr"] == 44100 for a in ok_aud), [(a["name"], a["sr"]) for a in ok_aud])
        check("29개 모두 바로 소리 시작 (앞 무음 60ms 이하)",
              all(0 <= a["onset"] <= 60 for a in ok_aud),
              [(a["name"], a["onset"]) for a in ok_aud if not (0 <= a["onset"] <= 60)])
        check("29개 모두 소리 끝이 파일 끝과 가까움 (뒤 무음 꼬리 250ms 이하)",
              all(a["sec"] - a["last"] / 1000 <= 0.25 for a in ok_aud),
              [(a["name"], round(a["sec"] - a["last"] / 1000, 3)) for a in ok_aud if a["sec"] - a["last"] / 1000 > 0.25])
        step1 = [a for a in step_aud if int(a["name"].split("_")[1]) <= 7]
        step2 = [a for a in step_aud if int(a["name"].split("_")[1]) >= 8]
        check("스텝 1개짜리 7개 길이 0.2~0.7초 (길던 BGM·모음 제거)",
              len(step1) == 7 and all(0.2 <= a["sec"] <= 0.7 for a in step1), [(a["name"], round(a["sec"], 3)) for a in step1])
        check("스텝 ×2 7개 길이 1.2~1.7초 (1개 길이 + 약 0.95초)",
              len(step2) == 7 and all(1.2 <= a["sec"] <= 1.7 for a in step2), [(a["name"], round(a["sec"], 3)) for a in step2])
        s03 = next((a for a in step_aud if a["name"] == "step_03"), None)
        check("발차기(step_03)는 한 번만 — 큰 소리 구간 1개, 0.6초 이하",
              bool(s03) and len(s03["runs"]) == 1 and s03["sec"] < 0.6, s03)
        # ×2 7개: 큰 소리 구간이 앞뒤 두 덩어리, 두 번째 덩어리 시작이 첫 번째보다 약 0.95초(0.90~1.00) 뒤
        x2ok, x2det = True, []
        for a in step2:
            runs = a["runs"]
            gaps = [round((runs[i+1][0] - runs[i][0]) / 1000, 3) for i in range(len(runs) - 1)]
            # 가장 큰 소리 구간 두 덩어리(1% 이상 간격)만 추림
            big = []
            for r in runs:
                if not big or r[0] - big[-1][1] >= 100: big.append(list(r))
                else: big[-1][1] = r[1]
            okx = len(big) >= 2 and 0.90 <= (big[1][0] - big[0][0]) / 1000 <= 1.00
            if not okx: x2ok = False
            x2det.append((a["name"], big[:3], round(a["sec"], 3)))
        check("×2 7개 모두 두 번 소리 남 · 앞뒤 간격 ≈0.95초 (0.90~1.00)", x2ok, x2det)
        s09 = next((a for a in step2 if a["name"] == "step_09"), None)
        check("무릎×2(step_09) 길이 ≈1.25초 · 두 번 소리", bool(s09) and 1.20 <= s09["sec"] <= 1.30, s09)
        s01 = next((a for a in step_aud if a["name"] == "step_01"), None)
        s07 = next((a for a in step_aud if a["name"] == "step_07"), None)
        check("바람·킥도 0.5초 이하로 타이트 (%.2f초 · %.2f초)" % (s01["sec"] if s01 else -1, s07["sec"] if s07 else -1),
              bool(s01) and bool(s07) and s01["sec"] <= 0.5 and s07["sec"] <= 0.5, (s01, s07))
        check("음악품새 15개도 앞 무음 정리됨 (이전 0.4~1.1초 공백 제거)",
              all(a["onset"] <= 60 for a in poom_aud), [(a["name"], a["onset"]) for a in poom_aud])
        check("count_1234.wav 200 · 1.81초 · 모노 (3, 2, 1 GO! 음성)",
              cnt_wav.get("ok") and abs(cnt_wav["sec"] - 1.8076) < 0.05 and cnt_wav["ch"] == 1, cnt_wav)
        n_err0, n_bad0 = len(errors), len(bad_responses)
        gone = page.evaluate("""async () => {
            const out = {};
            for (const n of ['audio/step_15.mp3', 'audio/step_16.mp3', 'audio/step_29.mp3']) {
                const r = await fetch(n); out[n] = r.status;
            }
            return out;
        }""")
        # 위 404는 '삭제 확인'용으로 일부러 요청한 것이라 오류 목록에서 치워 둔다
        del bad_responses[n_bad0:]
        del errors[n_err0:]
        check("쓰지 않는 스텝 효과음(step_15~29) 삭제됨 — 요청 시 404",
              all(v == 404 for v in gone.values()), gone)

        # ---------------------------------------------------------- 6. 미리 듣기·렌더·MP3 저장
        section("6. 미리 듣기 · 디코딩 · 오프라인 렌더 · 3, 2, 1 GO! 목소리 · MP3 저장")
        page.click("#playBtn")
        page.wait_for_timeout(600)
        playing = page.evaluate("() => ({ playing: !!window.__musicpick.state.playing, title: document.getElementById('playerTitle').textContent, sub: document.getElementById('playerSub').textContent })")
        check("미리 듣기 재생 시작", playing["playing"] and playing["title"] == "재생 중…", playing)
        check("미리 듣기 표시: '효과음 4개'", "효과음 4개" in playing["sub"], playing)
        page.click("#playBtn")
        page.wait_for_timeout(200)
        check("미리 듣기 정지", page.evaluate("() => !!window.__musicpick.state.playing") is False)
        render = page.evaluate("""async () => {
            try {
                const chans = await window.__musicpick.renderMix();
                let max = 0;
                const a = chans[0];
                for (let i = 0; i < a.length; i += 97) { const v = Math.abs(a[i]); if (v > max) max = v; }
                return { ok: true, channels: chans.length, samples: a.length, seconds: a.length / 44100, max };
            } catch (e) { return { ok: false, err: String(e) }; }
        }""")
        check("오프라인 믹스 렌더 성공 (디코딩 오류 없음)", render["ok"] and render["max"] > 0.0005, render)
        tl_info = page.evaluate("() => { const t = window.__musicpick.state.timeline; return { total: t.total, anchor: t.anchor, bpm: t.bpm }; }")
        check("믹스 길이 ≈ 타임라인 총 길이(%.2f초, BPM %.1f)" % (tl_info["total"], tl_info["bpm"]),
              render["ok"] and tl_info["total"] > 10 and abs(render["seconds"] - tl_info["total"]) <= 0.6,
              (render.get("seconds"), tl_info))

        # 3, 2, 1 GO! 음성이 실제 믹스(MP3로 나가는 소리)에 그 시각에 들어가는지 — 노래만 무음으로 바꿔 목소리만 렌더
        voice = page.evaluate("""async () => {
            const M = window.__musicpick;
            const savedItems = M.state.items.slice();
            const savedBpm = M.state.bpm, savedStart = M.state.start, savedDuck = M.state.duck;
            M.state.bpm = 120; M.state.start = 6; M.state.duck = 0.28;
            M.state.items = [{ cueId: 'st_count', beats: 4 }, { cueId: 's02', beats: 8 }];
            M.recompute();
            const tl = M.state.timeline;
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
            function rms(a, b) {
                let s = 0, n = 0;
                for (let i = Math.floor(a * sr); i < Math.min(ch.length, Math.floor(b * sr)); i++) { s += ch[i] * ch[i]; n++; }
                return n ? Math.sqrt(s / n) : 0;
            }
            return {
                starts: tl.items.map(x => x.start),
                pre: rms(5.60, 5.95),
                count: rms(6.05, 7.70),
                gap: rms(7.86, 7.98),
                step: rms(8.01, 8.27),
                after: rms(9.0, 10.0)
            };
        }""")
        check("무음 노래 렌더: 0:06.0 전에는 조용 (%.4f)" % voice["pre"], voice["pre"] < 0.002, voice)
        check("무음 노래 렌더: 0:06.0~7.7초에 3, 2, 1 GO! 목소리 실제로 나옴 (%.4f)" % voice["count"], voice["count"] > 0.01, voice)
        check("무음 노래 렌더: 0:08.0 '무릎 빡' 효과음도 나옴 (%.4f)" % voice["step"], voice["step"] > 0.01, voice)
        check("무음 노래 렌더: 목소리 끝난 뒤는 조용 (%.4f)" % voice["after"], voice["after"] < 0.002, voice)

        # MP3 저장 (다운로드)
        page.fill("#fileName", "뮤직픽_스텝_321테스트")
        page.wait_for_timeout(150)
        t0 = time.time()
        with page.expect_download(timeout=120000) as dl:
            page.click("#saveBtn")
        mp3 = dl.value
        dt = time.time() - t0
        mp3_path = os.path.join(TMP, "step-v18.mp3")
        mp3.save_as(mp3_path)
        size = os.path.getsize(mp3_path)
        check("스텝 모드 MP3 다운로드 완료 (%.1f초, %.0fKB)" % (dt, size / 1024), size > 30 * 1024, size)
        check("MP3 파일 이름 규칙", mp3.suggested_filename == "뮤직픽_스텝_321테스트.mp3", mp3.suggested_filename)
        with open(mp3_path, "rb") as f:
            head = f.read(4)
        is_mp3 = head[:2] == b"\xff\xfb" or head[:3] == b"ID3" or head[:2] == b"\xff\xf3" or head[:2] == b"\xff\xfa"
        check("MP3 헤더 정상", is_mp3, head)
        try:
            import imageio_ffmpeg
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ffmpeg_exe = "ffmpeg"
        probe = subprocess.run([ffmpeg_exe, "-hide_banner", "-i", mp3_path], capture_output=True, text=True)
        dm = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", probe.stderr)
        mp3_sec = (int(dm.group(1)) * 3600 + int(dm.group(2)) * 60 + float(dm.group(3))) if dm else -1
        timeline_total = page.evaluate("() => window.__musicpick.state.timeline.total")
        check("MP3 실제 길이 %.2f초 = 화면 총 길이 %.2f초" % (mp3_sec, timeline_total),
              abs(mp3_sec - timeline_total) < 0.4, (mp3_sec, timeline_total))
        page.wait_for_timeout(300)
        check("스튜디오 JS 오류 없음", not errors, errors[:5])
        check("실패한 요청 없음", not bad_responses, bad_responses[:5])

        # ---------------------------------------------------------- 7. 기존 모드 유지
        section("7. 기존 모드(몸풀기·줄넘기) 동작 유지")
        page.click("#backBtn")
        page.wait_for_selector("#viewHome:not([hidden])")
        page.click("#hubCards .hub-card[data-mode='warmup']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(250)
        warm_n = page.eval_on_selector_all("#timeline .item", "els => els.length")
        warm_pills = page.eval_on_selector_all("#timeline .count-pill", "els => els.length")
        warm_quick = page.is_visible("#quickCues") and "3, 2, 1 GO!" in page.inner_text("#quickCues")
        check("몸풀기: 자동 순서 18개 유지", warm_n == 18, warm_n)
        check("몸풀기: 카드별 📣 구령 토글 그대로 (동작 16개)", warm_pills == 16, warm_pills)
        check("몸풀기: 바로 쓰는 구령 줄 그대로 (3, 2, 1 GO!)", warm_quick, page.inner_text("#quickCues"))
        check("몸풀기: 제목·라벨 원래대로", page.inner_text("#paletteTitle").endswith("구령") and page.inner_text("#step2Title") == "구령 순서 짜기",
              [page.inner_text("#paletteTitle"), page.inner_text("#step2Title")])
        check("몸풀기 card countCueId = w_count 유지", page.evaluate("() => window.MusicPickCore.countCueId('warmup')") == "w_count")
        page.click("#backBtn")
        page.wait_for_timeout(150)
        page.click("#hubCards .hub-card[data-mode='rope']")
        page.wait_for_selector("#viewStudio:not([hidden])")
        page.wait_for_timeout(250)
        check("줄넘기: 기본 순서 2개(시작+마무리) 유지", page.eval_on_selector_all("#timeline .item", "els => els.length") == 2)
        check("줄넘기: 바로 쓰는 구령 줄 그대로", page.is_visible("#quickCues") and "3, 2, 1 GO!" in page.inner_text("#quickCues"))
        page.click("#backBtn")
        page.wait_for_timeout(150)
        check("기존 모드 JS 오류 없음", not errors, errors[:5])

        # ---------------------------------------------------------- 8. 데스크톱
        section("8. 데스크톱 (1280×800)")
        page.set_viewport_size({"width": 1280, "height": 800})
        page.goto(BASE + "/index.html")
        page.wait_for_selector("#hubCards .hub-card")
        page.wait_for_timeout(300)
        check("데스크톱 가로 넘침 없음", no_h_overflow(page))
        boxes = page.eval_on_selector_all(
            "#hubCards .hub-card",
            "els => els.map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width)]; })")
        check("데스크톱: 3카드 — 몸풀기·줄넘기 같은 줄, 스텝트레이닝 아래 전체 폭",
              len(boxes) == 3 and boxes[0][1] == boxes[1][1] and boxes[0][0] != boxes[1][0]
              and boxes[2][1] > boxes[0][1] and boxes[2][2] >= boxes[0][2] + boxes[1][2], boxes)
        page.screenshot(path=os.path.join(SHOTS, "music-pick-v18-home-desktop-%s.png" % TAG))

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
    for f in ("music-pick-v18-home", "music-pick-v18-poomsae", "music-pick-v18-step",
              "music-pick-v18-timeline", "music-pick-v18-home-desktop"):
        pth = os.path.join(SHOTS, "%s-%s.png" % (f, TAG))
        if os.path.exists(pth):
            print("  %s  (%.0fKB)" % (pth, os.path.getsize(pth) / 1024))
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
