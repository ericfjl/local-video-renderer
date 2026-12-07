# -*- coding: utf-8 -*-
"""Add edge-tts narration and synthesized BGM to a silent MP4, driven by spec.json.

v1.2.0: narration synthesis is concurrent + retried + content-addressed, and
the default mixer uses a numpy timeline instead of one ffmpeg `-i` per cue.
Pass --engine ffmpeg to use the original filter_complex path (kept for
compatibility and for A/B comparison).
"""
import argparse
import os
import sys

import numpy as np

import av_utils as av

SR = av.SR


def load_json(path):
    return av.load_json(path)


def ffmpeg_bin(name):
    return av.ffmpeg_bin(name)


def probe_duration(path):
    return av.probe_duration(path)


def synth_narration(cues, voice, rate, tmp, concurrency=4, retries=5):
    """Return a list of mp3 paths; failed cues are None (partial failure is OK)."""
    if not cues:
        return []
    full = [{'text': c.get('text', ''),
             'voice': c.get('voice') or voice,
             'at': c.get('at', 0)} for c in cues]
    return av.synth_cues(full, tmp, concurrency=concurrency,
                         retries=retries, rate=rate)


def synth_bgm_array(duration, style='soft', sr=SR):
    """The original v1.1.0 chord pad, returned as a float array (unchanged sound)."""
    n = int(sr * duration)
    t = np.arange(n) / sr
    chords = [
        [261.63, 329.63, 392.00, 493.88],
        [220.00, 261.63, 329.63, 392.00],
        [174.61, 220.00, 261.63, 329.63],
        [196.00, 246.94, 293.66, 392.00],
    ]
    sig = np.zeros(n, dtype=np.float64)
    for ci, freqs in enumerate(chords):
        for rep in range(4):
            st = ci * 4.0 + rep * 16.0
            if st >= duration:
                continue
            s0, s1 = int(st * sr), min(n, int((st + 4.2) * sr))
            if s1 <= s0:
                continue
            local_t = np.arange(s1 - s0) / sr
            env = np.zeros_like(local_t)
            for beat in np.arange(0, 4.0, 0.5):
                b0 = int(beat * sr)
                b1 = min(len(env), b0 + int(1.1 * sr))
                if b1 <= b0:
                    continue
                lt = np.arange(b1 - b0) / sr
                env[b0:b1] += np.minimum(1.0, lt / 0.012) * np.exp(-lt * 2.6)
            for fi, f in enumerate(freqs):
                w_ = (np.sin(2 * np.pi * f * local_t)
                      + 0.28 * np.sin(2 * np.pi * f * 2 * local_t)
                      + 0.10 * np.sin(2 * np.pi * f * 3 * local_t))
                sig[s0:s1] += w_ * env * (0.055 / (1 + fi * 0.35))
            sig[s0:s1] += (np.sin(2 * np.pi * freqs[0] / 2 * local_t)
                           * np.exp(-local_t * 0.55) * 0.045)
    for st in np.arange(0, duration, 2.0):
        s0, s1 = int(st * sr), min(n, int((st + 0.22) * sr))
        if s1 <= s0:
            continue
        lt = np.arange(s1 - s0) / sr
        f = 110 * np.exp(-lt * 24) + 45
        sig[s0:s1] += np.sin(2 * np.pi * f * lt) * np.exp(-lt * 16) * 0.11
    rng = np.random.default_rng(7)
    for st in np.arange(0.5, duration, 1.0):
        s0, s1 = int(st * sr), min(n, int((st + 0.055) * sr))
        if s1 <= s0:
            continue
        lt = np.arange(s1 - s0) / sr
        noise = rng.standard_normal(len(lt))
        noise = noise - np.concatenate(([0], noise[:-1]))
        sig[s0:s1] += noise * np.exp(-lt * 70) * 0.018
    fade = min(int(1.2 * sr), n // 2)
    if fade > 0:
        sig[:fade] *= np.linspace(0, 1, fade)
        sig[-fade:] *= np.linspace(1, 0, fade)
    return sig


def synth_bgm(duration, tmp, style='soft'):
    """Backward-compatible: write the pad to bgm.wav (used by --engine ffmpeg)."""
    os.makedirs(tmp, exist_ok=True)
    path = os.path.join(tmp, 'bgm.wav')
    av.write_wav(synth_bgm_array(duration, style), path)
    return path


def build_mix_ffmpeg(video, out, spec, voices, tmp):
    """Original filter_complex mixer. Works well for <100 cues."""
    meta = spec.get('meta', {})
    duration = float(meta.get('duration', 60))
    bgm_cfg = spec.get('bgm', {})
    cues = spec.get('narration', [])
    volume = float(bgm_cfg.get('volume', 0.14))
    bgm = synth_bgm(duration, tmp, bgm_cfg.get('style', 'soft'))
    inputs = ['-i', video, '-i', bgm]
    filters = [f'[1:a]volume={volume:.4f},aformat=channel_layouts=stereo[bgm]']
    labels = ['[bgm]']
    if voices:
        # Skip failed cues instead of handing ffmpeg a None input.
        pairs = [(c, v) for c, v in zip(cues, voices) if v]
        for i, (cue, v) in enumerate(pairs):
            start = float(cue.get('at', 0))
            idx = 2 + i
            inputs += ['-i', v]
            nxt = float(pairs[i + 1][0].get('at', duration)) if i + 1 < len(pairs) else duration
            budget = nxt - start - 0.15
            actual = probe_duration(v)
            tempo = max(0.88, min(1.15, actual / budget)) if budget > 0 else 1.0
            delay_ms = int(start * 1000)
            filters.append(f'[{idx}:a]atempo={tempo:.4f},aformat=channel_layouts=stereo,'
                           f'adelay={delay_ms}|{delay_ms}[v{i}]')
            labels.append(f'[v{i}]')
    mix = ''.join(labels) + f'amix=inputs={len(labels)}:duration=longest:normalize=0,alimiter=limit=0.95[a]'
    fc = ';'.join(filters + [mix])
    cmd = [ffmpeg_bin('ffmpeg'), '-y'] + inputs + [
        '-filter_complex', fc, '-map', '0:v', '-map', '[a]',
        '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k',
        '-t', str(duration), '-movflags', '+faststart', out,
    ]
    r = subprocess_run(cmd)
    if r.returncode != 0:
        print(r.stderr[-3000:])
        return False
    print('final video:', out, os.path.getsize(out), 'bytes')
    return True


def build_mix_timeline(video, out, spec, voices, tmp):
    """numpy timeline mixer: constant 2 ffmpeg inputs, any number of cues."""
    meta = spec.get('meta', {})
    duration = float(meta.get('duration', 60))
    bgm_cfg = spec.get('bgm', {})
    cues = spec.get('narration', [])
    volume = float(bgm_cfg.get('volume', 0.14))
    bgm = synth_bgm_array(duration, bgm_cfg.get('style', 'soft')) * volume
    wav = os.path.join(tmp, 'timeline_mixed.wav')
    paths = voices if voices else [None] * len(cues)
    av.mix_timeline(cues, paths, duration, wav, bgm=bgm)
    try:
        av.mux(video, wav, out, duration)
    except RuntimeError:
        return False
    return True


def subprocess_run(cmd):
    import subprocess
    return subprocess.run(cmd, capture_output=True, text=True)


def build_mix(video, out, spec, voices, tmp, engine='timeline'):
    if engine == 'ffmpeg':
        return build_mix_ffmpeg(video, out, spec, voices, tmp)
    return build_mix_timeline(video, out, spec, voices, tmp)


def main():
    ap = argparse.ArgumentParser(description='Mix narration and BGM into a silent MP4')
    ap.add_argument('spec', help='path to spec.json')
    ap.add_argument('--video', required=True, help='silent MP4 from render_frames.py')
    ap.add_argument('--out', help='output MP4 path (default: spec meta.final_output)')
    ap.add_argument('--no-tts', action='store_true', help='skip edge-tts narration, BGM only')
    ap.add_argument('--no-bgm', action='store_true', help='disable background music')
    ap.add_argument('--engine', choices=['timeline', 'ffmpeg'], default='timeline',
                    help='timeline=numpy mix (default, scales to 200+ cues); '
                         'ffmpeg=original filter_complex mixer')
    ap.add_argument('--concurrency', type=int, default=4, help='parallel edge-tts requests')
    ap.add_argument('--retries', type=int, default=5, help='retry attempts per cue')
    args = ap.parse_args()
    spec = load_json(args.spec)
    if args.no_bgm:
        spec.setdefault('bgm', {})['volume'] = 0.0
    meta = spec.get('meta', {})
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.spec)),
                                   meta.get('final_output', 'final.mp4'))
    tmp = os.path.join(os.path.dirname(os.path.abspath(out)), '_audio')
    os.makedirs(tmp, exist_ok=True)
    cues = spec.get('narration', [])
    voices = None
    if args.no_tts:
        print('--no-tts: 仅生成 BGM')
    elif cues:
        voice = spec.get('voice', {}).get('name', 'zh-CN-XiaoxiaoNeural')
        rate = spec.get('voice', {}).get('rate', '+8%')
        voices = synth_narration(cues, voice, rate, tmp,
                                 concurrency=args.concurrency, retries=args.retries)
        failed = sum(v is None for v in voices)
        print(f'语音合成完成: {len(cues) - failed}/{len(cues)} 段可用')
        if failed == len(cues):
            voices = None
    if voices is None and cues and not args.no_tts:
        print('警告：旁白不可用，成片将仅有 BGM')
    ok = build_mix(args.video, out, spec, voices, tmp, engine=args.engine)
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
