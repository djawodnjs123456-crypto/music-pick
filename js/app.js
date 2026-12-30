/*!
 * 🎵 뮤직픽 (MUSIC PICK) - app.js
 * 노래 올리기 → 박자·시작 시간 → 구령 순서 → 미리 듣기 → MP3/WAV 저장
 * 모든 처리는 브라우저(기기) 안에서만 이루어집니다.
 */
(function () {
  'use strict';

  var C = window.MusicPickCore;
  var STORE = 'musicpick:v1';
  var $ = function (id) { return document.getElementById(id); };
  var el = {};

  var state = {
    mode: null,
    track: null,              // { name, buffer, dur, sr, ch }
    wavePeaks: null,
    bpm: 120,
    start: 6,
    songStart: 0,           // 원곡에서 잘라 낸 시작 위치(초) — 완성본의 0:00
    tail: 3,
    fade: 3,
    duck: 0.28,
    musicVol: 1,           // 노래 전체 볼륨 (0.6 ~ 1.8) — 작은 노래는 키우고 큰 노래는 줄임
    items: [],
    durations: {},
    timeline: null,
    group: 'stand',
    fmt: 'mp3',
    kbps: 192,
    nameEdited: false,
    detecting: false
  };

  var cueCache = {};          // cueId -> AudioBuffer
  var cueLoading = {};        // cueId -> Promise
  var trackStore = { warmup: null, rope: null, step: null };   // 모드별로 올린 노래 기억
  var AC = null;
  var mixer = null;           // { sources:[], master, startedAt, from, raf, playing }
  var songPlayer = null;      // { src, startedAt, from, raf, playing }
  var tap = { active: false, taps: 0, raf: 0, lastRel: 0, dragging: false, dragEnded: false };   // v19: 🎙️ 노래 들으며 직접 찍기 · v20: 재생 바/이동
  var tapSeekTimer = 0;
  var tapLog = [];            // v20 검증용: 예약·즉시재생·취소 기록 (최근 160개)

  /* ---------------------------------------------------------- utils */
  function ac() {
    if (!AC) {
      var Ctx = window.AudioContext || window.webkitAudioContext;
      AC = new Ctx({ latencyHint: 'interactive' });
    }
    return AC;
  }
  function now() { return performance.now() / 1000; }
  function tick(ms) { return new Promise(function (r) { setTimeout(r, ms == null ? 0 : ms); }); }
  function raf(fn) { return requestAnimationFrame(fn); }
  function toast(msg, warn) {
    var t = $('toast');
    t.textContent = msg;
    t.className = 'on' + (warn ? ' warn' : '');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { t.className = ''; }, 2600);
  }
  function cueWord() {
    var m = C.getMode(state.mode);
    return (m && m.cueWord) || '구령';
  }
  function cueAudioWord() {
    return state.mode === 'step' ? '효과음' : '구령 음성';
  }
  /* v22: 카드 하나의 음량 배율 (item.vol, 기본 1 = 100%, 0 ~ 2) */
  function cardVol(item) {
    return C.itemVol(item);
  }
  function saveSettings() {
    try {
      var data = { fmt: state.fmt, kbps: state.kbps, modes: {} };
      Object.keys(C.MODES).forEach(function (m) {
        data.modes[m] = {
          bpm: state.mode === m ? state.bpm : undefined,
          start: state.mode === m ? state.start : undefined,
          songStart: state.mode === m ? state.songStart : undefined,
          tail: state.mode === m ? state.tail : undefined,
          fade: state.mode === m ? state.fade : undefined,
          duck: state.mode === m ? state.duck : undefined,
          musicVol: state.mode === m ? state.musicVol : undefined,
          items: state.mode === m ? state.items : undefined
        };
        // 이전에 저장한 다른 모드 값 유지
        var prev = saveSettings._cache && saveSettings._cache.modes && saveSettings._cache.modes[m];
        if (prev) {
          var cur = data.modes[m];
          Object.keys(cur).forEach(function (k) { if (cur[k] === undefined) cur[k] = prev[k]; });
        }
      });
      saveSettings._cache = data;
      localStorage.setItem(STORE, JSON.stringify(data));
    } catch (e) { /* 저장 실패는 조용히 무시 */ }
  }
  function loadSettings() {
    try {
      var raw = localStorage.getItem(STORE);
      if (!raw) return null;
      var data = JSON.parse(raw);
      /* v22: v21의 효과음별 음량(data.sfxVol)은 저장된 타임라인 카드(item.vol)로 옮깁니다.
         기존 타임라인·노래는 그대로 두고, 값이 바뀐 효과음이 있는 카드에만 vol을 붙입니다. */
      if (data.sfxVol && typeof data.sfxVol === 'object' && data.modes) {
        Object.keys(data.modes).forEach(function (m) {
          var md = data.modes[m];
          if (!md || !Array.isArray(md.items)) return;
          md.items.forEach(function (it) {
            if (!it || it.vol != null) return;
            if (Object.prototype.hasOwnProperty.call(data.sfxVol, it.cueId)) {
              var lv = C.clampSfxVol(data.sfxVol[it.cueId]);
              if (Math.abs(lv - 1) > 1e-6) it.vol = Math.round(lv * 100) / 100;
            }
          });
        });
        delete data.sfxVol;
      }
      saveSettings._cache = data;
      if (data.fmt) state.fmt = data.fmt;
      if (data.kbps) state.kbps = data.kbps;
      return data;
    } catch (e) { return null; }
  }

  /* ---------------------------------------------------------- cue audio */
  function loadCue(cueId) {
    if (cueCache[cueId]) return Promise.resolve(cueCache[cueId]);
    if (cueLoading[cueId]) return cueLoading[cueId];
    var cue = C.cueById(state.mode, cueId);
    if (!cue) return Promise.reject(new Error('없는 구령: ' + cueId));
    cueLoading[cueId] = fetch(cue.file)
      .then(function (res) {
        if (!res.ok) throw new Error('음성 파일을 불러오지 못했어요: ' + cue.file);
        return res.arrayBuffer();
      })
      .then(function (ab) { return ac().decodeAudioData(ab); })
      .then(function (buf) {
        cueCache[cueId] = buf;
        state.durations[cueId] = buf.duration;
        return buf;
      })
      .catch(function (err) {
        delete cueLoading[cueId];
        console.warn(err);
        throw err;
      });
    return cueLoading[cueId];
  }

  /* 화면에 필요한 구령부터 조용히 미리 받아 둡니다. */
  function warmCues() {
    var ids = state.items.map(function (i) { return i.cueId; });
    var countId = C.countCueId(state.mode);
    if (countId) ids.push(countId);      // 카드별 📣 구령은 늘 미리 받아 둡니다
    var mode = C.getMode(state.mode);
    if (mode) {
      mode.cues.forEach(function (c) { if (c.kind) ids.push(c.id); });
    }
    var seen = {};
    ids = ids.filter(function (id) {
      if (!id || seen[id] || cueCache[id] || cueLoading[id]) return false;
      seen[id] = 1; return true;
    });
    var i = 0;
    (function next() {
      if (i >= ids.length) return;
      var id = ids[i++];
      loadCue(id).then(function () {
        var used = state.items.some(function (it) { return it.cueId === id; }) ||
          (id === countId && usesCountIn());
        if (used) scheduleRecompute();
        setTimeout(next, 30);
      }).catch(function () { setTimeout(next, 30); });
    })();
  }

  /* ---------------------------------------------------------- timeline */
  /* 구령 음성이 하나씩 도착할 때마다 화면을 통째로 다시 그리면 느리고, 길게 누르던 카드도 사라집니다.
     잠깐 모아서 한 번만 다시 그립니다. */
  var recomputeTimer = 0;
  function scheduleRecompute() {
    if (recomputeTimer) return;
    recomputeTimer = setTimeout(function () {
      recomputeTimer = 0;
      recompute();
    }, 90);
  }

  function recompute() {
    if (!state.mode) return;
    function opts() {
      return {
        bpm: state.bpm,
        start: state.start,
        items: state.items,
        cueDur: state.durations,
        countCueId: C.countCueId(state.mode),
        tail: state.tail,
        fade: state.fade,
        audioDur: state.track ? state.track.dur : 0,
        songStart: state.songStart
      };
    }
    state.timeline = C.computeTimeline(opts());
    /* v19: 고정 시간 아이템이 섞이면 카드 순서도 시간순으로 맞춥니다 (끌고 있는 중에는 보류) */
    if (state.timeline.items.length > 1 && !(dnd && dnd.active)) {
      var ord = state.timeline.items.map(function (r) { return r.srcIndex; });
      var moved = ord.some(function (v, i) { return v !== i; });
      if (moved) {
        state.items = ord.map(function (i) { return state.items[i]; });
        state.timeline = C.computeTimeline(opts());
        saveSettings();
      }
    }
    renderTimeline();
    renderSummary();
    updateSongStartHint();
    drawWave();
  }

  /* 카드별 📣 구령을 붙일 수 있는 카드인가 (시작·마무리·구령 자체는 제외)
     카운트인 음성이 없는 모드(스텝트레이닝 & 음악품새)는 토글을 보여 주지 않습니다. */
  function isCountable(cue) {
    var cid = C.countCueId(state.mode);
    return !!cid && !!cue && !cue.kind && cue.id !== cid;
  }

  function usesCountIn() {
    return state.items.some(function (it) { return !!(it && it.countIn); });
  }

  function displayLabel(cue) {
    if (!cue) return '?';
    if (cue.kind === 'start') return cue.label + ' 멘트';
    if (cue.kind === 'end') return '마무리 멘트';
    return cue.label;
  }

  /* ---------------------------------------------------------- render: 타임라인 */
  function renderTimeline() {
    /* 끌고 있는 중에는 다시 그리지 않습니다(카드가 사라지면 끌기가 끊깁니다) */
    if (dnd && dnd.active) return;
    var ul = el.timeline;
    var tl = state.timeline;
    var frag = document.createDocumentFragment();
    var items = tl ? tl.items : [];

    el.timelineEmpty.hidden = items.length > 0;
    el.timelineCount.textContent = items.length + '개';
    if (el.timelineTip) el.timelineTip.hidden = items.length < 2;
    if (!items.length) {
      el.tlHint.textContent = '';
    } else if (tl && tl.overrun) {
      el.tlHint.textContent = '⚠️ 노래보다 길어 뒤가 잘려요';
      el.tlHint.className = 'hint warn';
    } else if (tl && tl.items.some(function (x) { return x.tight; })) {
      el.tlHint.textContent = '⚠️ 구령이 박자를 넘어 다음 동작과 겹쳐요';
      el.tlHint.className = 'hint warn';
    } else {
      el.tlHint.textContent = 'BPM ' + fmtBpm(state.bpm) + ' · 시작 ' + C.fmtClock(state.start);
      el.tlHint.className = 'hint';
    }

    items.forEach(function (it, i) {
      var cue = C.cueById(state.mode, it.cueId);
      var li = document.createElement('li');
      li.className = 'item';
      li.dataset.i = String(i);
      li.dataset.cue = it.cueId;

      var top = document.createElement('div');
      top.className = 'item-top';
      var grip = document.createElement('span');
      grip.className = 'grip';
      grip.textContent = '⠿';
      grip.title = '길게 눌러 끌면 순서를 바꿔요';
      grip.setAttribute('aria-hidden', 'true');
      var idx = document.createElement('span');
      idx.className = 'idx';
      idx.textContent = String(i + 1);
      var name = document.createElement('strong');
      name.textContent = displayLabel(cue);
      top.appendChild(grip); top.appendChild(idx); top.appendChild(name);

      /* 📣 구령 — 이름과 시각 사이 빈칸에 놓는 카드별 토글 */
      if (isCountable(cue)) {
        var on = !!(state.items[i] && state.items[i].countIn);
        var cbtn = document.createElement('button');
        cbtn.type = 'button';
        cbtn.className = 'count-pill' + (on ? ' on' : '');
        cbtn.dataset.act = 'countin';
        cbtn.setAttribute('aria-pressed', on ? 'true' : 'false');
        cbtn.setAttribute('aria-label', (on ? '구령 끄기' : '구령 켜기') + ' — ' + displayLabel(cue) + ' 뒤에 원 투 쓰리 포');
        cbtn.title = on ? '이 동작 뒤 구령을 끕니다' : '이 동작 뒤에 "원! 투! 쓰리! 포!"';
        cbtn.textContent = on ? '📣 구령 ✓' : '📣 구령';
        top.appendChild(cbtn);
      }

      /* v22: 🔊 카드 인라인 음량 슬라이더 — 스텝트레이닝 & 음악품새(효과음) 카드 윗줄, 효과음 이름과 시각 사이 (0~200%, step 5, 기본 100%)
         (몸풀기·줄넘기는 구령 이름과 📣 구령 버튼이 길어 카드 윗줄이 좁으므로 기존 그대로 둡니다) */
      if (state.mode === 'step') {
        top.classList.add('has-vol');
        var vpct = Math.round(cardVol(it) * 100);
        var vwrap = document.createElement('span');
        vwrap.className = 'vol-mini' + (vpct !== 100 ? ' changed' : '');
        var vico = document.createElement('span');
        vico.className = 'vol-ico';
        vico.textContent = '🔊';
        vico.setAttribute('aria-hidden', 'true');
        var vrng = document.createElement('input');
        vrng.type = 'range';
        vrng.min = '0'; vrng.max = '200'; vrng.step = '5';
        vrng.value = String(vpct);
        vrng.dataset.itemVol = String(i);
        vrng.style.setProperty('--p', (vpct / 2) + '%');
        vrng.setAttribute('aria-label', displayLabel(cue) + ' 음량');
        vrng.title = '음량 ' + vpct + '% (0~200%)';
        /* 슬라이더 조작이 카드 길게 눌러 끌기로 새지 않게 막습니다 */
        ['pointerdown', 'touchstart', 'mousedown', 'click'].forEach(function (evt) {
          vrng.addEventListener(evt, function (e) { e.stopPropagation(); });
        });
        var vp = document.createElement('span');
        vp.className = 'vol-pct';
        vp.textContent = vpct + '%';
        vwrap.appendChild(vico); vwrap.appendChild(vrng); vwrap.appendChild(vp);
        top.appendChild(vwrap);
      }

      var time = document.createElement('span');
      time.className = 'time';
      time.textContent = C.fmtTime(it.start);
      top.appendChild(time);

      var bot = document.createElement('div');
      bot.className = 'item-bot';

      /* v19: 박자 해제(고정 시간) — 박자 버튼은 모두 비활성 표시 + ⏱️ 배지·-0.1초/+0.1초 미세 조절 */
      var fixed = it.fixed === true || (it.beats == null && it.atSec != null);
      var beats = document.createElement('div');
      beats.className = 'beats' + (fixed ? ' is-fixed' : '');
      C.BEATS_OPTIONS.forEach(function (b) {
        var bb = document.createElement('button');
        bb.type = 'button';
        bb.textContent = b;
        bb.dataset.act = 'beats';
        bb.dataset.beats = String(b);
        if (!fixed && b === it.beats) bb.className = 'on';
        bb.title = fixed ? (b + '박자로 바꾸기 — 고정 시간을 풀고 박자에 맞춰요')
          : (b === it.beats ? (b + '박자 한 번 더 누르면 해제 → 이 시간대에 고정') : (b + '박자'));
        beats.appendChild(bb);
      });

      var btns = document.createElement('div');
      btns.className = 'row-btns';
      [['play', '▶', '여기서부터 미리 듣기'], ['up', '↑', '위로'], ['down', '↓', '아래로'], ['del', '✕', '빼기']].forEach(function (d) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'mini' + (d[0] === 'del' ? ' danger' : '');
        b.textContent = d[1];
        b.dataset.act = d[0];
        b.title = d[2];
        b.setAttribute('aria-label', d[2]);
        if (d[0] === 'up' && i === 0) b.disabled = true;
        if (d[0] === 'down' && i === items.length - 1) b.disabled = true;
        btns.appendChild(b);
      });

      bot.appendChild(beats);
      if (fixed) {
        var fctl = document.createElement('div');
        fctl.className = 'fixed-ctl';
        var badge = document.createElement('span');
        badge.className = 'fixed-badge';
        badge.textContent = '⏱️ ' + C.fmtSec2(it.start) + ' 고정';
        fctl.appendChild(badge);
        [['-0.1', '-0.1초', '0.1초 앞으로'], ['0.1', '+0.1초', '0.1초 뒤로']].forEach(function (d) {
          var nb = document.createElement('button');
          nb.type = 'button';
          nb.className = 'nudge';
          nb.dataset.act = 'nudge';
          nb.dataset.d = d[0];
          nb.textContent = d[1];
          nb.title = d[2];
          nb.setAttribute('aria-label', d[2]);
          fctl.appendChild(nb);
        });
        bot.appendChild(fctl);
      }
      bot.appendChild(btns);
      li.appendChild(top);
      li.appendChild(bot);
      frag.appendChild(li);
    });

    ul.innerHTML = '';
    ul.appendChild(frag);
  }

  /* ---------------------------------------------------------- 타임라인 끌어 순서 바꾸기
   * 모바일 터치와 마우스 모두: 카드를 220ms 길게 누르면 들리고, 끌면 순서가 바로 바뀝니다.
   * 길게 누르기 전에 손가락이 움직이면(8px) 끌기를 취소해 평소 스크롤을 그대로 둡니다.
   * 손잡이(⠿)를 잡으면 기다리지 않고 바로 끌 수 있습니다. */
  var DND_PRESS_MS = 220;
  var DND_TOL = 8;
  var dnd = null;
  var dndSuppressUntil = 0;

  function dndItemEls() {
    return Array.prototype.slice.call(el.timeline.querySelectorAll('.item'));
  }

  function dndIsControl(t) {
    return !!(t && t.closest && t.closest('button, input, select, textarea, a'));
  }

  function dndCancelPress() {
    if (dnd && dnd.timer) clearTimeout(dnd.timer);
    dnd = null;
  }

  function dndLift() {
    if (!dnd || dnd.active) return;
    var li = dnd.el;
    /* 그사이 구령 음성을 미리 받아 화면이 다시 그려졌으면 같은 순서의 카드를 찾아 잡습니다 */
    if (!li || !li.isConnected) {
      li = el.timeline.querySelector('.item[data-i="' + dnd.index + '"]');
      dnd.el = li;
    }
    if (!li || !li.parentNode) { dndCancelPress(); return; }
    if (dnd.timer) { clearTimeout(dnd.timer); dnd.timer = 0; }
    dnd.active = true;
    dnd.rect = li.getBoundingClientRect();
    dndSuppressUntil = now() + 0.5;

    var ghost = li.cloneNode(true);
    ghost.classList.remove('dragging');
    ghost.classList.add('drag-ghost');
    ghost.setAttribute('aria-hidden', 'true');
    ghost.style.width = dnd.rect.width + 'px';
    ghost.style.height = dnd.rect.height + 'px';
    ghost.style.left = dnd.rect.left + 'px';
    ghost.style.top = dnd.rect.top + 'px';
    document.body.appendChild(ghost);
    dnd.ghost = ghost;

    li.classList.add('dragging');
    document.body.classList.add('dnd-on');
    dndMove(dnd.point.x, dnd.point.y);
    if (navigator.vibrate) { try { navigator.vibrate(15); } catch (e) {} }
    toast('끌어서 놓으면 순서가 바뀌어요');
  }

  function dndMove(x, y) {
    if (!dnd || !dnd.active) return;
    var dy = y - dnd.point.y;
    dnd.ghost.style.transform = 'translate3d(0,' + dy + 'px,0) scale(1.02)';

    /* 화면 끝에 닿으면 자동으로 스크롤 */
    if (y < 80) window.scrollBy(0, -10);
    else if (y > window.innerHeight - 80) window.scrollBy(0, 10);

    /* 지금 손가락이 지나간 자리에 원래 카드(자리표시)를 옮겨 끼웁니다 */
    var els = dndItemEls();
    var target = null;
    for (var i = 0; i < els.length; i++) {
      if (els[i] === dnd.el) continue;
      var r = els[i].getBoundingClientRect();
      if (y < r.top + r.height / 2) { target = els[i]; break; }
    }
    if (target) {
      if (dnd.el.nextElementSibling !== target) el.timeline.insertBefore(dnd.el, target);
    } else if (el.timeline.lastElementChild !== dnd.el) {
      el.timeline.appendChild(dnd.el);
    }
  }

  function dndFinish(commit) {
    if (!dnd) return;
    var active = dnd.active;
    if (dnd.timer) clearTimeout(dnd.timer);
    if (!active) { dnd = null; return; }

    var order = dndItemEls().map(function (li) { return parseInt(li.dataset.i, 10); });
    if (dnd.ghost && dnd.ghost.parentNode) dnd.ghost.parentNode.removeChild(dnd.ghost);
    dnd.el.classList.remove('dragging');
    document.body.classList.remove('dnd-on');
    var moved = order.some(function (v, i) { return v !== i; });
    dnd = null;
    dndSuppressUntil = now() + 0.5;
    if (commit && moved) {
      var next = order.map(function (i) { return state.items[i]; }).filter(function (x) { return !!x; });
      if (next.length === state.items.length) {
        state.items = next;
        recompute(); saveSettings();
        toast('순서를 바꿨어요');
        return;
      }
    }
    if (!commit && moved) {
      /* 취소(브라우저가 제스처를 가져감) → 원래 순서로 되돌림 */
      var back = dndItemEls().sort(function (a, b) {
        return parseInt(a.dataset.i, 10) - parseInt(b.dataset.i, 10);
      });
      back.forEach(function (li) { el.timeline.appendChild(li); });
    }
    recompute();
  }

  function bindTimelineDrag() {
    var tl = el.timeline;

    function pressPoint(t) { return { x: t.clientX, y: t.clientY }; }

    /* --- 터치: 220ms 길게 누르면 들림, 그 전에 움직이면 스크롤 --- */
    tl.addEventListener('touchstart', function (e) {
      if (e.touches.length !== 1) return;
      var li = e.target.closest('.item');
      if (!li || !tl.contains(li)) return;
      var onGrip = !!e.target.closest('.grip');
      if (!onGrip && dndIsControl(e.target)) return;
      var t = e.touches[0];
      dndCancelPress();
      dnd = { el: li, index: parseInt(li.dataset.i, 10), point: pressPoint(t), timer: 0, active: false, touchId: t.identifier };
      if (onGrip) {
        e.preventDefault();
        dndLift();
        return;
      }
      dnd.timer = setTimeout(function () { dndLift(); }, DND_PRESS_MS);
    }, { passive: false });

    tl.addEventListener('touchmove', function (e) {
      if (!dnd) return;
      var t = null;
      for (var i = 0; i < e.touches.length; i++) {
        if (e.touches[i].identifier === dnd.touchId) { t = e.touches[i]; break; }
      }
      if (!t) return;
      if (!dnd.active) {
        var dx = t.clientX - dnd.point.x, dy = t.clientY - dnd.point.y;
        if (dx * dx + dy * dy > DND_TOL * DND_TOL) dndCancelPress();   // 스크롤 시작 → 끌기 아님
        return;
      }
      e.preventDefault();                                             // 끄는 동안 화면 스크롤 막기
      dndMove(t.clientX, t.clientY);
    }, { passive: false });

    tl.addEventListener('touchend', function () { if (dnd) dndFinish(true); });
    tl.addEventListener('touchcancel', function () { if (dnd) dndFinish(false); });

    /* --- 마우스: 카드를 220ms 누르면 들림, 손잡이는 바로 --- */
    tl.addEventListener('mousedown', function (e) {
        if (e.button !== 0) return;
      var li = e.target.closest('.item');
      if (!li || !tl.contains(li)) return;
      var onGrip = !!e.target.closest('.grip');
      if (!onGrip && dndIsControl(e.target)) return;
      dndCancelPress();
      dnd = { el: li, index: parseInt(li.dataset.i, 10), point: pressPoint(e), timer: 0, active: false, touchId: null };
      if (onGrip) { e.preventDefault(); dndLift(); return; }
      dnd.timer = setTimeout(function () { dndLift(); }, DND_PRESS_MS);
    });

    document.addEventListener('mousemove', function (e) {
      if (!dnd) return;
      if (!dnd.active) {
        var dx = e.clientX - dnd.point.x, dy = e.clientY - dnd.point.y;
        if (dx * dx + dy * dy > DND_TOL * DND_TOL) dndCancelPress();
        return;
      }
      e.preventDefault();
      dndMove(e.clientX, e.clientY);
    });

    document.addEventListener('mouseup', function () { if (dnd) dndFinish(true); });
    document.addEventListener('contextmenu', function (e) { if (dnd && dnd.active) e.preventDefault(); });
  }

  function fmtBpm(v) {
    return (Math.round(Number(v) * 10) / 10).toString();
  }

  /* ---------------------------------------------------------- render: 요약 */
  function renderSummary() {
    var tl = state.timeline;
    var total = tl ? tl.total : 0;
    el.sumTotal.textContent = C.fmtClock(total);
    el.sumCues.textContent = state.items.length + '개';
    el.sumFade.textContent = (Math.round(state.fade * 10) / 10) + '초';
    el.stickyTotal.textContent = C.fmtClock(total);
    el.totalTime.textContent = C.fmtClock(total);
    el.playerTime.textContent = C.fmtClock(state.playOffset || 0) + ' / ' + C.fmtClock(total);
    el.tailVal.textContent = state.tail + '초';
    el.fadeVal.textContent = state.fade + '초';
    el.duckVal.textContent = Math.round(state.duck * 100) + '%';
    el.duckRange.value = String(Math.round(state.duck * 100));
    el.musicVal.textContent = Math.round(state.musicVol * 100) + '%';
    el.musicRange.value = String(Math.round(state.musicVol * 100 / 5) * 5);
    if (!state.track) {
      el.playerSub.textContent = '노래를 올리면 들을 수 있어요';
    } else if (!state.items.length) {
      el.playerSub.textContent = cueWord() + '을 하나 이상 담아 주세요';
    } else if (tl && tl.overrun) {
      el.playerSub.textContent = '노래가 짧아 끝부분이 잘려요';
    } else {
      el.playerSub.textContent = mixTag();
    }
    el.saveBtn.disabled = !state.track || !state.items.length;
    el.stickyPlay.disabled = !state.track || !state.items.length;
    el.stickySave.disabled = !state.track || !state.items.length;
    el.waveEnd.textContent = state.track ? C.fmtClock(state.track.dur) : '끝';
  }

  /* ---------------------------------------------------------- 노래 시작 위치 표시 (파형 아래) */
  function updateSongStartHint() {
    if (!el.waveStart) return;
    var ss = state.track ? C.normalizeSongStart(state.songStart, state.track.dur) : 0;
    el.waveStart.textContent = '시작 ' + C.fmtClock(ss);
    if (el.resetSongStart) el.resetSongStart.hidden = !(state.track && ss > 0.005);
    if (el.waveTip) {
      if (!state.track) {
        el.waveTip.textContent = '노래를 올리면 파형을 밀어 시작 위치를 정할 수 있어요';
      } else if (ss > 0.005) {
        el.waveTip.textContent = '✂️ 원곡 ' + C.fmtClock(ss) + '부터 시작해요 · 완성본 노래 ' +
          C.fmtLong(Math.max(0, state.track.dur - ss));
      } else {
        el.waveTip.textContent = '👆 파형을 밀면 노래 시작 위치를 정해요 · 꾹 누르면 정밀 조절';
      }
    }
  }

  /* ---------------------------------------------------------- 파형
   * 파형을 밀어 노래 시작 위치를 정합니다.
   *  - 그냥 밀면 곡 전체 기준으로 빠르게
   *  - 꾹 누르면(0.35초) 그 자리 ±12초로 확대되어 0.1초 단위 정밀 조절
   */
  function waveView() {
    if (waveDrag && waveDrag.precision && waveDrag.viewFrom != null) {
      return { from: waveDrag.viewFrom, to: waveDrag.viewTo };
    }
    return { from: 0, to: state.track ? state.track.dur : 1 };
  }

  function drawWave() {
    var cv = el.wave;
    if (!cv) return;
    var w = cv.clientWidth;
    if (!w) return;
    var h = 66;
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
      cv.width = Math.round(w * dpr);
      cv.height = Math.round(h * dpr);
    }
    var g = cv.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    g.fillStyle = '#f7f7fd';
    g.fillRect(0, 0, w, h);

    if (!state.track) return;
    var dur = state.track.dur || 1;
    var view = waveView();
    var span = Math.max(0.2, view.to - view.from);
    function xOf(t) { return (t - view.from) / span * w; }

    var buckets = Math.max(48, Math.floor(w / 3.2));
    var peaks;
    if (view.from <= 0.001 && view.to >= dur - 0.001) {
      if (!state.wavePeaks || state.wavePeaks.length !== buckets) state.wavePeaks = C.peaks(state.track.buffer, buckets);
      peaks = state.wavePeaks;
    } else if (waveDrag && waveDrag.precision && waveDrag.peaks && waveDrag.peaks.length === buckets) {
      peaks = waveDrag.peaks;
    } else {
      peaks = C.peaksRange(state.track.buffer, view.from, view.to, buckets);
    }
    var bw = w / buckets;
    var barW = Math.max(1.2, Math.min(3, bw * 0.62));
    /* 모든 시각은 '노래 시작 위치'만큼 오른쪽으로 밀어 원곡 파형 위에 얹습니다 */
    var ss = state.songStart || 0;
    var ssX = Math.min(w, Math.max(0, xOf(ss)));
    var startX = Math.min(w, Math.max(0, xOf(ss + state.start)));

    /* 끝 페이드 구간을 은은하게 표시 */
    if (state.timeline && state.timeline.fadeEnd > state.timeline.fadeStart) {
      var fx = xOf(ss + state.timeline.fadeStart);
      var fw = Math.max(2, (state.timeline.fadeEnd - state.timeline.fadeStart) / span * w);
      var grad = g.createLinearGradient(fx, 0, fx + fw, 0);
      grad.addColorStop(0, 'rgba(108,92,231,0)');
      grad.addColorStop(1, 'rgba(108,92,231,0.20)');
      g.fillStyle = grad;
      g.fillRect(fx, 0, Math.min(fw, w - fx), h);
      g.fillStyle = 'rgba(108,92,231,0.35)';
      g.fillRect(Math.min(w - 1, fx), 0, 1, h);
    }

    for (var i = 0; i < buckets; i++) {
      var amp = Math.pow(Math.max(0.02, peaks[i]), 0.72);
      var bh = Math.max(2, amp * (h - 26));
      var x = i * bw + (bw - barW) / 2;
      var played = (x + barW / 2) < startX;
      g.fillStyle = played ? '#dfe1ee' : '#b9adfb';
      var r = Math.min(barW / 2, 1.6);
      g.beginPath();
      g.moveTo(x + r, (h - bh) / 2);
      g.lineTo(x + barW - r, (h - bh) / 2);
      g.quadraticCurveTo(x + barW, (h - bh) / 2, x + barW, (h - bh) / 2 + r);
      g.lineTo(x + barW, (h + bh) / 2 - r);
      g.quadraticCurveTo(x + barW, (h + bh) / 2, x + barW - r, (h + bh) / 2);
      g.lineTo(x + r, (h + bh) / 2);
      g.quadraticCurveTo(x, (h + bh) / 2, x, (h + bh) / 2 - r);
      g.lineTo(x, (h - bh) / 2 + r);
      g.quadraticCurveTo(x, (h - bh) / 2, x + r, (h - bh) / 2);
      g.fill();
    }

    /* 구령 위치 표시 */
    if (state.timeline) {
      state.timeline.items.forEach(function (it) {
        var tx = ss + it.start;
        if (tx < view.from - 0.5 || tx > view.to + 0.5) return;
        var x2 = Math.min(w - 1, Math.max(0, xOf(tx)));
        g.fillStyle = 'rgba(108,92,231,.75)';
        g.fillRect(Math.round(x2), 3, 1.5, 8);
      });
    }

    /* 노래 시작 위치(잘려 나가는 앞부분)는 흐리게 + 보라색 핸들 */
    if (ssX > 1) {
      g.fillStyle = 'rgba(120,126,150,0.16)';
      g.fillRect(0, 0, ssX, h);
    }
    g.save();
    g.strokeStyle = 'rgba(108,92,231,.9)';
    g.lineWidth = 2.5;
    g.beginPath();
    g.moveTo(Math.min(w - 1, Math.max(1, Math.round(ssX))) + 0.5, 0);
    g.lineTo(Math.min(w - 1, Math.max(1, Math.round(ssX))) + 0.5, h);
    g.stroke();
    g.restore();
    /* 핸들 손잡이 동그라미 */
    var knobX = Math.min(w - 8, Math.max(8, ssX));
    g.beginPath();
    g.arc(knobX, 11, 7, 0, Math.PI * 2);
    g.fillStyle = '#fff';
    g.fill();
    g.lineWidth = 2.5;
    g.strokeStyle = '#6c5ce7';
    g.stroke();
    g.beginPath();
    g.arc(knobX, 11, 2.4, 0, Math.PI * 2);
    g.fillStyle = '#6c5ce7';
    g.fill();
    if (ssX > 30) {
      g.fillStyle = 'rgba(120,126,150,.9)';
      g.font = '700 9.5px system-ui, -apple-system, sans-serif';
      g.textBaseline = 'top';
      g.fillText('✂️', Math.min(ssX - 16, w - 16), 5);
    }

    /* 구령 시작선 (얇은 삼각 표시) */
    g.fillStyle = '#c026d3';
    g.fillRect(Math.round(startX), h - 26, 1.5, 26);
    g.beginPath();
    g.moveTo(Math.round(startX) - 4, h - 26);
    g.lineTo(Math.round(startX) + 6, h - 26);
    g.lineTo(Math.round(startX) + 1, h - 19);
    g.closePath();
    g.fill();
  }

  /* ---------------------------------------------------------- 구령 팔레트 */
  function renderTabs() {
    var mode = C.getMode(state.mode);
    renderQuickCues(mode);
    var box = el.groupTabs;
    box.innerHTML = '';
    mode.groups.forEach(function (grp) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'tab' + (grp.id === state.group ? ' on' : '');
      b.dataset.group = grp.id;
      b.textContent = grp.emoji + ' ' + grp.name;
      box.appendChild(b);
    });
    var active = mode.groups.filter(function (g) { return g.id === state.group; })[0] || mode.groups[0];
    el.paletteTitle.textContent = active ? active.name + ' ' + cueWord() : cueWord();
    el.addAllBtn.hidden = !active || state.group === 'start';
    renderPalette();
    /* v19: 찍기 패널이 열려 있으면 탭에 맞는 패드를 바로 바꿔 줍니다 */
    if (tap.active) { renderTapPads(); preloadTapPads(); }
  }

  /* 탭 위에 늘 붙어 있는 '바로 쓰는 구령' (📣 원 투 쓰리 포!) */
  function renderQuickCues(mode) {
    var box = el.quickCues;
    if (!box) return;
    box.innerHTML = '';
    var cues = C.pinnedCues(mode.id);
    box.parentNode.hidden = !cues.length;
    cues.forEach(function (cue) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'chip' + (cue.kind ? ' kind-' + cue.kind : '');
      b.dataset.cue = cue.id;
      b.title = cue.say;
      var s = document.createElement('span');
      s.textContent = '📣 ' + cue.label;
      var em = document.createElement('em');
      em.textContent = '+';
      b.appendChild(s);
      b.appendChild(em);
      box.appendChild(b);
    });
  }

  function renderPalette() {
    /* v25: 화면에는 ×2(double) 효과음 버튼을 빼고 기본 효과음만 보여 줍니다 */
    var cues = C.uiCuesInGroup(state.mode, state.group);
    var box = el.cuePalette;
    box.innerHTML = '';
    /* v25: 스텝트레이닝도 2칸 그리드로 정렬해 보기 좋게 놓습니다 (×2 버튼은 숨김) */
    box.classList.toggle('pair-grid', state.mode === 'step' && state.group === 'step');
    cues.forEach(function (cue) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'chip' + (cue.kind ? ' kind-' + cue.kind : '') + (cue.double ? ' x2' : '');
      b.dataset.cue = cue.id;
      b.title = cue.say;
      var s = document.createElement('span');
      s.textContent = displayLabel(cue).replace(' 멘트', '');
      var em = document.createElement('em');
      em.textContent = '+';
      b.appendChild(s);
      b.appendChild(em);
      box.appendChild(b);
    });
  }

  /* ---------------------------------------------------------- v22: 카드 인라인 음량 슬라이더
   * 카드 하나의 음량(item.vol, 0~2)을 바꾸면 타임라인 rec.vol도 바로 맞춰
   * 미리듣기(playMix)·찍기 예약(scheduleSongCues)·저장(renderMix)에 곧장 반영됩니다.
   * 타임라인을 다시 그리지 않아 슬라이더를 끄는 동안에도 손이 끊기지 않습니다. */
  function clampVolPct(pct) {
    pct = Math.round(Number(pct) || 0);
    if (pct < 0) pct = 0;
    if (pct > 200) pct = 200;
    return Math.round(pct / 5) * 5;
  }

  function paintVolMini(li, pct) {
    if (!li) return;
    var wrap = li.querySelector('.vol-mini');
    var rng = li.querySelector('input[data-item-vol]');
    var lab = li.querySelector('.vol-pct');
    if (wrap) wrap.classList.toggle('changed', pct !== 100);
    if (rng) {
      if (String(rng.value) !== String(pct)) rng.value = String(pct);
      rng.style.setProperty('--p', (pct / 2) + '%');
      rng.title = '음량 ' + pct + '% (0~200%)';
    }
    if (lab) lab.textContent = pct + '%';
  }

  function setItemVol(i, pct, opts) {
    var item = state.items[i];
    if (!item) return 100;
    pct = clampVolPct(pct);
    if (pct === 100) delete item.vol;
    else item.vol = pct / 100;
    if (state.timeline && state.timeline.items) {
      state.timeline.items.forEach(function (rec) {
        if (rec.srcIndex === i) rec.vol = pct / 100;
      });
    }
    paintVolMini(el.timeline.querySelector('.item[data-i="' + i + '"]'), pct);
    if (!opts || opts.save !== false) saveSettings();
    return pct;
  }

  /* ---------------------------------------------------------- 노래 */
  /* ---------------------------------------------------------- 노래 기억 (IndexedDB)
   * 올린 노래를 모드별로 기기에 저장해 두고, 화면을 나가거나 앱을 꺼도 다시 살려 씁니다.
   * 실패(용량 초과·사생활 보호 모드)해도 앱은 그대로 계속 동작합니다. */
  var TRACK_DB = 'musicpick_db';
  var TRACK_STORE = 'tracks';
  var idbPromise = null;

  function idb() {
    if (!window.indexedDB) return Promise.reject(new Error('indexedDB 없음'));
    if (idbPromise) return idbPromise;
    idbPromise = new Promise(function (resolve, reject) {
      var req;
      try { req = window.indexedDB.open(TRACK_DB, 1); } catch (e) { reject(e); return; }
      req.onupgradeneeded = function () {
        var db = req.result;
        if (!db.objectStoreNames.contains(TRACK_STORE)) db.createObjectStore(TRACK_STORE, { keyPath: 'mode' });
      };
      req.onsuccess = function () { resolve(req.result); };
      req.onerror = function () { idbPromise = null; reject(req.error); };
    });
    return idbPromise;
  }

  function trackSave(mode, name, type, bytes) {
    if (!mode || !bytes) return Promise.resolve(false);
    return idb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(TRACK_STORE, 'readwrite');
        try {
          tx.objectStore(TRACK_STORE).put({
            mode: mode,
            name: name || '노래',
            type: type || '',
            bytes: bytes,
            savedAt: Date.now()
          });
        } catch (e) { reject(e); return; }
        tx.oncomplete = function () { resolve(true); };
        tx.onerror = function () { reject(tx.error); };
        tx.onabort = function () { reject(tx.error); };
      });
    }).catch(function (e) {
      console.warn('노래 저장을 건너뛰었어요', e);
      return false;
    });
  }

  function trackLoad(mode) {
    if (!mode) return Promise.resolve(null);
    return idb().then(function (db) {
      return new Promise(function (resolve) {
        var tx = db.transaction(TRACK_STORE, 'readonly');
        var req = tx.objectStore(TRACK_STORE).get(mode);
        req.onsuccess = function () { resolve(req.result || null); };
        req.onerror = function () { resolve(null); };
      });
    }).catch(function () { return null; });
  }

  function readFile(file) {
    if (!file) return;
    if (!/^audio\//.test(file.type) && !/\.(mp3|wav|m4a|aac|ogg|flac)$/i.test(file.name)) {
      toast('음악 파일을 골라 주세요', true);
      return;
    }
    el.drop.querySelector('b').textContent = '노래를 읽는 중…';
    el.drop.querySelector('.drop-ico').textContent = '⏳';
    var reader = new FileReader();
    reader.onload = function () {
      var bytes = reader.result;
      ac().decodeAudioData(bytes.slice(0))
        .then(function (buffer) {
          onTrack(file.name, buffer);
          trackSave(state.mode, file.name, file.type, bytes);   // 이 모드의 노래로 기억
        })
        .catch(function () {
          resetDrop();
          toast('이 파일은 열 수 없어요. MP3나 WAV로 다시 시도해 주세요.', true);
        });
    };
    reader.onerror = function () { resetDrop(); toast('파일을 읽지 못했어요', true); };
    reader.readAsArrayBuffer(file);
  }

  function resetDrop() {
    el.drop.querySelector('b').textContent = '노래 파일을 올려 주세요';
    el.drop.querySelector('.drop-ico').textContent = '🎵';
  }

  function onTrack(name, buffer) {
    applyTrackInfo({
      name: name,
      buffer: buffer,
      dur: buffer.duration,
      sr: buffer.sampleRate,
      ch: buffer.numberOfChannels
    }, { newSong: true });
    el.autoBpmBtn.hidden = false;
    autoDetectBpm(true);
    toast('노래를 불러왔어요 · ' + C.fmtLong(buffer.duration));
  }

  /* 화면에 노래를 올린 상태로 만듭니다 (새로 올린 곡 · 기억해 둔 곡 모두)
   * opts.newSong : 방금 새로 고른 파일 → 노래 시작 위치를 0:00으로
   * opts.keepSongStart : 기억해 둔 곡을 되살림 → 저장해 둔 위치 유지 */
  function applyTrackInfo(tr, opts) {
    if (!(opts && opts.keepSongStart)) state.songStart = 0;
    state.track = tr;
    trackStore[state.mode] = tr;
    state.wavePeaks = null;
    resetDrop();
    el.drop.hidden = true;
    el.dropHint.hidden = true;
    el.trackBox.hidden = false;
    el.autoBpmBtn.hidden = false;
    el.trackName.textContent = tr.name;
    el.trackDur.textContent = C.fmtLong(tr.dur) + ' · ' + (tr.sr / 1000).toFixed(1) + 'kHz' +
      (tr.ch > 1 ? ' · 스테레오' : ' · 모노');
    state.songStart = C.normalizeSongStart(state.songStart, tr.dur);
    state.start = Math.min(state.start, Math.max(0, tr.dur - state.songStart - 0.2));
    el.startInput.value = C.fmtClock(state.start);
    el.bpmInput.value = fmtBpm(state.bpm);          // 저장해 둔 박자를 그대로 (자동 감지로 덮지 않음)
    el.bpmHint.className = 'hint';
    el.bpmHint.textContent = '노래가 준비되어 있어요. 박자가 다르면 직접 고쳐 주세요.';
    if (!state.nameEdited) el.fileName.value = C.defaultFilename(state.mode);
    updateFileNote();
    songPlayerOffset = 0;
    updateSongSeekUI(0);
    drawWave();
    recompute();
  }

  /* 기기에 저장해 둔 노래를 다시 불러옵니다 (앱을 꺼도 그대로) */
  function restoreTrack(mode) {
    if (!window.indexedDB) return;
    trackLoad(mode).then(function (rec) {
      if (!rec || !rec.bytes || state.mode !== mode) return;
      return ac().decodeAudioData(rec.bytes.slice(0)).then(function (buffer) {
        if (state.mode !== mode) return;                 // 그사이 다른 모드로 갔으면 그만
        applyTrackInfo({
          name: rec.name || '노래',
          buffer: buffer,
          dur: buffer.duration,
          sr: buffer.sampleRate,
          ch: buffer.numberOfChannels
        }, { keepSongStart: true });
        toast('지난번에 올린 노래를 그대로 불러왔어요');
      });
    }).catch(function (e) { console.warn('노래를 다시 불러오지 못했어요', e); });
  }

  function monoExcerpt(buffer, seconds) {
    var chs = buffer.numberOfChannels;
    var sr = buffer.sampleRate;
    var skip = Math.min(buffer.duration * 0.15, 25);
    var startF = Math.floor(skip * sr);
    var len = Math.min(buffer.length - startF, Math.floor((seconds || 45) * sr));
    if (len <= 0) { startF = 0; len = Math.min(buffer.length, Math.floor((seconds || 45) * sr)); }
    var out = new Float32Array(len);
    for (var c = 0; c < chs; c++) {
      var d = buffer.getChannelData(c);
      for (var i = 0; i < len; i++) out[i] += d[startF + i] / chs;
    }
    return out;
  }

  function autoDetectBpm(showToast) {
    if (!state.track || state.detecting) return;
    state.detecting = true;
    el.bpmHint.className = 'hint';
    el.bpmHint.textContent = '박자를 찾는 중…';
    setTimeout(function () {
      try {
        var mono = monoExcerpt(state.track.buffer, 45);
        var res = C.detectBpm(mono, state.track.sr);
        var plausible = res.bpm >= 50 && res.bpm <= 210;
        if (plausible && res.confidence >= 0.18) {
          state.bpm = Math.round(res.bpm * 10) / 10;
          el.bpmInput.value = fmtBpm(state.bpm);
          el.bpmHint.className = 'hint ok';
          el.bpmHint.textContent = '자동 감지: BPM ' + fmtBpm(state.bpm) + ' (확신도 ' + Math.round(res.confidence * 100) + '%) — 다르면 직접 고쳐 주세요.';
          recompute();
          if (showToast) toast('박자를 찾았어요 · BPM ' + fmtBpm(state.bpm));
        } else if (plausible && res.confidence >= 0.06) {
          state.bpm = Math.round(res.bpm * 10) / 10;
          el.bpmInput.value = fmtBpm(state.bpm);
          el.bpmHint.className = 'hint';
          el.bpmHint.textContent = '자동 감지: BPM ' + fmtBpm(state.bpm) + ' — 박자가 다르면 직접 고치거나 탭 템포를 눌러 주세요.';
          recompute();
          if (showToast) toast('BPM ' + fmtBpm(state.bpm) + '로 맞춰 봤어요 · 확인해 주세요');
        } else {
          el.bpmHint.className = 'hint warn';
          el.bpmHint.textContent = '박자를 확실히 못 찾았어요. BPM을 직접 넣거나 탭 템포를 눌러 주세요.';
          if (showToast) toast('박자를 못 찾았어요. 직접 맞춰 주세요', true);
        }
      } catch (e) {
        el.bpmHint.className = 'hint warn';
        el.bpmHint.textContent = '박자 자동 감지에 실패했어요. 직접 넣어 주세요.';
      } finally {
        state.detecting = false;
      }
    }, 40);
  }

  /* ---------------------------------------------------------- BPM UI */
  var tapTimes = [], tapTimer = 0;
  function setBpm(v, opts) {
    var b = Math.round(C.clamp(v, 40, 240) * 10) / 10;
    state.bpm = b;
    if (!(opts && opts.silentInput)) el.bpmInput.value = fmtBpm(b);
    el.bpmTag.textContent = '';
    recompute();
    saveSettings();
  }

  /* ---------------------------------------------------------- 노래 시작 위치 (후렴부터)
   * 파형을 밀어서 정합니다. 정한 시각(songStart)은 완성본 노래의 0:00이 됩니다. */
  function applySongStart(v, how) {
    if (!state.track) { state.songStart = 0; updateSongStartHint(); return; }
    var want = Math.max(0, Number(v) || 0);
    var ss = C.normalizeSongStart(want, state.track.dur);
    state.songStart = ss;
    /* 구령 시작 시간도 완성본 길이 안으로 */
    state.start = Math.min(state.start, Math.max(0, state.track.dur - ss - 0.2));
    el.startInput.value = C.fmtClock(state.start);
    state.playOffset = 0;
    recompute(); saveSettings(); updatePlayerLabels();
    /* 손을 떼면 원곡 미리듣기도 그 위치(후렴)부터 준비해 둡니다 */
    if (songPlayerOffset < ss) { songPlayerOffset = ss; updateSongSeekUI(songPlayerOffset); }
    if (how === 'wave') {
      toast(ss > 0 ? '노래 시작을 ' + C.fmtClock(ss) + '로 맞췄어요' : '노래를 처음(0:00)부터 시작해요');
    }
  }

  /* ---------------------------------------------------------- 파형 밀어 시작 위치 정하기
   *  · 그냥 밀면 곡 전체(0:00~끝) 기준으로 쭉 이동
   *  · 꾹 누르고 있으면(PRESS_MS) 그 자리 ±12초로 확대되어 0.1초 단위 정밀 조절
   */
  var waveDrag = null;
  var WAVE_PRESS_MS = 350;     // 정밀 조절로 들어가는 꾹 누르기 시간
  var WAVE_PRESS_TOL = 6;      // 이만큼 움직이면 '끄는 중'으로 보고 꾹 누르기를 취소
  var WAVE_ZOOM_SPAN = 24;     // 정밀 조절 때 보여 주는 구간(초) — 앞뒤 ±12초

  function waveTimeAt(clientX) {
    var cv = el.wave;
    var rect = cv.getBoundingClientRect();
    var w = rect.width || 1;
    var dur = state.track ? state.track.dur : 0;
    var x = C.clamp(clientX - rect.left, 0, w);
    return dur * (x / w);
  }

  function waveDragTo(clientX) {
    if (!state.track) return;
    /* 끄는 동안에는 파형·표시만 바로바로 (카드 전체를 다시 그리지 않아 부드럽습니다) */
    state.songStart = C.normalizeSongStart(waveTimeAt(clientX), state.track.dur);
    drawWave();
    updateSongStartHint();
  }

  /* 정밀 조절 배지 (파형 위에 뜨는 0.1초 단위 시각) */
  function updateWaveBadge() {
    if (!el.waveBadge) return;
    var on = !!(waveDrag && waveDrag.precision);
    el.waveBadge.hidden = !on;
    if (!on) return;
    el.waveBadge.textContent = '🎯 정밀 조절 · ' + C.fmtTime(state.songStart);
    /* 손잡이와 겹치지 않게 반대쪽에 띄웁니다 */
    var view = waveView();
    var span = Math.max(0.2, view.to - view.from);
    var frac = (state.songStart - view.from) / span;
    el.waveBadge.style.left = '';
    el.waveBadge.style.right = '';
    if (frac < 0.5) el.waveBadge.style.right = '8px';
    else el.waveBadge.style.left = '8px';
  }

  function enterPrecision() {
    if (!waveDrag || waveDrag.precision || !state.track) return;
    var dur = state.track.dur;
    var span = Math.min(WAVE_ZOOM_SPAN, dur);
    var from = C.clamp(state.songStart - span / 2, 0, Math.max(0, dur - span));
    waveDrag.precision = true;
    waveDrag.entryX = waveDrag.lastX;
    waveDrag.entrySs = state.songStart;
    waveDrag.viewFrom = from;
    waveDrag.viewTo = Math.min(dur, from + span);
    waveDrag.peaks = C.peaksRange(state.track.buffer, waveDrag.viewFrom, waveDrag.viewTo,
      Math.max(48, Math.floor((el.wave.clientWidth || 320) / 3.2)));
    if (navigator.vibrate) { try { navigator.vibrate(15); } catch (e) {} }
    el.wave.dataset.precision = '1';
    updateWaveBadge();
    drawWave();
  }

  function bindWaveDrag() {
    var cv = el.wave;
    if (!cv) return;

    cv.addEventListener('pointerdown', function (e) {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      if (!state.track) { toast('노래를 먼저 올려 주세요'); return; }
      e.preventDefault();
      waveDrag = {
        id: e.pointerId, startX: e.clientX, lastX: e.clientX,
        precision: false, timer: setTimeout(enterPrecision, WAVE_PRESS_MS)
      };
      try { cv.setPointerCapture(e.pointerId); } catch (err) {}
      cv.classList.add('dragging');
      waveDragTo(e.clientX);
      updateWaveBadge();
    });

    cv.addEventListener('pointermove', function (e) {
      if (!waveDrag || e.pointerId !== waveDrag.id) return;
      e.preventDefault();
      waveDrag.lastX = e.clientX;
      if (waveDrag.precision) {
        var rect = cv.getBoundingClientRect();
        var w = rect.width || 1;
        var span2 = waveDrag.viewTo - waveDrag.viewFrom;
        var dt = (e.clientX - waveDrag.entryX) / w * span2;
        var v = C.normalizeSongStart(waveDrag.entrySs + dt, state.track.dur);
        state.songStart = Math.round(v * 10) / 10;      // 0.1초 단위
        drawWave();
        updateWaveBadge();
        updateSongStartHint();
        return;
      }
      if (Math.abs(e.clientX - waveDrag.startX) > WAVE_PRESS_TOL) {
        if (waveDrag.timer) { clearTimeout(waveDrag.timer); waveDrag.timer = 0; }
      }
      waveDragTo(e.clientX);
    });

    function endDrag(e) {
      if (!waveDrag || (e && e.pointerId !== waveDrag.id)) return;
      if (waveDrag.timer) clearTimeout(waveDrag.timer);
      waveDrag = null;
      cv.classList.remove('dragging');
      delete cv.dataset.precision;
      try { if (e) cv.releasePointerCapture(e.pointerId); } catch (err) {}
      updateWaveBadge();
      drawWave();
      applySongStart(state.songStart, 'wave');   // 확정: 타임라인·총 길이 다시 계산 + 저장
      if (songPlayer) playSong(songPlayerOffset, { minSongStart: true });
    }
    cv.addEventListener('pointerup', endDrag);
    cv.addEventListener('pointercancel', endDrag);
  }

  /* ---------------------------------------------------------- 노래 미리 듣기 (원곡) */
  function cancelSongCues(sp) {
    /* v20: 노래 재생과 함께 예약해 둔 찍기 효과음·구령을 모두 취소 (이동·일시정지·끝) */
    var bus = sp && sp.cueBus;
    if (!bus) return;
    try { bus.gain.gain.cancelScheduledValues(0); } catch (e) {}
    try { bus.gain.gain.setValueAtTime(0, ac().currentTime); } catch (e) { try { bus.gain.gain.value = 0; } catch (e2) {} }
    var list = bus.list || [];
    list.forEach(function (s) {
      try { s.stop(0); } catch (e) {}
      try { s.disconnect(); } catch (e) {}
    });
    try { bus.gain.disconnect(); } catch (e) {}
    try { if (bus.safe) bus.safe.disconnect(); } catch (e) {}
    sp.cueBus = null;
    if (list.length) tapLogAdd({ kind: 'cancel', n: list.length });
  }

  function tapLogAdd(rec) {
    rec.t = Math.round(now() * 1000) / 1000;
    tapLog.push(rec);
    if (tapLog.length > 160) tapLog.splice(0, tapLog.length - 160);
  }

  /* 노래가 rel(노래 시작 위치 songStart 기준 0:00)에서 출발할 때
   * 타임라인의 효과음·구령(카드별 📣 구령 포함)을 그 시각에 맞춰 함께 예약합니다.
   *  · rel 이후(오차 0.03초 포함)의 것만 예약합니다.
   *  · 패드로 방금 누른 소리는 monitorCue 가 즉시 들려주고, 여기서 다시 예약하지 않습니다. */
  function scheduleSongCues(sp, ctx, t0, rel) {
    if (!tap.active) return;
    var tl = state.timeline;
    if (!tl || !tl.items || !tl.items.length) return;
    var bus = ctx.createGain();
    bus.gain.value = 0.95;
    /* v21: 효과음별 음량을 200%까지 올려도 찢어지지 않게 기존 소프트클립을 통과시켜 내보냅니다 */
    var safe = ctx.createWaveShaper();
    safe.curve = softClipCurve();
    safe.oversample = 'none';
    bus.connect(safe); safe.connect(ctx.destination);
    sp.cueBus = { gain: bus, safe: safe, list: [] };
    var countId = tl.countCueId;
    tl.items.forEach(function (rec) {
      /* v22: 카드 하나의 음량(item.vol)이 그 카드의 효과음·구령에 함께 적용됩니다 */
      var cv = cardVol(rec);
      var voices = [];
      if (rec.start >= rel - 0.03) voices.push({ at: rec.start, buf: cueCache[rec.cueId], kind: 'cue', cueId: rec.cueId, vol: cv });
      if (rec.countIn && rec.countAt != null && rec.countAt >= rel - 0.03 && rec.cueId !== countId && countId) {
        voices.push({ at: rec.countAt, buf: cueCache[countId], kind: 'count', cueId: countId, vol: cv });
      }
      voices.forEach(function (v) {
        if (!v.buf) return;
        var when = t0 + (v.at - rel);
        if (when < ctx.currentTime) when = ctx.currentTime + 0.002;
        var s = ctx.createBufferSource();
        s.buffer = v.buf;
        var sg = ctx.createGain();
        var vol = C.clampSfxVol(v.vol);
        sg.gain.value = vol;
        s.connect(sg); sg.connect(bus);
        try { s.start(when); } catch (e) { return; }
        sp.cueBus.list.push(s);
        var entry = { cueId: v.cueId, kind: v.kind, rel: Math.round(v.at * 100) / 100,
          delay: Math.round((v.at - rel) * 1000) / 1000, gain: Math.round(vol * 100) / 100 };
        sp.cueSched.push(entry);
        tapLogAdd({ kind: 'sched', cueId: v.cueId, vkind: v.kind, rel: entry.rel, delay: entry.delay, gain: entry.gain });
      });
    });
  }

  function stopSong() {
    if (songPlayer) {
      cancelSongCues(songPlayer);
      try { songPlayer.src.stop(); } catch (e) {}
      cancelAnimationFrame(songPlayer.raf);
      songPlayer = null;
    }
    el.songPlay.textContent = '▶';
  }

  function updateSongSeekUI(pos) {
    var dur = state.track ? state.track.dur : 0;
    var pct = dur > 0 ? Math.min(100, Math.max(0, pos / dur * 100)) : 0;
    if (el.songSeek) {
      el.songSeek.value = String(Math.round(pct * 10));
      el.songSeek.style.setProperty('--p', pct + '%');
    }
    el.songTime.textContent = C.fmtClock(pos) + ' / ' + C.fmtClock(dur);
  }

  function songPos() {
    if (!songPlayer) return songPlayerOffset;
    return songPlayer.from + Math.max(0, ac().currentTime - songPlayer.startedAt);
  }
  var songPlayerOffset = 0;
  var songSeekTimer = 0;

  function playSong(from, opts) {
    if (!state.track) { toast('노래를 먼저 올려 주세요'); return; }
    stopMix();
    stopSong();
    var ctx = ac();
    ctx.resume();
    var t0 = ctx.currentTime + 0.06;
    var src = ctx.createBufferSource();
    src.buffer = state.track.buffer;
    var g = ctx.createGain();
    g.gain.value = 0.9;
    src.connect(g).connect(ctx.destination);
    var offset = C.clamp(from, 0, Math.max(0, state.track.dur - 0.05));
    /* ▶ 로 들을 때는 잘린 앞부분을 건너뛰고 '노래 시작 위치'부터 */
    if (opts && opts.minSongStart && state.songStart > 0.02 && offset < state.songStart) {
      offset = Math.min(state.songStart, Math.max(0, state.track.dur - 0.05));
    }
    src.start(t0, offset);
    songPlayer = { src: src, startedAt: t0, from: offset, raf: 0, cueBus: null, cueSched: [] };
    /* v20: 찍기 모드에서 노래를 틀면 이미 찍어 둔 효과음·구령도 그 시각에 함께 들려줍니다 */
    if (tap.active) scheduleSongCues(songPlayer, ctx, t0, offset - (state.songStart || 0));
    songPlayerOffset = offset;
    el.songPlay.textContent = '❚❚';
    (function loop() {
      if (!songPlayer) return;
      var pos = songPos();
      updateSongSeekUI(pos);
      if (pos >= state.track.dur - 0.02) {
        if (tap.active) tap.lastRel = tapSongDur();   // v20: 끝 위치를 정확히 기억 (끝난 상태 표시)
        stopSong();
        return;
      }
      songPlayer.raf = raf(loop);
    })();
  }

  function toggleSong() {
    if (songPlayer) {
      songPlayerOffset = songPos();
      if (tap.active) tap.lastRel = C.clamp(songPos() - (state.songStart || 0), 0, tapSongDur());
      stopSong();
      updateSongSeekUI(songPlayerOffset);
      if (tap.active) updateTapSeekUI();
    } else {
      playSong(songPlayerOffset >= (state.track ? state.track.dur - 0.2 : 0)
        ? state.songStart || 0
        : songPlayerOffset, { minSongStart: true });
    }
  }

  /* ---------------------------------------------------------- 믹스 미리 듣기 */
  function stopMix() {
    if (mixer) {
      mixer.sources.forEach(function (s) { try { s.stop(); } catch (e) {} });
      cancelAnimationFrame(mixer.raf);
      if (state.playing) state.playOffset = mixPos();
      mixer = null;
      state.playing = false;
    }
    el.playBtn.textContent = '▶';
    el.stickyPlay.textContent = '▶ 미리 듣기';
    el.playerTitle.textContent = '미리 듣기';
    if (el.seek) el.seek.style.setProperty('--p', (el.seek.value / 10) + '%');
  }

  function mixPos() {
    if (!mixer) return state.playOffset || 0;
    return Math.min(state.timeline.total, mixer.from + Math.max(0, ac().currentTime - mixer.startedAt));
  }

  function scheduleDuck(param, events, base, from, total) {
    param.setValueAtTime(C.envelopeGainAt(events, from), base);
    for (var i = 0; i < events.length; i++) {
      var e = events[i];
      if (e.t <= from + 1e-4) continue;
      if (e.t > total) break;
      var when = base + (e.t - from);
      if (e.curve === 'linear') param.linearRampToValueAtTime(e.v, when);
      else param.setValueAtTime(e.v, when);
    }
  }

  function scheduleFade(param, tl, base, from) {
    if (!(tl.fadeEnd > tl.fadeStart)) {
      param.setValueAtTime(1, base);
      return;
    }
    if (from >= tl.fadeEnd - 0.01) { param.setValueAtTime(0, base); return; }
    if (from >= tl.fadeStart) {
      param.setValueAtTime(C.fadeGainAt(from, tl.fadeStart, tl.fadeEnd), base);
      param.linearRampToValueAtTime(0.0001, base + (tl.fadeEnd - from));
      return;
    }
    param.setValueAtTime(1, base);
    var N = 64, curve = new Float32Array(N);
    for (var i = 0; i < N; i++) curve[i] = Math.cos((i / (N - 1)) * Math.PI / 2);
    try {
      param.setValueCurveAtTime(curve, base + (tl.fadeStart - from), Math.max(0.05, tl.fadeEnd - tl.fadeStart));
    } catch (e) {
      param.linearRampToValueAtTime(0.0001, base + (tl.fadeEnd - from));
    }
  }

  /* 미리 듣기·저장 공통 표시: 구령/덕킹/노래 볼륨 */
  function mixTag() {
    var v = Math.round(state.musicVol * 100);
    return cueWord() + ' ' + state.items.length + '개 · 덕킹 ' + Math.round(state.duck * 100) + '%' +
      (v !== 100 ? ' · 노래 ' + v + '%' : '');
  }

  var SOFT_CLIP_KNEE = 0.85, SOFT_CLIP_TOP = 0.99;
  var clipCurve = null;
  function softClipCurve() {
    if (clipCurve) return clipCurve;
    var N = 4096, c = new Float32Array(N);
    for (var i = 0; i < N; i++) {
      var x = i / (N - 1) * 2 - 1;
      var a = Math.abs(x), y;
      if (a <= SOFT_CLIP_KNEE) y = a;
      else y = SOFT_CLIP_KNEE + (SOFT_CLIP_TOP - SOFT_CLIP_KNEE) *
        Math.tanh((a - SOFT_CLIP_KNEE) / (SOFT_CLIP_TOP - SOFT_CLIP_KNEE));
      c[i] = x < 0 ? -y : y;
    }
    clipCurve = c;
    return c;
  }

  function buildGraph(ctx, tl, from, base, dest) {
    var nodes = { sources: [] };
    var musicVol = C.clamp(Number(state.musicVol) || 1, 0.6, 1.8);
    var master = ctx.createGain();
    master.gain.value = 0.9;
    /* 100% 넘게 키운 소리가 1.0을 넘어 찢어지지 않게 마지막에 리미터 */
    var limiter = ctx.createDynamicsCompressor();
    limiter.threshold.value = -1.5;
    limiter.knee.value = 3;
    limiter.ratio.value = 12;
    limiter.attack.value = 0.003;
    limiter.release.value = 0.08;
    master.connect(limiter);
    /* 브라우저 리미터는 메이크업 게인 때문에 순간 피크가 1.0을 넘기는 경우가 있습니다.
       (실측: 180% 큰 소리에서 1.24)
       그래서 그 위에 한 번 더 안전장치를 둩니다 — 0.85까지는 그대로, 그 위만 부드럽게 눌러
       0.99를 넘지 않게. 평소 크기는 건드리지 않아 소리가 달라지지 않습니다. */
    var safe = ctx.createWaveShaper();
    safe.curve = softClipCurve();
    safe.oversample = 'none';
    limiter.connect(safe);
    safe.connect(dest);

    /* 노래 '전체' 볼륨 — 덕킹(구령 때 줄이기)은 이 값에 비례해 함께 줄어듭니다.
       미리 듣는 중에 이 노드의 gain만 바꾸면 재생을 끊지 않고 바로 반영됩니다. */
    var volumeG = ctx.createGain();
    volumeG.gain.value = musicVol;
    volumeG.connect(master);

    /* 노래는 '노래 시작 위치'부터 재생합니다. 미리듣기·저장 모두 이 그래프 하나를 씁니다. */
    var songStart = Math.max(0, Number(tl.songStart) || 0);
    var FADE_IN = 0.35;              // 잘린 시작이 '툭' 끊기지 않게 아주 짧은 페이드인
    var music = ctx.createBufferSource();
    music.buffer = state.track.buffer;
    var duckG = ctx.createGain();
    var fadeInG = ctx.createGain();
    var fadeG = ctx.createGain();
    var events = C.buildDuckEnvelope(tl.cueWindows, { duck: state.duck, total: tl.total });
    scheduleDuck(duckG.gain, events, base, from, tl.total);
    scheduleFade(fadeG.gain, tl, base, from);
    if (songStart > 0.001) {
      var nowGain = from >= FADE_IN ? 1 : Math.max(0.0001, from / FADE_IN);
      fadeInG.gain.setValueAtTime(nowGain, base);
      if (from < FADE_IN) fadeInG.gain.linearRampToValueAtTime(1, base + (FADE_IN - from));
    } else {
      fadeInG.gain.value = 1;
    }
    music.connect(duckG); duckG.connect(fadeInG); fadeInG.connect(fadeG); fadeG.connect(volumeG);
    var playDur = Math.max(0.01, tl.total - from);
    var offset = Math.min(songStart + from, Math.max(0, music.buffer.duration - 0.02));
    music.start(base, offset, Math.min(playDur, Math.max(0.01, music.buffer.duration - offset)));
    nodes.sources.push(music);
    nodes.master = master;
    nodes.volume = volumeG;
    /* 테스트·확인용: 이 그래프가 원곡 어디서부터 도는지 */
    nodes.info = { songStart: songStart, offset: offset, playDur: playDur, from: from, total: tl.total,
      fadeIn: songStart > 0.001, fadeInSec: FADE_IN, musicVol: musicVol, limiter: {
        threshold: limiter.threshold.value, knee: limiter.knee.value, ratio: limiter.ratio.value,
        attack: limiter.attack.value, release: limiter.release.value },
      safety: { knee: SOFT_CLIP_KNEE, top: SOFT_CLIP_TOP } };
    if (window.__musicpick) window.__musicpick.lastGraph = nodes.info;

    /* v22: 카드별 음량(item.vol) — 미리 듣기·저장(렌더) 모두 이 그래프 하나를 씁니다 */
    var cueInfo = [];
    tl.items.forEach(function (it) {
      /* 카드의 동작 이름 + (켜져 있으면) 이어지는 📣 구령 — 둘 다 이 카드의 음량을 씁니다 */
      var cv = cardVol(it);
      var voices = [];
      if (it.start >= from - 0.03) voices.push({ at: it.start, buf: cueCache[it.cueId], cueId: it.cueId, vol: cv });
      if (it.countIn && it.countAt != null && it.countAt >= from - 0.03) {
        voices.push({ at: it.countAt, buf: cueCache[tl.countCueId], cueId: tl.countCueId, vol: cv });
      }
      voices.forEach(function (v) {
        if (!v.buf) return;
        var s = ctx.createBufferSource();
        s.buffer = v.buf;
        var g = ctx.createGain();
        var vol = C.clampSfxVol(v.vol);
        g.gain.value = vol;
        s.connect(g); g.connect(master);
        var when = base + (v.at - from);
        if (when < ctx.currentTime) return;
        s.start(when, 0, v.buf.duration);
        nodes.sources.push(s);
        cueInfo.push({ cueId: v.cueId, at: Math.round(v.at * 100) / 100, gain: Math.round(vol * 100) / 100 });
      });
    });
    nodes.info.cues = cueInfo;
    return nodes;
  }

  function playMix(from) {
    if (tap.active) finishTap();          // 찍기 중이면 노래를 멈추고 찍은 것까지 확정합니다
    if (!state.track) { toast('노래를 먼저 올려 주세요'); return; }
    if (!state.items.length) { toast(cueWord() + '을 하나 이상 담아 주세요'); return; }
    if (!state.timeline || !(state.timeline.total > 0.2)) { toast('순서를 확인해 주세요'); return; }
    /* 카드별 구령 음성이 아직 없으면 먼저 받아 옵니다 */
    var cid = C.countCueId(state.mode);
    if (cid && usesCountIn() && !cueCache[cid]) {
      toast(cueAudioWord() + ' 준비하는 중…');
      loadCue(cid).then(function () { playMix(from); })
        .catch(function () { toast(cueAudioWord() + ' 불러오지 못했어요. 인터넷 연결을 확인해 주세요.', true); });
      return;
    }
    stopMix();
    stopSong();
    var ctx = ac();
    ctx.resume();
    var tl = state.timeline;
    var startAt = C.clamp(from, 0, Math.max(0, tl.total - 0.05));
    var t0 = ctx.currentTime + 0.12;
    var g = buildGraph(ctx, tl, startAt, t0, ctx.destination);
    mixer = { sources: g.sources, startedAt: t0, from: startAt, raf: 0, volume: g.volume };
    state.playing = true;
    state.playOffset = startAt;
    el.playBtn.textContent = '❚❚';
    el.stickyPlay.textContent = '❚❚ 미리 듣기 중';
    el.playerTitle.textContent = '재생 중…';

    (function loop() {
      if (!mixer) return;
      var pos = mixPos();
      state.playOffset = pos;
      var total = tl.total;
      var pct = total > 0 ? Math.min(100, pos / total * 100) : 0;
      el.seek.value = String(Math.round(pct * 10));
      el.seek.style.setProperty('--p', pct + '%');
      el.prevTime.textContent = C.fmtClock(pos);
      el.playerTime.textContent = C.fmtClock(pos) + ' / ' + C.fmtClock(total);
      el.playerSub.textContent = mixTag();
      if (pos >= total - 0.02) { stopMix(); updatePlayerLabels(); return; }
      mixer.raf = raf(loop);
    })();
  }

  /* 재생 중인 믹스에 노래 볼륨을 즉시 반영 (0.02초 시간상수로 살짝 부드럽게) */
  function applyMusicVol() {
    if (!mixer || !mixer.volume) return;
    var ctx = ac();
    try { mixer.volume.gain.setTargetAtTime(state.musicVol, ctx.currentTime, 0.02); }
    catch (e) { mixer.volume.gain.value = state.musicVol; }
  }

  function toggleMix() {
    if (mixer) { stopMix(); updatePlayerLabels(); }
    else playMix(state.playOffset || 0);
  }

  function updatePlayerLabels() {
    var total = state.timeline ? state.timeline.total : 0;
    var pos = state.playing ? mixPos() : (state.playOffset || 0);
    el.prevTime.textContent = C.fmtClock(pos);
    el.playerTime.textContent = C.fmtClock(pos) + ' / ' + C.fmtClock(total);
    el.seek.value = String(total > 0 ? Math.round(pos / total * 1000) : 0);
    el.seek.style.setProperty('--p', (total > 0 ? pos / total * 100 : 0) + '%');
    el.playerTitle.textContent = '미리 듣기';
    el.playBtn.textContent = '▶';
    el.stickyPlay.textContent = '▶ 미리 듣기';
  }

  /* ---------------------------------------------------------- v19: 🎙️ 노래 들으며 직접 찍기
   * 노래를 재생하면서 현재 탭의 효과음 패드를 누르면
   *  - 그 소리를 바로 들려주고(모니터링)
   *  - 노래의 지금 위치(완성본 0:00 기준, 0.01초 단위)에 고정 시간 아이템으로 담습니다.
   * v20: 재생 바(슬라이더) · ⏪ -5초 · ▶️ 재생/⏸ 일시정지 · ⏩ +5초
   *      + 노래를 재생할 때 이미 찍어 둔 효과음도 그 시각에 함께 들려줍니다.
   */
  function tapSongDur() {
    if (!state.track) return 0;
    return Math.max(0, state.track.dur - (state.songStart || 0));
  }

  function tapNow() {
    if (!state.track) return 0;
    if (tap.dragging) return Math.max(0, Math.min(tap.lastRel, tapSongDur()));
    if (songPlayer) return Math.max(0, songPos() - (state.songStart || 0));
    return Math.max(0, Math.min(tap.lastRel, tapSongDur()));
  }

  function tapCurRel() {
    var max = tapSongDur();
    var rel = tap.dragging ? tap.lastRel : (songPlayer ? songPos() - (state.songStart || 0) : tap.lastRel);
    return C.clamp(Number(rel) || 0, 0, max);
  }

  /* 완성본 기준 상대 시각 rel(0:00 = songStart) → 원곡 절대 시각 */
  function tapAbs(rel) {
    var max = Math.max(0, state.track ? state.track.dur - 0.05 : 0);
    return C.clamp((state.songStart || 0) + rel, 0, max);
  }

  /* 0:00.00 ~ 1:10.00 표기 (재생 바 양쪽 시각) */
  function tapFmtSeek(sec) {
    sec = Math.max(0, Number(sec) || 0);
    var r = Math.round(sec * 100) / 100;
    var m = Math.floor(r / 60);
    var s = r - m * 60;
    return m + ':' + (s < 10 ? '0' : '') + s.toFixed(2);
  }

  function updateTapSeekUI() {
    if (!el.tapSeek) return;
    var max = tapSongDur();
    var rel = C.clamp(tap.lastRel || 0, 0, max);
    var pct = max > 0 ? rel / max * 100 : 0;
    if (!tap.dragging) el.tapSeek.value = String(Math.round(pct * 10));
    el.tapSeek.style.setProperty('--p', pct + '%');
    if (el.tapCur) el.tapCur.textContent = tapFmtSeek(rel);
    if (el.tapDur) el.tapDur.textContent = tapFmtSeek(max);
    if (el.tapElapsed) el.tapElapsed.textContent = C.fmtSec2(rel);
    if (el.tapPlay) el.tapPlay.textContent = songPlayer ? '⏸ 일시정지' : '▶️ 재생';
  }

  /* 슬라이더 끌기: 재생 중이면 잠깐 뒤 그 위치에서 다시 재생(예약 재배치), 멈춤이면 위치만 옮깁니다 */
  function tapSeekTo(rel, opts) {
    if (!state.track) return 0;
    opts = opts || {};
    var max = tapSongDur();
    rel = C.roundSec2(C.clamp(Number(rel) || 0, 0, max));
    var wasPlaying = !!songPlayer;
    tap.lastRel = rel;
    songPlayerOffset = tapAbs(rel);
    updateSongSeekUI(songPlayerOffset);
    updateTapSeekUI();
    if (wasPlaying) {
      clearTimeout(tapSeekTimer);
      if (opts.debounce) {
        tapSeekTimer = setTimeout(function () {
          if (!tap.active || !songPlayer) return;
          if (tap.lastRel >= tapSongDur() - 0.02) { stopSong(); return; }
          playSong(tapAbs(tap.lastRel), { minSongStart: true });
        }, 70);
      } else if (rel >= max - 0.02) {
        stopSong();
      } else {
        playSong(songPlayerOffset, { minSongStart: true });
      }
    }
    return rel;
  }

  /* 슬라이더에서 손을 떼면: 끝난 상태였다면 그 위치부터 바로 이어서 재생 */
  function tapSeekCommit(rel, wasEnded) {
    if (!state.track) return 0;
    var max = tapSongDur();
    rel = C.roundSec2(C.clamp(Number(rel) || 0, 0, max));
    clearTimeout(tapSeekTimer);
    var playing = !!songPlayer;
    tap.dragging = false;
    tap.lastRel = rel;
    songPlayerOffset = tapAbs(rel);
    updateSongSeekUI(songPlayerOffset);
    if (playing) {
      if (rel >= max - 0.02) stopSong();
      else playSong(songPlayerOffset, { minSongStart: true });
    } else if (wasEnded && rel < max - 0.02) {
      playSong(songPlayerOffset, { minSongStart: true });
    }
    updateTapSeekUI();
    return rel;
  }

  /* ⏪ -5초 / ⏩ +5초 — 재생 중·끝난 직후에는 그 자리에서 바로 다시 재생, 멈춤 상태면 위치만 이동 */
  function tapStepBy(delta) {
    if (!state.track) { toast('노래를 먼저 올려 주세요', true); return 0; }
    var max = tapSongDur();
    var cur = tapCurRel();
    var wasPlaying = !!songPlayer;
    var wasEnded = !wasPlaying && tap.lastRel >= max - 0.05;
    var target = C.roundSec2(C.clamp(cur + delta, 0, max));
    tap.dragging = false;
    tap.lastRel = target;
    songPlayerOffset = tapAbs(target);
    updateSongSeekUI(songPlayerOffset);
    clearTimeout(tapSeekTimer);
    if (wasPlaying || wasEnded) {
      if (target >= max - 0.02) stopSong();
      else playSong(songPlayerOffset, { minSongStart: true });
    }
    updateTapSeekUI();
    return target;
  }

  /* ▶️ 재생 / ⏸ 일시정지 */
  function tapTogglePlayback() {
    if (!state.track) { toast('노래를 먼저 올려 주세요', true); return; }
    var max = tapSongDur();
    clearTimeout(tapSeekTimer);
    tap.dragging = false;
    if (songPlayer) {
      var rel = C.roundSec2(C.clamp(songPos() - (state.songStart || 0), 0, max));
      songPlayerOffset = tapAbs(rel);
      stopSong();                       // 예약된 효과음도 함께 취소
      tap.lastRel = rel;
      updateTapSeekUI();
      el.tapStatus.textContent = '❚❚ 일시정지 · ▶ 재생으로 이어 찍기';
      return;
    }
    var startRel = tap.lastRel;
    if (startRel >= max - 0.05) startRel = 0;       // 끝난 뒤 ▶ 재생 → 처음부터
    startRel = C.roundSec2(C.clamp(startRel, 0, max));
    tap.lastRel = startRel;
    songPlayerOffset = tapAbs(startRel);
    updateSongSeekUI(songPlayerOffset);
    if (startRel < max - 0.02) {
      playSong(songPlayerOffset, { minSongStart: true });
      el.tapStatus.textContent = '▶ 노래 재생 중 · 패드를 탁!';
    }
    updateTapSeekUI();
  }

  /* v22: 카드 ▶·찍기 패드 바로 듣기 — vol은 그 카드의 음량 배율 (기본 1) */
  function monitorCue(cueId, vol) {
    var buf = cueCache[cueId];
    var v = C.clampSfxVol(vol);
    if (!buf) {
      /* 아직 받지 않은 효과음도 받은 뒤 바로 들려줍니다 */
      loadCue(cueId).then(function () { monitorCue(cueId, v); }).catch(function () {});
      return;
    }
    try {
      var ctx = ac();
      ctx.resume();
      var s = ctx.createBufferSource();
      s.buffer = buf;
      var g = ctx.createGain();
      g.gain.value = 0.95 * v;
      /* 200%까지 키워도 찢어지지 않게 기존 소프트클립을 통과 */
      var safe = ctx.createWaveShaper();
      safe.curve = softClipCurve();
      safe.oversample = 'none';
      s.connect(g); g.connect(safe); safe.connect(ctx.destination);
      s.start();
      tapLogAdd({ kind: 'monitor', cueId: cueId, rel: C.roundSec2(tapNow()), gain: Math.round(v * 100) / 100 });
    } catch (e) {}
  }

  function renderTapPads() {
    if (!el.tapPads) return;
    /* v25: 스텝트레이닝 & 음악품새는 두 탭 모두 맨 윗줄에 공통 구령 2개(3, 2, 1 GO! · 겨루기스텝 시작) */
    var cues = C.tapPadCues(state.mode, state.group);
    el.tapPads.innerHTML = '';
    el.tapPads.classList.toggle('step-pads', state.mode === 'step' && state.group === 'step');
    cues.forEach(function (cue) {
      var b = document.createElement('button');
      b.type = 'button';
      /* 📣 맨 윗줄 공통 구령은 연노랑(cue)·연보라(start) 포인트 톤으로 효과음 패드와 구분 */
      var pin = state.mode === 'step' && cue.pin === true;
      b.className = 'tap-pad' + (pin ? ' pin ' + (cue.kind === 'cue' ? 'pin-cue' : 'pin-start') : '') + (cue.double ? ' x2' : '');
      b.dataset.tapCue = cue.id;
      b.title = cue.say;
      b.setAttribute('aria-label', displayLabel(cue) + ' 찍기');
      b.textContent = (pin ? '📣 ' : '') + displayLabel(cue).replace(' 멘트', '');
      el.tapPads.appendChild(b);
    });
    if (el.tapWord) el.tapWord.textContent = cueWord();
  }

  function preloadTapPads() {
    if (!state.mode) return;
    C.tapPadCues(state.mode, state.group).forEach(function (cue) {
      if (cueCache[cue.id] || cueLoading[cue.id]) return;
      loadCue(cue.id).then(function () { if (tap.active) scheduleRecompute(); }).catch(function () {});
    });
  }

  function updateTapCount() {
    if (el.tapCount) el.tapCount.textContent = tap.taps + '개 찍음';
  }

  function tapLoop() {
    if (!tap.active) return;
    var max = tapSongDur();
    if (!tap.dragging) {
      if (songPlayer) tap.lastRel = C.clamp(songPos() - (state.songStart || 0), 0, max);
      else if (tap.lastRel >= max - 0.05) tap.lastRel = max;
    }
    if (songPlayer) el.tapStatus.textContent = '▶ 노래 재생 중 · 패드를 탁!';
    else if (tap.lastRel >= max - 0.05) el.tapStatus.textContent = '⏹ 노래가 끝났어요 · ⏪ -5초 또는 바를 끌어 이어 찍기';
    else el.tapStatus.textContent = '❚❚ 일시정지 · ▶ 재생으로 이어 찍기';
    updateTapSeekUI();
    tap.raf = raf(tapLoop);
  }

  function startTapPlayback() {
    if (!state.track) { toast('노래를 먼저 올려 주세요', true); return; }
    clearTimeout(tapSeekTimer);
    tap.dragging = false;
    tap.lastRel = 0;
    songPlayerOffset = tapAbs(0);
    updateSongSeekUI(songPlayerOffset);
    playSong(songPlayerOffset, { minSongStart: true });
    el.tapStatus.textContent = '▶ 노래 재생 중 · 패드를 탁!';
    updateTapSeekUI();
  }

  function openTap() {
    if (tap.active) return;
    if (!state.track) { toast('노래를 먼저 올려 주세요', true); return; }
    stopMix();
    tap.active = true;
    tap.taps = 0;
    tap.dragging = false;
    tap.dragEnded = false;
    el.tapPanel.hidden = false;
    el.tapOpen.hidden = true;
    el.tapFeed.className = 'tap-feed idle';
    el.tapFeed.textContent = '아직 찍은 게 없어요 · 패드를 누르면 그 시간(0.01초)에 바로 담겨요';
    histPush('tap');
    updateTapCount();
    renderTapPads();
    preloadTapPads();
    /* 이미 담아 둔 효과음도 노래와 함께 들려줄 수 있게 미리 받아 둡니다 */
    state.items.forEach(function (it) { if (it && it.cueId) loadCue(it.cueId).catch(function () {}); });
    startTapPlayback();
    cancelAnimationFrame(tap.raf);
    tap.raf = raf(tapLoop);
    try { el.tapPanel.scrollIntoView({ block: 'nearest' }); } catch (e) {}
  }

  function closeTap(fromNav) {
    if (!tap.active) return;
    tap.active = false;
    tap.dragging = false;
    clearTimeout(tapSeekTimer);
    cancelAnimationFrame(tap.raf);
    stopSong();
    el.tapPanel.hidden = true;
    el.tapOpen.hidden = false;
    if (!fromNav && window.history && history.state && history.state.k === 'tap') {
      histArmSkip();
      try { history.back(); } catch (e) { histSkip = 0; }
    }
  }

  function finishTap() {
    if (!tap.active) return;
    var n = tap.taps;
    closeTap();
    recompute();
    saveSettings();
    if (n > 0) toast(n + '개 찍었어요 · 바로 ▶ 미리 듣기 / ⬇ 저장');
    else toast('찍은 효과음이 없어요');
  }

  function tapCue(cueId) {
    if (!tap.active) return;
    var cue = C.cueById(state.mode, cueId);
    if (!cue) return;
    var t = C.roundSec2(tapNow());
    monitorCue(cueId);
    state.items.push({ cueId: cueId, beats: null, atSec: t });
    if (!state.durations[cueId]) loadCue(cueId).then(recompute).catch(function () {});
    tap.taps++;
    tap.lastRel = t;
    recompute();
    saveSettings();
    updateTapCount();
    el.tapFeed.className = 'tap-feed';
    el.tapFeed.textContent = '📍 ' + displayLabel(cue).replace(' 멘트', '') + ' · ' + C.fmtSec2(t) + ' 찍힘!';
    var pad = el.tapPads.querySelector('[data-tap-cue="' + cueId + '"]');
    if (pad) {
      pad.classList.add('hit');
      setTimeout(function () { pad.classList.remove('hit'); }, 140);
    }
  }

  /* ---------------------------------------------------------- 저장 (렌더 + 인코딩) */
  function setProgress(on, pct, stage) {
    el.saveProgress.classList.toggle('on', !!on);
    if (!on) return;
    if (pct != null) {
      el.saveBar.style.width = Math.max(0, Math.min(100, pct)) + '%';
      el.savePct.textContent = Math.round(Math.max(0, Math.min(100, pct))) + '%';
    }
    if (stage) el.saveStage.textContent = stage;
  }

  function renderMix() {
    var tl = state.timeline;
    var sr = 44100;
    var ch = state.track.ch > 1 ? 2 : 1;
    var len = Math.max(1, Math.ceil(tl.total * sr));
    var octx = new OfflineAudioContext(ch, len, sr);
    buildGraph(octx, tl, 0, 0, octx.destination);
    return octx.startRendering().then(function (buf) {
      var out = [];
      for (var c = 0; c < buf.numberOfChannels; c++) out.push(buf.getChannelData(c));
      return out;
    });
  }

  function floatToInt16(src, from, len, dst) {
    for (var i = 0; i < len; i++) {
      var v = src[from + i];
      v = v > 1 ? 1 : (v < -1 ? -1 : v);
      dst[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
    }
  }

  function encodeMp3(chans, sampleRate, kbps, onProgress) {
    return new Promise(function (resolve, reject) {
      if (!window.lamejs || !window.lamejs.Mp3Encoder) {
        reject(new Error('MP3 인코더를 불러오지 못했어요'));
        return;
      }
      var enc;
      try { enc = new window.lamejs.Mp3Encoder(chans.length, sampleRate, kbps); }
      catch (e) { reject(e); return; }

      var n = chans[0].length;
      var block = 1152 * 16;
      var L = new Int16Array(block);
      var R = chans.length > 1 ? new Int16Array(block) : null;
      var parts = [];
      var i = 0, batches = 0;

      function step() {
        try {
          var guard = 0;
          while (i < n && guard < 6) {
            var len = Math.min(block, n - i);
            floatToInt16(chans[0], i, len, L);
            var buf;
            if (R) {
              floatToInt16(chans[1], i, len, R);
              buf = enc.encodeBuffer(L.subarray(0, len), R.subarray(0, len));
            } else {
              buf = enc.encodeBuffer(L.subarray(0, len));
            }
            if (buf.length) parts.push(new Int8Array(buf));
            i += len;
            guard++;
            batches++;
          }
          if (onProgress) onProgress(Math.min(1, i / n));
          if (i < n) { setTimeout(step, 0); return; }
          var tail = enc.flush();
          if (tail.length) parts.push(new Int8Array(tail));
          resolve(new Blob(parts, { type: 'audio/mpeg' }));
        } catch (e) { reject(e); }
      }
      step();
    });
  }

  function downloadBlob(blob, filename) {
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.style.display = 'none';
    document.body.appendChild(a);
    a.click();
    setTimeout(function () {
      try { a.remove(); URL.revokeObjectURL(url); } catch (e) {}
    }, 15000);
  }

  var saving = false;
  function save() {
    if (saving) return;
    if (!state.track) { toast('노래를 먼저 올려 주세요', true); return; }
    if (!state.items.length) { toast(cueWord() + '을 하나 이상 담아 주세요', true); return; }
    if (!(state.timeline && state.timeline.total > 0.2)) { toast('순서를 확인해 주세요', true); return; }

    /* 아직 받지 못한 구령 음성이 있으면 먼저 준비합니다 */
    var missing = [];
    state.items.forEach(function (it) { if (!cueCache[it.cueId]) missing.push(it.cueId); });
    var countId = C.countCueId(state.mode);
    if (countId && usesCountIn() && !cueCache[countId]) missing.push(countId);
    if (missing.length) {
      toast(cueAudioWord() + ' 준비하는 중…');
      Promise.all(missing.map(function (id) { return loadCue(id).catch(function () {}); })).then(function () {
        var still = state.items.filter(function (it) { return !cueCache[it.cueId]; });
        if (countId && usesCountIn() && !cueCache[countId]) still.push(countId);
        if (still.length) toast(cueAudioWord() + ' 불러오지 못했어요. 인터넷 연결을 확인해 주세요.', true);
        else save();
      });
      return;
    }

    saving = true;
    stopMix();
    el.saveBtn.disabled = true;
    el.stickySave.disabled = true;
    var ext = state.fmt === 'wav' ? 'wav' : 'mp3';
    var filename = C.sanitizeFilename(el.fileName.value, ext);
    setProgress(true, 2, '믹싱 준비 중…');

    var fake = 4;
    var ticker = setInterval(function () {
      if (fake < 45) { fake += 1.5; setProgress(true, fake, '노래와 ' + cueWord() + '을 섞는 중…'); }
    }, 220);

    tick(60)
      .then(function () { return renderMix(); })
      .then(function (chans) {
        clearInterval(ticker);
        setProgress(true, 48, '믹싱 완료');
        if (ext === 'wav') {
          setProgress(true, 60, 'WAV 만드는 중…');
          var ab = C.encodeWav(chans, 44100);
          return { blob: new Blob([ab], { type: 'audio/wav' }), size: ab.byteLength };
        }
        return encodeMp3(chans, 44100, state.kbps, function (p) {
          setProgress(true, 50 + p * 48, 'MP3로 바꾸는 중…');
        }).then(function (blob) { return { blob: blob, size: blob.size }; });
      })
      .then(function (res) {
        setProgress(true, 100, '저장 완료!');
        downloadBlob(res.blob, filename);
        toast('저장했어요 · ' + filename + ' (' + C.fmtBytes(res.size) + ')');
        setTimeout(function () { setProgress(false); }, 1800);
      })
      .catch(function (err) {
        clearInterval(ticker);
        setProgress(false);
        console.error(err);
        toast('저장에 실패했어요: ' + (err && err.message ? err.message : '다시 시도해 주세요'), true);
      })
      .then(function () {
        saving = false;
        el.saveBtn.disabled = false;
        el.stickySave.disabled = false;
      });
  }

  /* ---------------------------------------------------------- 파일 이름 */
  function updateFileNote() {
    var ext = state.fmt === 'wav' ? 'wav' : 'mp3';
    var full = C.sanitizeFilename(el.fileName.value, ext);
    el.fileExt.textContent = '.' + ext;
    el.fileNote.textContent = full;
    el.saveLabel.textContent = (ext === 'wav' ? 'WAV' : 'MP3') + '로 저장';
    el.saveBtn.firstChild.textContent = '⬇️ ';
  }

  /* ---------------------------------------------------------- 🔙 뒤로가기 가드 (v26)
   * 안드로이드 뒤로가기(popstate):
   *   · 찍기 패드(하위 패널)·스튜디오 화면이 열려 있으면 → 그 화면만 닫고 전 화면으로 복귀 (앱 밖으로 안 나감)
   *   · 맨 앞 홈 화면에서는 1번째 뒤로가기 → '한 번 더 누르면 종료돼요' 토스트(2초) · 2번째에 종료 허용
   *   · history 항목은 화면 단계(홈→스튜디오→찍기 패드)와 1:1 로 맞추고,
   *     화면의 ← 버튼으로 홈까지 돌아갈 때는 history.go(-n) 로 함께 정리합니다. */
  var HIST_EXIT_MS = 2000;
  var histSkip = 0, histSkipTm = null;
  var histExitArmed = false, histExitTm = null;
  function histIsGuard() { var s = window.history && history.state; return !!(s && s.k === 'guard'); }
  function histPushGuard() {
    if (histIsGuard()) return;
    try { history.pushState({ mp: 1, k: 'guard' }, ''); } catch (e) {}
  }
  function histDisarmExit() { histExitArmed = false; clearTimeout(histExitTm); }
  function histArmSkip() {
    histSkip = 1; clearTimeout(histSkipTm);
    histSkipTm = setTimeout(function () { histSkip = 0; }, 900);
  }
  function histInit() {
    try { history.replaceState({ mp: 1, k: 'home' }, ''); } catch (e) {}
    histPushGuard();
  }
  function histPush(k, extra) {
    histDisarmExit();
    var cur = window.history && history.state;
    var st = Object.assign({ mp: 1, k: k }, extra || {});
    try {
      if (cur && cur.k === k) { history.replaceState(st, ''); return; }   /* 같은 화면이면 항목을 더 쌓지 않음 */
      if (!cur || !cur.k || cur.k === 'home') histPushGuard();            /* 홈 베이스 위에 가드가 없으면 먼저 쌓음 */
      history.pushState(st, '');
    } catch (e) {}
  }
  function onPopState() {
    if (histSkip > 0) { histSkip = 0; clearTimeout(histSkipTm); return; }
    if (tap.active) { closeTap(true); return; }                             /* 찍기 패드만 닫기 → 스튜디오 유지 */
    if (!$('viewStudio').hidden) { goHomeDom(); histPushGuard(); return; }  /* 스튜디오 → 홈 */
    if (histExitArmed) { histDisarmExit(); return; }                        /* 2번째 뒤로가기 → 종료 허용 */
    histExitArmed = true;
    toast('한 번 더 누르면 종료돼요');
    clearTimeout(histExitTm);
    histExitTm = setTimeout(function () {
      histExitArmed = false;
      if ($('viewStudio').hidden && !tap.active) histPushGuard();
    }, HIST_EXIT_MS);
  }
  window.addEventListener('popstate', onPopState);

  /* ---------------------------------------------------------- 모드 · 화면 */
  function openMode(mode) {
    var m = C.getMode(mode);
    if (!m) return;
    stopMix();
    stopSong();
    closeTap();
    state.mode = mode;
    state.group = m.defaultGroup || (m.groups[1] ? m.groups[1].id : m.groups[0].id);
    state.playOffset = 0;
    state.nameEdited = false;
    state.track = null;
    state.wavePeaks = null;
    state.durations = {};
    Object.keys(cueCache).forEach(function (k) {
      if (C.cueById(mode, k) && cueCache[k]) state.durations[k] = cueCache[k].duration;
    });
    state.bpm = 120;
    state.start = 6;
    state.songStart = 0;
    state.musicVol = 1;
    state.items = C.defaultTimeline(mode);

    var saved = saveSettings._cache && saveSettings._cache.modes && saveSettings._cache.modes[mode];
    if (saved) {
      if (saved.bpm >= 40 && saved.bpm <= 240) state.bpm = saved.bpm;
      if (saved.start >= 0) state.start = saved.start;
      if (saved.songStart >= 0) state.songStart = saved.songStart;   // 노래를 되살릴 때 곡 길이에 맞춰 다시 보정
      if (saved.tail >= 0) state.tail = saved.tail;
      if (saved.fade >= 0) state.fade = saved.fade;
      if (saved.duck >= 0 && saved.duck <= 1) state.duck = saved.duck;
      if (saved.musicVol >= 0.6 && saved.musicVol <= 1.8) state.musicVol = saved.musicVol;
      if (Array.isArray(saved.items) === false && saved.items) { /* noop */ }
      if (Array.isArray(saved.items) && saved.items.length) {
        var valid = saved.items.filter(function (it) { return it && C.cueById(mode, it.cueId); })
          .map(function (it) {
            /* 저장된 '카드별 구령'은 동작 카드에만 되살립니다 */
            var cue = C.cueById(mode, it.cueId);
            var back;
            if (it.beats == null && it.atSec != null && isFinite(Number(it.atSec))) {
              /* v19: 박자 해제(고정 시간) 카드는 고정 시각 그대로 되살립니다 */
              back = { cueId: it.cueId, beats: null, atSec: C.roundSec2(it.atSec) };
            } else {
              back = { cueId: it.cueId, beats: it.beats };
            }
            if (it.countIn && cue && !cue.kind && cue.id !== C.countCueId(mode)) back.countIn = true;
            /* v22: 카드별 음량(item.vol) 되살리기 */
            if (it.vol != null) {
              var iv = C.clampSfxVol(it.vol);
              if (Math.abs(iv - 1) > 1e-6) back.vol = Math.round(iv * 100) / 100;
            }
            return back;
          });
        if (valid.length) state.items = valid;
      }
    }

    el.drop.hidden = false;
    el.dropHint.hidden = false;
    el.trackBox.hidden = true;
    resetDrop();
    el.fileInput.value = '';
    el.autoBpmBtn.hidden = true;
    el.studioEmoji.textContent = m.emoji;
    el.studioTitle.textContent = m.name;
    el.studioSub.textContent = m.subtitle;
    el.studioMode.textContent = 'MUSIC PICK · STUDIO';
    el.bpmInput.value = fmtBpm(state.bpm);
    el.startInput.value = C.fmtClock(state.start);
    el.bpmHint.className = 'hint';
    el.bpmHint.textContent = '노래를 올리면 박자를 자동으로 찾아 드려요.';
    el.bpmTag.textContent = '';
    el.fileName.value = C.defaultFilename(mode);
    updateFileNote();
    songPlayerOffset = 0;
    if (el.songSeek) { el.songSeek.value = '0'; el.songSeek.style.setProperty('--p', '0%'); }
    el.songTime.textContent = '0:00 / 0:00';
    el.trackName.textContent = '';
    el.trackDur.textContent = '';

    /* 모드별 호칭 (몸풀기·줄넘기 "구령" / 스텝트레이닝 & 음악품새 "효과음") */
    var cw = cueWord();
    el.startLabel.textContent = cw + ' 시작 시간';
    el.startHint.textContent = '이 시각부터 첫 ' + cw + '이 나와요';
    el.step2Title.textContent = cw + ' 순서 짜기';
    el.step2Sub.textContent = cw + '을 누르면 아래 순서에 담겨요';
    el.emptyBold.textContent = '아직 담긴 ' + cw + '이 없어요.';
    el.emptySub.textContent = '위에서 쓰는 ' + cw + '을 눌러 순서를 만들어 주세요.';
    el.sumCuesLabel.textContent = cw;

    /* 이 모드에서 이미 올린 노래가 있으면 그대로 되살립니다 (메모리 → 기기 저장소) */
    if (trackStore[mode]) {
      applyTrackInfo(trackStore[mode], { keepSongStart: true });
    } else {
      state.track = null;
      restoreTrack(mode);
    }
    el.seek.value = '0';
    el.prevTime.textContent = '0:00';
    state.playing = false;

    renderTabs();
    recompute();
    updatePlayerLabels();
    updateFmtUI();

    $('viewHome').hidden = true;
    $('viewStudio').hidden = false;
    window.scrollTo(0, 0);
    histPush('studio', { mode: mode });
    warmCues();
    saveSettings();
  }

  function goHomeDom() {
    stopMix();
    stopSong();
    closeTap(true);
    $('viewStudio').hidden = true;
    $('viewHome').hidden = false;
    window.scrollTo(0, 0);
    state.mode = null;
  }
  function goHome() {
    goHomeDom();
    histDisarmExit();
    var k = window.history && history.state && history.state.k;
    var n = k === 'tap' ? 2 : (k === 'studio' ? 1 : 0);
    if (n > 0) { histArmSkip(); try { history.go(-n); } catch (e) { histSkip = 0; } }
    else histPushGuard();
  }

  /* ---------------------------------------------------------- 이벤트 */
  function bind() {
    el.hubCards.addEventListener('click', function (e) {
      var b = e.target.closest('[data-mode]');
      if (b) openMode(b.dataset.mode);
    });
    el.backBtn.addEventListener('click', goHome);

    /* 패치 배지 — 서비스 워커 캐시만 비우고 새로고침 (localStorage·IndexedDB는 그대로) */
    (function bindPatch() {
      var pb = $('patchRefresh');
      if (!pb) return;
      var go = function () {
        toast('최신 버전 불러오는 중…');
        var done = false;
        var finish = function () {
          if (done) return;
          done = true;
          var u = new URL(location.href);
          u.searchParams.set('_r', Date.now());
          location.replace(u.toString());
        };
        var tasks = [];
        try {
          if ('caches' in window) {
            tasks.push(caches.keys().then(function (ks) {
              return Promise.all(ks.map(function (k) { return caches.delete(k); }));
            }));
          }
          if (navigator.serviceWorker && navigator.serviceWorker.getRegistrations) {
            tasks.push(navigator.serviceWorker.getRegistrations().then(function (regs) {
              return Promise.all(regs.map(function (r) { return r.update().catch(function () {}); }));
            }));
          }
        } catch (e) {}
        /* 안내 문구가 보이도록 최소 0.25초는 두고, 늦어도 0.9초 안에 새로고침 */
        var afterTasks = function () { setTimeout(finish, 250); };
        Promise.all(tasks).then(afterTasks, afterTasks);
        setTimeout(finish, 900);
      };
      pb.addEventListener('click', go);
      pb.addEventListener('keydown', function (ev) {
        if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); go(); }
      });
    })();

    /* 파일 */
    el.drop.addEventListener('click', function () { el.fileInput.click(); });
    el.fileInput.addEventListener('change', function (e) { readFile(e.target.files && e.target.files[0]); });
    el.changeTrack.addEventListener('click', function () { el.fileInput.click(); });
    ['dragenter', 'dragover'].forEach(function (t) {
      el.drop.addEventListener(t, function (e) { e.preventDefault(); el.drop.classList.add('over'); });
    });
    ['dragleave', 'drop'].forEach(function (t) {
      el.drop.addEventListener(t, function (e) { e.preventDefault(); el.drop.classList.remove('over'); });
    });
    el.drop.addEventListener('drop', function (e) {
      var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      readFile(f);
    });

    /* BPM */
    el.bpmMinus.addEventListener('click', function () { setBpm(Math.round(state.bpm) - 1); });
    el.bpmPlus.addEventListener('click', function () { setBpm(Math.round(state.bpm) + 1); });
    el.bpmInput.addEventListener('change', function () { setBpm(parseFloat(el.bpmInput.value)); });
    el.bpmInput.addEventListener('input', function () {
      var v = parseFloat(el.bpmInput.value);
      if (isFinite(v) && v >= 40 && v <= 240) { state.bpm = v; recompute(); }
    });
    el.bpmInput.addEventListener('blur', function () { setBpm(parseFloat(el.bpmInput.value)); });
    el.tapBtn.addEventListener('click', onTap);
    $('autoBpmBtn').addEventListener('click', function () {
      if (!state.track) toast('노래를 먼저 올려 주세요');
      else autoDetectBpm(true);
    });

    /* 노래 시작 위치 — 파형을 밀어서 (꾹 누르면 정밀 조절) */
    bindWaveDrag();
    el.resetSongStart.addEventListener('click', function () {
      if (!state.track) return;
      applySongStart(0, 'wave');
    });

    /* 시작 시간 */
    el.startInput.addEventListener('change', function () {
      var maxStart = state.track ? Math.max(0, state.track.dur - state.songStart - 0.2) : 9999;
      state.start = Math.min(C.parseClock(el.startInput.value), maxStart);
      el.startInput.value = C.fmtClock(state.start);
      state.playOffset = 0;
      recompute(); saveSettings(); updatePlayerLabels();
    });
    el.startInput.addEventListener('keydown', function (e) { if (e.key === 'Enter') el.startInput.blur(); });
    el.usePos.addEventListener('click', function () {
      if (!state.track) { toast('노래를 먼저 올려 주세요'); return; }
      var pos = songPlayer ? songPos() : songPlayerOffset;
      var ss = state.songStart || 0;
      if (pos <= 0 && ss <= 0) { toast('먼저 노래를 재생한 뒤 눌러 주세요', true); return; }
      var rel = Math.max(0, pos - ss);
      state.start = Math.min(rel, Math.max(0, state.track.dur - ss - 0.2));
      el.startInput.value = C.fmtClock(state.start);
      recompute(); saveSettings(); updatePlayerLabels();
      toast(cueWord() + ' 시작을 ' + C.fmtClock(state.start) + '로 맞췄어요');
    });
    el.songPlay.addEventListener('click', toggleSong);
    el.songRewind.addEventListener('click', function () {
      if (!state.track) { toast('노래를 먼저 올려 주세요'); return; }
      var wasPlaying = !!songPlayer;
      songPlayerOffset = state.songStart || 0;
      updateSongSeekUI(songPlayerOffset);
      if (wasPlaying) playSong(songPlayerOffset);
    });
    el.songSeek.addEventListener('input', function () {
      if (!state.track) { el.songSeek.value = '0'; el.songSeek.style.setProperty('--p', '0%'); return; }
      var pos = state.track.dur * (parseInt(el.songSeek.value, 10) / 1000);
      songPlayerOffset = pos;
      updateSongSeekUI(pos);
      if (songPlayer) {
        clearTimeout(songSeekTimer);
        songSeekTimer = setTimeout(function () {
          if (songPlayer) playSong(songPlayerOffset);
        }, 70);
      }
    });

    /* 팔레트 */
    el.groupTabs.addEventListener('click', function (e) {
      var b = e.target.closest('[data-group]');
      if (!b) return;
      state.group = b.dataset.group;
      renderTabs();
    });
    el.quickCues.addEventListener('click', function (e) {
      var b = e.target.closest('[data-cue]');
      if (!b) return;
      addCue(b.dataset.cue);
    });
    el.cuePalette.addEventListener('click', function (e) {
      var b = e.target.closest('[data-cue]');
      if (!b) return;
      addCue(b.dataset.cue);
    });
    el.addAllBtn.addEventListener('click', function () {
      /* v25: 화면에 보이는 기본 효과음만 담습니다 (×2 숨김) */
      var cues = C.uiCuesInGroup(state.mode, state.group);
      cues.forEach(function (c) { addCue(c.id, true); });
      toast(cues.length + '개 ' + cueWord() + '을 담았어요');
    });
    el.clearList.addEventListener('click', function () {
      if (!state.items.length) return;
      state.items = [];
      recompute(); saveSettings();
      toast('순서를 비웠어요');
    });

    /* 타임라인 */
    /* v22: 카드 윗줄 미니 음량 슬라이더 — 드래그·재렌더 없이 값만 바로 반영 */
    el.timeline.addEventListener('input', function (e) {
      var r = e.target.closest && e.target.closest('input[data-item-vol]');
      if (!r) return;
      e.stopPropagation();
      var li = r.closest('.item');
      if (!li) return;
      setItemVol(parseInt(li.dataset.i, 10), parseInt(r.value, 10));
    });
    el.timeline.addEventListener('change', function (e) {
      var r = e.target.closest && e.target.closest('input[data-item-vol]');
      if (!r) return;
      e.stopPropagation();
      var li = r.closest('.item');
      if (!li) return;
      setItemVol(parseInt(li.dataset.i, 10), parseInt(r.value, 10));
    });
    el.timeline.addEventListener('click', function (e) {
      if (now() < dndSuppressUntil) { e.preventDefault(); e.stopPropagation(); return; }
      var btn = e.target.closest('[data-act]');
      if (!btn) return;
      var li = btn.closest('.item');
      var i = parseInt(li.dataset.i, 10);
      var act = btn.dataset.act;
      if (act === 'countin') {
        var item = state.items[i];
        if (!item || !isCountable(C.cueById(state.mode, item.cueId))) return;
        item.countIn = !item.countIn;
        if (item.countIn) {
          var cid = C.countCueId(state.mode);
          if (cid && !cueCache[cid]) loadCue(cid).then(recompute).catch(function () {});
          toast('이 동작 뒤에 "원! 투! 쓰리! 포!"');
        } else {
          toast('구령을 껐어요');
        }
        recompute(); saveSettings();
        return;
      }
      if (act === 'beats') {
        var bi = state.items[i];
        if (!bi) return;
        var want = parseInt(btn.dataset.beats, 10);
        var at = state.timeline && state.timeline.items[i] ? state.timeline.items[i].start : 0;
        if (C.toggleItemBeats(bi, want, at) === 'fixed') {
          /* v19: 선택된 박자 버튼을 한 번 더 누르면 해제 → 지금 시각에 고정 */
          toast('⏱️ 박자 해제 · ' + C.fmtSec2(bi.atSec) + '에 고정했어요');
        }
        recompute(); saveSettings();
        return;
      }
      if (act === 'nudge') {
        var ni = state.items[i];
        if (!ni || ni.beats != null || !isFinite(Number(ni.atSec))) return;
        C.nudgeItemSec(ni, parseFloat(btn.dataset.d));
        recompute(); saveSettings();
        toast('⏱️ ' + C.fmtSec2(ni.atSec) + ' 고정');
        return;
      }
      if (act === 'del') {
        state.items.splice(i, 1);
        recompute(); saveSettings();
        return;
      }
      if (act === 'up' && i > 0) {
        var t = state.items[i - 1]; state.items[i - 1] = state.items[i]; state.items[i] = t;
        recompute(); saveSettings();
        return;
      }
      if (act === 'down' && i < state.items.length - 1) {
        var t2 = state.items[i + 1]; state.items[i + 1] = state.items[i]; state.items[i] = t2;
        recompute(); saveSettings();
        return;
      }
      if (act === 'play') {
        if (!state.track) { toast('노래를 먼저 올려 주세요'); return; }
        var startAt = Math.max(0, state.timeline.items[i].start - 0.7);
        playMix(startAt);
        toast(C.fmtTime(state.timeline.items[i].start) + '부터 미리 듣기');
      }
    });

    /* 타임라인 — 길게 눌러 끌어 순서 바꾸기 */
    bindTimelineDrag();

    /* v19: 노래 들으며 직접 찍기 (v20: 재생 바 · -5초/+5초 · 재생/일시정지) */
    el.tapOpen.addEventListener('click', openTap);
    el.tapDone.addEventListener('click', finishTap);
    el.tapReplay.addEventListener('click', startTapPlayback);
    el.tapPlay.addEventListener('click', tapTogglePlayback);
    el.tapMinus5.addEventListener('click', function () { tapStepBy(-5); });
    el.tapPlus5.addEventListener('click', function () { tapStepBy(5); });
    el.tapSeek.addEventListener('input', function () {
      if (!state.track) return;
      if (!tap.dragging) {
        tap.dragEnded = !songPlayer && tap.lastRel >= tapSongDur() - 0.05;
      }
      tap.dragging = true;
      var max = tapSongDur();
      var rel = max * (parseInt(el.tapSeek.value, 10) / 1000);
      tapSeekTo(rel, { debounce: !!songPlayer });
    });
    el.tapSeek.addEventListener('change', function () {
      if (!state.track) { tap.dragging = false; return; }
      var max = tapSongDur();
      var rel = max * (parseInt(el.tapSeek.value, 10) / 1000);
      var wasEnded = tap.dragEnded;
      tap.dragEnded = false;
      tapSeekCommit(rel, wasEnded);
    });
    el.tapPads.addEventListener('pointerdown', function (e) {
      var b = e.target.closest('[data-tap-cue]');
      if (!b) return;
      e.preventDefault();
      tapCue(b.dataset.tapCue);
    });
    el.tapPads.addEventListener('click', function (e) {
      if (e.detail !== 0) return;     // 키보드 Enter·Space 로 누른 경우만
      var b = e.target.closest('[data-tap-cue]');
      if (b) tapCue(b.dataset.tapCue);
    });

    /* 여운 · 페이드 · 덕킹 */
    el.tailMinus.addEventListener('click', function () { state.tail = Math.max(0, state.tail - 1); recompute(); saveSettings(); });
    el.tailPlus.addEventListener('click', function () { state.tail = Math.min(12, state.tail + 1); recompute(); saveSettings(); });
    el.fadeMinus.addEventListener('click', function () { state.fade = Math.max(0, state.fade - 1); recompute(); saveSettings(); });
    el.fadePlus.addEventListener('click', function () { state.fade = Math.min(12, state.fade + 1); recompute(); saveSettings(); });
    el.duckRange.addEventListener('input', function () {
      state.duck = C.clamp(parseFloat(el.duckRange.value) / 100, 0, 1);
      el.duckVal.textContent = Math.round(state.duck * 100) + '%';
      if (state.items.length) el.playerSub.textContent = mixTag();
      recompute(); saveSettings();
    });

    /* 노래 볼륨 — 재생 중이면 지금 소리에 바로, 아니면 다음 미리 듣기·저장에 적용 */
    el.musicRange.addEventListener('input', function () {
      state.musicVol = C.clamp(parseFloat(el.musicRange.value) / 100, 0.6, 1.8);
      el.musicVal.textContent = Math.round(state.musicVol * 100) + '%';
      applyMusicVol();
      if (state.track && state.items.length && state.timeline && !state.timeline.overrun) {
        el.playerSub.textContent = mixTag();
      }
      saveSettings();
    });

    /* 미리 듣기 */
    el.playBtn.addEventListener('click', toggleMix);
    el.stickyPlay.addEventListener('click', toggleMix);
    el.seek.addEventListener('input', function () {
      var total = state.timeline ? state.timeline.total : 0;
      var pos = total * (parseInt(el.seek.value, 10) / 1000);
      state.playOffset = pos;
      if (mixer) { stopMix(); playMix(pos); }
      else { updatePlayerLabels(); }
    });

    /* 저장 */
    el.saveBtn.addEventListener('click', save);
    el.stickySave.addEventListener('click', save);
    el.fileName.addEventListener('input', function () {
      state.nameEdited = true;
      updateFileNote();
    });
    el.fileName.addEventListener('blur', function () {
      el.fileName.value = C.sanitizeFilename(el.fileName.value, '');
      updateFileNote();
    });
    el.fileName.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { el.fileName.blur(); save(); }
    });
    el.fmtSeg.addEventListener('click', function (e) {
      var b = e.target.closest('button[data-fmt]');
      if (!b) return;
      state.fmt = b.dataset.fmt;
      state.kbps = b.dataset.kbps ? parseInt(b.dataset.kbps, 10) : state.kbps;
      updateFmtUI();
      updateFileNote();
      saveSettings();
    });

    window.addEventListener('resize', function () { drawWave(); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !$('viewStudio').hidden) goHome();
    });
  }

  function updateFmtUI() {
    Array.prototype.forEach.call(el.fmtSeg.children, function (b) {
      var on = b.dataset.fmt === state.fmt && (state.fmt === 'wav' || parseInt(b.dataset.kbps, 10) === state.kbps);
      b.classList.toggle('on', on);
    });
  }

  function addCue(cueId, silent) {
    var cue = C.cueById(state.mode, cueId);
    if (!cue) return;
    state.items.push({ cueId: cueId, beats: cue.beats ? cue.beats : (cue.kind ? 8 : 16) });
    if (!state.durations[cueId]) loadCue(cueId).then(recompute).catch(function () {});
    recompute();
    saveSettings();
    if (!silent) toast(displayLabel(cue).replace(' 멘트', '') + ' 담았어요');
  }

  function onTap() {
    var t = now();
    if (tapTimes.length && t - tapTimes[tapTimes.length - 1] > 2.5) tapTimes = [];
    tapTimes.push(t);
    el.tapBtn.classList.add('on');
    setTimeout(function () { el.tapBtn.classList.remove('on'); }, 130);
    var bpm = C.bpmFromTaps(tapTimes);
    clearTimeout(tapTimer);
    tapTimer = setTimeout(function () { tapTimes = []; }, 3000);
    if (bpm) {
      setBpm(bpm);
      el.bpmHint.className = 'hint ok';
      el.bpmHint.textContent = tapTimes.length + '번 탭 · BPM ' + fmtBpm(bpm);
    } else {
      el.bpmHint.className = 'hint';
      el.bpmHint.textContent = '노래 박자에 맞춰 2번 이상 톡톡 눌러 주세요.';
    }
  }

  /* ---------------------------------------------------------- 시작 */
  function init() {
    el = {
      hubCards: $('hubCards'),
      backBtn: $('backBtn'),
      studioEmoji: $('studioEmoji'), studioTitle: $('studioTitle'), studioSub: $('studioSub'), studioMode: $('studioMode'),
      startLabel: $('startLabel'), startHint: $('startHint'),
      step2Title: $('step2Title'), step2Sub: $('step2Sub'), emptyBold: $('emptyBold'), emptySub: $('emptySub'), sumCuesLabel: $('sumCuesLabel'),
      drop: $('drop'), dropHint: $('dropHint'), fileInput: $('fileInput'), trackBox: $('trackBox'), trackName: $('trackName'), trackDur: $('trackDur'),
      changeTrack: $('changeTrack'), wave: $('wave'), waveEnd: $('waveEnd'), waveStart: $('waveStart'),
      bpmInput: $('bpmInput'), bpmMinus: $('bpmMinus'), bpmPlus: $('bpmPlus'), tapBtn: $('tapBtn'), bpmHint: $('bpmHint'), bpmTag: $('bpmTag'),
      resetSongStart: $('resetSongStart'), waveTip: $('waveTip'), waveBadge: $('waveBadge'),
      startInput: $('startInput'), usePos: $('usePos'), songRewind: $('songRewind'), songPlay: $('songPlay'), songSeek: $('songSeek'), songTime: $('songTime'),
      groupTabs: $('groupTabs'), quickCues: $('quickCues'), cuePalette: $('cuePalette'), paletteTitle: $('paletteTitle'), addAllBtn: $('addAllBtn'),
      timeline: $('timeline'), timelineEmpty: $('timelineEmpty'), timelineCount: $('timelineCount'), tlHint: $('tlHint'), timelineTip: $('tlTip'), clearList: $('clearList'),
      tapOpen: $('tapOpen'), tapPanel: $('tapPanel'), tapStatus: $('tapStatus'), tapElapsed: $('tapElapsed'),
      tapReplay: $('tapReplay'), tapDone: $('tapDone'), tapPads: $('tapPads'), tapFeed: $('tapFeed'),
      tapSeek: $('tapSeek'), tapCur: $('tapCur'), tapDur: $('tapDur'), tapPlay: $('tapPlay'),
      tapMinus5: $('tapMinus5'), tapPlus5: $('tapPlus5'),
      tapCount: $('tapCount'), tapWord: $('tapWord'),
      sumTotal: $('sumTotal'), sumCues: $('sumCues'), sumFade: $('sumFade'),
      tailMinus: $('tailMinus'), tailPlus: $('tailPlus'), tailVal: $('tailVal'),
      fadeMinus: $('fadeMinus'), fadePlus: $('fadePlus'), fadeVal: $('fadeVal'),
      duckRange: $('duckRange'), duckVal: $('duckVal'),
      musicRange: $('musicRange'), musicVal: $('musicVal'),
      playBtn: $('playBtn'), seek: $('seek'), prevTime: $('prevTime'), totalTime: $('totalTime'),
      playerTitle: $('playerTitle'), playerSub: $('playerSub'), playerTime: $('playerTime'),
      fileName: $('fileName'), fileExt: $('fileExt'), fileNote: $('fileNote'), fmtSeg: $('fmtSeg'), autoBpmBtn: $('autoBpmBtn'),
      saveBtn: $('saveBtn'), saveLabel: $('saveLabel'), saveProgress: $('saveProgress'), saveBar: $('saveBar'), saveStage: $('saveStage'), savePct: $('savePct'),
      stickyTotal: $('stickyTotal'), stickyPlay: $('stickyPlay'), stickySave: $('stickySave')
    };
    state.playOffset = 0;
    loadSettings();
    bind();
    updateFmtUI();
    histInit();

    document.addEventListener('pointerdown', function once() {
      try { ac().resume(); } catch (e) {}
      document.removeEventListener('pointerdown', once);
    }, { once: true });

    if ('serviceWorker' in navigator && location.protocol !== 'file:') {
      navigator.serviceWorker.register('sw.js').catch(function () {});
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();

  /* 테스트에서 쓰는 작은 창구 */
  window.__musicpick = {
    state: state,
    openMode: openMode,
    playMix: playMix,
    stopMix: stopMix,
    encodeMp3: encodeMp3,
    renderMix: renderMix,
    recompute: recompute,
    saveSettings: saveSettings,
    save: save,
    openTap: openTap,
    finishTap: finishTap,
    tapCue: tapCue,
    tapTogglePlayback: tapTogglePlayback,
    tapStepBy: tapStepBy,
    tapSeekTo: tapSeekTo,
    tapState: function () { return { active: tap.active, taps: tap.taps, lastRel: tap.lastRel, dragging: !!tap.dragging }; },
    /* v20: 찍기 재생 바·예약된 효과음 확인 창구 */
    tapDebug: function () {
      return {
        active: tap.active, playing: !!songPlayer, lastRel: Math.round(tap.lastRel * 100) / 100,
        songStart: state.songStart || 0, songDur: Math.round(tapSongDur() * 100) / 100,
        songPos: songPlayer ? Math.round(songPos() * 100) / 100 : null,
        sched: (songPlayer && songPlayer.cueSched ? songPlayer.cueSched : []).map(function (c) {
          return { cueId: c.cueId, kind: c.kind, rel: c.rel, delay: c.delay, gain: c.gain };
        }),
        log: tapLog.slice(-60)
      };
    },
    /* 재생 중 노래 볼륨이 실제로 반영됐는지 확인하는 창구 */
    mixVolume: function () { return mixer && mixer.volume ? mixer.volume.gain.value : null; },
    /* v22: 카드별 음량 확인·설정 창구 (타임라인 카드 인덱스 0부터) */
    getItemVol: function (i) { return cardVol(state.items[i]); },
    setItemVol: setItemVol,
    monitorCue: monitorCue,
    waveInfo: function () {
      return waveDrag ? { precision: !!waveDrag.precision, from: waveDrag.viewFrom, to: waveDrag.viewTo,
        songStart: state.songStart } : null;
    }
  };
})();
