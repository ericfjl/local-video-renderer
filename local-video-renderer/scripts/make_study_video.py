#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Wordlist highlight mode: a whole list on one screen, the spoken row lights up.

Unlike the spec-driven scene renderer, this mode is built for drill-style
learning material (vocabulary, characters, formulae, poem lines): the entire
list stays visible so learners can see where they are, while the current entry
is enlarged and highlighted at the top.

Input is a plain TSV; no spec.json, no cloud API, no credits.

    python make_study_video.py --input words.tsv --preset english --out out.mp4
    python make_study_video.py --input words.tsv --preset chinese --preview
"""
import argparse
import json
import math
import os
import random
import re
import subprocess
import sys

try:
    from PIL import Image, ImageDraw
    import av_utils as av
except ImportError as e:
    sys.exit(f'缺少依赖 {e}；请运行: pip install pillow numpy edge-tts')

W, H, FPS = 720, 1280, 24

# ---------------------------------------------------------------- presets
PRESETS = {
    'chinese': {
        'label_main': '语文', 'hint_name': '拼音 / 注音', 'meaning_name': '释义',
        'footer': '读到哪里，哪个字就放大发亮',
        'main_voice': 'zh-CN-XiaoxiaoNeural', 'main_lang': 'zh',
        'meaning_voice': 'zh-CN-XiaoxiaoNeural',
        'read_main': True, 'read_meaning': True,
    },
    'english': {
        'label_main': '英语', 'hint_name': '音标', 'meaning_name': '中文',
        'footer': '读到哪里，哪个单词就放大发亮',
        'main_voice': 'en-US-AriaNeural', 'main_lang': 'en',
        'meaning_voice': 'zh-CN-XiaoxiaoNeural',
        'read_main': True, 'read_meaning': True,
    },
    'math': {
        'label_main': '数学', 'hint_name': '读法', 'meaning_name': '结果',
        'footer': '读到哪里，哪条算式就放大发亮',
        'main_voice': 'zh-CN-XiaoxiaoNeural', 'main_lang': 'zh',
        'meaning_voice': 'zh-CN-XiaoxiaoNeural',
        'read_main': True, 'read_meaning': True,
    },
    'poem': {
        'label_main': '古诗文', 'hint_name': '作者 / 朝代', 'meaning_name': '译文',
        'footer': '读到哪里，哪句诗就放大发亮',
        'main_voice': 'zh-CN-YunxiNeural', 'main_lang': 'zh',
        'meaning_voice': 'zh-CN-XiaoxiaoNeural',
        'read_main': True, 'read_meaning': True,
    },
    'general': {
        'label_main': '知识点', 'hint_name': '标注', 'meaning_name': '说明',
        'footer': '读到哪里，哪条就放大发亮',
        'main_voice': 'zh-CN-XiaoxiaoNeural', 'main_lang': 'zh',
        'meaning_voice': 'zh-CN-XiaoxiaoNeural',
        'read_main': True, 'read_meaning': True,
    },
}

COLORS = {
    'bg1': [10, 14, 34], 'bg2': [30, 22, 58],
    'cyan': [150, 200, 255], 'purple': [190, 160, 245],
    'green': [150, 225, 195], 'gold': [255, 216, 150],
    'white': [242, 243, 252], 'muted': [130, 142, 175],
    'panel': [26, 34, 64],
}

FONT_CN, FONT_EN = av.default_fonts()
if not FONT_CN and not FONT_EN:
    sys.exit('未找到可用字体。Windows 请确认 C:/Windows/Fonts；Linux 请安装 fonts-noto-cjk。')


def font_for(text):
    return av.pick_font(text, FONT_CN, FONT_EN)


def paste_text(img, text, center, size, color_name, stroke=0):
    col = COLORS.get(color_name, color_name)
    av.paste_tile(img, text, center, size, tuple(col), font_for(text), stroke)


def fit_size(text, base, limit):
    return av.fit_size(text, font_for(text), base, limit)


# ---------------------------------------------------------------- wordlist
def load_cards(path):
    """TSV: main  hint  meaning  [speak_main]  [speak_meaning]

    Lines starting with # are comments/metadata. utf-8-sig handles BOM from
    Excel / Notepad. Optional columns let you override what TTS actually reads
    (e.g. keep /muːn/ on screen but say "moon").
    """
    cards = []
    with open(path, 'r', encoding='utf-8-sig') as f:
        for line in f:
            line = line.rstrip('\n').rstrip('\r')
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            cols = [c.strip() for c in line.split('\t')]
            if len(cols) < 2:
                continue
            main = cols[0]
            hint = cols[1] if len(cols) > 1 else ''
            meaning = cols[2] if len(cols) > 2 else ''
            cards.append({
                'main': main,
                'hint': hint,
                'meaning': meaning,
                'speak_main': cols[3] if len(cols) > 3 and cols[3] else main,
                'speak_meaning': cols[4] if len(cols) > 4 and cols[4] else meaning,
            })
    if not cards:
        sys.exit(f'词表为空或格式错误: {path}')
    return cards


def clean_speak(text):
    """Strip IPA, bracketed notes and answers so TTS does not read them aloud."""
    text = re.sub(r'\([^)]*\)', '', text)
    text = re.sub(r'[（(].*?[)）]', '', text)
    text = re.sub(r'\s*=\s*.*$', '', text)
    text = re.sub(r'[\[\]/]', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def build_cues(cards, preset, lead, per_card):
    cfg = PRESETS[preset]
    cues = []
    for i, card in enumerate(cards):
        base = lead + i * per_card
        if cfg['read_main']:
            cues.append({'at': round(base + 0.15, 3),
                         'text': clean_speak(card['speak_main']),
                         'voice': cfg['main_voice']})
        if cfg['read_meaning'] and card['speak_meaning']:
            offset = 0.15 + (per_card * 0.5
                             if cfg['main_lang'] == 'en' and cfg['read_main'] else 0.9)
            cues.append({'at': round(base + offset, 3),
                         'text': clean_speak(card['speak_meaning']) + '。',
                         'voice': cfg['meaning_voice']})
    return cues


# ---------------------------------------------------------------- frames
def make_bg():
    img = Image.new('RGB', (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        r = y / H
        c = tuple(int(COLORS['bg1'][i] * (1 - r) + COLORS['bg2'][i] * r)
                  for i in range(3))
        d.line([(0, y), (W, y)], fill=c)
    return img


def make_particles(seed=7, n=55):
    rng = random.Random(seed)
    return [(rng.uniform(0, W), rng.uniform(0, H),
             rng.uniform(0.4, 1.6), rng.uniform(0, 6.28)) for _ in range(n)]


def render_frame(ctx, t, cards, title, lead, per_card, footer):
    img = ctx['bg'].copy()
    d = ImageDraw.Draw(img, 'RGBA')
    for x, y, r, ph in ctx['particles']:
        a = int(28 + 24 * math.sin(t * 0.7 + ph))
        d.ellipse([x - r, y - r, x + r, y + r],
                  fill=(150, 190, 255, max(0, a)))

    n = len(cards)
    idx = int((t - lead) / per_card)
    cur = idx if 0 <= idx < n else (n - 1 if t >= lead else 0)

    paste_text(img, title, (W / 2, 56), 30, 'cyan')
    paste_text(img, f'正在读  {cur + 1} / {n}', (W / 2, 100), 22, 'muted')
    d = ImageDraw.Draw(img, 'RGBA')

    card = cards[cur]
    d.rounded_rectangle([60, 130, W - 60, 320], radius=24,
                        fill=(*COLORS['panel'], 215),
                        outline=(*COLORS['gold'], 255), width=3)
    paste_text(img, card['main'], (W / 2, 180),
               fit_size(card['main'], 82, W - 160), 'gold', stroke=1)
    if card['hint']:
        paste_text(img, card['hint'], (W / 2, 244),
                   fit_size(card['hint'], 34, W - 160), 'purple')
    if card['meaning']:
        paste_text(img, card['meaning'], (W / 2, 292),
                   fit_size(card['meaning'], 40, W - 160), 'white')

    # Whole list on one screen: adaptive columns, vertically centred when short.
    cols = max(2 if n >= 6 else 1, min(6, math.ceil(n / 20)))
    rows = math.ceil(n / cols)
    avail_h = 852.0                      # list region: y = 348 .. 1200
    row_h = min(34, avail_h / max(rows, 1))
    top = 348 + max(0, (avail_h - rows * row_h) / 2)
    col_w = (W - 120) / cols
    for i, c in enumerate(cards):
        col, row = divmod(i, rows)
        x = 60 + col * col_w + col_w / 2
        y = top + row * row_h + row_h / 2
        active = (i == cur)
        label = c['main']
        if len(label) > 10:
            label = label[:9] + '.'
        sz = 17 if active else 13
        if active:
            d.rounded_rectangle([x - col_w / 2 + 3, y - 11,
                                 x + col_w / 2 - 3, y + 11],
                                radius=7, fill=(*COLORS['panel'], 235),
                                outline=(*COLORS['gold'], 240), width=2)
        paste_text(img, label, (x, y), sz,
                   'gold' if active else 'muted')
    paste_text(img, footer, (W / 2, 1244), 20, 'muted')
    return img.convert('RGB')


def render_silent(ctx, cards, title, lead, per_card, footer, out):
    cmd = [av.ffmpeg_bin('ffmpeg'), '-y', '-f', 'rawvideo', '-vcodec', 'rawvideo',
           '-s', f'{W}x{H}', '-pix_fmt', 'rgb24', '-r', str(FPS), '-i', '-',
           '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23',
           '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    total = int(ctx['duration'] * FPS)
    try:
        for i in range(total):
            p.stdin.write(render_frame(ctx, i / FPS, cards, title,
                                       lead, per_card, footer).tobytes())
            if i % 2400 == 0:
                print(f'  渲染 {i}/{total} 帧', flush=True)
    finally:
        p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError('ffmpeg 画面渲染失败')
    print(f'无声视频完成: {out} ({os.path.getsize(out)} bytes)', flush=True)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description='整表高亮跟读视频生成器')
    ap.add_argument('--input', required=True, help='词表 TSV 文件')
    ap.add_argument('--preset', default='general', choices=PRESETS.keys(), help='科目预设')
    ap.add_argument('--title', default='', help='视频标题（默认自动生成）')
    ap.add_argument('--out', default='study_video.mp4', help='输出 MP4 路径')
    ap.add_argument('--per-card', type=float, default=3.0, help='每条停留秒数')
    ap.add_argument('--lead', type=float, default=1.0, help='开头留白秒数')
    ap.add_argument('--tail', type=float, default=1.0, help='结尾留白秒数')
    ap.add_argument('--rate', default='-8%', help='edge-tts 语速，如 -8% / +0%')
    ap.add_argument('--concurrency', type=int, default=4, help='并行 TTS 请求数')
    ap.add_argument('--retries', type=int, default=5, help='单条 TTS 失败重试次数')
    ap.add_argument('--no-bgm', action='store_true', help='关闭背景垫乐')
    ap.add_argument('--no-tts', action='store_true', help='跳过语音，仅生成画面（+可选垫乐）')
    ap.add_argument('--preview', action='store_true', help='只渲染 4 张预览帧，不出片')
    args = ap.parse_args()

    cards = load_cards(args.input)
    cfg = PRESETS[args.preset]
    title = args.title or f"{cfg['label_main']} · {len(cards)} 条"
    footer = cfg['footer']
    duration = args.lead + len(cards) * args.per_card + args.tail
    cues = build_cues(cards, args.preset, args.lead, args.per_card)
    print(f'词表 {len(cards)} 条，时长 {duration:.0f}s，语音 {len(cues)} 段，'
          f'预设 {args.preset}', flush=True)

    out_dir = os.path.dirname(os.path.abspath(args.out)) or '.'
    os.makedirs(out_dir, exist_ok=True)
    ctx = {'bg': make_bg(), 'particles': make_particles(), 'duration': duration}

    if args.preview:
        pdir = os.path.join(out_dir, '_preview')
        os.makedirs(pdir, exist_ok=True)
        marks = [args.lead + i * args.per_card + 0.5 for i in
                 [0, len(cards) // 3, 2 * len(cards) // 3, len(cards) - 1]]
        for t in marks:
            render_frame(ctx, t, cards, title, args.lead,
                         args.per_card, footer).save(
                os.path.join(pdir, f't{int(t):04d}.png'))
        print(f'预览帧已保存到 {pdir}', flush=True)
        return

    silent = os.path.join(out_dir, '_study_tmp', 'silent.mp4')
    os.makedirs(os.path.dirname(silent), exist_ok=True)
    render_silent(ctx, cards, title, args.lead, args.per_card, footer, silent)

    if args.no_tts:
        paths = [None] * len(cues)
        print('--no-tts: 跳过语音合成', flush=True)
    else:
        paths = av.synth_cues(cues, os.path.join(out_dir, '_study_tmp'),
                              concurrency=args.concurrency,
                              retries=args.retries, rate=args.rate)
        failed = sum(p is None for p in paths)
        print(f'语音合成完成，失败 {failed}/{len(cues)} 段', flush=True)

    wav = os.path.join(out_dir, '_study_tmp', 'mixed.wav')
    bgm = None if args.no_bgm else av.soft_bgm(duration)
    av.mix_timeline(cues, paths, duration, wav, bgm=bgm)
    av.mux(silent, wav, args.out, duration)

    report = {
        'mode': 'wordlist-highlight', 'title': title, 'preset': args.preset,
        'cards': len(cards), 'duration': round(duration, 2),
        'voice_segments': len(cues),
        'voice_failed': sum(p is None for p in paths),
        'output': os.path.abspath(args.out),
    }
    with open(os.path.join(out_dir, 'build_report.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print('完成报告:', json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
