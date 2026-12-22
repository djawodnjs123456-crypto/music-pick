#!/usr/bin/env python3
"""🎵 뮤직픽 구령 음성(audio/*.wav) 만들기

그가 고른 1번 목소리: ko-KR-SunHiNeural, rate=+5%, pitch=+0Hz.
edge-tts로 문장을 만들고 ffmpeg로
  1) 앞뒤 무음을 0ms까지 잘라 '말이 바로 시작'하게 하고
  2) 배경음악 위에서도 또렷하도록 다듬고(highpass·EQ·압축)
  3) 피크를 -0.5dBFS로 정확히 올립니다.
저장: 22050Hz · 모노 · 16bit WAV (가볍고 OfflineAudioContext에서 빠르게 디코딩)

    python3 tests/make-audio.py            # 전체 생성
    python3 tests/make-audio.py --check    # 파일/길이만 확인
"""
import asyncio
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'audio')

try:
    import edge_tts
except Exception:  # --check 는 edge_tts 없이도 동작
    edge_tts = None

try:
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG = shutil.which('ffmpeg') or 'ffmpeg'

VOICE = 'ko-KR-SunHiNeural'
RATE = '+5%'
PITCH = '+0Hz'
SR = 22050

# (파일 이름, 읽을 문장)
CLIPS = [
    ('start_warmup', '음악 몸풀기를 시작하겠습니다'),
    ('warm_01', '손목 발목 돌려주기'),
    ('warm_02', '깍지 끼고 아래로 숙여주기'),
    ('warm_03', '어깨 돌려주기'),
    ('warm_04', '목 돌려주기'),
    ('warm_05', '허리 돌려주기'),
    ('warm_06', '반대로'),
    ('warm_07', '무릎 굽혔다 펴주기'),
    ('warm_08', '골반 눌러주기'),
    ('warm_09', '모두 앉아주세요'),
    ('warm_10', '손목 발목 털어주기'),
    ('warm_11', '앞으로 숙여주기'),
    ('warm_12', '발바닥 붙혀 털어주기'),
    ('warm_13', '발바닥 잡고 무릎 펴주기'),
    ('warm_14', '다리 벌려주기'),
    ('warm_15', '왼쪽으로 숙여주기'),
    ('warm_16', '왼쪽 앞뒤로 벌려주기'),
    ('start_rope', '음악 줄넘기를 시작하겠습니다'),
    ('start_step', '스텝 트레이닝을 시작하겠습니다'),
    ('start_gyeorugi', '음악 겨루기스텝을 시작하겠습니다'),

    ('rope_01', '모아뛰기'),
    ('rope_02', '앞뒤이동뛰기'),
    ('rope_03', '좌우이동뛰기'),
    ('rope_04', '트위스트뛰기'),
    ('rope_05', '앞뒤벌려모아뛰기'),
    ('rope_06', '좌우벌려모아뛰기'),
    ('rope_07', '좌우벌려교차뛰기'),
    ('rope_08', '번갈아뛰기'),
    ('rope_09', '엇걸어풀어뛰기'),
    ('rope_10', '번갈아 두박자뛰기'),
    ('rope_11', '앞흔들어뛰기'),
    ('rope_12', '뒤들어모아뛰기'),
    ('rope_13', '옆흔들어뛰기'),
    ('rope_14', '가위바위보뛰기'),
    ('rope_15', '느린 스윙'),
    ('rope_16', '빠른 스윙'),
    ('rope_17', '되돌리기'),
    ('rope_18', '되돌려뛰기'),
    ('rope_19', '이중 뛰기'),
    ('rope_20', '더블 스윙'),
    ('rope_21', '씨오'),
    ('rope_22', '씨씨'),
    ('rope_23', '에스오'),
    ('rope_24', '에스씨'),
    ('rope_25', '디씨'),
    ('rope_26', '일점오중 에스오'),
    ('rope_27', '일점오중 에스씨'),
    ('rope_28', '토드'),
    ('rope_29', '삼중 뛰기'),
    ('rope_30', '토드 스윙'),
    ('rope_31', '이비'),
    ('rope_32', '에이에스'),
    ('rope_33', '씨엘'),
    ('rope_34', '토드 이중 뛰기'),
    ('rope_35', '메간'),
    ('rope_36', '오오씨'),
    ('rope_37', '오씨오'),
    ('rope_38', '씨씨오'),
    ('rope_39', '씨오씨'),
    ('rope_40', '에스씨씨'),
    ('rope_41', '에스씨오'),
    ('rope_42', '인벌스 토드'),
    ('rope_43', '엘리펀트 토드'),
    ('end', '수고하셨습니다!'),
]

# 📣 구령 카운트인 — 수업에서 바로 외치듯 조금 더 빠르고 밝게(rate/pitch 따로)
PUNCHY_CLIPS = [
    ('count_1234', '원, 투, 쓰리, 포!', '+8%', '+4Hz'),
]

# 전체 목록: (파일 이름, 읽을 문장, rate, pitch)
ALL_CLIPS = [(n, t, RATE, PITCH) for n, t in CLIPS] + PUNCHY_CLIPS

LEAD = 'silenceremove=start_periods=1:start_duration=0:start_threshold=-50dB:detection=peak'
TRIM = LEAD + ',areverse,' + LEAD + ',areverse'
MASTER = (
    'highpass=f=85,'
    'equalizer=f=250:t=q:w=1.0:g=-1.2,'
    'equalizer=f=2600:t=q:w=1.4:g=3.0,'
    'acompressor=threshold=-18dB:ratio=2.6:attack=5:release=120:makeup=4dB'
)
PEAK_DBFS = -0.5


def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        sys.stderr.write(p.stderr.decode('utf-8', 'replace')[-1500:])
        raise SystemExit('실패: ' + ' '.join(cmd))
    return p


def peak_normalize(path, target_dbfs=PEAK_DBFS):
    with wave.open(path, 'rb') as w:
        params = w.getparams()
        raw = w.readframes(w.getnframes())
    if params.nchannels != 1 or params.sampwidth != 2:
        raise SystemExit('16bit 모노 wav가 아닙니다: ' + path)
    n = len(raw) // 2
    if not n:
        return 0
    samples = struct.unpack('<%dh' % n, raw)
    peak = max(max(samples), -min(samples))
    if peak <= 0:
        return 0
    target = int(32768 * (10 ** (target_dbfs / 20.0)))
    gain = target / float(peak)
    lim = 32767
    out = struct.pack('<%dh' % n, *[max(-lim, min(lim, int(s * gain + (0.5 if s >= 0 else -0.5)))) for s in samples])
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(params.framerate)
        w.writeframes(out)
    return target


def wav_info(path):
    with wave.open(path, 'rb') as w:
        n = w.getnframes()
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        raw = w.readframes(min(n, 2048))
    first = struct.unpack('<%dh' % (len(raw) // 2), raw)
    onset = next((i for i, s in enumerate(first) if abs(s) > 300), None)
    return {'sec': round(n / float(sr), 3), 'sr': sr, 'ch': ch, 'sw': sw,
            'onset_ms': None if onset is None else round(onset / sr * 1000, 1),
            'bytes': os.path.getsize(path)}


async def synth_all(jobs):
    if edge_tts is None:
        raise SystemExit('edge_tts가 필요합니다: pip install edge-tts')
    sem = asyncio.Semaphore(3)

    async def one(name, text, rate, pitch):
        raw = os.path.join(OUT, '.raw-%s.mp3' % name)
        for attempt in range(4):
            try:
                async with sem:
                    await edge_tts.Communicate(text, voice=VOICE, rate=rate, pitch=pitch).save(raw)
                return
            except Exception as e:
                if attempt == 3:
                    raise
                await asyncio.sleep(1.5 * (attempt + 1))

    await asyncio.gather(*(one(n, t, r, p) for n, t, r, p in jobs))


def main():
    os.makedirs(OUT, exist_ok=True)
    check = '--check' in sys.argv

    if check:
        bad = []
        for name, _t, _r, _p in ALL_CLIPS:
            p = os.path.join(OUT, name + '.wav')
            if not os.path.exists(p):
                bad.append(name + ' (없음)')
                continue
            info = wav_info(p)
            if info['sr'] != SR or info['ch'] != 1 or info['sw'] != 2:
                bad.append('%s (형식 %s)' % (name, info))
        print('검사: %d개 / 문제 %d개' % (len(ALL_CLIPS), len(bad)))
        for b in bad:
            print('  ✗', b)
        raise SystemExit(1 if bad else 0)

    todo = [(n, t, r, p) for n, t, r, p in ALL_CLIPS if not os.path.exists(os.path.join(OUT, n + '.wav'))
            or '--force' in sys.argv]
    print('생성 %d개 (전체 %d개)' % (len(todo), len(ALL_CLIPS)))
    if todo:
        asyncio.run(synth_all(todo))

    for name, text, _rate, _pitch in todo:
        raw = os.path.join(OUT, '.raw-%s.mp3' % name)
        dst = os.path.join(OUT, name + '.wav')
        run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-i', raw,
             '-af', TRIM + ',' + MASTER + ',asetpts=N/SR/TB',
             '-ac', '1', '-ar', str(SR), '-c:a', 'pcm_s16le', dst])
        os.remove(raw)
        peak = peak_normalize(dst)
        i = wav_info(dst)
        print('  %-13s %-26s %5.2fs  %.1fdB  onset %sms' % (
            name, text, i['sec'], 20 * math.log10(max(1, peak) / 32768.0), i['onset_ms']))

    total = 0
    rows = []
    for name, text, _rate, _pitch in ALL_CLIPS:
        p = os.path.join(OUT, name + '.wav')
        if not os.path.exists(p):
            continue
        i = wav_info(p)
        total += i['bytes']
        rows.append((name, text, i))
    avg = sum(r[2]['sec'] for r in rows) / len(rows)
    print('\n총 %d개 · %.1fKB · 평균 %.2fs · 최대 %.2fs' % (
        len(rows), total / 1024.0, avg, max(r[2]['sec'] for r in rows)))
    with open(os.path.join(HERE, 'audio-manifest.json'), 'w', encoding='utf-8') as f:
        json.dump({r[0]: {'text': r[1], 'sec': r[2]['sec'], 'onset_ms': r[2]['onset_ms']} for r in rows},
                  f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
