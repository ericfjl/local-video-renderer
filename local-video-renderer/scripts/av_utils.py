# -*- coding: utf-8 -*-
"""Shared audio / font helpers for local-video-renderer.

Both modes of this skill (spec-driven scenes and wordlist highlight) use this
module.  Most of it was distilled from a 231-entry wordlist video that exposed
several real-world failure modes of the original v1.1.0 scripts:

* edge-tts used to be awaited one cue at a time, with no retry.  A single 503
  killed the whole narration.  Now: bounded concurrency + exponential backoff.
* The voice cache was keyed by cue index, so re-running with a different list
  in the same directory could play the *previous* word's audio ("串音").
  Now: content-addressed by md5(voice|rate|text).
* The ffmpeg `filter_complex` mixer added one `-i` per cue.  At ~200 cues the
  Windows command line exceeds its 32k limit (CreateProcess error 206).
  Now: numpy timeline mixing into a single WAV, then one 2-input mux.
* `utf-8-sig` for anything a user might have saved from Excel / Notepad.
* Font lookup is recursive and works on Windows / macOS / Linux; CJK vs Latin
  glyphs are picked per string so mixed text never renders as tofu.

No hard dependency on edge-tts at import time: narration degrades gracefully.
"""
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import wave
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SR = 44100


# --------------------------------------------------------------------- io / env
def ffmpeg_bin(name):
    """Locate ffmpeg/ffprobe, including common Windows install paths."""
    found = shutil.which(name)
    if found:
        return found
    ext = '.exe' if os.name == 'nt' else ''
    candidates = ['C:/Program Files/ffmpeg/bin', 'C:/ffmpeg/bin',
                  '/usr/bin', '/usr/local/bin', '/opt/homebrew/bin']
    if sys.platform == 'win32':
        candidates.insert(0, os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'System32'))
    for d in candidates:
        p = os.path.join(d, name + ext)
        if os.path.isfile(p):
            return p
    raise RuntimeError('未找到 ' + name + '，请安装 ffmpeg 或将其加入 PATH')


def load_json(path):
    """utf-8-sig tolerates BOM written by Excel / Windows Notepad."""
    with open(path, 'r', encoding='utf-8-sig') as f:
        return json.load(f)


def probe_duration(path):
    r = subprocess.run([ffmpeg_bin('ffprobe'), '-v', 'error',
                        '-show_entries', 'format=duration',
                        '-of', 'default=noprint_wrappers=1:nokey=1', path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except (ValueError, AttributeError):
        return 0.0


# --------------------------------------------------------------------- fonts
def font_dirs():
    if sys.platform == 'win32':
        return [os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts'),
                os.path.expanduser('~/AppData/Local/Microsoft/Windows/Fonts')]
    if sys.platform == 'darwin':
        return ['/System/Library/Fonts', '/Library/Fonts',
                os.path.expanduser('~/Library/Fonts')]
    return ['/usr/share/fonts/truetype', '/usr/share/fonts/opentype',
            '/usr/share/fonts', '/usr/local/share/fonts',
            os.path.expanduser('~/.fonts')]


_FONT_CACHE = {}


def find_font(names):
    """Recursive lookup (fonts often live in subdirectories), first match wins.

    Accepts list or tuple; results are memoized so a per-frame renderer never
    walks the font tree twice.
    """
    key = tuple(names)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    result = None
    for d in font_dirs():
        if not os.path.isdir(d):
            continue
        for root, _dirs, files in os.walk(d):
            lower = {f.lower(): f for f in files}
            for name in key:
                hit = lower.get(name.lower())
                if hit:
                    result = os.path.join(root, hit)
                    break
            if result:
                break
        if result:
            break
    _FONT_CACHE[key] = result
    return result


def default_fonts():
    """Return (cjk, latin) font paths, or (None, None)."""
    cn = find_font(('msyh.ttc', 'msyhbd.ttc', 'simhei.ttf', 'simsun.ttc',
                    'PingFang.ttc', 'NotoSansCJK-Regular.ttc',
                    'SourceHanSansSC-Regular.otf', 'wqy-zenhei.ttc'))
    en = find_font(('arialbd.ttf', 'arial.ttf', 'DejaVuSans-Bold.ttf',
                    'DejaVuSans.ttf', 'LiberationSans-Bold.ttf'))
    return cn, en


def has_cjk(text):
    return any('\u4e00' <= ch <= '\u9fff' for ch in text)


def pick_font(text, cn=None, en=None):
    if cn is None or en is None:
        _cn, _en = default_fonts()
        cn = cn if cn is not None else _cn
        en = en if en is not None else _en
    return (cn or en) if has_cjk(text) else (en or cn)


def fit_size(text, font_path, base, limit, min_size=18, step=2):
    """Shrink a font size until the string fits `limit` pixels wide."""
    size = int(base)
    while size > min_size:
        try:
            f = ImageFont.truetype(font_path, size)
            if f.getlength(text) <= limit:
                return size
        except OSError:
            break
        size -= step
    return max(min_size, size)


@lru_cache(maxsize=2048)
def text_tile(text, size, rgb, font_path, stroke=0):
    """Render text once and cache the RGBA tile (big win for per-frame loops)."""
    font = ImageFont.truetype(font_path, size)
    probe = ImageDraw.Draw(Image.new('RGB', (1, 1)))
    box = probe.textbbox((0, 0), text, font=font, stroke_width=stroke)
    w = max(1, box[2] - box[0] + 8)
    h = max(1, box[3] - box[1] + 8)
    img = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((4 - box[0], 4 - box[1]), text, font=font,
                             fill=(*rgb, 255), stroke_width=stroke,
                             stroke_fill=(0, 0, 0, 255) if stroke else None)
    return img


def paste_tile(img, text, center, size, rgb, font_path, stroke=0):
    tile = text_tile(text, size, tuple(rgb), font_path, stroke)
    img.paste(tile, (int(center[0] - tile.width / 2),
                     int(center[1] - tile.height / 2)), tile)


# --------------------------------------------------------------------- narration
def cue_cache_key(cue, rate='-8%'):
    """Content-addressed: same text+voice+rate always maps to the same file."""
    raw = f"{cue.get('voice', '')}|{rate}|{cue.get('text', '')}".encode('utf-8')
    return hashlib.md5(raw).hexdigest()[:16]


async def _synth_all(cues, tmp, concurrency, retries, rate, quiet):
    try:
        import edge_tts
    except ImportError:
        print('edge_tts 未安装，跳过旁白')
        return [None] * len(cues)

    sem = asyncio.Semaphore(max(1, concurrency))
    paths = [os.path.join(tmp, f'cue_{cue_cache_key(c, rate)}.mp3') for c in cues]

    async def one(i, cue, path):
        if os.path.isfile(path) and os.path.getsize(path) > 800:
            return path
        last = 'unknown'
        for attempt in range(max(1, retries)):
            try:
                async with sem:
                    await edge_tts.Communicate(cue.get('text', ''),
                                               cue['voice'], rate=rate).save(path)
                if os.path.isfile(path) and os.path.getsize(path) > 800:
                    return path
                last = 'empty/corrupt output'
            except Exception as e:                       # 503 / timeout / reset
                last = f'{type(e).__name__}: {e}'
                try:
                    if os.path.isfile(path):
                        os.remove(path)                  # never cache a partial mp3
                except OSError:
                    pass
            await asyncio.sleep(min(4.0, 0.5 * (2 ** attempt)))
        if not quiet:
            print(f'  语音 {i} 合成失败（已重试 {retries} 次）: {last}', flush=True)
        return None

    return await asyncio.gather(*[one(i, c, p)
                                  for i, (c, p) in enumerate(zip(cues, paths))])


def synth_cues(cues, tmp, concurrency=4, retries=5, rate='-8%', quiet=False):
    """Synthesize narration. Returns a list of mp3 paths (None = that cue failed).

    Partial failure is tolerated: the remaining cues still land in the mix.
    """
    if not cues:
        return []
    os.makedirs(tmp, exist_ok=True)
    return list(asyncio.run(_synth_all(cues, tmp, concurrency, retries, rate, quiet)))


# --------------------------------------------------------------------- mixing
def decode_audio(path, sr=SR):
    """Decode any ffmpeg-readable audio to a mono float64 numpy array."""
    if not path or not os.path.isfile(path):
        return np.zeros(0, dtype=np.float64)
    cmd = [ffmpeg_bin('ffmpeg'), '-v', 'error', '-i', path,
           '-f', 'f32le', '-acodec', 'pcm_f32le', '-ac', '1', '-ar', str(sr), '-']
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not r.stdout:
        return np.zeros(0, dtype=np.float64)
    return np.frombuffer(r.stdout, dtype='<f4').astype(np.float64)


def soft_bgm(duration, sr=SR):
    """Very quiet royalty-free pad; no external asset, no network."""
    t = np.arange(int(duration * sr)) / sr
    w = (np.sin(2 * np.pi * 220 * t)
         + np.sin(2 * np.pi * 277.18 * t) * 0.6
         + np.sin(2 * np.pi * 329.63 * t) * 0.4)
    env = 0.5 + 0.5 * np.sin(2 * np.pi * 0.08 * t)
    return w * env * 0.012


def write_wav(signal, out_wav, sr=SR):
    pcm = (np.clip(signal, -1, 1) * 32767).astype('<i2')
    with wave.open(out_wav, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def mix_timeline(cues, paths, duration, out_wav, bgm=None,
                 sr=SR, gain=1.05, quiet=False):
    """Mix narration onto a single numpy timeline, then write one WAV.

    Replaces the old `ffmpeg -i cue1 -i cue2 ... amix=inputs=N` approach:
    the number of ffmpeg inputs is now always 2, regardless of cue count.
    Each clip is time-compressed (not pitch-shifted) to fit the gap before the
    next cue, so dense wordlists never overlap into an unintelligible blur.
    """
    n = max(1, int(duration * sr))
    track = np.zeros(n, dtype=np.float64)
    for i, cue in enumerate(cues):
        p = paths[i] if i < len(paths) else None
        audio = decode_audio(p, sr)
        if audio.size == 0:
            continue
        start = max(0.0, float(cue.get('at', 0)))
        nxt = float(cues[i + 1].get('at', duration)) if i + 1 < len(cues) else duration
        budget = max(0.2, nxt - start - 0.1)
        actual = len(audio) / sr
        if actual > budget:
            target = max(1, int(budget * sr))
            audio = np.interp(np.linspace(0, len(audio) - 1, target),
                              np.arange(len(audio)), audio)
        s0 = int(start * sr)
        s1 = min(n, s0 + len(audio))
        if s1 > s0:
            track[s0:s1] += audio[:s1 - s0]
        if not quiet and i % 100 == 0:
            print(f'  混音 {i}/{len(cues)}', flush=True)
    if bgm is not None:
        b = np.asarray(bgm, dtype=np.float64)
        m = min(n, len(b))
        track[:m] += b[:m]
    mixed = np.tanh(track * gain) * 0.95
    write_wav(mixed, out_wav, sr)
    if not quiet:
        print(f'音轨完成: {out_wav}', flush=True)
    return out_wav


def mux(silent, wav, out, duration):
    """Attach the mixed WAV to the silent MP4 (video stream is copied)."""
    cmd = [ffmpeg_bin('ffmpeg'), '-y', '-i', silent, '-i', wav,
           '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
           '-c:a', 'aac', '-b:a', '160k', '-t', str(duration),
           '-movflags', '+faststart', out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-2000:])
        raise RuntimeError('音视频合成失败')
    print(f'成片: {out} ({os.path.getsize(out)} bytes)', flush=True)
    return out
