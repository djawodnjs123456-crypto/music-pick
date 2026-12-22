/*!
 * 🎵 뮤직픽 단위 테스트
 * 브라우저(tests/index.html)와 Node(node tests/test-core.js) 양쪽에서 실행됩니다.
 */
(function (root) {
  'use strict';
  var isNode = typeof module === 'object' && module.exports;
  var C = isNode ? require('../js/core.js') : root.MusicPickCore;

  var results = [];
  function ok(name, cond, detail) {
    results.push({ name: name, pass: !!cond, detail: cond ? '' : (detail || '') });
  }
  function eq(name, actual, expected) {
    var a = JSON.stringify(actual), b = JSON.stringify(expected);
    results.push({ name: name, pass: a === b, detail: a === b ? '' : ('기대 ' + b + ' / 실제 ' + a) });
  }
  function near(name, actual, expected, tol) {
    var t = tol == null ? 0.001 : tol;
    var pass = Math.abs(Number(actual) - Number(expected)) <= t;
    results.push({ name: name, pass: pass, detail: pass ? '' : ('기대 ' + expected + ' / 실제 ' + actual) });
  }
  function section(t) { results.push({ section: t }); }

  /* ---------------------------------------------------------- 카탈로그 */
  section('구령 카탈로그');

  var W = C.getMode('warmup'), R = C.getMode('rope');
  ok('몸풀기 모드가 있음', !!W);
  ok('줄넘기 모드가 있음', !!R);
  eq('몸풀기 구령 19개 (16동작 + 구령 + 시작/마무리)', W.cues.length, 19);
  eq('줄넘기 구령 47개 (43기술 + 구령 + 시작 2 + 마무리)', R.cues.length, 47);
  eq('몸풀기 동작 16개', W.cues.filter(function (c) { return !c.kind; }).length, 16);
  eq('줄넘기 기술 43개', R.cues.filter(function (c) { return !c.kind; }).length, 43);

  eq('줄넘기 초급 18', C.cuesInGroup('rope', 'b').length, 18);
  eq('줄넘기 중급 9', C.cuesInGroup('rope', 'i').length, 9);
  eq('줄넘기 상급 16', C.cuesInGroup('rope', 'a').length, 16);
  eq('몸풀기 서서 8', C.cuesInGroup('warmup', 'stand').length, 8);
  eq('몸풀기 앉아서 8', C.cuesInGroup('warmup', 'sit').length, 8);

  /* 📣 구령(원 투 쓰리 포!) 카운트인 */
  section('구령 카운트인 (원 투 쓰리 포!)');

  ['warmup', 'rope'].forEach(function (m) {
    var mode = C.getMode(m);
    var cue = C.pinnedCues(m)[0];
    ok(m + ' 바로 쓰는 구령 줄에 카운트인 1개', C.pinnedCues(m).length === 1 && !!cue);
    ok(m + ' 카운트인은 탭 그룹에 넣지 않음', !!cue && mode.groups.every(function (g) { return g.id !== cue.group; }));
    ok(m + ' 카운트인 이름', !!cue && cue.label === '구령 (3, 2, 1 GO!)');
    ok(m + ' 카운트인 읽기', !!cue && cue.say === '3, 2, 1 GO!');
    ok(m + ' 카운트인 음성', !!cue && cue.file === 'audio/count_1234.wav');
    ok(m + ' 카운트인은 구령 종류', !!cue && cue.kind === 'cue');
    eq(m + ' 카운트인 기본 4박', cue && cue.beats, 4);
    ok(m + ' 카운트인은 기본 순서에 자동으로 안 들어감', C.defaultTimeline(m).every(function (it) {
      return it.cueId.indexOf('count') < 0;
    }));
    ok(m + ' 기본 탭은 연습 그룹', mode.defaultGroup === (m === 'warmup' ? 'stand' : 'b'));
  });

  var allCues = W.cues.concat(R.cues);
  var idSet = {};
  ok('구령 id는 모두 고유', allCues.every(function (c) { return !idSet[c.id] && (idSet[c.id] = 1); }));
  var fileSet = { warmup: {}, rope: {} };
  ok('한 모드 안에서 음성 파일은 고유', ['warmup', 'rope'].every(function (m) {
    return C.getMode(m).cues.every(function (c) {
      if (fileSet[m][c.file]) return false;
      fileSet[m][c.file] = 1; return true;
    });
  }));
  ok('모든 음성 파일은 audio/*.wav', allCues.every(function (c) { return /^audio\/[a-z0-9_]+\.wav$/.test(c.file); }));
  ok('모든 구령에 읽을 문장이 있음', allCues.every(function (c) { return c.say && c.say.trim().length > 0; }));
  ok('모든 구령에 이름이 있음', allCues.every(function (c) { return c.label && c.label.trim().length > 0; }));
  ok('시작 구령: 몸풀기 1개 · 줄넘기 2개(시작·스텝 시작) · 마무리는 각각 1개', ['warmup', 'rope'].every(function (m) {
    var cs = C.getMode(m).cues;
    return cs.filter(function (c) { return c.kind === 'start'; }).length === (m === 'rope' ? 2 : 1) &&
      cs.filter(function (c) { return c.kind === 'end'; }).length === 1;
  }));

  /* 🔊 효과음별 음량 (v21) */
  section('효과음별 음량 (v21)');

  eq('기본 음량 100% = 배율 1', C.SFX_VOL_DEFAULT, 1);
  near('undefined 는 기본 1', C.clampSfxVol(undefined), 1);
  near('null 은 기본 1', C.clampSfxVol(null), 1);
  near('0.8 은 그대로', C.clampSfxVol(0.8), 0.8);
  near('2.5 는 200%로 제한', C.clampSfxVol(2.5), 2);
  near('음수는 0으로 제한', C.clampSfxVol(-1), 0);
  near('0%는 그대로 0', C.clampSfxVol(0), 0);
  near('sfxGain 저장값(바람 1.5)', C.sfxGain({ s01: 1.5 }, 's01'), 1.5);
  near('sfxGain 저장 안 한 효과음은 1', C.sfxGain({ s01: 1.5 }, 's02'), 1);
  near('sfxGain 0% 저장값', C.sfxGain({ s02: 0 }, 's02'), 0);
  near('sfxGain 빈 값은 1', C.sfxGain(null, 's01'), 1);
  var adj = C.sfxAdjustableCues('step');
  eq('조절 가능한 효과음 31개 (스텝 16 + 음악품새 15)', adj.length, 31);
  ok('스텝 16개·음악품새 15개 포함', adj.filter(function (c) { return c.group === 'step'; }).length === 16 &&
    adj.filter(function (c) { return c.group === 'poomsae'; }).length === 15);
  ok('바람(s01)·바람×2(s08) 포함', adj.some(function (c) { return c.id === 's01' && c.label === '바람'; }) &&
    adj.some(function (c) { return c.id === 's08' && c.label === '바람×2'; }));
  ok('발바꾸기(s15)·발바꾸기×2(s16) 포함', adj.some(function (c) { return c.id === 's15' && c.label === '발바꾸기'; }) &&
    adj.some(function (c) { return c.id === 's16' && c.label === '발바꾸기×2'; }));
  ok('바로 쓰는 구령(st_count)은 효과음 음량 대상 아님', !adj.some(function (c) { return c.id === 'st_count'; }));
  eq('몸풀기·줄넘기는 효과음 음량 대상 없음', [C.sfxAdjustableCues('warmup').length, C.sfxAdjustableCues('rope').length], [0, 0]);
  ok('모든 조절 대상 효과음은 step_/poomsae_ mp3 파일', adj.every(function (c) { return /^audio\/(step|poomsae)_\d+\.mp3$/.test(c.file); }));

  /* 🎚️ 카드별 음량 (v22) — item.vol (0~2, 기본 1) */
  section('카드별 음량 (v22)');
  near('itemVol 기본 1', C.itemVol({ cueId: 's01' }), 1);
  near('itemVol 1.5', C.itemVol({ cueId: 's01', vol: 1.5 }), 1.5);
  near('itemVol 0.7', C.itemVol({ vol: 0.7 }), 0.7);
  near('itemVol 0', C.itemVol({ vol: 0 }), 0);
  near('itemVol 2.5는 2로 제한', C.itemVol({ vol: 2.5 }), 2);
  near('itemVol 음수는 0', C.itemVol({ vol: -1 }), 0);
  var volTl = C.computeTimeline({
    bpm: 120, start: 0,
    items: [{ cueId: 's01', beats: 2, vol: 1.5 }, { cueId: 's02', beats: 2, vol: 0.7 }, { cueId: 's03', beats: null, atSec: 4 }],
    cueDur: { s01: 0.3, s02: 0.3, s03: 0.3 }, tail: 0, fade: 0
  });
  near('타임라인 rec.vol (박자 카드) 1.5', volTl.items[0].vol, 1.5);
  near('타임라인 rec.vol (고정 카드) 0.7', volTl.items[1].vol, 0.7);
  near('타임라인 rec.vol 기본 1', volTl.items[2].vol, 1);

  /* 📣 카드별 구령 — 동작 이름 뒤에 '원! 투! 쓰리! 포!' */
  section('카드별 구령 (countIn)');

  eq('몸풀기 카드 구령 id', C.countCueId('warmup'), 'w_count');
  eq('줄넘기 카드 구령 id', C.countCueId('rope'), 'r_count');
  eq('없는 모드는 빈 값', C.countCueId('nope'), '');
  near('이름 뒤 쉼은 0.12초', C.COUNT_GAP, 0.12);

  var ctl = C.computeTimeline({
    bpm: 120, start: 6,
    items: [{ cueId: 'w01', beats: 16, countIn: true }, { cueId: 'w02', beats: 16 }],
    cueDur: { w01: 1.5, w02: 1.5, w_count: 2.157 }, countCueId: 'w_count',
    tail: 3, fade: 3, audioDur: 0
  });
  near('구령은 이름이 끝난 뒤 0.12초', ctl.items[0].countAt, 6 + 1.5 + 0.12);
  near('구령 길이', ctl.items[0].countDur, 2.157);
  near('구령 끝', ctl.items[0].countEnd, 6 + 1.5 + 0.12 + 2.157);
  near('말이 끝나는 시각은 구령 끝', ctl.items[0].voiceEnd, 6 + 1.5 + 0.12 + 2.157);
  ok('16박(8초) 카드 안에 들어감', ctl.items[0].tight === undefined);
  ok('안 켠 카드에는 구령 없음', ctl.items[1].countAt === undefined);
  near('덕킹 창이 이름부터 구령 끝까지', ctl.cueWindows[0].end, 6 + 1.5 + 0.12 + 2.157 + 0.06, 0.02);
  eq('카드 구령 id를 타임라인에 남김', ctl.countCueId, 'w_count');

  var dev = C.buildDuckEnvelope(ctl.cueWindows, { duck: 0.28, total: ctl.total });
  near('구령 소리 동안에도 노래는 28%', C.envelopeGainAt(dev, ctl.items[0].countAt + 0.6), 0.28, 0.02);
  near('이름 말하는 동안도 28%', C.envelopeGainAt(dev, ctl.items[0].start + 0.4), 0.28, 0.02);
  near('구령이 끝나면 볼륨 회복', C.envelopeGainAt(dev, ctl.items[0].countEnd + 0.6), 1, 0.02);

  var tight = C.computeTimeline({
    bpm: 120, start: 0, items: [{ cueId: 'a', beats: 4, countIn: true }],
    cueDur: { a: 1.5, w_count: 2.157 }, countCueId: 'w_count', tail: 0, fade: 0
  });
  ok('4박 카드는 구령이 박자를 넘어 tight', tight.items[0].tight === true);
  near('넘쳐도 구령은 이름 뒤에 그대로', tight.items[0].countAt, 1.62);

  var lastTl = C.computeTimeline({
    bpm: 120, start: 0, items: [{ cueId: 'a', beats: 16, countIn: true }],
    cueDur: { a: 1.5, w_count: 2.157 }, countCueId: 'w_count', tail: 3, fade: 3
  });
  near('여운은 구령이 끝난 뒤부터', lastTl.anchor, 1.5 + 0.12 + 2.157);
  near('총 길이 = 구령 끝 + 여운 + 페이드', lastTl.total, 1.5 + 0.12 + 2.157 + 6);

  var selfTl = C.computeTimeline({
    bpm: 120, start: 0, items: [{ cueId: 'w_count', beats: 4, countIn: true }],
    cueDur: { w_count: 2.157 }, countCueId: 'w_count', tail: 0, fade: 0
  });
  ok('구령 카드 자체에는 또 붙지 않음', selfTl.items[0].countAt === undefined);

  var noId = C.computeTimeline({
    bpm: 120, start: 0, items: [{ cueId: 'a', beats: 16, countIn: true }],
    cueDur: { a: 1.5, w_count: 2.157 }, tail: 0, fade: 0
  });
  ok('카드 구령 id가 없으면 무시', noId.items[0].countAt === undefined);

  var plainTl = C.computeTimeline({
    bpm: 120, start: 0, items: [{ cueId: 'a', beats: 16 }],
    cueDur: { a: 1.5, w_count: 2.157 }, countCueId: 'w_count', tail: 0, fade: 0
  });
  ok('countIn 없으면 예전과 똑같음', plainTl.items[0].countAt === undefined && Math.abs(plainTl.items[0].voiceEnd - 1.5) < 1e-9);

  /* 요청받은 실제 기술 이름 */
  var ropeLabels = R.cues.map(function (c) { return c.label; });
  ['모아뛰기', '앞뒤이동뛰기', '좌우이동뛰기', '가위바위보뛰기', '2중뛰기', '더블스윙', 'CO', 'CC', 'SO', 'SC', 'DC',
    '1.5중SO', '1.5중SC', '토드', '3중뛰기', '메간', 'OOC', 'OCO', 'CCO', 'COC', 'SCC', 'SCO', '인벌스토드', '엘리펀트토드'
  ].forEach(function (n) {
    ok('줄넘기 기술 "' + n + '" 포함', ropeLabels.indexOf(n) >= 0);
  });
  eq('CO는 "씨오"로 읽음', C.cueById('rope', 'r21').say, '씨오');
  eq('1.5중SO는 "일점오중 에스오"로 읽음', C.cueById('rope', 'r26').say, '일점오중 에스오');
  eq('2중뛰기는 "이중 뛰기"로 읽음', C.cueById('rope', 'r19').say, '이중 뛰기');
  eq('시작 멘트(몸풀기)', C.cueById('warmup', 'w_start').say, '음악 몸풀기를 시작하겠습니다');
  eq('시작 멘트(줄넘기)', C.cueById('rope', 'r_start').say, '음악 줄넘기를 시작하겠습니다');
  eq('스텝 시작 멘트(줄넘기)', C.cueById('rope', 'r_step_start').say, '스텝 트레이닝을 시작하겠습니다');
  eq('스텝 시작 버튼 이름', C.cueById('rope', 'r_step_start').label, '스텝 시작');
  eq('스텝 시작 음성 파일', C.cueById('rope', 'r_step_start').file, 'audio/start_step.wav');
  ok('스텝 시작은 시작 그룹·시작 종류', C.cueById('rope', 'r_step_start').group === 'start' &&
    C.cueById('rope', 'r_step_start').kind === 'start');
  eq('시작 그룹 순서: 시작 · 스텝 시작 · 마무리',
    C.cuesInGroup('rope', 'start').map(function (c) { return c.id; }), ['r_start', 'r_step_start', 'r_end']);
  ok('스텝 시작은 기본 순서에 자동으로 안 들어감', C.defaultTimeline('rope').every(function (it) {
    return it.cueId !== 'r_step_start';
  }));
  eq('마무리 멘트', C.cueById('rope', 'r_end').say, '수고하셨습니다!');
  eq('몸풀기 순서 5번은 허리돌려주기', C.cueById('warmup', 'w05').label, '허리돌려주기');

  eq('몸풀기 기본 순서 18개', C.defaultTimeline('warmup').length, 18);
  eq('줄넘기 기본 순서는 시작+마무리', C.defaultTimeline('rope').length, 2);
  ok('기본 순서의 구령은 모두 존재', C.defaultTimeline('warmup').concat(C.defaultTimeline('rope')).every(function (it) {
    return !!C.cueById('warmup', it.cueId) || !!C.cueById('rope', it.cueId);
  }));

  /* ---------------------------------------------------------- 박자 → 초 */
  section('박자 → 초 계산');

  near('16박자 @120 = 8초', C.beatsToSeconds(16, 120), 8);
  near('4박자 @120 = 2초', C.beatsToSeconds(4, 120), 2);
  near('8박자 @140 = 3.4286초', C.beatsToSeconds(8, 140), 60 / 140 * 8, 1e-6);
  near('8박자 @90 = 5.3333초', C.beatsToSeconds(8, 90), 60 / 90 * 8, 1e-6);
  near('초 → 박자 (4초 @120 = 8박)', C.secondsToBeats(4, 120), 8);
  eq('이상한 박자는 기본 16으로', C.normalizeBeats('abc'), 16);
  eq('0박자는 1로 보정', C.normalizeBeats(0), 1);

  /* ---------------------------------------------------------- 타임라인 */
  section('타임라인 계산');

  var tl = C.computeTimeline({
    bpm: 120, start: 12,
    items: [{ cueId: 'w01', beats: 16 }, { cueId: 'w02', beats: 8 }],
    cueDur: { w01: 2.0, w02: 2.0 }, tail: 3, fade: 3, audioDur: 0
  });
  near('첫 구령은 시작 시간(12초)', tl.items[0].start, 12);
  near('둘째 구령은 12 + 8초', tl.items[1].start, 20);
  near('구간 길이 16박 = 8초', tl.items[0].slot, 8);
  near('프로그램 끝 24초', tl.programEnd, 24);
  near('여운 시작 22초 (마지막 목소리 끝)', tl.anchor, 22);
  near('총 길이 = 22 + 여운3 + 페이드3', tl.total, 28);
  near('페이드 시작 25초', tl.fadeStart, 25);
  near('페이드 끝 28초', tl.fadeEnd, 28);

  var tl2 = C.computeTimeline({
    bpm: 120, start: 12,
    items: [{ cueId: 'w01', beats: 16 }, { cueId: 'w02', beats: 8 }],
    cueDur: { w01: 2.0, w02: 2.0 }, tail: 3, fade: 3, audioDur: 26
  });
  near('노래가 짧으면 총 길이는 노래 길이', tl2.total, 26);
  ok('노래보다 길게 나가면 overrun 경고', tl2.overrun === true);
  near('짧은 노래에서 페이드 시작 보정', tl2.fadeStart, 23);

  var tl3 = C.computeTimeline({ bpm: 120, start: 5, items: [], cueDur: {}, tail: 3, fade: 3, audioDur: 100 });
  eq('구령이 없으면 아이템 0', tl3.items.length, 0);
  near('구령이 없으면 총 길이 0', tl3.total, 0);

  var tl4 = C.computeTimeline({ bpm: 100, start: 0, items: [{ cueId: 'a', beats: 4 }], cueDur: { a: 0.8 }, tail: 2, fade: 2, audioDur: 0 });
  near('BPM 100에서 4박 = 2.4초', tl4.items[0].slot, 2.4);
  near('여운2+페이드2 = 총 4.8초', tl4.total, 4.8);
  eq('BPM은 30~300으로 보정', C.computeTimeline({ bpm: 900, start: 0, items: [], audioDur: 0 }).bpm, 300);

  /* 순서 바꾸기 · 박자 바꾸기 */
  var tl5 = C.computeTimeline({
    bpm: 120, start: 0,
    items: [{ cueId: 'a', beats: 4 }, { cueId: 'b', beats: 4 }, { cueId: 'c', beats: 4 }],
    cueDur: { a: 1, b: 1, c: 1 }, tail: 0, fade: 0, audioDur: 0
  });
  eq('세 구령 시각', tl5.items.map(function (i) { return Math.round(i.start * 100) / 100; }), [0, 2, 4]);
  var moved = [tl5.items[2], tl5.items[0], tl5.items[1]];
  var tl6 = C.computeTimeline({
    bpm: 120, start: 0,
    items: moved.map(function (i) { return { cueId: i.cueId, beats: i.beats }; }),
    cueDur: { a: 1, b: 1, c: 1 }, tail: 0, fade: 0, audioDur: 0
  });
  eq('순서를 바꾸면 시각도 따라감', tl6.items.map(function (i) { return i.cueId; }), ['c', 'a', 'b']);

  /* ---------------------------------------------------------- 덕킹 */
  section('자동 볼륨 조절(덕킹)');

  var ev = C.buildDuckEnvelope([{ start: 12, end: 14 }], { duck: 0.28, attack: 0.15, release: 0.35, total: 30 });
  near('구령 전에는 음악 100%', C.envelopeGainAt(ev, 11.0), 1, 1e-6);
  near('구령 시작 순간 28%', C.envelopeGainAt(ev, 12.0), 0.28, 1e-6);
  near('구령 중 28%', C.envelopeGainAt(ev, 13.0), 0.28, 1e-6);
  near('구령 끝 28%', C.envelopeGainAt(ev, 14.0), 0.28, 0.001);
  near('페이드 업 중간 64%', C.envelopeGainAt(ev, 14.175), 0.64, 0.01);
  near('페이드 업 끝 100%', C.envelopeGainAt(ev, 14.35), 1, 0.01);
  near('내려가는 중간도 선형', C.envelopeGainAt(ev, 11.925), 0.64, 0.01);
  ok('이벤트는 시간 순서', ev.every(function (e, i) { return i === 0 || e.t >= ev[i - 1].t - 1e-9; }));
  near('첫 이벤트는 0초 100%', ev[0].t, 0);

  var ev2 = C.buildDuckEnvelope([{ start: 12, end: 14 }, { start: 14.2, end: 16 }], { duck: 0.3, attack: 0.15, release: 0.35, total: 30 });
  near('붙어 있는 구령은 볼륨이 올라가지 않음', C.envelopeGainAt(ev2, 14.2), 0.3, 0.001);

  var ev3 = C.buildDuckEnvelope([{ start: 5, end: 6 }, { start: 10, end: 11 }], { duck: 0.25, attack: 0.15, release: 0.35, total: 30 });
  near('떨어진 구령 사이는 100%', C.envelopeGainAt(ev3, 8), 1, 1e-6);
  near('두 번째 구령도 25%', C.envelopeGainAt(ev3, 10.5), 0.25, 1e-6);

  var ev4 = C.buildDuckEnvelope([{ start: 29.9, end: 31 }], { duck: 0.2, attack: 0.15, release: 0.35, total: 30 });
  near('총 길이를 넘는 부분은 잘림', C.envelopeGainAt(ev4, 30), 0.2, 0.001);
  ok('총 길이 뒤 이벤트 없음', ev4.every(function (e) { return e.t <= 30 + 1e-9; }));

  eq('mergeWindows: 겹치는 창 합치기', C.mergeWindows([{ start: 1, end: 3 }, { start: 2, end: 5 }, { start: 9, end: 10 }]),
    [{ start: 1, end: 5 }, { start: 9, end: 10 }]);

  /* ---------------------------------------------------------- 페이드 */
  section('페이드 아웃');
  near('페이드 전 100%', C.fadeGainAt(2, 3, 6), 1);
  near('페이드 중간 50%', C.fadeGainAt(4.5, 3, 6), 0.5, 1e-6);
  near('페이드 끝 0%', C.fadeGainAt(6, 3, 6), 0);
  near('페이드 없으면 그대로', C.fadeGainAt(10, 5, 5), 0);

  /* ---------------------------------------------------------- BPM */
  section('BPM 감지 · 탭 템포');

  function clickTrack(bpm, seconds, sr, withNoise) {
    var n = Math.floor(seconds * sr);
    var out = new Float32Array(n);
    var beat = 60 / bpm;
    var seed = 12345;
    for (var t = 0; t < seconds - 0.01; t += beat) {
      var i0 = Math.floor(t * sr);
      var len = Math.floor(sr * 0.035);
      for (var k = 0; k < len && i0 + k < n; k++) {
        var env = Math.exp(-k / (sr * 0.007));
        out[i0 + k] += Math.sin(2 * Math.PI * 70 * k / sr) * 0.8 * env;
      }
    }
    if (withNoise) {
      for (var i = 0; i < n; i++) {
        seed = (seed * 1664525 + 1013904223) >>> 0;
        out[i] += ((seed / 4294967296) - 0.5) * 0.03;
      }
    }
    return out;
  }

  var bpm120 = C.detectBpm(clickTrack(120, 20, 22050, true), 22050);
  near('클릭 120BPM을 120으로 감지', bpm120.bpm, 120, 2);
  ok('120BPM 확신도 있음', bpm120.confidence > 0.1, 'confidence=' + bpm120.confidence);

  var bpm140 = C.detectBpm(clickTrack(140, 20, 22050, true), 22050);
  near('클릭 140BPM을 140으로 감지', bpm140.bpm, 140, 2);

  var silence = C.detectBpm(new Float32Array(22050 * 5), 22050);
  eq('무음이면 확신도 0', Math.round(silence.confidence * 1000), 0);
  eq('무음일 때 기본 120', silence.bpm, 120);

  near('박자 접기 240 → 120', C.foldBpm(240), 120, 1e-6);
  near('박자 접기 45 → 90', C.foldBpm(45), 90, 1e-6);

  near('탭 0.5초 간격 → 120BPM', C.bpmFromTaps([0, 0.5, 1.0, 1.5]), 120, 0.01);
  near('탭 0.4286초 → 140BPM', C.bpmFromTaps([1, 1.4286, 1.8572, 2.2858]), 140, 0.5);
  eq('탭이 1개면 0', C.bpmFromTaps([1]), 0);
  ok('이상하게 빠른 탭은 무시', C.bpmFromTaps([0, 0.5, 0.51, 1.01]) >= 100);

  /* ---------------------------------------------------------- 노래 시작 위치(트림) */
  section('노래 시작 위치 (후렴부터 시작)');

  near('보정: 음수는 0', C.normalizeSongStart(-5, 200), 0);
  near('보정: 곡 길이 - 2초가 최대', C.normalizeSongStart(500, 200), 198);
  near('보정: 곡이 2초보다 짧으면 0', C.normalizeSongStart(1, 1.5), 0);
  near('보정: 숫자가 아니면 0', C.normalizeSongStart('abc', 200), 0);
  near('보정: 소수 둘째 자리까지', C.normalizeSongStart(48.126, 200), 48.13);
  near('보정: 곡 길이를 모르면 0', C.normalizeSongStart(30, 0), 0);

  var trimTl = C.computeTimeline({
    bpm: 120, start: 6,
    items: [{ cueId: 'w01', beats: 16 }, { cueId: 'w02', beats: 16 }],
    cueDur: { w01: 1.5, w02: 1.5 }, tail: 3, fade: 3, audioDur: 180, songStart: 48
  });
  near('남는 노래 길이 = 원곡 - 시작 위치', trimTl.songDur, 132);
  near('원곡 시작 위치를 결과에 남김', trimTl.songStart, 48);
  near('시각은 완성본 0:00 기준 그대로 (첫 구령 6초)', trimTl.items[0].start, 6);
  near('총 길이는 남은 노래 안에서', trimTl.total, trimTl.natural);
  ok('남은 노래가 넉넉하면 overrun 아님', trimTl.overrun === false);

  var trimNear = C.computeTimeline({
    bpm: 120, start: 6,
    items: [{ cueId: 'w01', beats: 16 }, { cueId: 'w02', beats: 16 }],
    cueDur: { w01: 1.5, w02: 1.5 }, tail: 3, fade: 3, audioDur: 30, songStart: 28
  });
  near('남은 노래가 2초면 총 길이 2초', trimNear.total, 2);
  ok('남은 노래보다 길면 overrun 경고', trimNear.overrun === true);
  near('페이드 끝은 총 길이', trimNear.fadeEnd, trimNear.total);
  near('페이드는 남은 노래 안에서 시작', trimNear.fadeStart, 2 - 3 > trimNear.anchor ? 2 - 3 : trimNear.anchor);

  var trimHuge = C.computeTimeline({
    bpm: 120, start: 0, items: [{ cueId: 'a', beats: 4 }],
    cueDur: { a: 1 }, tail: 0, fade: 0, audioDur: 60, songStart: 999
  });
  near('범위를 넘는 값은 곡 끝 - 2초로', trimHuge.songStart, 58);
  near('남은 노래 2초', trimHuge.songDur, 2);

  var trimNone = C.computeTimeline({
    bpm: 120, start: 0, items: [{ cueId: 'a', beats: 4 }],
    cueDur: { a: 1 }, tail: 0, fade: 0, audioDur: 60
  });
  near('songStart가 없으면 처음부터', trimNone.songStart, 0);
  near('songStart가 없으면 예전처럼 여운·페이드로 끝', trimNone.total, trimNone.natural);
  near('songStart가 없을 때 총 길이 1초', trimNone.total, 1);

  /* ---------------------------------------------------------- 표기 */
  section('시간 표기');
  eq('fmtTime 72.34 → 1:12.3', C.fmtTime(72.34), '1:12.3');
  eq('fmtTime 8 → 0:08.0', C.fmtTime(8), '0:08.0');
  eq('fmtClock 72.6 → 1:13', C.fmtClock(72.6), '1:13');
  eq('fmtTime 9.999 → 0:10.0 (자리 올림)', C.fmtTime(9.999), '0:10.0');
  eq('fmtTime 59.97 → 1:00.0 (분 올림)', C.fmtTime(59.97), '1:00.0');
  eq('fmtTime 65.45 → 1:05.5', C.fmtTime(65.45), '1:05.5');
  eq('fmtLong 60 → 1분', C.fmtLong(60), '1분');
  eq('fmtLong 65 → 1분 5초', C.fmtLong(65), '1분 5초');
  eq('fmtLong 45 → 45초', C.fmtLong(45), '45초');
  near('parseClock "1:05"', C.parseClock('1:05'), 65);
  near('parseClock "12"', C.parseClock('12'), 12);
  near('parseClock "1:05.5"', C.parseClock('1:05.5'), 65.5);
  near('parseClock "1분 5초"', C.parseClock('1분 5초'), 65);
  near('parseClock 빈 값', C.parseClock(''), 0);

  /* ---------------------------------------------------------- 파일 이름 */
  section('저장 파일 이름');

  eq('금지 문자는 공백으로', C.sanitizeFilename('뮤직픽:몸풀기/1', 'mp3'), '뮤직픽 몸풀기 1.mp3');
  eq('확장자 하나만', C.sanitizeFilename('뮤직픽_음악몸풀기.mp3', 'mp3'), '뮤직픽_음악몸풀기.mp3');
  eq('확장자를 WAV로 바꾸기', C.sanitizeFilename('뮤직픽_음악몸풀기.mp3', 'wav'), '뮤직픽_음악몸풀기.wav');
  eq('빈 이름은 기본 이름', C.sanitizeFilename('   ', 'wav'), '뮤직픽_음원.wav');
  eq('점만 있는 이름', C.sanitizeFilename('...', 'mp3'), '뮤직픽_음원.mp3');
  ok('80자 제한', C.sanitizeFilename(new Array(120).join('가'), 'mp3').length <= 84);
  eq('오늘 이름 (몸풀기)', C.defaultFilename('warmup', new Date(2026, 11, 3)), '뮤직픽_음악몸풀기_2026-12-03');
  eq('오늘 이름 (줄넘기)', C.defaultFilename('rope', new Date(2026, 11, 3)), '뮤직픽_음악줄넘기_2026-12-03');

  /* ---------------------------------------------------------- WAV */
  section('WAV 인코딩');

  var samples = new Float32Array(100);
  for (var i = 0; i < 100; i++) samples[i] = Math.sin(i / 10) * 0.5;
  var ab = C.encodeWav([samples], 44100);
  var dv = new DataView(ab);
  function str(off) { var s = ''; for (var i = 0; i < 4; i++) s += String.fromCharCode(dv.getUint8(off + i)); return s; }
  eq('RIFF 헤더', str(0), 'RIFF');
  eq('WAVE 헤더', str(8), 'WAVE');
  eq('fmt 헤더', str(12), 'fmt ');
  eq('data 헤더', str(36), 'data');
  eq('채널 1', dv.getUint16(22, true), 1);
  eq('샘플레이트 44100', dv.getUint32(24, true), 44100);
  eq('16bit', dv.getUint16(34, true), 16);
  eq('데이터 크기 = 100샘플 × 2바이트', dv.getUint32(40, true), 200);
  eq('전체 크기 = 44 + 200', ab.byteLength, 244);
  eq('RIFF 크기 필드', dv.getUint32(4, true), 236);
  near('첫 샘플 값', dv.getInt16(44, true) / 32768, 0, 0.001);

  var ab2 = C.encodeWav([new Float32Array([2, -2]), new Float32Array([0.5, 0.5])], 22050);
  eq('스테레오 채널 2', new DataView(ab2).getUint16(22, true), 2);
  eq('클리핑: 1.0으로 제한', new DataView(ab2).getInt16(44, true), 32767);
  eq('클리핑: -1.0으로 제한', new DataView(ab2).getInt16(48, true), -32768);

  /* ---------------------------------------------------------- 피크 */
  section('파형 그리기');
  var fakeBuf = {
    numberOfChannels: 1,
    length: 1000,
    getChannelData: function () {
      var a = new Float32Array(1000);
      for (var i = 0; i < 1000; i++) a[i] = (i < 500 ? 0.5 : 0.1) * Math.sin(i);
      return a;
    }
  };
  var pk = C.peaks(fakeBuf, 10);
  eq('피크 10버킷', pk.length, 10);
  ok('앞쪽이 더 큼', pk[2] > pk[8], pk[2] + ' vs ' + pk[8]);

  /* 파형 확대(정밀 조절)용 구간 피크 */
  var mapBuf = {
    numberOfChannels: 1,
    length: 1000,
    sampleRate: 1000,                        // 1초짜리 모노 버퍼
    getChannelData: function () {
      var a = new Float32Array(1000);
      for (var i = 0; i < 1000; i++) a[i] = i < 500 ? 0.2 : 0.8;
      return a;
    }
  };
  var pr1 = C.peaksRange(mapBuf, 0, 0.5, 10);
  eq('구간 피크 10버킷', pr1.length, 10);
  near('앞 0.5초는 0.2', pr1[0], 0.2, 1e-6);
  near('앞 구간 끝도 0.2', pr1[9], 0.2, 1e-6);
  var pr2 = C.peaksRange(mapBuf, 0.5, 1.0, 10);
  near('뒤 0.5초는 0.8', pr2[0], 0.8, 1e-6);
  near('뒤 구간 끝도 0.8', pr2[9], 0.8, 1e-6);
  var pr3 = C.peaksRange(mapBuf, 0.25, 0.75, 10);
  ok('중간 구간은 앞은 작고 뒤는 큼', pr3[2] < 0.3 && pr3[7] > 0.7, [pr3[2], pr3[7]]);
  eq('구간을 벗어나도 길이는 맞춰 줌', C.peaksRange(mapBuf, 2, 3, 5).length, 5);
  eq('이상한 구간은 0으로', Array.from(C.peaksRange(mapBuf, 2, 3, 5)), [0, 0, 0, 0, 0]);
  near('범위를 넘는 시작도 곡 안으로', C.peaksRange(mapBuf, -5, 0.5, 4)[0], 0.2, 0.2);

  /* ---------------------------------------------------------- 스텝트레이닝 & 음악품새 (v15 → v16 → v17) */
  section('스텝트레이닝 & 음악품새 모드');
  var S = C.getMode('step');
  ok('스텝 모드가 있음', !!S);
  eq('모드 이름', S && S.name, '스텝트레이닝 & 음악품새');
  eq('탭 그룹: 음악품새 · 스텝트레이닝', S && S.groups.map(function (g) { return g.id; }), ['poomsae', 'step']);
  eq('기본 탭은 음악품새', S && S.defaultGroup, 'poomsae');
  eq('음악품새 효과음 15개', C.cuesInGroup('step', 'poomsae').length, 15);
  eq('스텝트레이닝 효과음 16개 (1개짜리 8 + ×2 8)', C.cuesInGroup('step', 'step').length, 16);
  eq('효과음 31개 + 바로 쓰는 구령 2개(3, 2, 1 GO! · 겨루기스텝 시작) = 33개', S ? S.cues.length : 0, 33);
  eq('스텝트레이닝 16개 순서와 이름 (1개 │ ×2 짝)', C.cuesInGroup('step', 'step').map(function (c) { return c.label; }),
    ['바람', '바람×2', '무릎 빡', '무릎×2', '발차기', '발차기×2', '손날', '손날×2',
      '피하기', '피하기×2', '주먹', '주먹×2', '킥', '킥×2', '발바꾸기', '발바꾸기×2']);
  eq('피하기·피하기×2 id는 기존 s05·s12 그대로 (저장된 타임라인 호환)',
    C.cuesInGroup('step', 'step').filter(function (c) { return c.label.indexOf('피하기') === 0; }).map(function (c) { return c.id; }),
    ['s05', 's12']);
  eq('피하기 설명: 피하기 · 피하기 두 번',
    C.cuesInGroup('step', 'step').filter(function (c) { return c.id === 's05' || c.id === 's12'; }).map(function (c) { return c.say; }),
    ['피하기', '피하기 두 번']);
  eq('발바꾸기·발바꾸기×2: id s15·s16 · say · 파일 · ×2 double',
    C.cuesInGroup('step', 'step').filter(function (c) { return c.id === 's15' || c.id === 's16'; })
      .map(function (c) { return [c.id, c.label, c.say, c.file, !!c.double]; }),
    [['s15', '발바꾸기', '발바꾸기', 'audio/step_15.mp3', false],
      ['s16', '발바꾸기×2', '발바꾸기 두 번', 'audio/step_16.mp3', true]]);
  eq('스텝트레이닝 16개 파일', C.cuesInGroup('step', 'step').map(function (c) { return c.file; }),
    ['audio/step_01.mp3', 'audio/step_08.mp3', 'audio/step_02.mp3', 'audio/step_09.mp3',
      'audio/step_03.mp3', 'audio/step_10.mp3', 'audio/step_04.mp3', 'audio/step_11.mp3',
      'audio/step_05.mp3', 'audio/step_12.mp3', 'audio/step_06.mp3', 'audio/step_13.mp3',
      'audio/step_07.mp3', 'audio/step_14.mp3', 'audio/step_15.mp3', 'audio/step_16.mp3']);
  eq('×2 8개는 double 표시 · 1개짜리는 없음', C.cuesInGroup('step', 'step').filter(function (c) { return c.double === true; }).map(function (c) { return c.id; }),
    ['s08', 's09', 's10', 's11', 's12', 's13', 's14', 's16']);
  eq('×2 id ↔ 파일 짝: s08=step_01×2 … s16=step_15×2', C.cuesInGroup('step', 'step').filter(function (c) { return c.double === true; }).map(function (c) { return c.file; }),
    ['audio/step_08.mp3', 'audio/step_09.mp3', 'audio/step_10.mp3', 'audio/step_11.mp3',
      'audio/step_12.mp3', 'audio/step_13.mp3', 'audio/step_14.mp3', 'audio/step_16.mp3']);
  eq('자동 타임라인은 빈 목록 (직접 담기)', C.defaultTimeline('step').length, 0);
  eq('카드별 원투쓰리포 구령 없음', C.countCueId('step'), '');
  var stepFx = C.cuesInGroup('step', 'poomsae').concat(C.cuesInGroup('step', 'step'));
  ok('효과음 31개 파일은 모두 audio/poomsae_XX.mp3 · step_XX.mp3', stepFx.length === 31 && stepFx.every(function (c) {
    return /^audio\/(poomsae_\d\d|step_\d\d)\.mp3$/.test(c.file);
  }), stepFx.filter(function (c) { return !/^audio\/(poomsae_\d\d|step_\d\d)\.mp3$/.test(c.file); }).map(function (c) { return c.file; }));
  var stepIds = {};
  ok('효과음 id는 모두 고유', S && S.cues.every(function (c) { return !stepIds[c.id] && (stepIds[c.id] = 1); }));
  var stepFiles = {};
  ok('효과음 파일 이름은 모두 고유', S && S.cues.every(function (c) { return !stepFiles[c.file] && (stepFiles[c.file] = 1); }));
  ok('모든 효과음에 이름·설명이 있음', S && S.cues.every(function (c) { return c.label && c.label.trim() && c.say && c.say.trim(); }));
  var stepLabels = S ? S.cues.map(function (c) { return c.label; }) : [];
  [['시작 (효과음)', '시작! (음성)'], ['준비 (효과음)', '준비! (음성)'], ['바로 (효과음)', '바로! (음성)'], ['쉬어 (효과음)', '쉬어! (음성)']].forEach(function (pair) {
    ok('효과음·음성 구분: ' + pair[0] + ' / ' + pair[1],
      stepLabels.indexOf(pair[0]) >= 0 && stepLabels.indexOf(pair[1]) >= 0, stepLabels);
  });
  eq('스텝 모드 기본 파일 이름', C.defaultFilename('step', new Date(2026, 11, 21)), '뮤직픽_스텝트레이닝음악품새_2026-12-21');

  var longFx = C.computeTimeline({
    bpm: 120, start: 0, items: [{ cueId: 's03', beats: 8 }, { cueId: 's01', beats: 4 }],
    cueDur: { s03: 4.8, s01: 0.35 }, tail: 3, fade: 6, audioDur: 0
  });
  near('박자 칸보다 긴 효과음도 끝까지 총 길이에 포함', longFx.total, 4.8 + 3 + 6);
  near('뒤 카드 시작은 박자 칸대로', longFx.items[1].start, 4);

  /* 📣 v17: 스텝트레이닝 & 음악품새 — 탭과 무관하게 늘 보이는 3, 2, 1 GO! */
  section('스텝트레이닝 & 음악품새 — 바로 쓰는 3, 2, 1 GO! (v17)');
  var stPin = C.pinnedCues('step');
  ok('스텝 모드 바로 쓰는 구령 줄에 2개 (3, 2, 1 GO! → 겨루기스텝 시작 순서)',
    stPin.length === 2 && stPin[0].id === 'st_count' && stPin[1].id === 'st_gyeorugi', stPin);
  ok('스텝 구령 이름', !!stPin[0] && stPin[0].label === '구령 (3, 2, 1 GO!)', stPin[0]);
  ok('스텝 구령 읽기', !!stPin[0] && stPin[0].say === '3, 2, 1 GO!', stPin[0]);
  ok('스텝 구령 음성은 count_1234.wav', !!stPin[0] && stPin[0].file === 'audio/count_1234.wav', stPin[0]);
  ok('스텝 구령은 구령 종류', !!stPin[0] && stPin[0].kind === 'cue', stPin[0]);
  eq('스텝 구령 기본 4박', stPin[0] && stPin[0].beats, 4);
  ok('스텝 구령은 탭 그룹에 넣지 않음 (음악품새·스텝트레이닝 양쪽에서 위에 늘 보임)',
    !!stPin[0] && stPin[0].group === 'quick' && S.groups.every(function (g) { return g.id !== stPin[0].group; }), stPin[0]);
  ok('스텝 구령은 효과음 두 묶음에 섞이지 않음',
    C.cuesInGroup('step', 'poomsae').every(function (c) { return c.id !== 'st_count' && c.id !== 'st_gyeorugi'; }) &&
    C.cuesInGroup('step', 'step').every(function (c) { return c.id !== 'st_count' && c.id !== 'st_gyeorugi'; }));
  ok('스텝 구령은 기본 순서에 자동으로 안 들어감', C.defaultTimeline('step').every(function (it) {
    return it.cueId !== 'st_count' && it.cueId !== 'st_gyeorugi';
  }));
  ok('스텝 구령은 카드별 구령 음성이 아님 (원투쓰리포 토글 없음)',
    !!stPin[0] && stPin[0].countInVoice !== true && C.countCueId('step') === '');
  ok('몸풀기·줄넘기 카운트인은 그대로 카드별 구령 음성',
    C.cueById('warmup', 'w_count').countInVoice === true && C.cueById('rope', 'r_count').countInVoice === true);

  /* 📣 v24: 스텝트레이닝 & 음악품새 — 바로 쓰는 '겨루기스텝 시작' (음악 겨루기스텝을 시작하겠습니다) */
  section('스텝트레이닝 & 음악품새 — 바로 쓰는 겨루기스텝 시작 (v24)');
  var gy = C.cueById('step', 'st_gyeorugi');
  ok('겨루기스텝 시작 구령이 있음', !!gy, gy);
  ok('겨루기스텝 시작 이름', !!gy && gy.label === '겨루기스텝 시작', gy);
  ok('겨루기스텝 시작 읽기', !!gy && gy.say === '음악 겨루기스텝을 시작하겠습니다', gy);
  ok('겨루기스텝 시작 음성은 audio/start_gyeorugi.wav', !!gy && gy.file === 'audio/start_gyeorugi.wav', gy);
  ok('겨루기스텝 시작은 시작 종류(kind: start — r_step_start와 같은 패턴)', !!gy && gy.kind === 'start', gy);
  ok('겨루기스텝 시작은 탭 위 바로 쓰는 구령 줄에 늘 보임 (group: quick · pin: true)',
    !!gy && gy.group === 'quick' && gy.pin === true && S.groups.every(function (g) { return g.id !== gy.group; }), gy);
  ok('겨루기스텝 시작은 기본 박자 지정 없음 (addCue가 시작 구령 8박으로 담음)', !!gy && gy.beats === undefined, gy);
  ok('겨루기스텝 시작은 카드별 구령 음성이 아님', !!gy && gy.countInVoice !== true, gy);
  ok('겨루기스텝 시작은 효과음 음량 대상 아님 (그룹 step/poomsae 아님)',
    !C.sfxAdjustableCues('step').some(function (c) { return c.id === 'st_gyeorugi'; }));
  var gyTl = C.computeTimeline({
    bpm: 120, start: 6, items: [{ cueId: 'st_gyeorugi', beats: 8 }, { cueId: 's03', beats: 8 }],
    cueDur: { st_gyeorugi: 2.049, s03: 0.48 }, countCueId: C.countCueId('step'), tail: 3, fade: 3, audioDur: 0
  });
  near('겨루기스텝 시작은 시작 시간(6초)에 나옴', gyTl.items[0].start, 6);
  near('겨루기스텝 시작 소리 길이 반영', gyTl.items[0].voiceEnd, 6 + 2.049);
  near('다음 효과음은 8박(4초) 뒤', gyTl.items[1].start, 10);
  near('겨루기스텝 시작도 덕킹 창에 들어감', gyTl.cueWindows[0].start, 6);
  near('겨루기스텝 시작 덕킹 창 끝 = 소리 끝 + 0.06초', gyTl.cueWindows[0].end, 6 + 2.049 + 0.06, 0.02);
  ok('겨루기스텝 시작 카드에는 카드별 countIn 없음', gyTl.items[0].countAt === undefined);

  var stTl = C.computeTimeline({
    bpm: 120, start: 6, items: [{ cueId: 'st_count', beats: 4 }, { cueId: 's03', beats: 8 }],
    cueDur: { st_count: 1.8076, s03: 0.48 }, countCueId: C.countCueId('step'), tail: 3, fade: 3, audioDur: 0
  });
  near('스텝 구령은 시작 시간(6초)에 나옴', stTl.items[0].start, 6);
  near('스텝 구령 소리 길이 반영', stTl.items[0].voiceEnd, 6 + 1.8076);
  near('다음 효과음은 4박(2초) 뒤', stTl.items[1].start, 8);
  ok('스텝 구령 카드에는 카드별 countIn 없음', stTl.items[0].countAt === undefined);
  near('스텝 구령도 덕킹 창에 들어감', stTl.cueWindows[0].start, 6);
  near('스텝 구령 덕킹 창 끝 = 소리 끝 + 0.06초', stTl.cueWindows[0].end, 6 + 1.8076 + 0.06, 0.02);

  /* 🎙️ v25: 노래 들으며 직접 찍기 패드 맨 윗줄에 공통 구령 2개 (스텝트레이닝 & 음악품새) */
  section('직접 찍기 패드 — 스텝트레이닝 & 음악품새 공통 구령 2개 (v25)');
  var padPoom = C.tapPadCues('step', 'poomsae');
  var padStep = C.tapPadCues('step', 'step');
  var padWarm = C.tapPadCues('warmup', 'stand');
  var padRope = C.tapPadCues('rope', 'b');
  eq('음악품새 탭 패드 17개 (공통 구령 2 + 음악품새 효과음 15)', padPoom.length, 17);
  eq('스텝트레이닝 탭 패드 10개 (공통 구령 2 + ×2 뺀 기본 스텝 효과음 8)', padStep.length, 10);
  eq('두 탭 모두 맨 앞 2개가 st_count → st_gyeorugi (맨 윗줄 두 칸)',
    [padPoom[0].id, padPoom[1].id, padStep[0].id, padStep[1].id],
    ['st_count', 'st_gyeorugi', 'st_count', 'st_gyeorugi']);
  eq('패드 공통 구령 이름: 구령 (3, 2, 1 GO!) · 겨루기스텝 시작',
    [padPoom[0].label, padPoom[1].label], ['구령 (3, 2, 1 GO!)', '겨루기스텝 시작']);
  ok('패드 공통 구령은 pin 표시 · kind cue / start',
    padPoom[0].pin === true && padPoom[0].kind === 'cue' && padPoom[1].pin === true && padPoom[1].kind === 'start');
  ok('패드 공통 구령 음원: count_1234.wav · start_gyeorugi.wav',
    padPoom[0].file === 'audio/count_1234.wav' && padPoom[1].file === 'audio/start_gyeorugi.wav');
  eq('음악품새 탭 그 아래는 음악품새 효과음 15개 그대로 (p01~p15)',
    padPoom.slice(2).map(function (c) { return c.id; }),
    C.cuesInGroup('step', 'poomsae').map(function (c) { return c.id; }));
  eq('스텝트레이닝 탭 그 아래는 기본 효과음 8개 (s01~s07 · s15 발바꾸기)',
    padStep.slice(2).map(function (c) { return c.id; }),
    ['s01', 's02', 's03', 's04', 's05', 's06', 's07', 's15']);
  eq('스텝트레이닝 탭 패드 이름: 바람·무릎 빡·발차기·손날·피하기·주먹·킥·발바꾸기',
    padStep.slice(2).map(function (c) { return c.label; }),
    ['바람', '무릎 빡', '발차기', '손날', '피하기', '주먹', '킥', '발바꾸기']);
  ok('직접 찍기 패드에는 ×2(double) 효과음이 하나도 없음 (스텝트레이닝 탭)',
    padStep.every(function (c) { return c.double !== true; }), padStep.map(function (c) { return c.id; }));
  ok('패드 목록에 중복 없음 (음악품새·스텝 모두)',
    padPoom.every(function (c, i) { return padPoom.findIndex(function (x) { return x.id === c.id; }) === i; }) &&
    padStep.every(function (c, i) { return padStep.findIndex(function (x) { return x.id === c.id; }) === i; }));
  ok('패드 공통 구령은 두 탭에서 같은 2개',
    padPoom.slice(0, 2).map(function (c) { return c.id; }).join() === padStep.slice(0, 2).map(function (c) { return c.id; }).join());
  ok('몸풀기·줄넘기 직접 찍기 패드는 기존 그대로 (공통 구령이 앞에 붙지 않음)',
    padWarm.length === C.cuesInGroup('warmup', 'stand').length && padWarm[0].id === 'w01' &&
    padRope.length === C.cuesInGroup('rope', 'b').length && padRope[0].id === 'r01', [padWarm[0], padRope[0]]);
  ok('모르는 모드는 빈 배열', C.tapPadCues('nope', 'x').length === 0);
  ok('패드 공통 구령은 효과음 음량 대상 아님 (sfxAdjustableCues 제외)',
    !C.sfxAdjustableCues('step').some(function (c) { return c.id === 'st_count' || c.id === 'st_gyeorugi'; }));
  ok('패드 공통 구령도 고정 시간 아이템(beats null + atSec)으로 담김',
    C.isFixedItem({ cueId: 'st_count', beats: null, atSec: 6.00 }) === true &&
    C.isFixedItem({ cueId: 'st_gyeorugi', beats: null, atSec: 7.99 }) === true);
  var padTl = C.computeTimeline({
    bpm: 120, start: 0,
    items: [{ cueId: 'st_count', beats: null, atSec: 6.00 }, { cueId: 'st_gyeorugi', beats: null, atSec: 7.99 }],
    cueDur: { st_count: 1.8076, st_gyeorugi: 2.049 }, countCueId: C.countCueId('step'), tail: 3, fade: 3, audioDur: 0
  });
  near('패드 공통 구령 두 개 고정 시각 그대로 (6.00초 · 7.99초)', padTl.items[0].start, 6.00);
  near('패드 공통 구령 두 번째 시각 7.99초', padTl.items[1].start, 7.99);
  ok('패드 공통 구령 카드도 fixed · 카드별 countIn 없음', padTl.items[0].fixed === true && padTl.items[1].fixed === true && padTl.items[0].countAt === undefined && padTl.items[1].countAt === undefined);

  /* 🥋 v25: 스텝트레이닝 ×2 버튼은 화면에서 숨김 — 정의·음원은 저장 호환으로 그대로 */
  section('스텝트레이닝 ×2 버튼 숨김 — 기본 8개만 표시 · 정의는 유지 (v25)');
  var uiStep = C.uiCuesInGroup('step', 'step');
  var uiPoom = C.uiCuesInGroup('step', 'poomsae');
  eq('화면에 보이는 스텝트레이닝 효과음 8개 (×2 숨김)', uiStep.length, 8);
  eq('화면에 보이는 스텝트레이닝 8개 id: s01~s07 · s15',
    uiStep.map(function (c) { return c.id; }), ['s01', 's02', 's03', 's04', 's05', 's06', 's07', 's15']);
  ok('화면 목록에 double: true 없음', uiStep.every(function (c) { return c.double !== true; }));
  eq('음악품새 15개는 그대로 (숨길 ×2 없음)', uiPoom.length, 15);
  eq('몸풀기·줄넘기 화면 목록은 기존과 같음 (×2 없음)', [C.uiCuesInGroup('warmup', 'stand').length, C.uiCuesInGroup('rope', 'b').length], [8, 18]);
  eq('정의는 그대로 남김: cuesInGroup 스텝트레이닝 16개 (×2 8개 포함)', C.cuesInGroup('step', 'step').length, 16);
  ok('×2 8개(s08·s09·s10·s11·s12·s13·s14·s16)는 cueById로 여전히 찾을 수 있음 (저장 타임라인 호환)',
    ['s08', 's09', 's10', 's11', 's12', 's13', 's14', 's16'].every(function (id) {
      var c = C.cueById('step', id);
      return !!c && c.double === true && /^audio\/step_\d+\.mp3$/.test(c.file);
    }));
  ok('숨긴 ×2 효과음도 타임라인·durations 계산에는 그대로 (s08·s12·s16)',
    ['s08', 's12', 's16'].every(function (id) { return !!C.cueById('step', id); }));
  eq('uiCuesInGroup 모르는 모드는 빈 배열', C.uiCuesInGroup('nope', 'x').length, 0);

  /* 🎵 v18: 타임라인 카드 박자 선택 1·2·4·8·16·32 + 스텝 ×2 */
  section('박자 선택 1·2박 추가 · 스텝 효과음 ×2 (v18)');
  eq('박자 선택 옵션: 1 · 2 · 4 · 8 · 16 · 32', C.BEATS_OPTIONS, [1, 2, 4, 8, 16, 32]);
  near('1박 @120 = 0.5초', C.beatsToSeconds(1, 120), 0.5);
  near('2박 @120 = 1초', C.beatsToSeconds(2, 120), 1);
  var tl12 = C.computeTimeline({
    bpm: 120, start: 0, items: [{ cueId: 's09', beats: 1 }, { cueId: 's09', beats: 2 }, { cueId: 's03', beats: 4 }],
    cueDur: { s09: 1.255, s03: 0.48 }, tail: 3, fade: 3, audioDur: 0
  });
  near('1박 카드 다음은 0.5초', tl12.items[1].start, 0.5);
  near('2박 카드 다음은 1.5초', tl12.items[2].start, 1.5);
  near('1.255초짜리 무릎×2는 1박(0.5초) 칸보다 길어 끝까지 총 길이에 포함',
    C.computeTimeline({ bpm: 120, start: 0, items: [{ cueId: 's09', beats: 1 }], cueDur: { s09: 1.255 }, tail: 3, fade: 3, audioDur: 0 }).programEnd, 1.255);

  /* 🎙️ v19: 박자 토글 해제(고정 시간 atSec) · 노래 들으며 직접 찍기 */
  section('박자 해제(고정 시간) · 직접 찍기 (v19)');

  eq('고정 시간 표기 12.34초', C.fmtSec2(12.34), '12.34초');
  eq('고정 시간 표기 5 → 5.00초', C.fmtSec2(5), '5.00초');
  eq('고정 시간 표기 0 → 0.00초', C.fmtSec2(0), '0.00초');
  eq('고정 시간 표기 65.5 → 1:05.50', C.fmtSec2(65.5), '1:05.50');
  near('0.01초 반올림', C.roundSec2(12.346), 12.35);
  near('0.01초 내림 반올림', C.roundSec2(12.344), 12.34);
  near('음수는 0으로', C.roundSec2(-3), 0);
  ok('고정 아이템 판별: beats null + atSec', C.isFixedItem({ cueId: 's02', beats: null, atSec: 12.34 }) === true);
  ok('박자 아이템은 고정 아님', C.isFixedItem({ cueId: 's02', beats: 4, atSec: 12.34 }) === false);
  ok('atSec 없는 카드는 고정 아님', C.isFixedItem({ cueId: 's02', beats: null }) === false);

  /* 박자 버튼 토글: 같은 박자를 한 번 더 누르면 해제(고정 시간) */
  var tog = { cueId: 's02', beats: 16 };
  eq('선택된 16박을 한 번 더 누르면 → fixed', C.toggleItemBeats(tog, 16, 12.346), 'fixed');
  ok('해제된 카드는 beats null · atSec 12.35(0.01초 반올림)', tog.beats === null && tog.atSec === 12.35, tog);
  eq('고정 카드에서 4박을 누르면 → beats 복귀', C.toggleItemBeats(tog, 4, 99), 'beats');
  ok('복귀하면 beats 4 · atSec 제거', tog.beats === 4 && tog.atSec === undefined, tog);
  eq('다른 박자(8박)를 누르면 박자만 바뀜', C.toggleItemBeats(tog, 8, 0), 'beats');
  eq('8박으로 변경됨', tog.beats, 8);
  eq('8박을 한 번 더 누르면 해제', C.toggleItemBeats(tog, 8, 3.5), 'fixed');
  ok('해제 시 atSec 3.5', tog.beats === null && tog.atSec === 3.5, tog);
  var tog2 = { cueId: 's02', beats: null, atSec: 10 };
  eq('고정 카드에서 2박을 누르면 박자 모드로 복귀', C.toggleItemBeats(tog2, 2, 99), 'beats');
  ok('복귀 후 beats 2 · atSec 없음', tog2.beats === 2 && !('atSec' in tog2), tog2);

  /* 미세 조절 -0.1초 / +0.1초 */
  var nud = { cueId: 's02', beats: null, atSec: 12.34 };
  C.nudgeItemSec(nud, 0.1);
  near('+0.1초 → 12.44', nud.atSec, 12.44);
  C.nudgeItemSec(nud, -0.1);
  C.nudgeItemSec(nud, -0.1);
  near('0.1초 두 번 빼면 12.24', nud.atSec, 12.24);
  var nud0 = { cueId: 's02', beats: null, atSec: 0.05 };
  C.nudgeItemSec(nud0, -0.1);
  near('0 아래로는 내려가지 않음 (0)', nud0.atSec, 0);
  var nudBeat = { cueId: 's02', beats: 4 };
  C.nudgeItemSec(nudBeat, 0.1);
  ok('박자 카드는 미세 조절해도 그대로', nudBeat.beats === 4 && nudBeat.atSec === undefined, nudBeat);

  var fixedTl = C.computeTimeline({
    bpm: 120, start: 6, items: [{ cueId: 's02', beats: null, atSec: 12.34 }],
    cueDur: { s02: 0.30 }, tail: 3, fade: 3, audioDur: 0
  });
  near('고정 아이템은 누른 시각 그대로 (12.34초)', fixedTl.items[0].start, 12.34);
  ok('고정 아이템은 fixed · beats null', fixedTl.items[0].fixed === true && fixedTl.items[0].beats === null);
  near('고정 아이템 소리 끝 = 12.34 + 0.30', fixedTl.items[0].voiceEnd, 12.64);
  near('고정 아이템은 박자 칸 0', fixedTl.items[0].slot, 0);
  near('덕킹 창이 고정 시각에서 시작', fixedTl.cueWindows[0].start, 12.34);
  near('여운은 고정 아이템 소리가 끝난 뒤부터', fixedTl.anchor, 12.64);
  near('총 길이 = 12.64 + 여운3 + 페이드3', fixedTl.total, 18.64);
  near('음수 고정 시각은 0으로', C.computeTimeline({ bpm: 120, start: 6, items: [{ cueId: 's02', beats: null, atSec: -2 }], cueDur: { s02: 0.3 }, tail: 0, fade: 0 }).items[0].start, 0);

  /* 박자 아이템 뒤 고정 아이템 → 고정 시각 그대로, 다음 박자 아이템은 소리 끝 이후에서 이어짐 */
  var mixTl = C.computeTimeline({
    bpm: 120, start: 6,
    items: [
      { cueId: 'st_count', beats: 4 },
      { cueId: 's02', beats: null, atSec: 9.20 },
      { cueId: 's03', beats: 8 }
    ],
    cueDur: { st_count: 1.8, s02: 0.3, s03: 0.48 }, tail: 3, fade: 3, audioDur: 0
  });
  eq('섞여도 시각 순서: st_count → s02 → s03', mixTl.items.map(function (x) { return x.cueId; }), ['st_count', 's02', 's03']);
  near('첫 박자 아이템은 시작 시간 6초', mixTl.items[0].start, 6);
  near('고정 아이템은 9.20초 그대로', mixTl.items[1].start, 9.20);
  near('다음 박자 아이템은 고정 소리 끝(9.5초)에서 이어짐', mixTl.items[2].start, 9.50);
  near('srcIndex로 원래 순서를 남김', mixTl.items[2].srcIndex, 2);

  /* 박자만 바뀌어도 고정 아이템은 절대 시각 그대로 */
  var fixedAbsA = C.computeTimeline({
    bpm: 120, start: 6,
    items: [{ cueId: 'w01', beats: 16 }, { cueId: 'w02', beats: null, atSec: 14.00 }, { cueId: 'w03', beats: 16 }],
    cueDur: { w01: 1.5, w02: 1.5, w03: 1.5 }, tail: 3, fade: 3, audioDur: 0
  });
  var fixedAbsB = C.computeTimeline({
    bpm: 120, start: 6,
    items: [{ cueId: 'w01', beats: 4 }, { cueId: 'w02', beats: null, atSec: 14.00 }, { cueId: 'w03', beats: 16 }],
    cueDur: { w01: 1.5, w02: 1.5, w03: 1.5 }, tail: 3, fade: 3, audioDur: 0
  });
  near('앞 카드 박자를 바꿔도 고정 카드는 14.00초 그대로 (A)', fixedAbsA.items[1].start, 14);
  near('앞 카드 박자를 바꿔도 고정 카드는 14.00초 그대로 (B)', fixedAbsB.items[1].start, 14);
  near('A: 셋째 박자 카드는 고정 소리 끝 15.5초', fixedAbsA.items[2].start, 15.5);
  near('B: 셋째 박자 카드도 고정 소리 끝 15.5초', fixedAbsB.items[2].start, 15.5);

  /* 입력 순서와 시각이 어긋나면 시간순으로 정렬 */
  var unsortedTl = C.computeTimeline({
    bpm: 120, start: 0,
    items: [{ cueId: 's02', beats: null, atSec: 12.34 }, { cueId: 's03', beats: null, atSec: 5.50 }, { cueId: 's01', beats: null, atSec: 8.00 }],
    cueDur: { s01: 0.3, s02: 0.3, s03: 0.3 }, tail: 0, fade: 0, audioDur: 0
  });
  eq('고정 아이템은 시간순으로 정렬 (5.50 → 8.00 → 12.34)',
    unsortedTl.items.map(function (x) { return x.start; }), [5.5, 8, 12.34]);
  eq('정렬해도 srcIndex로 원래 순서를 알 수 있음',
    unsortedTl.items.map(function (x) { return x.srcIndex; }), [1, 2, 0]);

  /* 고정 아이템 + 카드별 구령(countIn) */
  var fixedCountTl = C.computeTimeline({
    bpm: 120, start: 0, items: [{ cueId: 'w01', beats: null, atSec: 10, countIn: true }],
    cueDur: { w01: 1.5, w_count: 2.157 }, countCueId: 'w_count', tail: 0, fade: 0
  });
  near('고정 카드의 카드별 구령도 이름 뒤 0.12초', fixedCountTl.items[0].countAt, 10 + 1.5 + 0.12);
  ok('고정 카드는 tight 경고 없음', fixedCountTl.items[0].tight === undefined);

  /* ---------------------------------------------------------- 결과 */
  var passed = results.filter(function (r) { return r.section || r.pass; }).length;
  var failed = results.filter(function (r) { return !r.section && !r.pass; });
  var total = results.filter(function (r) { return !r.section; }).length;

  if (isNode) {
    results.forEach(function (r) {
      if (r.section) console.log('\n[' + r.section + ']');
      else console.log((r.pass ? '  ✓ ' : '  ✗ ') + r.name + (r.pass ? '' : '  << ' + r.detail));
    });
    console.log('\n' + (total - failed.length) + '/' + total + ' 통과');
    if (failed.length) process.exitCode = 1;
  } else {
    var sum = document.getElementById('summary');
    var out = document.getElementById('out');
    sum.textContent = (failed.length ? '❌ ' : '✅ ') + (total - failed.length) + ' / ' + total + ' 통과' +
      (failed.length ? ' · 실패 ' + failed.length : '');
    sum.className = failed.length ? 'fail' : 'pass';
    results.forEach(function (r) {
      if (r.section) {
        var h = document.createElement('div');
        h.className = 'sec';
        h.textContent = r.section;
        out.appendChild(h);
        return;
      }
      var d = document.createElement('div');
      d.className = r.pass ? 'pass' : 'fail';
      d.textContent = (r.pass ? '✓ ' : '✗ ') + r.name;
      if (!r.pass && r.detail) {
        var s = document.createElement('small');
        s.textContent = ' ' + r.detail;
        d.appendChild(s);
      }
      out.appendChild(d);
    });
    root.__testSummary = { total: total, failed: failed.length, passed: total - failed.length, failures: failed };
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);
