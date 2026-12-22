/*!
 * 🎵 뮤직픽 (MUSIC PICK) - core.js
 * 도장 수업 음원 스튜디오의 순수 계산 모듈
 *  - 구령 목록(카탈로그)
 *  - 박자 → 초 변환, 타임라인 계산
 *  - 자동 볼륨 조절(덕킹) 엔벨로프, 페이드 아웃
 *  - BPM 자동 감지, 탭 템포
 *  - WAV 인코딩, 시간 표기
 * 브라우저(tests/index.html, 앱)와 Node(node tests/test-core.js) 양쪽에서 씁니다.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.MusicPickCore = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  /* ============================================================
   * 1. 구령 카탈로그
   * ============================================================ */

  var GROUPS_WARMUP = [
    { id: 'start', name: '시작·마무리', emoji: '♪' },
    { id: 'stand', name: '서서', emoji: '🧍' },
    { id: 'sit', name: '앉아서', emoji: '🪑' }
  ];

  var GROUPS_ROPE = [
    { id: 'start', name: '시작·마무리', emoji: '♪' },
    { id: 'b', name: '초급', emoji: '🌱' },
    { id: 'i', name: '중급', emoji: '🔥' },
    { id: 'a', name: '상급', emoji: '⭐' }
  ];

  /* 🥋 스텝트레이닝 & 음악품새 — 효과음 두 묶음(음악품새 / 스텝트레이닝).
     두 묶음의 효과음을 한 타임라인에 섞어 담을 수 있습니다. */
  var GROUPS_STEP = [
    { id: 'poomsae', name: '음악품새', emoji: '🥋' },
    { id: 'step', name: '스텝트레이닝', emoji: '⚡' }
  ];

  /* 📣 구령 카운트인 — '원 투 쓰리 포!' 한 번에 세는 소리.
     탭 그룹에 넣지 않고 탭 위 '바로 쓰는 구령' 줄에 늘 보이게 둡니다.
     (모드를 오가도 한 번에 눌러 담을 수 있고, 탭 줄이 길어져 밀리지 않습니다.)
     담을 때 기본 4박(한 마디)이라 다음 동작이 바로 이어집니다.
     countInVoice: 카드별 📣 구령 토글에 쓰는 '원! 투! 쓰리! 포!' 음성이라는 표시.
     (스텝트레이닝 & 음악품새의 바로 쓰는 3, 2, 1 GO! 는 이 토글 없이 버튼만 씁니다) */
  function countCue(id) {
    return { id: id, label: '구령 (3, 2, 1 GO!)', say: '3, 2, 1 GO!',
      file: 'audio/count_1234.wav', group: 'quick', kind: 'cue', beats: 4, pin: true, countInVoice: true };
  }

  /* 📣 스텝트레이닝 & 음악품새 — 탭 위 '바로 쓰는 구령' 줄에 늘 붙어 있는 3, 2, 1 GO!
     음악품새 탭·스텝트레이닝 탭 어느 쪽에서도 바로 눌러 타임라인에 담습니다. */
  function stepCountCue() {
    return { id: 'st_count', label: '구령 (3, 2, 1 GO!)', say: '3, 2, 1 GO!',
      file: 'audio/count_1234.wav', group: 'quick', kind: 'cue', beats: 4, pin: true };
  }

  /* 📣 v24: 스텝트레이닝 & 음악품새 — 1번 목소리(ko-KR-SunHiNeural, +5%)로 만든
     '음악 겨루기스텝을 시작하겠습니다' 시작 구령. 3, 2, 1 GO! 옆에 나란히 늘 보입니다.
     (줄넘기의 r_step_start '스텝 시작'과 같은 kind: 'start' 패턴) */
  function stepGyeorugiCue() {
    return { id: 'st_gyeorugi', label: '겨루기스텝 시작', say: '음악 겨루기스텝을 시작하겠습니다',
      file: 'audio/start_gyeorugi.wav', group: 'quick', kind: 'start', pin: true };
  }

  var WARMUP_CUES = [
    countCue('w_count'),
    { id: 'w_start', label: '시작', say: '음악 몸풀기를 시작하겠습니다', file: 'audio/start_warmup.wav', group: 'start', kind: 'start' },
    { id: 'w01', label: '손목발목 돌려주기', say: '손목 발목 돌려주기', file: 'audio/warm_01.wav', group: 'stand' },
    { id: 'w02', label: '깍지끼고 아래로 숙여주기', say: '깍지 끼고 아래로 숙여주기', file: 'audio/warm_02.wav', group: 'stand' },
    { id: 'w03', label: '어깨돌려주기', say: '어깨 돌려주기', file: 'audio/warm_03.wav', group: 'stand' },
    { id: 'w04', label: '목돌려주기', say: '목 돌려주기', file: 'audio/warm_04.wav', group: 'stand' },
    { id: 'w05', label: '허리돌려주기', say: '허리 돌려주기', file: 'audio/warm_05.wav', group: 'stand' },
    { id: 'w06', label: '반대로', say: '반대로', file: 'audio/warm_06.wav', group: 'stand' },
    { id: 'w07', label: '무릎 굽혔다 펴주기', say: '무릎 굽혔다 펴주기', file: 'audio/warm_07.wav', group: 'stand' },
    { id: 'w08', label: '골반 눌러주기', say: '골반 눌러주기', file: 'audio/warm_08.wav', group: 'stand' },
    { id: 'w09', label: '모두 앉아주세요', say: '모두 앉아주세요', file: 'audio/warm_09.wav', group: 'sit' },
    { id: 'w10', label: '손목 발목 털어주기', say: '손목 발목 털어주기', file: 'audio/warm_10.wav', group: 'sit' },
    { id: 'w11', label: '앞으로 숙여주기', say: '앞으로 숙여주기', file: 'audio/warm_11.wav', group: 'sit' },
    { id: 'w12', label: '발바닥 붙혀 털어주기', say: '발바닥 붙혀 털어주기', file: 'audio/warm_12.wav', group: 'sit' },
    { id: 'w13', label: '발바닥 잡고 무릎 펴주기', say: '발바닥 잡고 무릎 펴주기', file: 'audio/warm_13.wav', group: 'sit' },
    { id: 'w14', label: '다리벌려주기', say: '다리 벌려주기', file: 'audio/warm_14.wav', group: 'sit' },
    { id: 'w15', label: '왼쪽으로 숙여주기', say: '왼쪽으로 숙여주기', file: 'audio/warm_15.wav', group: 'sit' },
    { id: 'w16', label: '왼쪽 앞뒤로 벌려주기', say: '왼쪽 앞뒤로 벌려주기', file: 'audio/warm_16.wav', group: 'sit' },
    { id: 'w_end', label: '마무리', say: '수고하셨습니다!', file: 'audio/end.wav', group: 'start', kind: 'end' }
  ];

  var ROPE_CUES = [
    countCue('r_count'),
    { id: 'r_start', label: '시작', say: '음악 줄넘기를 시작하겠습니다', file: 'audio/start_rope.wav', group: 'start', kind: 'start' },
    { id: 'r_step_start', label: '스텝 시작', say: '스텝 트레이닝을 시작하겠습니다', file: 'audio/start_step.wav', group: 'start', kind: 'start' },

    { id: 'r01', label: '모아뛰기', say: '모아뛰기', file: 'audio/rope_01.wav', group: 'b' },
    { id: 'r02', label: '앞뒤이동뛰기', say: '앞뒤이동뛰기', file: 'audio/rope_02.wav', group: 'b' },
    { id: 'r03', label: '좌우이동뛰기', say: '좌우이동뛰기', file: 'audio/rope_03.wav', group: 'b' },
    { id: 'r04', label: '트위스트뛰기', say: '트위스트뛰기', file: 'audio/rope_04.wav', group: 'b' },
    { id: 'r05', label: '앞뒤벌려모아뛰기', say: '앞뒤벌려모아뛰기', file: 'audio/rope_05.wav', group: 'b' },
    { id: 'r06', label: '좌우벌려모아뛰기', say: '좌우벌려모아뛰기', file: 'audio/rope_06.wav', group: 'b' },
    { id: 'r07', label: '좌우벌려교차뛰기', say: '좌우벌려교차뛰기', file: 'audio/rope_07.wav', group: 'b' },
    { id: 'r08', label: '번갈아뛰기', say: '번갈아뛰기', file: 'audio/rope_08.wav', group: 'b' },
    { id: 'r09', label: '엇걸어풀어뛰기', say: '엇걸어풀어뛰기', file: 'audio/rope_09.wav', group: 'b' },
    { id: 'r10', label: '번갈아두박자뛰기', say: '번갈아 두박자뛰기', file: 'audio/rope_10.wav', group: 'b' },
    { id: 'r11', label: '앞흔들어뛰기', say: '앞흔들어뛰기', file: 'audio/rope_11.wav', group: 'b' },
    { id: 'r12', label: '뒤들어모아뛰기', say: '뒤들어모아뛰기', file: 'audio/rope_12.wav', group: 'b' },
    { id: 'r13', label: '옆흔들어뛰기', say: '옆흔들어뛰기', file: 'audio/rope_13.wav', group: 'b' },
    { id: 'r14', label: '가위바위보뛰기', say: '가위바위보뛰기', file: 'audio/rope_14.wav', group: 'b' },
    { id: 'r15', label: '느린스윙', say: '느린 스윙', file: 'audio/rope_15.wav', group: 'b' },
    { id: 'r16', label: '빠른스윙', say: '빠른 스윙', file: 'audio/rope_16.wav', group: 'b' },
    { id: 'r17', label: '되돌리기', say: '되돌리기', file: 'audio/rope_17.wav', group: 'b' },
    { id: 'r18', label: '되돌려뛰기', say: '되돌려뛰기', file: 'audio/rope_18.wav', group: 'b' },

    { id: 'r19', label: '2중뛰기', say: '이중 뛰기', file: 'audio/rope_19.wav', group: 'i' },
    { id: 'r20', label: '더블스윙', say: '더블 스윙', file: 'audio/rope_20.wav', group: 'i' },
    { id: 'r21', label: 'CO', say: '씨오', file: 'audio/rope_21.wav', group: 'i' },
    { id: 'r22', label: 'CC', say: '씨씨', file: 'audio/rope_22.wav', group: 'i' },
    { id: 'r23', label: 'SO', say: '에스오', file: 'audio/rope_23.wav', group: 'i' },
    { id: 'r24', label: 'SC', say: '에스씨', file: 'audio/rope_24.wav', group: 'i' },
    { id: 'r25', label: 'DC', say: '디씨', file: 'audio/rope_25.wav', group: 'i' },
    { id: 'r26', label: '1.5중SO', say: '일점오중 에스오', file: 'audio/rope_26.wav', group: 'i' },
    { id: 'r27', label: '1.5중SC', say: '일점오중 에스씨', file: 'audio/rope_27.wav', group: 'i' },

    { id: 'r28', label: '토드', say: '토드', file: 'audio/rope_28.wav', group: 'a' },
    { id: 'r29', label: '3중뛰기', say: '삼중 뛰기', file: 'audio/rope_29.wav', group: 'a' },
    { id: 'r30', label: '토드스윙', say: '토드 스윙', file: 'audio/rope_30.wav', group: 'a' },
    { id: 'r31', label: 'EB', say: '이비', file: 'audio/rope_31.wav', group: 'a' },
    { id: 'r32', label: 'AS', say: '에이에스', file: 'audio/rope_32.wav', group: 'a' },
    { id: 'r33', label: 'CL', say: '씨엘', file: 'audio/rope_33.wav', group: 'a' },
    { id: 'r34', label: '토드2중뛰기', say: '토드 이중 뛰기', file: 'audio/rope_34.wav', group: 'a' },
    { id: 'r35', label: '메간', say: '메간', file: 'audio/rope_35.wav', group: 'a' },
    { id: 'r36', label: 'OOC', say: '오오씨', file: 'audio/rope_36.wav', group: 'a' },
    { id: 'r37', label: 'OCO', say: '오씨오', file: 'audio/rope_37.wav', group: 'a' },
    { id: 'r38', label: 'CCO', say: '씨씨오', file: 'audio/rope_38.wav', group: 'a' },
    { id: 'r39', label: 'COC', say: '씨오씨', file: 'audio/rope_39.wav', group: 'a' },
    { id: 'r40', label: 'SCC', say: '에스씨씨', file: 'audio/rope_40.wav', group: 'a' },
    { id: 'r41', label: 'SCO', say: '에스씨오', file: 'audio/rope_41.wav', group: 'a' },
    { id: 'r42', label: '인벌스토드', say: '인벌스 토드', file: 'audio/rope_42.wav', group: 'a' },
    { id: 'r43', label: '엘리펀트토드', say: '엘리펀트 토드', file: 'audio/rope_43.wav', group: 'a' },

    { id: 'r_end', label: '마무리', say: '수고하셨습니다!', file: 'audio/end.wav', group: 'start', kind: 'end' }
  ];

  /* 🥋 음악품새 효과음 15개 (사용자가 보낸 순서와 다른 효과음/음성 짝을 나란히 배치) */
  var POOMSAE_CUES = [
    { id: 'p01', label: '시작 (효과음)', say: '시작 효과음', file: 'audio/poomsae_01.mp3', group: 'poomsae' },
    { id: 'p02', label: '시작! (음성)', say: '시작!', file: 'audio/poomsae_02.mp3', group: 'poomsae' },
    { id: 'p03', label: '준비 (효과음)', say: '준비 효과음', file: 'audio/poomsae_03.mp3', group: 'poomsae' },
    { id: 'p04', label: '준비! (음성)', say: '준비!', file: 'audio/poomsae_04.mp3', group: 'poomsae' },
    { id: 'p05', label: '준비하시 (음성)', say: '준비하시', file: 'audio/poomsae_05.mp3', group: 'poomsae' },
    { id: 'p06', label: '바로 (효과음)', say: '바로 효과음', file: 'audio/poomsae_06.mp3', group: 'poomsae' },
    { id: 'p07', label: '바로! (음성)', say: '바로!', file: 'audio/poomsae_07.mp3', group: 'poomsae' },
    { id: 'p08', label: '쉬어 (효과음)', say: '쉬어 효과음', file: 'audio/poomsae_08.mp3', group: 'poomsae' },
    { id: 'p09', label: '쉬어! (음성)', say: '쉬어!', file: 'audio/poomsae_09.mp3', group: 'poomsae' },
    { id: 'p10', label: '태극 1장 (효과음)', say: '태극 1장 효과음', file: 'audio/poomsae_10.mp3', group: 'poomsae' },
    { id: 'p11', label: '태극 1장 주고받기! (음성)', say: '태극 1장 주고받기!', file: 'audio/poomsae_11.mp3', group: 'poomsae' },
    { id: 'p12', label: '태극 2장 주고받기! (음성)', say: '태극 2장 주고받기!', file: 'audio/poomsae_12.mp3', group: 'poomsae' },
    { id: 'p13', label: '태극 3장~금강 준비 (음성)', say: '태극 3장~금강 준비', file: 'audio/poomsae_13.mp3', group: 'poomsae' },
    { id: 'p14', label: '기합소리 (효과음)', say: '기합소리 효과음', file: 'audio/poomsae_14.mp3', group: 'poomsae' },
    { id: 'p15', label: '헙! (기합)', say: '헙! 기합', file: 'audio/poomsae_15.mp3', group: 'poomsae' }
  ];

  /* ⚡ 스텝트레이닝 효과음 16개 — 1개짜리 8개 + 같은 소리를 0.95초(사용자 녹음 '무릎 두박자' 실측 간격) 뒤에
     한 번 더 내는 ×2 8개를 짝지어 둡니다. (v16: 앞 무음 트림 · 발차기는 한 번만 나오게 첫 번째 소리만 남김)
     (v18: ×2 — 무릎×2·바람×2 등 7개 추가 · v24: 발바꾸기·발바꾸기×2 추가) */
  var STEP_CUES = [
    { id: 's01', label: '바람', say: '바람', file: 'audio/step_01.mp3', group: 'step' },
    { id: 's08', label: '바람×2', say: '바람 두 번', file: 'audio/step_08.mp3', group: 'step', double: true },
    { id: 's02', label: '무릎 빡', say: '무릎 빡', file: 'audio/step_02.mp3', group: 'step' },
    { id: 's09', label: '무릎×2', say: '무릎 두 번', file: 'audio/step_09.mp3', group: 'step', double: true },
    { id: 's03', label: '발차기', say: '발차기', file: 'audio/step_03.mp3', group: 'step' },
    { id: 's10', label: '발차기×2', say: '발차기 두 번', file: 'audio/step_10.mp3', group: 'step', double: true },
    { id: 's04', label: '손날', say: '손날', file: 'audio/step_04.mp3', group: 'step' },
    { id: 's11', label: '손날×2', say: '손날 두 번', file: 'audio/step_11.mp3', group: 'step', double: true },
    { id: 's05', label: '피하기', say: '피하기', file: 'audio/step_05.mp3', group: 'step' },
    { id: 's12', label: '피하기×2', say: '피하기 두 번', file: 'audio/step_12.mp3', group: 'step', double: true },
    { id: 's06', label: '주먹', say: '주먹', file: 'audio/step_06.mp3', group: 'step' },
    { id: 's13', label: '주먹×2', say: '주먹 두 번', file: 'audio/step_13.mp3', group: 'step', double: true },
    { id: 's07', label: '킥', say: '킥', file: 'audio/step_07.mp3', group: 'step' },
    { id: 's14', label: '킥×2', say: '킥 두 번', file: 'audio/step_14.mp3', group: 'step', double: true },
    { id: 's15', label: '발바꾸기', say: '발바꾸기', file: 'audio/step_15.mp3', group: 'step' },
    { id: 's16', label: '발바꾸기×2', say: '발바꾸기 두 번', file: 'audio/step_16.mp3', group: 'step', double: true }
  ];

  var STEP_COUNT_CUE = stepCountCue();
  var STEP_GYEORUGI_CUE = stepGyeorugiCue();

  var MODES = {
    warmup: {
      id: 'warmup',
      name: '음악 몸풀기',
      emoji: '🧘',
      subtitle: '스트레칭 구령을 박자에 맞춰',
      cueWord: '구령',
      groups: GROUPS_WARMUP,
      defaultGroup: 'stand',
      cues: WARMUP_CUES
    },
    rope: {
      id: 'rope',
      name: '음악 줄넘기',
      emoji: '🪢',
      subtitle: '줄넘기 기술 43종목을 박자에 맞춰',
      cueWord: '구령',
      groups: GROUPS_ROPE,
      defaultGroup: 'b',
      cues: ROPE_CUES
    },
    step: {
      id: 'step',
      name: '스텝트레이닝 & 음악품새',
      emoji: '🥋',
      subtitle: '효과음을 박자에 맞춰 직접 담아요',
      cueWord: '효과음',
      fileBase: '스텝트레이닝음악품새',
      groups: GROUPS_STEP,
      defaultGroup: 'poomsae',
      cues: [STEP_COUNT_CUE, STEP_GYEORUGI_CUE].concat(POOMSAE_CUES, STEP_CUES)
    }
  };

  /* v18: 1·2박도 고를 수 있게 앞에 추가 (짧은 효과음 연타에 1·2박을 바로 씁니다) */
  var BEATS_OPTIONS = [1, 2, 4, 8, 16, 32];

  /* 카드별 '📣 구령' — 동작 이름을 말한 뒤 이만큼 쉬고 '원! 투! 쓰리! 포!' */
  var COUNT_GAP = 0.12;

  function getMode(mode) {
    return MODES[mode] || null;
  }

  function cueById(mode, id) {
    var m = MODES[mode];
    if (!m) return null;
    for (var i = 0; i < m.cues.length; i++) if (m.cues[i].id === id) return m.cues[i];
    return null;
  }

  /* 이 모드에서 카드별 구령으로 쓰는 음성 (w_count / r_count)
     스텝트레이닝 & 음악품새의 바로 쓰는 3, 2, 1 GO!(st_count)는 카드별 토글이 없으므로 '' */
  function countCueId(mode) {
    var m = MODES[mode];
    if (!m) return '';
    for (var i = 0; i < m.cues.length; i++) if (m.cues[i].countInVoice === true) return m.cues[i].id;
    return '';
  }

  /* 탭 위에 늘 붙어 있는 '바로 쓰는 구령' */
  function pinnedCues(mode) {
    var m = MODES[mode];
    if (!m) return [];
    return m.cues.filter(function (c) { return c.pin === true; });
  }

  function cuesInGroup(mode, group) {
    var m = MODES[mode];
    if (!m) return [];
    return m.cues.filter(function (c) { return c.group === group; });
  }

  /* 🥋 v25: 화면(효과음 버튼 목록·직접 찍기 패드·모두 담기)에 보여 주는 구령.
     스텝트레이닝 ×2(double: true) 버튼은 숨깁니다.
     (s08~s14·s16 정의와 audio/step_*.mp3는 저장된 타임라인 호환을 위해 그대로 남겨 둡니다) */
  function uiCuesInGroup(mode, group) {
    var m = MODES[mode];
    if (!m) return [];
    return m.cues.filter(function (c) { return c.group === group && c.double !== true; });
  }

  /* 🎙️ v25: 노래 들으며 직접 찍기 패드 목록.
     스텝트레이닝 & 음악품새는 두 탭(음악품새·스텝트레이닝) 모두 맨 윗줄에
     바로 쓰는 공통 구령 2개(st_count 3, 2, 1 GO! · st_gyeorugi 겨루기스텝 시작)를
     먼저 놓고, 그 아래에 그 탭의 효과음을 둡니다. (2칸 그리드라 두 구령이 첫 줄에 나란히)
     ×2(double: true) 효과음은 패드에도 보이지 않습니다. */
  function tapPadCues(mode, group) {
    var m = MODES[mode];
    if (!m) return [];
    var groupCues = uiCuesInGroup(mode, group);
    if (mode !== 'step') return groupCues;
    return pinnedCues(mode).concat(groupCues);
  }

  /* ============================================================
   * 1.5 카드별 효과음 음량 (v22 — v21의 cueId별 음량을 카드 기준으로 옮김)
   *   카드 item.vol -> 배율 (0 ~ 2, 기본 1 = 100%)
   *   타임라인 카드 슬라이더(0~200%) 값은 카드마다 item.vol에 저장되어
   *   미리듣기·직접 찍기·저장(렌더)에 모두 같은 값으로 들어갑니다.
   *   (v21의 clampSfxVol·sfxGain·sfxAdjustableCues는 단위 테스트·호환용으로 남겨 둡니다)
   * ============================================================ */
  var SFX_VOL_MIN = 0, SFX_VOL_MAX = 2, SFX_VOL_DEFAULT = 1;

  function clampSfxVol(v) {
    if (v === null || v === undefined || v === '') return SFX_VOL_DEFAULT;
    v = Number(v);
    if (!isFinite(v)) return SFX_VOL_DEFAULT;
    if (v < SFX_VOL_MIN) v = SFX_VOL_MIN;
    if (v > SFX_VOL_MAX) v = SFX_VOL_MAX;
    return v;
  }

  function sfxGain(vols, cueId) {
    if (!vols || !Object.prototype.hasOwnProperty.call(vols, cueId)) return SFX_VOL_DEFAULT;
    return clampSfxVol(vols[cueId]);
  }

  /* 카드(item) 하나의 배율 — item.vol (0~2, 기본 1) */
  function itemVol(it) {
    return it && it.vol != null ? clampSfxVol(it.vol) : SFX_VOL_DEFAULT;
  }

  /* 음량 조절 패널에 보여 줄 효과음 — 스텝트레이닝 16개 + 음악품새 15개 (바로 쓰는 구령 3,2,1 GO!·겨루기스텝 시작 제외) */
  function sfxAdjustableCues(mode) {
    if (mode !== 'step') return [];
    return MODES.step.cues.filter(function (c) { return c.group === 'step' || c.group === 'poomsae'; });
  }

  /* 기본 순서 — 몸풀기는 실제 수업 순서 전체를 미리 채워 둡니다. */
  function defaultTimeline(mode) {
    if (mode === 'warmup') {
      var items = [{ cueId: 'w_start', beats: 8 }];
      WARMUP_CUES.forEach(function (c) {
        if (c.kind) return;
        items.push({ cueId: c.id, beats: 16 });
      });
      items.push({ cueId: 'w_end', beats: 8 });
      return items;
    }
    if (mode === 'rope') {
      return [{ cueId: 'r_start', beats: 8 }, { cueId: 'r_end', beats: 8 }];
    }
    /* 스텝트레이닝 & 음악품새 — 자동으로 채우지 않고 빈 타임라인에서 시작 */
    return [];
  }

  /* ============================================================
   * 2. 박자 · 타임라인
   * ============================================================ */

  function clamp(v, lo, hi) {
    v = Number(v);
    if (!isFinite(v)) v = lo;
    return v < lo ? lo : (v > hi ? hi : v);
  }

  function normalizeBeats(b) {
    b = Math.round(Number(b));
    if (!isFinite(b)) return 16;
    return clamp(b, 1, 128);
  }

  function beatsToSeconds(beats, bpm) {
    var b = clamp(bpm, 30, 300);
    return normalizeBeats(beats) * 60 / b;
  }

  function secondsToBeats(sec, bpm) {
    return Number(sec) * clamp(bpm, 30, 300) / 60;
  }

  /* v19: 박자 해제(고정 시간) 아이템 — beats가 없고 atSec(초)만 있는 카드 */
  function isFixedItem(it) {
    return !!it && it.beats == null && it.atSec != null && isFinite(Number(it.atSec));
  }

  /** 초를 소수 둘째 자리(0.01초)까지 반올림 — 고정 시간은 0 이상 */
  function roundSec2(v) {
    var n = Number(v);
    if (!isFinite(n)) return 0;
    return Math.round(Math.max(0, n) * 100) / 100;
  }

  /** 고정 시간 표기: 12.34초 (1분 넘으면 1:05.34) */
  function fmtSec2(sec) {
    sec = Number(sec);
    if (!isFinite(sec) || sec < 0) sec = 0;
    var r = Math.round(sec * 100) / 100;
    if (r < 60) return r.toFixed(2) + '초';
    var m = Math.floor(r / 60);
    var s = r - m * 60;
    return m + ':' + (s < 10 ? '0' : '') + s.toFixed(2);
  }

  /**
   * 타임라인 카드의 박자 버튼 토글 (v19)
   *  - 이미 같은 박자가 선택돼 있으면 → 해제: beats=null, atSec=현재 배치 시각(0.01초)
   *  - 다른 박자를 누르면 → 그 박자로 바뀜 (atSec 제거)
   *  - 고정 시간 카드에서 박자를 누르면 → 박자 모드로 복귀 (atSec 제거)
   * @returns {string} 'fixed' | 'beats'
   */
  function toggleItemBeats(it, wantBeats, currentStart) {
    if (!it) return 'beats';
    var b = normalizeBeats(wantBeats);
    if (!isFixedItem(it) && normalizeBeats(it.beats) === b) {
      it.beats = null;
      it.atSec = roundSec2(currentStart);
      return 'fixed';
    }
    it.beats = b;
    delete it.atSec;
    return 'beats';
  }

  /** 고정 시간 카드의 미세 조절 (-0.1초 / +0.1초) — 0 아래로는 내려가지 않음 */
  function nudgeItemSec(it, delta) {
    if (!it || !isFixedItem(it)) return it;
    var d = Number(delta);
    if (!isFinite(d)) d = 0;
    it.atSec = roundSec2(Math.max(0, Number(it.atSec) + d));
    return it;
  }

  /**
   * 노래 시작 위치(트림 시작점) 보정
   *  - 0 이상 `곡 길이 - 2초` 이하로 맞춥니다. (마지막 2초는 남겨 둡니다)
   *  - 곡 길이를 모르거나 2초보다 짧으면 0.
   */
  function normalizeSongStart(v, dur) {
    var d = Number(dur);
    if (!(d > 0)) return 0;
    var max = Math.max(0, d - 2);
    var s = Number(v);
    if (!isFinite(s) || s < 0) s = 0;
    return Math.min(Math.round(s * 100) / 100, Math.round(max * 100) / 100);
  }

  /**
   * 타임라인 계산
   * @param {Object} o
   *   bpm, start(초), items[{cueId,beats,countIn} | {cueId,beats:null,atSec}], cueDur{cueId:초}, tail(여운 초), fade(페이드 초),
   *   audioDur(원곡 길이), songStart(원곡에서 잘라 낸 시작 위치·초)
   *   countCueId — 카드별 구령 음성 id (w_count / r_count). 없으면 countIn은 무시됩니다.
   *   ※ 모든 시각(start·item·total)은 **잘린 완성본 노래의 0:00 기준**입니다.
   *   ※ v19: beats가 없고 atSec이 있는 아이템은 그 절대 시각(초)에 고정합니다.
   *          결과 items는 시각 순서대로 정렬되며 srcIndex(원래 순서)를 남깁니다.
   * @returns {Object} {items, programEnd, anchor, fadeStart, fadeEnd, total, cueWindows, overrun,
   *                   countCueId, countDur, audioDur, songStart, songDur}
   */
  function computeTimeline(o) {
    o = o || {};
    var bpm = clamp(o.bpm || 120, 30, 300);
    var beatSec = 60 / bpm;
    var startAt = Math.max(0, Number(o.start) || 0);
    var cueDur = o.cueDur || {};
    var tail = Math.max(0, o.tail == null ? 3 : Number(o.tail) || 0);
    var fade = Math.max(0, o.fade == null ? 3 : Number(o.fade) || 0);
    var audioDur = Number(o.audioDur) > 0 ? Number(o.audioDur) : 0;
    var songStart = normalizeSongStart(o.songStart, audioDur);
    /* 잘라 낸 뒤 완성본에 남는 노래 길이 (audioDur - songStart) */
    var songDur = audioDur > 0 ? Math.max(0, audioDur - songStart) : 0;
    var items = Array.isArray(o.items) ? o.items : [];
    var countId = o.countCueId ? String(o.countCueId) : '';
    var countDur = countId && Number(cueDur[countId]) > 0 ? Number(cueDur[countId]) : 0;

    var t = startAt;
    var out = [];
    for (var i = 0; i < items.length; i++) {
      var it = items[i] || {};
      var dur = Number(cueDur[it.cueId]) > 0 ? Number(cueDur[it.cueId]) : 0;
      var rec;
      if (isFixedItem(it)) {
        /* v19: 박자 해제(고정 시간) — 내가 누른/고정한 시각(atSec)에 그대로 둡니다 */
        var at = roundSec2(it.atSec);
        rec = {
          cueId: it.cueId,
          beats: null,
          fixed: true,
          atSec: at,
          start: at,
          slot: 0,
          end: at,
          voiceEnd: at + dur,
          voiceDur: dur,
          srcIndex: i,
          vol: itemVol(it)
        };
      } else {
        var beats = normalizeBeats(it.beats);
        var slot = beats * beatSec;
        rec = {
          cueId: it.cueId,
          beats: beats,
          start: t,
          slot: slot,
          end: t + slot,
          voiceEnd: t + dur,
          voiceDur: dur,
          srcIndex: i,
          vol: itemVol(it)
        };
        t += slot;
      }
      /* 카드별 📣 구령 — 동작 이름이 끝난 뒤 0.12초 쉬고 이어서 '원! 투! 쓰리! 포!'
         (박자는 그대로 두고, 두 목소리가 이 카드 안에서 나갑니다) */
      if (it.countIn && countDur > 0 && it.cueId !== countId) {
        rec.countIn = true;
        rec.countAt = rec.start + dur + COUNT_GAP;
        rec.countDur = countDur;
        rec.countEnd = rec.countAt + countDur;
        rec.voiceEnd = Math.max(rec.voiceEnd, rec.countEnd);
        if (!rec.fixed && rec.voiceEnd > rec.start + rec.slot + 1e-6) rec.tight = true;   // 박자보다 길어 다음 동작과 겹침
      }
      /* 고정 시간 아이템 뒤의 상대 박자 아이템은 이 소리가 끝난 시점 이후에서 이어집니다 */
      if (rec.fixed && rec.voiceEnd > t) t = rec.voiceEnd;
      out.push(rec);
    }

    /* 고정 시간 아이템이 섞여도 타임라인·믹싱은 시각 순서대로 (같은 시각이면 원래 순서) */
    if (out.length > 1) {
      out.sort(function (a, b) {
        return (a.start - b.start) || (a.srcIndex - b.srcIndex);
      });
    }

    if (!out.length) {
      return {
        bpm: bpm, beatSec: beatSec, start: startAt, items: [],
        programEnd: startAt, anchor: startAt, fadeStart: startAt, fadeEnd: startAt,
        total: 0, natural: 0, cueWindows: [], overrun: false,
        audioDur: audioDur, songStart: songStart, songDur: songDur,
        countCueId: countId, countDur: countDur
      };
    }

    var last = out[out.length - 1];
    /* 효과음 모드에는 박자 칸보다 긴 소리(모음·BGM)가 들어올 수 있어
       어느 카드든 소리가 끝나는 시각까지 전체 길이에 반영합니다. */
    var maxVoiceEnd = last.voiceEnd;
    for (var ve = 0; ve < out.length; ve++) {
      if (out[ve].voiceEnd > maxVoiceEnd) maxVoiceEnd = out[ve].voiceEnd;
    }
    var programEnd = Math.max(last.end, maxVoiceEnd);
    /* 마지막 구령 목소리가 끝난 뒤 여운(tail) → 페이드 */
    var anchor = last ? Math.max(last.start + Math.min(last.slot, Math.max(last.voiceDur, 0.4)), last.voiceEnd, maxVoiceEnd) : startAt;
    var natural = anchor + tail + fade;
    /* 여운·페이드는 잘린 완성본에 남은 노래 길이를 넘지 않게 */
    var total = audioDur > 0 ? Math.min(natural, songDur) : natural;
    var fadeEnd = total;
    var fadeStart = Math.max(anchor, fadeEnd - fade);

    var windows = [];
    for (var j = 0; j < out.length; j++) {
      var oi = out[j];
      var vd = oi.voiceDur > 0 ? oi.voiceDur : Math.min(oi.slot, 1.6);
      /* 구령까지 붙은 카드는 두 목소리를 하나로 이어 덕킹합니다 */
      var span = Math.max(vd, oi.voiceEnd - oi.start);
      var s = oi.start;
      var e = oi.start + span + 0.06;
      if (e <= 0) continue;
      if (fadeEnd > 0 && s >= fadeEnd) continue;
      windows.push({ start: Math.max(0, s), end: Math.max(Math.max(0, s) + 0.12, Math.min(e, fadeEnd)) });
    }

    return {
      bpm: bpm,
      beatSec: beatSec,
      start: startAt,
      items: out,
      programEnd: programEnd,
      anchor: anchor,
      fadeStart: fadeStart,
      fadeEnd: fadeEnd,
      total: Math.max(0, total),
      natural: natural,
      cueWindows: windows,
      overrun: audioDur > 0 ? natural > songDur + 0.05 : false,
      audioDur: audioDur,
      songStart: songStart,
      songDur: songDur,
      countCueId: countId,
      countDur: countDur
    };
  }

  /* ============================================================
   * 3. 덕킹(자동 볼륨 조절) · 페이드
   * ============================================================ */

  function mergeWindows(windows, gap) {
    var list = (windows || [])
      .filter(function (w) { return w && isFinite(w.start) && isFinite(w.end) && w.end > w.start; })
      .map(function (w) { return { start: Math.max(0, w.start), end: Math.max(0, w.end) }; })
      .sort(function (a, b) { return a.start - b.start; });
    var g = gap == null ? 0 : Math.max(0, gap);
    var out = [];
    for (var i = 0; i < list.length; i++) {
      var w = list[i];
      var prev = out[out.length - 1];
      if (prev && w.start <= prev.end + g) prev.end = Math.max(prev.end, w.end);
      else out.push({ start: w.start, end: w.end });
    }
    return out;
  }

  /**
   * 음악 볼륨 엔벨로프 이벤트 만들기
   * 이벤트: {t, v, curve:'set'|'linear'}
   *  set    = 그 시각까지 이전 값을 유지하고 그 시각에 v로 바꿈
   *  linear = 직전 이벤트 값에서 v까지 선형 변화
   */
  function buildDuckEnvelope(windows, o) {
    o = o || {};
    var base = o.base == null ? 1 : Number(o.base);
    var duck = o.duck == null ? 0.28 : clamp(o.duck, 0, 1);
    var attack = Math.max(0.01, o.attack == null ? 0.15 : Number(o.attack));
    var release = Math.max(0.01, o.release == null ? 0.35 : Number(o.release));
    var total = Number(o.total) > 0 ? Number(o.total) : null;

    var list = mergeWindows(windows, release + 0.02);
    var events = [{ t: 0, v: base, curve: 'set' }];

    for (var i = 0; i < list.length; i++) {
      var w = list[i];
      if (total != null && w.start >= total) continue;
      var s = Math.max(0, w.start);
      var e = total != null ? Math.min(w.end, total) : w.end;
      if (e <= s) continue;
      var downAt = Math.max(0, s - attack);
      events.push({ t: downAt, v: base, curve: 'set' });
      events.push({ t: s, v: duck, curve: 'linear' });
      events.push({ t: e, v: duck, curve: 'set' });
      /* 곡이 끝나기 전에 볼륨을 다 올릴 수 없으면 올리지 않고 그대로 끝냅니다 */
      if (total == null || e + release <= total) {
        events.push({ t: e + release, v: base, curve: 'linear' });
      }
    }

    /* 시간 순 정리 + 같은 시각 중복 제거 */
    events.sort(function (a, b) { return a.t - b.t; });
    var clean = [];
    for (var k = 0; k < events.length; k++) {
      var ev = events[k];
      if (total != null && ev.t > total) continue;
      var last = clean[clean.length - 1];
      if (last && Math.abs(last.t - ev.t) < 1e-6) { clean[clean.length - 1] = ev; continue; }
      clean.push(ev);
    }
    return clean;
  }

  /** 엔벨로프의 특정 시각 볼륨 (구간 선형 보간) */
  function envelopeGainAt(events, t) {
    if (!events || !events.length) return 1;
    var base = events[0].v;
    var prev = { t: events[0].t, v: events[0].v };
    if (t <= prev.t) return prev.v;
    for (var i = 1; i < events.length; i++) {
      var e = events[i];
      if (t < e.t - 1e-9) {
        if (e.curve === 'linear' && e.t > prev.t) {
          var f = (t - prev.t) / (e.t - prev.t);
          return prev.v + (e.v - prev.v) * f;
        }
        return prev.v;
      }
      prev = { t: e.t, v: e.v };
    }
    return prev.v;
  }

  /** 페이드 아웃 구간의 목표 볼륨 (0~1) */
  function fadeGainAt(t, fadeStart, fadeEnd) {
    if (!(fadeEnd > fadeStart)) return t >= fadeEnd ? 0 : 1;
    if (t <= fadeStart) return 1;
    if (t >= fadeEnd) return 0;
    return 1 - (t - fadeStart) / (fadeEnd - fadeStart);
  }

  /* ============================================================
   * 4. BPM 감지 · 탭 템포
   * ============================================================ */

  function foldBpm(bpm, lo, hi) {
    lo = lo || 70; hi = hi || 180;
    var b = Number(bpm);
    if (!isFinite(b) || b <= 0) return 120;
    while (b < lo) b *= 2;
    while (b > hi) b /= 2;
    return b;
  }

  /**
   * 에너지 온셋 자기상관 + 콤 점수로 BPM 찾기
   * @param {Float32Array} mono 모노 PCM (-1~1)
   * @param {number} sampleRate
   * @returns {{bpm:number, confidence:number, raw:number}}
   */
  function detectBpm(mono, sampleRate) {
    var fallback = { bpm: 120, confidence: 0, raw: 120 };
    if (!mono || !mono.length || !sampleRate) return fallback;

    /* 11kHz로 줄이기 (평균 다운샘플) */
    var step = Math.max(1, Math.round(sampleRate / 11025));
    var n = Math.floor(mono.length / step);
    if (n < 2000) return fallback;
    var ds = new Float32Array(n);
    for (var i = 0; i < n; i++) {
      var s = 0;
      for (var k = 0; k < step; k++) s += mono[i * step + k];
      ds[i] = s / step;
    }
    var sr = sampleRate / step;
    var hop = 128, win = 512;
    var frames = Math.floor((n - win) / hop);
    if (frames < 30) return fallback;

    var energy = new Float32Array(frames);
    for (var f = 0; f < frames; f++) {
      var sum = 0, off = f * hop;
      for (var j = 0; j < win; j += 4) { var v = ds[off + j]; sum += v * v; }
      energy[f] = sum / (win / 4);
    }

    /* 로그 에너지 차분 = 온셋 강도 */
    var onset = new Float32Array(frames);
    for (var f2 = 1; f2 < frames; f2++) {
      var d = Math.log(1e-6 + energy[f2]) - Math.log(1e-6 + energy[f2 - 1]);
      onset[f2] = d > 0 ? d : 0;
    }

    /* 이동 평균 빼기 + 반파 정류 */
    var radius = 8, smooth = new Float32Array(frames), run = 0;
    var winLen = radius * 2 + 1;
    for (var f3 = 0; f3 < frames; f3++) {
      run += onset[f3];
      if (f3 - winLen >= 0) run -= onset[f3 - winLen];
      smooth[f3] = run / winLen;
    }
    for (var f4 = 0; f4 < frames; f4++) {
      var r = onset[f4] - smooth[f4];
      onset[f4] = r > 0 ? r : 0;
    }

    var fps = sr / hop;

    /* DC 성분을 덜어내고 반파 정류 (큰 소리 구간이 상관을 독차지하지 않게) */
    var mean = 0;
    for (var f5 = 0; f5 < frames; f5++) mean += onset[f5];
    mean /= frames;
    var maxOnset = 0;
    for (var f6 = 0; f6 < frames; f6++) {
      onset[f6] = Math.max(0, onset[f6] - mean * 0.6);
      if (onset[f6] > maxOnset) maxOnset = onset[f6];
    }
    if (maxOnset <= 1e-5) return fallback;

    /* 온셋 자기상관: 같은 박자가 되풀이되는 간격에서 가장 크게 나옵니다. */
    function autocorr(lag) {
      var i0 = Math.floor(lag), fr = lag - i0;
      if (i0 < 1) return 0;
      var num = 0, e1 = 0, e2 = 0;
      for (var i = 0; i + i0 + 1 < frames; i++) {
        var a = onset[i];
        var b = onset[i + i0] * (1 - fr) + onset[i + i0 + 1] * fr;
        num += a * b; e1 += a * a; e2 += b * b;
      }
      if (e1 <= 1e-9 || e2 <= 1e-9) return 0;
      return num / Math.sqrt(e1 * e2);
    }

    var lagMin = fps * 60 / 200;   // 200 BPM
    var lagMax = fps * 60 / 60;    // 60 BPM
    var bestLag = fps * 60 / 120, bestR = -1, bestBpm = 120;
    var rs = [];
    for (var lag = lagMin; lag <= lagMax; lag += 0.25) {
      var r = autocorr(lag);
      var cand = 60 * fps / lag;
      var prior = Math.exp(-0.5 * Math.pow(Math.log(cand / 120) / 0.85, 2));
      var sc = r * prior;
      rs.push(sc);
      if (sc > bestR) { bestR = sc; bestLag = lag; bestBpm = cand; }
    }
    if (bestR <= 0.02) return fallback;

    /* 포물선 보정으로 간격을 조금 더 정확히 */
    var r0 = autocorr(bestLag - 0.5), r1 = autocorr(bestLag), r2 = autocorr(bestLag + 0.5);
    var denom = (r0 - 2 * r1 + r2);
    var shift = denom !== 0 ? 0.5 * (r0 - r2) / denom : 0;
    shift = clamp(shift, -0.6, 0.6);
    var refined = 60 * fps / (bestLag + shift);

    var meanR = 0;
    for (var q = 0; q < rs.length; q++) meanR += rs[q];
    meanR /= rs.length;
    var confidence = clamp((bestR - meanR) * 2.4, 0, 1);

    var folded = foldBpm(refined, 70, 180);
    return {
      bpm: Math.round(folded * 2) / 2,
      confidence: confidence,
      raw: Math.round(refined * 2) / 2,
      r: Math.round(bestR * 1000) / 1000,
      meanR: Math.round(meanR * 1000) / 1000,
      fps: Math.round(fps * 10) / 10,
      frames: frames
    };
  }

  /** 탭한 시각들(초) → BPM */
  function bpmFromTaps(taps) {
    if (!taps || taps.length < 2) return 0;
    var recent = taps.slice(-9);
    var gaps = [];
    for (var i = 1; i < recent.length; i++) {
      var g = recent[i] - recent[i - 1];
      if (g >= 0.22 && g <= 2.2) gaps.push(g);
    }
    if (!gaps.length) return 0;
    /* 가운데 50% 평균으로 튀는 값 무시 */
    gaps.sort(function (a, b) { return a - b; });
    var lo = Math.floor(gaps.length * 0.25), hi = Math.ceil(gaps.length * 0.75);
    var sel = gaps.slice(lo, Math.max(lo + 1, hi));
    var sum = 0;
    for (var k = 0; k < sel.length; k++) sum += sel[k];
    var avg = sum / sel.length;
    if (!(avg > 0)) return 0;
    return Math.round(clamp(60 / avg, 40, 240) * 10) / 10;
  }

  /* ============================================================
   * 5. 시간 표기 · WAV
   * ============================================================ */

  function fmtTime(sec) {
    sec = Number(sec);
    if (!isFinite(sec) || sec < 0) sec = 0;
    /* 0.1초 단위로 먼저 반올림해 '0:010.0' 같은 표기를 막습니다 */
    var tenths = Math.round(sec * 10);
    var m = Math.floor(tenths / 600);
    var s = (tenths - m * 600) / 10;
    return m + ':' + (s < 10 ? '0' : '') + s.toFixed(1);
  }

  function fmtClock(sec) {
    sec = Number(sec);
    if (!isFinite(sec) || sec < 0) sec = 0;
    var total = Math.round(sec);
    var m = Math.floor(total / 60);
    var s = total % 60;
    return m + ':' + (s < 10 ? '0' : '') + s;
  }

  function fmtLong(sec) {
    sec = Number(sec);
    if (!isFinite(sec) || sec < 0) sec = 0;
    var total = Math.round(sec);
    var m = Math.floor(total / 60);
    var s = total % 60;
    if (!m) return s + '초';
    return m + '분' + (s ? ' ' + s + '초' : '');
  }

  function parseClock(text) {
    if (text == null) return 0;
    var str = String(text).trim().replace(/초|분|:/g, function (m) {
      return m === '분' ? ':' : m === '초' ? '' : ':';
    }).replace(/\s+/g, '');
    if (!str) return 0;
    if (str.indexOf(':') >= 0) {
      var parts = str.split(':');
      var m = parseFloat(parts[0]) || 0;
      var s = parseFloat(parts[1]) || 0;
      return Math.max(0, m * 60 + s);
    }
    return Math.max(0, parseFloat(str) || 0);
  }

  /** 파일 이름 정리: 금지 문자 제거, 확장자 하나만 남기기 */
  function sanitizeFilename(name, ext) {
    var base = String(name == null ? '' : name)
      .replace(/[\\/:*?"<>|]/g, ' ')
      .replace(/[\u0000-\u001f\u007f]/g, '')
      .replace(/\.(mp3|wav)$/i, '')
      .replace(/\s+/g, ' ')
      .replace(/^[.\s]+|[.\s]+$/g, '')
      .trim();
    if (!base) base = '뮤직픽_음원';
    if (base.length > 80) base = base.slice(0, 80).replace(/[.\s]+$/g, '');
    var e = String(ext || '').replace(/^\./, '').toLowerCase();
    return e ? base + '.' + e : base;
  }

  function defaultFilename(mode, date) {
    var m = MODES[mode];
    var base = '뮤직픽_' + (m ? (m.fileBase || m.name.replace(/\s+/g, '')) : '음원');
    var d = date instanceof Date ? date : new Date();
    var y = d.getFullYear();
    var mo = ('0' + (d.getMonth() + 1)).slice(-2);
    var da = ('0' + d.getDate()).slice(-2);
    return base + '_' + y + '-' + mo + '-' + da;
  }

  function fmtBytes(bytes) {
    var b = Number(bytes) || 0;
    if (b >= 1024 * 1024) return (b / 1024 / 1024).toFixed(1) + 'MB';
    return Math.max(0, Math.round(b / 1024)) + 'KB';
  }

  /** Float32 채널들 → 16bit PCM WAV ArrayBuffer */
  function encodeWav(channels, sampleRate) {
    if (!channels || !channels.length) throw new Error('채널이 없습니다');
    var numCh = channels.length;
    var len = channels[0].length;
    for (var c = 0; c < numCh; c++) len = Math.min(len, channels[c].length);
    var bytes = 44 + len * numCh * 2;
    var ab = new ArrayBuffer(bytes);
    var view = new DataView(ab);
    function str(off, s) { for (var i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); }
    str(0, 'RIFF');
    view.setUint32(4, bytes - 8, true);
    str(8, 'WAVE');
    str(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, numCh, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * numCh * 2, true);
    view.setUint16(32, numCh * 2, true);
    view.setUint16(34, 16, true);
    str(36, 'data');
    view.setUint32(40, len * numCh * 2, true);
    var off = 44;
    for (var i2 = 0; i2 < len; i2++) {
      for (var ch = 0; ch < numCh; ch++) {
        var v = channels[ch][i2];
        if (v > 1) v = 1; else if (v < -1) v = -1;
        view.setInt16(off, v < 0 ? v * 0x8000 : v * 0x7FFF, true);
        off += 2;
      }
    }
    return ab;
  }

  /* 오디오 버퍼의 일부 구간(fromSec~toSec) 피크 — 파형 확대(정밀 조절)용 */
  function peaksRange(buffer, fromSec, toSec, buckets) {
    var chs = buffer.numberOfChannels || 1;
    var sr = buffer.sampleRate || 44100;
    var len = buffer.length;
    var f = Number(fromSec), t = Number(toSec);
    if (!isFinite(f) || f < 0) f = 0;
    if (!isFinite(t) || t <= f) t = f + 1;
    var a = Math.max(0, Math.min(len, Math.round(f * sr)));
    var b = Math.max(a + 1, Math.min(len, Math.round(t * sr)));
    var n = Math.max(1, buckets | 0);
    var out = new Float32Array(n);
    var per = (b - a) / n;
    var data = [];
    for (var c = 0; c < chs; c++) data.push(buffer.getChannelData(c));
    for (var k = 0; k < n; k++) {
      var s0 = Math.floor(a + k * per);
      var s1 = Math.min(b, Math.floor(a + (k + 1) * per));
      if (s1 <= s0) s1 = Math.min(len, s0 + 1);
      var peak = 0;
      for (var i = s0; i < s1; i++) {
        for (var c2 = 0; c2 < chs; c2++) {
          var v = Math.abs(data[c2][i]);
          if (v > peak) peak = v;
        }
      }
      out[k] = peak;
    }
    return out;
  }

  /* 오디오 버퍼의 피크(파형 그리기용) */
  function peaks(buffer, buckets) {
    var chs = buffer.numberOfChannels || 1;
    var data = [];
    for (var c = 0; c < chs; c++) data.push(buffer.getChannelData(c));
    var len = buffer.length;
    var n = Math.max(1, buckets | 0);
    var out = new Float32Array(n);
    var per = len / n;
    for (var b = 0; b < n; b++) {
      var s0 = Math.floor(b * per), s1 = Math.min(len, Math.floor((b + 1) * per));
      var peak = 0;
      for (var i = s0; i < s1; i += 1) {
        var v = 0;
        for (var c2 = 0; c2 < chs; c2++) v = Math.max(v, Math.abs(data[c2][i]));
        if (v > peak) peak = v;
      }
      out[b] = peak;
    }
    return out;
  }

  return {
    MODES: MODES,
    getMode: getMode,
    cueById: cueById,
    cuesInGroup: cuesInGroup,
    uiCuesInGroup: uiCuesInGroup,
    tapPadCues: tapPadCues,
    SFX_VOL_MIN: SFX_VOL_MIN,
    SFX_VOL_MAX: SFX_VOL_MAX,
    SFX_VOL_DEFAULT: SFX_VOL_DEFAULT,
    clampSfxVol: clampSfxVol,
    sfxGain: sfxGain,
    itemVol: itemVol,
    sfxAdjustableCues: sfxAdjustableCues,
    pinnedCues: pinnedCues,
    countCueId: countCueId,
    defaultTimeline: defaultTimeline,
    BEATS_OPTIONS: BEATS_OPTIONS,
    COUNT_GAP: COUNT_GAP,
    clamp: clamp,
    normalizeSongStart: normalizeSongStart,
    normalizeBeats: normalizeBeats,
    beatsToSeconds: beatsToSeconds,
    secondsToBeats: secondsToBeats,
    isFixedItem: isFixedItem,
    roundSec2: roundSec2,
    fmtSec2: fmtSec2,
    toggleItemBeats: toggleItemBeats,
    nudgeItemSec: nudgeItemSec,
    computeTimeline: computeTimeline,
    mergeWindows: mergeWindows,
    buildDuckEnvelope: buildDuckEnvelope,
    envelopeGainAt: envelopeGainAt,
    fadeGainAt: fadeGainAt,
    foldBpm: foldBpm,
    detectBpm: detectBpm,
    bpmFromTaps: bpmFromTaps,
    fmtTime: fmtTime,
    fmtClock: fmtClock,
    fmtLong: fmtLong,
    parseClock: parseClock,
    sanitizeFilename: sanitizeFilename,
    defaultFilename: defaultFilename,
    fmtBytes: fmtBytes,
    encodeWav: encodeWav,
    peaks: peaks,
    peaksRange: peaksRange
  };
});
