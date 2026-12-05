# -*- coding: utf-8 -*-
"""Add edge-tts narration and synthesized BGM to a silent MP4, driven by spec.json."""
import argparse
import json
import os
import subprocess
import sys
import wave

import numpy as np

SR = 44100


def load_json(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def ffmpeg_bin(name):
    import shutil
    found = shutil.which(name)
    if found:
        return found
    for d in ['C:/Program Files/ffmpeg/bin', 'C:/ffmpeg/bin', '/usr/bin', '/opt/homebrew/bin']:
        p = os.path.join(d, name + ('.exe' if os.name == 'nt' else ''))
        if os.path.isfile(p):
            return p
    raise RuntimeError('未找到 ' + name + '，请安装 ffmpeg 或设置 PATH')


def probe_duration(path):
    r = subprocess.run([ffmpeg_bin('ffprobe'), '-v', 'error', '-show_entries', 'format=duration',
                        '-of', 'default=noprint_wrappers=1:nokey=1', path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def synth_narration(cues, voice, rate, tmp):
    try:
        import asyncio
        import edge_tts
    except ImportError:
        print('edge_tts 未安装，跳过旁白')
        return None
    paths = [None] * len(cues)

    async def _all():
        for i, cue in enumerate(cues):
            p = os.path.join(tmp, f'cue_{i:02d}.mp3')
            await edge_tts.Communicate(cue.get('text', ''), voice, rate=rate).save(p)
            paths[i] = p

    try:
        asyncio.run(_all())
        return paths
    except Exception as e:
        print('edge_tts 合成失败，跳过旁白:', repr(e))
        return None


def synth_bgm(duration, tmp, style='soft'):
    n = int(SR * duration)
    t = np.arange(n) / SR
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
            s0, s1 = int(st * SR), min(n, int((st + 4.2) * SR))
            if s1 <= s0:
                continue
            local_t = np.arange(s1 - s0) / SR
            env = np.zeros_like(local_t)
            for beat in np.arange(0, 4.0, 0.5):
                b0 = int(beat * SR)
                b1 = min(len(env), b0 + int(1.1 * SR))
                if b1 <= b0:
                    continue
                lt = np.arange(b1 - b0) / SR
                env[b0:b1] += np.minimum(1.0, lt / 0.012) * np.exp(-lt * 2.6)
            for fi, f in enumerate(freqs):
                w_ = (np.sin(2 * np.pi * f * local_t)
                      + 0.28 * np.sin(2 * np.pi * f * 2 * local_t)
                      + 0.10 * np.sin(2 * np.pi * f * 3 * local_t))
                sig[s0:s1] += w_ * env * (0.055 / (1 + fi * 0.35))
            sig[s0:s1] += np.sin(2 * np.pi * freqs[0] / 2 * local_t) * np.exp(-local_t * 0.55) * 0.045
    for st in np.arange(0, duration, 2.0):
        s0, s1 = int(st * SR), min(n, int((st + 0.22) * SR))
        if s1 <= s0:
            continue
        lt = np.arange(s1 - s0) / SR
        f = 110 * np.exp(-lt * 24) + 45
        sig[s0:s1] += np.sin(2 * np.pi * f * lt) * np.exp(-lt * 16) * 0.11
    rng = np.random.default_rng(7)
    for st in np.arange(0.5, duration, 1.0):
        s0, s1 = int(st * SR), min(n, int((st + 0.055) * SR))
        if s1 <= s0:
            continue
        lt = np.arange(s1 - s0) / SR
        noise = rng.standard_normal(len(lt))
        noise = noise - np.concatenate(([0], noise[:-1]))
        sig[s0:s1] += noise * np.exp(-lt * 70) * 0.018
    fade = min(int(1.2 * SR), n // 2)
    sig[:fade] *= np.linspace(0, 1, fade)
    sig[-fade:] *= np.linspace(1, 0, fade)
    pcm = (np.clip(sig, -1, 1) * 32767).astype('<i2')
    path = os.path.join(tmp, 'bgm.wav')
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path


def build_mix(video, out, spec, voices, tmp):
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
        for i, cue in enumerate(cues):
            start = float(cue.get('at', 0))
            v = voices[i]
            idx = 2 + i
            inputs += ['-i', v]
            next_start = float(cues[i + 1].get('at', duration)) if i + 1 < len(cues) else duration
            budget = next_start - start - 0.15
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
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-3000:])
        return False
    print('final video:', out, os.path.getsize(out), 'bytes')
    return True


def main():
    ap = argparse.ArgumentParser(description='Mix narration and BGM into a silent MP4')
    ap.add_argument('spec', help='path to spec.json')
    ap.add_argument('--video', required=True, help='silent MP4 from render_frames.py')
    ap.add_argument('--out', help='output MP4 path (default: spec meta.final_output)')
    ap.add_argument('--no-tts', action='store_true', help='skip edge-tts narration, BGM only')
    args = ap.parse_args()
    spec = load_json(args.spec)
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
        voices = synth_narration(cues, voice, rate, tmp)
    if voices is None and cues and not args.no_tts:
        print('警告：旁白不可用，成片将仅有 BGM')
    sys.exit(0 if build_mix(args.video, out, spec, voices, tmp) else 1)


if __name__ == '__main__':
    main()
