/* 🎵 뮤직픽 서비스 워커 — 오프라인/설치용 캐시
 * 파일을 고치면 CACHE 버전을 올려 주세요. (예: musicpick-v2)
 * 구령 음성(audio/*.wav)까지 모두 미리 받아 두어 비행기 모드에서도 수업이 됩니다.
 * 음악품새·스텝트레이닝 효과음(audio/poomsae_*.mp3, audio/step_*.mp3)은 가볍지만
 * 필요한 것만 누를 때 받도록 BG_AUDIO에 넣지 않고 일반 fetch 런타임 캐시로 받습니다.
 * (v24: 새로 추가한 audio/step_15.mp3 · audio/step_16.mp3는 프리캐시에도 함께 받습니다.)
 * (v25: 직접 찍기 패드 맨 윗줄에 공통 구령 2개 추가 — 새 음원 없이 기존 count_1234.wav · start_gyeorugi.wav를 씁니다.)
 */
const CACHE = 'musicpick-v25';
const ASSETS = [
  './',
  './index.html',
  './install.html',
  './manifest.json',
  './icon.svg',
  './icon-192.png',
  './icon-512.png',
  './js/core.js?v=25',
  './js/app.js?v=25',
  './js/vendor/lame.min.js?v=25'
];
const BG_AUDIO = [
  './audio/count_1234.wav',
  './audio/end.wav',
  './audio/rope_01.wav',
  './audio/rope_02.wav',
  './audio/rope_03.wav',
  './audio/rope_04.wav',
  './audio/rope_05.wav',
  './audio/rope_06.wav',
  './audio/rope_07.wav',
  './audio/rope_08.wav',
  './audio/rope_09.wav',
  './audio/rope_10.wav',
  './audio/rope_11.wav',
  './audio/rope_12.wav',
  './audio/rope_13.wav',
  './audio/rope_14.wav',
  './audio/rope_15.wav',
  './audio/rope_16.wav',
  './audio/rope_17.wav',
  './audio/rope_18.wav',
  './audio/rope_19.wav',
  './audio/rope_20.wav',
  './audio/rope_21.wav',
  './audio/rope_22.wav',
  './audio/rope_23.wav',
  './audio/rope_24.wav',
  './audio/rope_25.wav',
  './audio/rope_26.wav',
  './audio/rope_27.wav',
  './audio/rope_28.wav',
  './audio/rope_29.wav',
  './audio/rope_30.wav',
  './audio/rope_31.wav',
  './audio/rope_32.wav',
  './audio/rope_33.wav',
  './audio/rope_34.wav',
  './audio/rope_35.wav',
  './audio/rope_36.wav',
  './audio/rope_37.wav',
  './audio/rope_38.wav',
  './audio/rope_39.wav',
  './audio/rope_40.wav',
  './audio/rope_41.wav',
  './audio/rope_42.wav',
  './audio/rope_43.wav',
  './audio/start_rope.wav',
  './audio/start_step.wav',
  './audio/start_gyeorugi.wav',
  './audio/step_15.mp3',
  './audio/step_16.mp3',
  './audio/start_warmup.wav',
  './audio/warm_01.wav',
  './audio/warm_02.wav',
  './audio/warm_03.wav',
  './audio/warm_04.wav',
  './audio/warm_05.wav',
  './audio/warm_06.wav',
  './audio/warm_07.wav',
  './audio/warm_08.wav',
  './audio/warm_09.wav',
  './audio/warm_10.wav',
  './audio/warm_11.wav',
  './audio/warm_12.wav',
  './audio/warm_13.wav',
  './audio/warm_14.wav',
  './audio/warm_15.wav',
  './audio/warm_16.wav',
];

self.addEventListener('install', function (e) {
  e.waitUntil(
    caches.open(CACHE)
      .then(function (c) {
        setTimeout(function () {
          BG_AUDIO.forEach(function (u) { c.add(u).catch(function () {}); });
        }, 500);
        return c.addAll(ASSETS);
      })
      .catch(function () {})
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (e) {
  e.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('fetch', function (e) {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;

  /* 문서는 네트워크 우선(새 버전 반영), 실패하면 캐시 */
  if (req.mode === 'navigate' || /\.html?$/.test(url.pathname)) {
    e.respondWith(
      fetch(req).then(function (res) {
        const copy = res.clone();
        caches.open(CACHE).then(function (c) { c.put(req, copy); }).catch(function () {});
        return res;
      }).catch(function () {
        return caches.match(req).then(function (r) { return r || caches.match('./index.html'); });
      })
    );
    return;
  }

  /* 정적 파일은 캐시 우선 */
  e.respondWith(
    caches.match(req).then(function (hit) {
      if (hit) return hit;
      return fetch(req).then(function (res) {
        const copy = res.clone();
        caches.open(CACHE).then(function (c) { c.put(req, copy); }).catch(function () {});
        return res;
      });
    })
  );
});
