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
    tail: 3,
    fade: 3,
    duck: 0.28,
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
  var trackStore = { warmup: null, rope: null };   // 모드별로 올린 노래 기억
  var AC = null;
  var mixer = null;           // { sources:[], master, startedAt, from, raf, playing }
  var songPlayer = null;      // { src, startedAt, from, raf, playing }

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
  function saveSettings() {
    try {
      var data = { fmt: state.fmt, kbps: state.kbps, modes: {} };
      ['warmup', 'rope'].forEach(function (m) {
        data.modes[m] = {
          bpm: state.mode === m ? state.bpm : undefined,
          start: state.mode === m ? state.start : undefined,
          tail: state.mode === m ? state.tail : undefined,
          fade: state.mode === m ? state.fade : undefined,
          duck: state.mode === m ? state.duck : undefined,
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
        var used = state.items.some(function (it) { return it.cueId === id; });
        if (used) recompute();
        setTimeout(next, 30);
      }).catch(function () { setTimeout(next, 30); });
    })();
  }

  /* ---------------------------------------------------------- timeline */
  function recompute() {
    if (!state.mode) return;
    state.timeline = C.computeTimeline({
      bpm: state.bpm,
      start: state.start,
      items: state.items,
      cueDur: state.durations,
      tail: state.tail,
      fade: state.fade,
      audioDur: state.track ? state.track.dur : 0
    });
    renderTimeline();
    renderSummary();
    drawWave();
  }

  function displayLabel(cue) {
    if (!cue) return '?';
    if (cue.kind === 'start') return '시작 멘트';
    if (cue.kind === 'end') return '마무리 멘트';
    return cue.label;
  }

  /* ---------------------------------------------------------- render: 타임라인 */
  function renderTimeline() {
    var ul = el.timeline;
    var tl = state.timeline;
    var frag = document.createDocumentFragment();
    var items = tl ? tl.items : [];

    el.timelineEmpty.hidden = items.length > 0;
    el.timelineCount.textContent = items.length + '개';
    if (!items.length) {
      el.tlHint.textContent = '';
    } else if (tl && tl.overrun) {
      el.tlHint.textContent = '⚠️ 노래보다 길어 뒤가 잘려요';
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
      var idx = document.createElement('span');
      idx.className = 'idx';
      idx.textContent = String(i + 1);
      var name = document.createElement('strong');
      name.textContent = displayLabel(cue);
      var time = document.createElement('span');
      time.className = 'time';
      time.textContent = C.fmtTime(it.start);
      top.appendChild(idx); top.appendChild(name); top.appendChild(time);

      var bot = document.createElement('div');
      bot.className = 'item-bot';

      var beats = document.createElement('div');
      beats.className = 'beats';
      C.BEATS_OPTIONS.forEach(function (b) {
        var bb = document.createElement('button');
        bb.type = 'button';
        bb.textContent = b;
        bb.dataset.act = 'beats';
        bb.dataset.beats = String(b);
        if (b === it.beats) bb.className = 'on';
        bb.title = b + '박자';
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
      bot.appendChild(btns);
      li.appendChild(top);
      li.appendChild(bot);
      frag.appendChild(li);
    });

    ul.innerHTML = '';
    ul.appendChild(frag);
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
    if (!state.track) {
      el.playerSub.textContent = '노래를 올리면 들을 수 있어요';
    } else if (!state.items.length) {
      el.playerSub.textContent = '구령을 하나 이상 담아 주세요';
    } else if (tl && tl.overrun) {
      el.playerSub.textContent = '노래가 짧아 끝부분이 잘려요';
    } else {
      el.playerSub.textContent = '구령 ' + state.items.length + '개 · 덕킹 ' + Math.round(state.duck * 100) + '%';
    }
    el.saveBtn.disabled = !state.track || !state.items.length;
    el.stickyPlay.disabled = !state.track || !state.items.length;
    el.stickySave.disabled = !state.track || !state.items.length;
    el.waveEnd.textContent = state.track ? C.fmtClock(state.track.dur) : '끝';
  }

  /* ---------------------------------------------------------- 파형 */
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
    var buckets = Math.max(48, Math.floor(w / 3.2));
    var peaks = C.peaks(state.track.buffer, buckets);
    var bw = w / buckets;
    var barW = Math.max(1.2, Math.min(3, bw * 0.62));
    var startX = Math.min(w, Math.max(0, state.start / dur * w));

    /* 끝 페이드 구간을 은은하게 표시 */
    if (state.timeline && state.timeline.fadeEnd > state.timeline.fadeStart) {
      var fx = state.timeline.fadeStart / dur * w;
      var fw = Math.max(2, (state.timeline.fadeEnd - state.timeline.fadeStart) / dur * w);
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
        var x = Math.min(w - 1, Math.max(0, it.start / dur * w));
        g.fillStyle = 'rgba(108,92,231,.75)';
        g.fillRect(Math.round(x), 3, 1.5, 8);
      });
    }

    /* 시작선 */
    g.fillStyle = '#6c5ce7';
    g.fillRect(Math.round(startX), 0, 2, h);
    g.beginPath();
    g.moveTo(Math.round(startX) - 4, 0);
    g.lineTo(Math.round(startX) + 6, 0);
    g.lineTo(Math.round(startX) + 1, 7);
    g.closePath();
    g.fill();
  }

  /* ---------------------------------------------------------- 구령 팔레트 */
  function renderTabs() {
    var mode = C.getMode(state.mode);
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
    el.paletteTitle.textContent = active ? active.name + ' 구령' : '구령';
    el.addAllBtn.hidden = !active || state.group === 'start';
    renderPalette();
  }

  function renderPalette() {
    var cues = C.cuesInGroup(state.mode, state.group);
    var box = el.cuePalette;
    box.innerHTML = '';
    cues.forEach(function (cue) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'chip' + (cue.kind ? ' kind-' + cue.kind : '');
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

  /* ---------------------------------------------------------- 노래 */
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
      ac().decodeAudioData(reader.result.slice(0))
        .then(function (buffer) { onTrack(file.name, buffer); })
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
    state.track = {
      name: name,
      buffer: buffer,
      dur: buffer.duration,
      sr: buffer.sampleRate,
      ch: buffer.numberOfChannels
    };
    trackStore[state.mode] = state.track;
    state.wavePeaks = null;
    resetDrop();
    el.drop.hidden = true;
    el.dropHint.hidden = true;
    el.trackBox.hidden = false;
    el.trackName.textContent = name;
    el.trackDur.textContent = C.fmtLong(buffer.duration) + ' · ' + (buffer.sampleRate / 1000).toFixed(1) + 'kHz' +
      (buffer.numberOfChannels > 1 ? ' · 스테레오' : ' · 모노');
    el.songBar.style.width = '0%';
    el.songTime.textContent = '0:00 / ' + C.fmtClock(buffer.duration);
    if (state.start > Math.max(0, buffer.duration - 1)) state.start = Math.max(0, Math.min(6, buffer.duration - 1));
    el.startInput.value = C.fmtClock(state.start);
    if (!state.nameEdited) el.fileName.value = C.defaultFilename(state.mode);
    updateFileNote();
    drawWave();
    recompute();
    el.autoBpmBtn.hidden = false;
    autoDetectBpm(true);
    toast('노래를 불러왔어요 · ' + C.fmtLong(buffer.duration));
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

  /* ---------------------------------------------------------- 노래 미리 듣기 (원곡) */
  function stopSong() {
    if (songPlayer) {
      try { songPlayer.src.stop(); } catch (e) {}
      cancelAnimationFrame(songPlayer.raf);
      songPlayer = null;
    }
    el.songPlay.textContent = '▶';
  }

  function songPos() {
    if (!songPlayer) return songPlayerOffset;
    return songPlayer.from + Math.max(0, ac().currentTime - songPlayer.startedAt);
  }
  var songPlayerOffset = 0;

  function playSong(from) {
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
    src.start(t0, offset);
    songPlayer = { src: src, startedAt: t0, from: offset, raf: 0 };
    songPlayerOffset = offset;
    el.songPlay.textContent = '❚❚';
    (function loop() {
      if (!songPlayer) return;
      var pos = songPos();
      el.songBar.style.width = Math.min(100, pos / state.track.dur * 100) + '%';
      el.songTime.textContent = C.fmtClock(pos) + ' / ' + C.fmtClock(state.track.dur);
      if (pos >= state.track.dur - 0.02) { stopSong(); return; }
      songPlayer.raf = raf(loop);
    })();
  }

  function toggleSong() {
    if (songPlayer) {
      songPlayerOffset = songPos();
      stopSong();
      el.songBar.style.width = Math.min(100, songPlayerOffset / state.track.dur * 100) + '%';
      el.songTime.textContent = C.fmtClock(songPlayerOffset) + ' / ' + C.fmtClock(state.track.dur);
    } else {
      playSong(songPlayerOffset >= (state.track ? state.track.dur - 0.2 : 0) ? 0 : songPlayerOffset);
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

  function buildGraph(ctx, tl, from, base, dest) {
    var nodes = { sources: [] };
    var master = ctx.createGain();
    master.gain.value = 0.9;
    var limiter = ctx.createDynamicsCompressor();
    limiter.threshold.value = -3;
    limiter.knee.value = 0;
    limiter.ratio.value = 20;
    limiter.attack.value = 0.003;
    limiter.release.value = 0.25;
    master.connect(limiter);
    limiter.connect(dest);

    var music = ctx.createBufferSource();
    music.buffer = state.track.buffer;
    var duckG = ctx.createGain();
    var fadeG = ctx.createGain();
    var events = C.buildDuckEnvelope(tl.cueWindows, { duck: state.duck, total: tl.total });
    scheduleDuck(duckG.gain, events, base, from, tl.total);
    scheduleFade(fadeG.gain, tl, base, from);
    music.connect(duckG); duckG.connect(fadeG); fadeG.connect(master);
    var playDur = Math.max(0.01, tl.total - from);
    music.start(base, from, playDur);
    nodes.sources.push(music);
    nodes.master = master;

    tl.items.forEach(function (it) {
      if (it.start < from - 0.03) return;
      var buf = cueCache[it.cueId];
      if (!buf) return;
      var s = ctx.createBufferSource();
      s.buffer = buf;
      var g = ctx.createGain();
      g.gain.value = 1;
      s.connect(g); g.connect(master);
      var when = base + (it.start - from);
      if (when < ctx.currentTime) return;
      var offset = 0;
      s.start(when, offset, buf.duration);
      nodes.sources.push(s);
    });
    return nodes;
  }

  function playMix(from) {
    if (!state.track) { toast('노래를 먼저 올려 주세요'); return; }
    if (!state.items.length) { toast('구령을 하나 이상 담아 주세요'); return; }
    if (!state.timeline || !(state.timeline.total > 0.2)) { toast('순서를 확인해 주세요'); return; }
    stopMix();
    stopSong();
    var ctx = ac();
    ctx.resume();
    var tl = state.timeline;
    var startAt = C.clamp(from, 0, Math.max(0, tl.total - 0.05));
    var t0 = ctx.currentTime + 0.12;
    var g = buildGraph(ctx, tl, startAt, t0, ctx.destination);
    mixer = { sources: g.sources, startedAt: t0, from: startAt, raf: 0 };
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
      el.playerSub.textContent = '구령 ' + state.items.length + '개 · 덕킹 ' + Math.round(state.duck * 100) + '%';
      if (pos >= total - 0.02) { stopMix(); updatePlayerLabels(); return; }
      mixer.raf = raf(loop);
    })();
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
    if (!state.items.length) { toast('구령을 하나 이상 담아 주세요', true); return; }
    if (!(state.timeline && state.timeline.total > 0.2)) { toast('순서를 확인해 주세요', true); return; }

    /* 아직 받지 못한 구령 음성이 있으면 먼저 준비합니다 */
    var missing = [];
    state.items.forEach(function (it) { if (!cueCache[it.cueId]) missing.push(it.cueId); });
    if (missing.length) {
      toast('구령 음성을 준비하는 중…');
      Promise.all(missing.map(function (id) { return loadCue(id).catch(function () {}); })).then(function () {
        var still = state.items.filter(function (it) { return !cueCache[it.cueId]; });
        if (still.length) toast('구령 음성을 불러오지 못했어요. 인터넷 연결을 확인해 주세요.', true);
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
      if (fake < 45) { fake += 1.5; setProgress(true, fake, '노래와 구령을 섞는 중…'); }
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

  /* ---------------------------------------------------------- 모드 · 화면 */
  function openMode(mode) {
    var m = C.getMode(mode);
    if (!m) return;
    stopMix();
    stopSong();
    state.mode = mode;
    state.group = m.groups[1] ? m.groups[1].id : m.groups[0].id;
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
    state.items = C.defaultTimeline(mode);

    var saved = saveSettings._cache && saveSettings._cache.modes && saveSettings._cache.modes[mode];
    if (saved) {
      if (saved.bpm >= 40 && saved.bpm <= 240) state.bpm = saved.bpm;
      if (saved.start >= 0) state.start = saved.start;
      if (saved.tail >= 0) state.tail = saved.tail;
      if (saved.fade >= 0) state.fade = saved.fade;
      if (saved.duck >= 0 && saved.duck <= 1) state.duck = saved.duck;
      if (Array.isArray(saved.items) === false && saved.items) { /* noop */ }
      if (Array.isArray(saved.items) && saved.items.length) {
        var valid = saved.items.filter(function (it) { return it && C.cueById(mode, it.cueId); });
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
    el.songBar.style.width = '0%';
    el.songTime.textContent = '0:00 / 0:00';
    songPlayerOffset = 0;
    el.trackName.textContent = '';
    el.trackDur.textContent = '';

    /* 이 모드에서 이미 올린 노래가 있으면 그대로 되살립니다 */
    if (trackStore[mode]) {
      var tr = trackStore[mode];
      state.track = tr;
      state.wavePeaks = null;
      el.drop.hidden = true;
      el.trackBox.hidden = false;
      el.autoBpmBtn.hidden = false;
      el.trackName.textContent = tr.name;
      el.trackDur.textContent = C.fmtLong(tr.dur) + ' · ' + (tr.sr / 1000).toFixed(1) + 'kHz' +
        (tr.ch > 1 ? ' · 스테레오' : ' · 모노');
      state.start = Math.min(state.start, Math.max(0, tr.dur - 0.2));
      el.startInput.value = C.fmtClock(state.start);
      el.bpmHint.className = 'hint';
      el.bpmHint.textContent = '노래가 준비되어 있어요. 박자가 다르면 직접 고쳐 주세요.';
    } else {
      state.track = null;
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
    warmCues();
    saveSettings();
  }

  function goHome() {
    stopMix();
    stopSong();
    $('viewStudio').hidden = true;
    $('viewHome').hidden = false;
    window.scrollTo(0, 0);
    state.mode = null;
  }

  /* ---------------------------------------------------------- 이벤트 */
  function bind() {
    el.hubCards.addEventListener('click', function (e) {
      var b = e.target.closest('[data-mode]');
      if (b) openMode(b.dataset.mode);
    });
    el.backBtn.addEventListener('click', goHome);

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

    /* 시작 시간 */
    el.startInput.addEventListener('change', function () {
      state.start = Math.min(C.parseClock(el.startInput.value), state.track ? Math.max(0, state.track.dur - 0.2) : 9999);
      el.startInput.value = C.fmtClock(state.start);
      state.playOffset = 0;
      recompute(); saveSettings(); updatePlayerLabels();
    });
    el.startInput.addEventListener('keydown', function (e) { if (e.key === 'Enter') el.startInput.blur(); });
    el.usePos.addEventListener('click', function () {
      if (!state.track) { toast('노래를 먼저 올려 주세요'); return; }
      var pos = songPlayer ? songPos() : songPlayerOffset;
      if (pos <= 0) { toast('먼저 노래를 재생한 뒤 눌러 주세요', true); return; }
      state.start = Math.min(pos, Math.max(0, state.track.dur - 0.2));
      el.startInput.value = C.fmtClock(state.start);
      recompute(); saveSettings(); updatePlayerLabels();
      toast('구령 시작을 ' + C.fmtClock(state.start) + '로 맞췄어요');
    });
    el.songPlay.addEventListener('click', toggleSong);

    /* 팔레트 */
    el.groupTabs.addEventListener('click', function (e) {
      var b = e.target.closest('[data-group]');
      if (!b) return;
      state.group = b.dataset.group;
      renderTabs();
    });
    el.cuePalette.addEventListener('click', function (e) {
      var b = e.target.closest('[data-cue]');
      if (!b) return;
      addCue(b.dataset.cue);
    });
    el.addAllBtn.addEventListener('click', function () {
      var cues = C.cuesInGroup(state.mode, state.group);
      cues.forEach(function (c) { addCue(c.id, true); });
      toast(cues.length + '개 구령을 담았어요');
    });
    el.clearList.addEventListener('click', function () {
      if (!state.items.length) return;
      state.items = [];
      recompute(); saveSettings();
      toast('순서를 비웠어요');
    });

    /* 타임라인 */
    el.timeline.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-act]');
      if (!btn) return;
      var li = btn.closest('.item');
      var i = parseInt(li.dataset.i, 10);
      var act = btn.dataset.act;
      if (act === 'beats') {
        state.items[i].beats = parseInt(btn.dataset.beats, 10);
        recompute(); saveSettings();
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

    /* 여운 · 페이드 · 덕킹 */
    el.tailMinus.addEventListener('click', function () { state.tail = Math.max(0, state.tail - 1); recompute(); saveSettings(); });
    el.tailPlus.addEventListener('click', function () { state.tail = Math.min(12, state.tail + 1); recompute(); saveSettings(); });
    el.fadeMinus.addEventListener('click', function () { state.fade = Math.max(0, state.fade - 1); recompute(); saveSettings(); });
    el.fadePlus.addEventListener('click', function () { state.fade = Math.min(12, state.fade + 1); recompute(); saveSettings(); });
    el.duckRange.addEventListener('input', function () {
      state.duck = C.clamp(parseFloat(el.duckRange.value) / 100, 0, 1);
      el.duckVal.textContent = Math.round(state.duck * 100) + '%';
      recompute(); saveSettings();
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
    state.items.push({ cueId: cueId, beats: cue ? (cue.kind ? 8 : 16) : 16 });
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
      drop: $('drop'), dropHint: $('dropHint'), fileInput: $('fileInput'), trackBox: $('trackBox'), trackName: $('trackName'), trackDur: $('trackDur'),
      changeTrack: $('changeTrack'), wave: $('wave'), waveEnd: $('waveEnd'),
      bpmInput: $('bpmInput'), bpmMinus: $('bpmMinus'), bpmPlus: $('bpmPlus'), tapBtn: $('tapBtn'), bpmHint: $('bpmHint'), bpmTag: $('bpmTag'),
      startInput: $('startInput'), usePos: $('usePos'), songPlay: $('songPlay'), songBar: $('songBar'), songTime: $('songTime'),
      groupTabs: $('groupTabs'), cuePalette: $('cuePalette'), paletteTitle: $('paletteTitle'), addAllBtn: $('addAllBtn'),
      timeline: $('timeline'), timelineEmpty: $('timelineEmpty'), timelineCount: $('timelineCount'), tlHint: $('tlHint'), clearList: $('clearList'),
      sumTotal: $('sumTotal'), sumCues: $('sumCues'), sumFade: $('sumFade'),
      tailMinus: $('tailMinus'), tailPlus: $('tailPlus'), tailVal: $('tailVal'),
      fadeMinus: $('fadeMinus'), fadePlus: $('fadePlus'), fadeVal: $('fadeVal'),
      duckRange: $('duckRange'), duckVal: $('duckVal'),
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
    save: save
  };
})();
