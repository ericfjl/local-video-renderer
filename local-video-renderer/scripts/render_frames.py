# -*- coding: utf-8 -*-
"""Data-driven frame renderer: spec.json -> silent MP4 via ffmpeg rawvideo pipe."""
import argparse
import json
import math
import os
import random
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont, features as pil_features

import av_utils as av

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(os.path.dirname(HERE), 'assets')
DEFAULT_THEME = os.path.join(ASSETS, 'theme_default.json')

# v1.2.0: recursive, three-platform font lookup (see av_utils.font_dirs)
FONT_SEARCH_DIRS = av.font_dirs()


def load_json(path):
    """utf-8-sig tolerates BOM written by Excel / Windows Notepad."""
    return av.load_json(path)


def deep_merge(base, override):
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def find_font_file(names):
    """Backward-compatible wrapper around the shared recursive font finder."""
    return av.find_font(names)


def build_context(spec):
    meta = spec.get('meta', {})
    theme = deep_merge(load_json(DEFAULT_THEME), spec.get('theme', {}))
    W = int(meta.get('width', 720))
    H = int(meta.get('height', 1280))
    FPS = int(meta.get('fps', 24))
    DURATION = float(meta.get('duration', 60))
    colors = {}
    for k, v in theme.get('colors', {}).items():
        colors[k] = tuple(int(x) for x in v) if isinstance(v, (list, tuple)) else v
    ctx = {
        'spec': spec, 'theme': theme, 'colors': colors,
        'W': W, 'H': H, 'FPS': FPS, 'DURATION': DURATION,
        '_fonts': {}, '_texts': {}, '_font_files': {}, '_char_images': {}, 'spec_dir': '',
    }
    for key, names in theme.get('fonts', {}).items():
        ctx['_font_files'][key] = find_font_file(names)
    yy, xx = np.mgrid[0:H, 0:W]
    tt = yy / H
    top = np.array(colors.get('bg1', (8, 14, 32)), dtype=float)
    bottom = np.array(colors.get('bg2', (22, 16, 52)), dtype=float)
    base = top[None, None, :] * (1 - tt[..., None]) + bottom[None, None, :] * tt[..., None]
    cx, cy = W / 2, H * 0.34
    r = np.sqrt(((xx - cx) / W) ** 2 + ((yy - cy) / H) ** 2)
    glow = np.clip(1 - r * 1.6, 0, 1)[..., None] * np.array(theme.get('glow', [14, 28, 52]), dtype=float)
    base = np.clip(base + glow, 0, 255).astype('uint8')
    ctx['bg'] = Image.fromarray(base, 'RGB').convert('RGBA')
    rng = random.Random(42)
    n = int(theme.get('particles', 70))
    ctx['particles'] = [
        {'x': rng.uniform(0, W), 'y': rng.uniform(0, H),
         's': rng.uniform(0.25, 1.1), 'r': rng.uniform(1.2, 3.2),
         'p': rng.uniform(0, 6.28)} for _ in range(n)
    ]
    return ctx


def font(ctx, key, size):
    ck = (key, size)
    if ck in ctx['_fonts']:
        return ctx['_fonts'][ck]
    path = ctx['_font_files'].get(key)
    if not path:
        f = ImageFont.load_default(size=size)
    elif key == 'emoji':
        if pil_features.check('raqm'):
            f = ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)
        else:
            f = ImageFont.truetype(path, size)
    else:
        f = ImageFont.truetype(path, size)
    ctx['_fonts'][ck] = f
    return f


def color(ctx, name, alpha=255):
    c = ctx['colors'].get(name, (232, 238, 249))
    if isinstance(c, str):
        c = ctx['colors'].get(c, (232, 238, 249))
    return (int(c[0]), int(c[1]), int(c[2]), int(alpha))


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def seg(t, s, e):
    return clamp((t - s) / max(0.0001, e - s))


def ease(t):
    return 1 - (1 - clamp(t)) ** 3


def text_image(ctx, text, fkey, size, col, stroke=0, sf=None, emoji=False):
    f = font(ctx, fkey, size)
    key = (text, fkey, size, col, stroke, sf, emoji)
    if key in ctx['_texts']:
        return ctx['_texts'][key]
    bbox = f.getbbox(text) if emoji else f.getbbox(text, stroke_width=stroke)
    w = max(1, bbox[2] - bbox[0] + 28)
    h = max(1, bbox[3] - bbox[1] + 28)
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pos = (14 - bbox[0], 14 - bbox[1])
    if emoji:
        d.text(pos, text, font=f, embedded_color=True)
    else:
        d.text(pos, text, font=f, fill=col, stroke_width=stroke, stroke_fill=sf)
    ctx['_texts'][key] = im
    return im


def paste_text(ctx, img, text, xy, fkey, size, col, alpha=1.0, scale=1.0,
               anchor='mm', stroke=0, sf=None, emoji=False, max_width=None):
    """Draw text. Optional `max_width` auto-shrinks the font to avoid overflow.

    v1.2.0 addition; omitted by default so existing spec.json files render
    byte-identically to v1.1.0.
    """
    if alpha <= 0.005:
        return
    if max_width and not emoji:
        path = ctx['_font_files'].get(fkey)
        if path:
            size = av.fit_size(text, path, size, float(max_width))
    im = text_image(ctx, text, fkey, size, col, stroke, sf, emoji)
    if scale != 1.0:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))),
                       Image.Resampling.LANCZOS)
    x, y = xy
    if anchor == 'mm':
        left, top = x - im.width / 2, y - im.height / 2
    elif anchor == 'lm':
        left, top = x, y - im.height / 2
    elif anchor == 'rm':
        left, top = x - im.width, y - im.height / 2
    elif anchor == 'mt':
        left, top = x - im.width / 2, y
    else:
        left, top = x, y
    if alpha < 0.999:
        im = im.copy()
        im.putalpha(im.getchannel('A').point(lambda p: int(p * alpha)))
    img.paste(im, (int(left), int(top)), im)


def card(ctx, img, box, fill_name='panel', border_name='border', width=2, radius=18, alpha=230):
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box, radius=radius, fill=color(ctx, fill_name, alpha),
                        outline=color(ctx, border_name), width=width)


def flash(ctx, img, t, start=0.0, dur=0.5):
    p = seg(t, start, start + dur)
    if p < 1:
        a = int(150 * (1 - ease(p)))
        if a > 0:
            img.paste(Image.new('RGBA', (ctx['W'], ctx['H']), (255, 255, 255, a)))


def draw_particles(ctx, img, t):
    d = ImageDraw.Draw(img)
    W, H = ctx['W'], ctx['H']
    c = ctx['colors'].get('cyan', (56, 189, 248))
    for p in ctx['particles']:
        y = (p['y'] - t * p['s'] * 34) % (H + 40)
        x = p['x'] + math.sin(t * 0.8 + p['p']) * 12
        a = 0.18 + 0.22 * (0.5 + 0.5 * math.sin(t * 1.6 + p['p']))
        d.ellipse([x - p['r'], y - p['r'], x + p['r'], y + p['r']],
                  fill=(int(c[0] * a), int(c[1] * a), int(c[2] * a), 255))


def draw_progress(ctx, img, t):
    d = ImageDraw.Draw(img)
    W = ctx['W']
    prog = int(clamp(t / max(0.001, ctx['DURATION'])) * W)
    d.rectangle([0, 0, prog, 5], fill=color(ctx, 'cyan'))
    d.rectangle([prog, 0, W, 5], fill=(30, 42, 70, 255))


def scene_intro(ctx, img, sc, lt, dur):
    W = ctx['W']
    S = dur / 6.0
    d = ImageDraw.Draw(img)
    a = seg(lt, 0.2 * S, 0.9 * S)
    card(ctx, img, [W / 2 - 150, 150, W / 2 + 150, 208], 'panel', 'cyan', radius=29, alpha=220)
    paste_text(ctx, img, sc.get('label', ''), (W / 2, 179), 'cn', 28, color(ctx, 'cyan'), alpha=a)
    p = seg(lt, 0.6 * S, 1.5 * S)
    paste_text(ctx, img, sc.get('headline', ''), (W / 2, 340), 'cn_bold', 76,
               color(ctx, 'white'), alpha=p, scale=0.7 + 0.3 * ease(p), stroke=2, sf=(0, 0, 0, 255))
    p2 = seg(lt, 1.6 * S, 2.5 * S)
    if p2 > 0:
        paste_text(ctx, img, sc.get('question', ''), (W / 2, 470), 'cn', 46, color(ctx, 'muted'), alpha=p2)
        if sc.get('question_emoji'):
            paste_text(ctx, img, sc['question_emoji'], (W / 2 + 250, 470), 'emoji', 56,
                       color(ctx, 'white'), alpha=p2, emoji=True)
        if p2 > 0.7:
            k = seg(p2, 0.7, 1.0)
            d.line([W / 2 - 215, 470, W / 2 - 215 + 430 * k, 470], fill=color(ctx, 'red'), width=5)
    p3 = seg(lt, 2.8 * S, 4.0 * S)
    if p3 > 0:
        paste_text(ctx, img, sc.get('solution', ''), (W / 2, 640), 'cn_bold', 58,
                   color(ctx, 'cyan'), alpha=p3, scale=0.75 + 0.25 * ease(p3), stroke=2, sf=(0, 0, 0, 255))
        if sc.get('solution_emoji'):
            paste_text(ctx, img, sc['solution_emoji'], (W / 2 + 270, 630), 'emoji', 54,
                       color(ctx, 'white'), alpha=p3, emoji=True)
    p4 = seg(lt, 4.1 * S, 5.0 * S)
    if p4 > 0 and sc.get('highlight'):
        card(ctx, img, [W / 2 - 290, 760, W / 2 + 290, 860], 'panel', 'gold', radius=24, alpha=220)
        paste_text(ctx, img, sc['highlight'], (W / 2, 810), 'cn_bold', 40, color(ctx, 'gold'), alpha=p4)
    emojis = sc.get('emojis', [])
    for i, em in enumerate(emojis[:3]):
        pp = seg(lt, (4.6 + i * 0.28) * S, (5.4 + i * 0.28) * S)
        paste_text(ctx, img, em, (W / 2 - 170 + i * 170, 990), 'emoji', 92,
                   color(ctx, 'white'), alpha=pp, scale=0.4 + 0.6 * ease(pp), emoji=True)
    p6 = seg(lt, 5.0 * S, 6.0 * S)
    paste_text(ctx, img, sc.get('footer', ''), (W / 2, 1120), 'cn', 28, color(ctx, 'muted'), alpha=p6)


def scene_root_card(ctx, img, sc, lt, dur):
    W = ctx['W']
    S = dur / 16.0
    flash(ctx, img, lt, 0, 0.45 * S)
    accent = sc.get('accent', 'cyan')
    p = seg(lt, 0.4 * S, 1.4 * S)
    paste_text(ctx, img, sc.get('emoji', ''), (W / 2, 210), 'emoji', 110,
               color(ctx, 'white'), alpha=p, scale=0.5 + 0.5 * ease(p), emoji=True)
    p2 = seg(lt, 0.9 * S, 2.0 * S)
    paste_text(ctx, img, sc.get('root', ''), (W / 2, 370), 'en_bold', 104, color(ctx, accent),
               alpha=p2, scale=0.7 + 0.3 * ease(p2), stroke=2, sf=(0, 0, 0, 255))
    card(ctx, img, [W / 2 - 210, 450, W / 2 + 210, 512], 'panel', accent, radius=31, alpha=220)
    paste_text(ctx, img, sc.get('origin', ''), (W / 2, 481), 'cn', 30, color(ctx, 'white'), alpha=p2)
    ys = [640, 850, 1060]
    for i, item in enumerate(sc.get('formulas', [])[:3]):
        st = (2.4 + i * 3.2) * S
        pp = seg(lt, st, st + 0.9 * S)
        if pp <= 0:
            continue
        y = ys[i] + (1 - ease(pp)) * 50
        a = pp
        card(ctx, img, [80, y - 78, W - 80, y + 92], 'panel', 'border', radius=22, alpha=235)
        paste_text(ctx, img, item.get('prefix', ''), (145, y - 18), 'en_bold', 40, color(ctx, 'purple'), alpha=a)
        paste_text(ctx, img, '+', (215, y - 18), 'en_bold', 30, color(ctx, 'muted'), alpha=a)
        paste_text(ctx, img, item.get('root', ''), (330, y - 18), 'en_bold', 46, color(ctx, accent), alpha=a)
        paste_text(ctx, img, '→', (470, y - 18), 'cn', 38, color(ctx, 'gold'), alpha=a)
        paste_text(ctx, img, item.get('word', ''), (600, y - 18), 'en_bold', 40, color(ctx, 'gold'), alpha=a)
        paste_text(ctx, img, item.get('meaning', ''), (W / 2, y + 50), 'cn', 30, color(ctx, 'white'), alpha=a)
    p3 = seg(lt, 12.6 * S, 13.8 * S)
    if p3 > 0:
        paste_text(ctx, img, sc.get('tagline', ''), (W / 2, 1210), 'cn_bold', 34, color(ctx, 'green'), alpha=p3)


def scene_outro(ctx, img, sc, lt, dur):
    W = ctx['W']
    S = dur / 6.0
    flash(ctx, img, lt, 0, 0.4 * S)
    p = seg(lt, 0.3 * S, 1.3 * S)
    paste_text(ctx, img, sc.get('title', ''), (W / 2, 330), 'cn_bold', 56, color(ctx, 'cyan'),
               alpha=p, scale=0.75 + 0.25 * ease(p), stroke=2, sf=(0, 0, 0, 255))
    p2 = seg(lt, 1.2 * S, 2.2 * S)
    paste_text(ctx, img, sc.get('subtitle', ''), (W / 2, 440), 'cn', 38, color(ctx, 'white'), alpha=p2)
    p3 = seg(lt, 2.0 * S, 3.0 * S)
    if p3 > 0 and sc.get('badge'):
        card(ctx, img, [W / 2 - 300, 560, W / 2 + 300, 690], 'panel', 'gold', radius=28, alpha=230)
        paste_text(ctx, img, sc['badge'], (W / 2, 625), 'cn_bold', 38, color(ctx, 'gold'), alpha=p3)
    p4 = seg(lt, 3.2 * S, 4.2 * S)
    if sc.get('emoji'):
        paste_text(ctx, img, sc['emoji'], (W / 2, 830), 'emoji', 110,
                   color(ctx, 'white'), alpha=p4, scale=0.6 + 0.4 * ease(p4), emoji=True)
    p5 = seg(lt, 4.0 * S, 5.0 * S)
    paste_text(ctx, img, sc.get('cta', ''), (W / 2, 980), 'cn_bold', 36, color(ctx, 'green'),
               alpha=p5, stroke=2, sf=(0, 0, 0, 255))
    p6 = seg(lt, 4.6 * S, 5.6 * S)
    paste_text(ctx, img, sc.get('footnote', ''), (W / 2, 1140), 'cn', 24, color(ctx, 'muted'), alpha=p6)


def scene_text(ctx, img, sc, lt, dur):
    W = ctx['W']
    if sc.get('title'):
        p = seg(lt, 0.3, 1.2)
        paste_text(ctx, img, sc['title'], (W / 2, sc.get('title_y', 300)), 'cn_bold',
                   int(sc.get('title_size', 62)), color(ctx, 'cyan'),
                   alpha=p, scale=0.8 + 0.2 * ease(p), stroke=2, sf=(0, 0, 0, 255),
                   max_width=sc.get('title_max_width'))
    for i, line in enumerate(sc.get('lines', [])):
        at = float(line.get('at', 0.8 + i * 2.5))
        pp = seg(lt, at, at + 0.8)
        if pp <= 0:
            continue
        y = float(line.get('y', 500 + i * 160))
        txt = line.get('text', '')
        if line.get('box'):
            card(ctx, img, [80, y - 70, W - 80, y + 70], 'panel', line.get('border', 'border'), radius=22)
        if line.get('emoji'):
            paste_text(ctx, img, line['emoji'], (140, y), 'emoji', 72,
                       color(ctx, 'white'), alpha=pp, scale=0.6 + 0.4 * ease(pp), emoji=True)
        paste_text(ctx, img, txt, (W / 2 + (60 if line.get('emoji') else 0), y),
                   line.get('font', 'cn'), int(line.get('size', 44)),
                   color(ctx, line.get('color', 'white')),
                   alpha=pp, scale=0.85 + 0.15 * ease(pp), stroke=1, sf=(0, 0, 0, 255),
                   max_width=line.get('max_width'))


def _mix(a, b, r):
    return tuple(int(a[i] * (1 - r) + b[i] * r) for i in range(3))


def silhouette_base(ctx, kind):
    """Draw a 300x480 cut-paper style character silhouette on transparent RGBA."""
    im = Image.new('RGBA', (300, 480), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    gold = color(ctx, 'gold')
    red = color(ctx, 'red')
    robe = _mix(color(ctx, 'panel')[:3], gold[:3], 0.42)
    dark = _mix(color(ctx, 'panel')[:3], (0, 0, 0), 0.35)
    outline = (*gold[:3], 225)
    halo = (*gold[:3], 44)

    if kind == 'ancient':
        d.ellipse([35, 20, 265, 250], fill=halo)
        d.polygon([(120, 190), (180, 190), (240, 250), (268, 470), (32, 470), (60, 250)],
                  fill=(*robe, 240), outline=outline, width=3)
        d.line([(150, 222), (150, 462)], fill=(*gold[:3], 150), width=3)
        d.polygon([(65, 250), (120, 195), (108, 330), (40, 350)],
                  fill=(*robe, 240), outline=outline, width=3)
        d.polygon([(235, 250), (180, 195), (192, 330), (260, 350)],
                  fill=(*robe, 240), outline=outline, width=3)
        d.ellipse([122, 85, 178, 155], fill=(*robe, 245), outline=outline, width=3)
        d.rounded_rectangle([108, 50, 192, 92], radius=8, fill=(*dark, 245), outline=outline, width=3)
        d.rectangle([132, 32, 168, 56], fill=(*dark, 245), outline=outline, width=3)
        for i in range(5):
            x = 130 + i * 10
            d.rounded_rectangle([x, 275, x + 7, 375], radius=3, fill=(*gold[:3], 215))
    elif kind == 'modern':
        d.ellipse([35, 20, 265, 250], fill=halo)
        d.polygon([(112, 195), (188, 195), (225, 235), (248, 470), (52, 470), (75, 235)],
                  fill=(*robe, 240), outline=outline, width=3)
        d.polygon([(75, 235), (112, 195), (100, 330), (55, 345)],
                  fill=(*robe, 240), outline=outline, width=3)
        d.polygon([(225, 235), (188, 195), (205, 330), (250, 345)],
                  fill=(*robe, 240), outline=outline, width=3)
        d.ellipse([124, 90, 176, 152], fill=(*robe, 245), outline=outline, width=3)
        d.pieslice([118, 72, 182, 138], 180, 360, fill=(*dark, 250))
        d.rounded_rectangle([196, 268, 224, 330], radius=6, fill=(*gold[:3], 235))
        d.rounded_rectangle([201, 275, 219, 320], radius=3, fill=(56, 189, 248, 220))
    elif kind == 'zaojun':
        d.ellipse([15, 10, 285, 280], fill=(*gold[:3], 56))
        d.ellipse([35, 30, 265, 260], fill=(*gold[:3], 28), outline=(*gold[:3], 120), width=2)
        d.polygon([(115, 195), (185, 195), (255, 260), (285, 470), (15, 470), (45, 260)],
                  fill=(*red[:3], 225), outline=outline, width=3)
        d.line([(150, 222), (150, 465)], fill=(*gold[:3], 190), width=4)
        d.polygon([(45, 260), (115, 195), (100, 350), (25, 370)],
                  fill=(*red[:3], 225), outline=outline, width=3)
        d.polygon([(255, 260), (185, 195), (200, 350), (275, 370)],
                  fill=(*red[:3], 225), outline=outline, width=3)
        d.ellipse([120, 95, 180, 160], fill=(*robe, 245), outline=outline, width=3)
        d.rounded_rectangle([105, 55, 195, 100], radius=8, fill=(*red[:3], 240), outline=outline, width=3)
        d.rounded_rectangle([62, 66, 108, 82], radius=6, fill=(*red[:3], 240), outline=outline, width=2)
        d.rounded_rectangle([192, 66, 238, 82], radius=6, fill=(*red[:3], 240), outline=outline, width=2)
        d.polygon([(133, 148), (167, 148), (162, 255), (150, 275), (138, 255)],
                  fill=(245, 240, 225, 235), outline=(*gold[:3], 160), width=2)
        d.rounded_rectangle([180, 285, 245, 365], radius=6, fill=(*gold[:3], 200), outline=outline, width=3)
        d.line([(190, 305), (235, 305)], fill=(*dark, 220), width=3)
        d.line([(190, 325), (235, 325)], fill=(*dark, 220), width=3)
    else:
        d.ellipse([60, 80, 240, 400], fill=(*robe, 200), outline=outline, width=3)
    return im


def character_image(ctx, cfg):
    if cfg.get('path'):
        key = ('path', cfg['path'])
    else:
        key = ('kind', cfg.get('kind', 'ancient'))
    if key in ctx['_char_images']:
        return ctx['_char_images'][key]
    if cfg.get('path'):
        p = cfg['path']
        if not os.path.isabs(p):
            p = os.path.join(ctx.get('spec_dir') or '.', p)
        im = Image.open(p).convert('RGBA')
        if im.getchannel('A').getextrema() == (255, 255):
            corners = [im.getpixel((0, 0)), im.getpixel((im.width - 1, 0)),
                       im.getpixel((0, im.height - 1)), im.getpixel((im.width - 1, im.height - 1))]
            bg = tuple(sum(c[i] for c in corners) // 4 for i in range(3))
            px = im.load()
            for yy in range(im.height):
                for xx in range(im.width):
                    r, g, b, a = px[xx, yy]
                    if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) < 60:
                        px[xx, yy] = (r, g, b, 0)
    else:
        im = silhouette_base(ctx, cfg.get('kind', 'ancient'))
    ctx['_char_images'][key] = im
    return im


def draw_characters(ctx, img, sc, lt):
    refs = sc.get('characters') or []
    if not refs:
        return
    defs = ctx['spec'].get('characters', {})
    W, H = ctx['W'], ctx['H']
    for ref in refs:
        cid = ref.get('id')
        cfg = dict(defs.get(cid, {}) if cid else {})
        for k in ('kind', 'path', 'x', 'y', 'size', 'alpha', 'float', 'mirror'):
            if k in ref:
                cfg[k] = ref[k]
        at = float(ref.get('at', 0))
        out = float(ref.get('out', 1e9))
        fade = float(ref.get('fade', 0.6))
        alpha = float(cfg.get('alpha', 1.0))
        if lt < at or lt >= out:
            continue
        a = min(seg(lt, at, at + fade), seg(out - lt, 0, fade)) if fade > 0 else 1.0
        a *= alpha
        if a <= 0.005:
            continue
        im = character_image(ctx, cfg)
        h = max(1, int(float(cfg.get('size', 420))))
        w = max(1, int(h * im.width / im.height))
        im = im.resize((w, h), Image.Resampling.LANCZOS)
        if cfg.get('mirror'):
            im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        x = float(cfg.get('x', W / 2))
        y = float(cfg.get('y', H / 2)) + math.sin(lt * 1.2) * float(cfg.get('float', 0))
        if a < 0.999:
            im = im.copy()
            im.putalpha(im.getchannel('A').point(lambda p: int(p * a)))
        img.paste(im, (int(x - w / 2), int(y - h / 2)), im)


def draw_background_image(ctx, img, sc, lt):
    path = sc.get('image')
    if not path:
        return
    key = ('bgimg', path)
    if key not in ctx['_char_images']:
        p = path
        if not os.path.isabs(p):
            p = os.path.join(ctx.get('spec_dir') or '.', p)
        ctx['_char_images'][key] = Image.open(p).convert('RGBA')
    src = ctx['_char_images'][key]
    W, H = ctx['W'], ctx['H']
    scale = max(W / src.width, H / src.height)
    nw, nh = max(W, int(src.width * scale)), max(H, int(src.height * scale))
    scaled = src.resize((nw, nh), Image.Resampling.LANCZOS)
    left, top = (nw - W) // 2, (nh - H) // 2
    img.paste(scaled.crop((left, top, left + W, top + H)), (0, 0))
    dim = float(sc.get('image_dim', 0))
    if dim > 0:
        overlay = Image.new('RGBA', (W, H), (0, 0, 0, int(255 * min(1.0, dim))))
        img.paste(overlay, (0, 0), overlay)


SCENES = {
    'intro': scene_intro,
    'root-card': scene_root_card,
    'outro': scene_outro,
    'text': scene_text,
}


def render_frame(ctx, t):
    img = ctx['bg'].copy()
    draw_particles(ctx, img, t)
    for sc in ctx['spec'].get('scenes', []):
        start = float(sc.get('start', 0))
        end = float(sc.get('end', ctx['DURATION']))
        if start <= t < end:
            draw_background_image(ctx, img, sc, t - start)
            draw_characters(ctx, img, sc, t - start)
            fn = SCENES.get(sc.get('type', 'text'), scene_text)
            fn(ctx, img, sc, t - start, end - start)
    if ctx['theme'].get('progress', True):
        draw_progress(ctx, img, t)
    return img.convert('RGB')


def ffmpeg_bin(name):
    p = os.environ.get('VIDEO_FFMPEG') if name == 'ffmpeg' else None
    if p and os.path.isfile(p):
        return p
    import shutil
    found = shutil.which(name)
    if found:
        return found
    for d in ['C:/Program Files/ffmpeg/bin', 'C:/ffmpeg/bin', '/usr/bin', '/opt/homebrew/bin']:
        p = os.path.join(d, name + ('.exe' if os.name == 'nt' else ''))
        if os.path.isfile(p):
            return p
    raise RuntimeError('未找到 ' + name + '，请安装 ffmpeg 或设置环境变量 VIDEO_FFMPEG')


def render_video(spec, out, fps=None, duration=None, spec_dir=None):
    ctx = build_context(spec)
    ctx['spec_dir'] = spec_dir or ''
    FPS = int(fps or ctx['FPS'])
    DURATION = float(duration or ctx['DURATION'])
    total = int(FPS * DURATION)
    cmd = [ffmpeg_bin('ffmpeg'), '-y', '-f', 'rawvideo', '-vcodec', 'rawvideo',
           '-s', f"{ctx['W']}x{ctx['H']}", '-pix_fmt', 'rgb24', '-r', str(FPS), '-i', '-',
           '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23',
           '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for i in range(total):
            t = i / FPS
            p.stdin.write(render_frame(ctx, t).tobytes())
            if i % 240 == 0:
                print(f'frame {i}/{total}  t={t:.1f}s', flush=True)
    finally:
        p.stdin.close()
    ret = p.wait()
    if ret != 0 or not os.path.exists(out):
        raise RuntimeError(f'ffmpeg 退出码 {ret}，输出文件缺失')
    print('silent video:', out, os.path.getsize(out), 'bytes')


def main():
    ap = argparse.ArgumentParser(description='Render a silent MP4 from spec.json')
    ap.add_argument('spec', help='path to spec.json')
    ap.add_argument('--out', help='output MP4 path (default: spec meta.output or silent.mp4)')
    ap.add_argument('--fps', type=int, help='override fps (for quick tests)')
    ap.add_argument('--duration', type=float, help='override duration (for quick tests)')
    args = ap.parse_args()
    spec = load_json(args.spec)
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.spec)),
                                   spec.get('meta', {}).get('output', 'silent.mp4'))
    render_video(spec, out, args.fps, args.duration,
                 os.path.dirname(os.path.abspath(args.spec)))


if __name__ == '__main__':
    main()
