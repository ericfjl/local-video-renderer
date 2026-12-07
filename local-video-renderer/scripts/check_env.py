# -*- coding: utf-8 -*-
"""Report local rendering prerequisites: Python, packages, ffmpeg, fonts."""
import json
import os
import shutil
import sys


def check():
    report = {'python': sys.version.split()[0], 'ok': True, 'missing': [], 'warnings': []}
    if sys.version_info < (3, 9):
        report['ok'] = False
        report['missing'].append('Python >= 3.9')
    for mod in ['PIL', 'numpy']:
        try:
            __import__(mod)
            report[mod] = 'ok'
        except ImportError:
            report[mod] = 'missing'
            report['ok'] = False
            report['missing'].append(mod)
    try:
        import edge_tts  # noqa: F401
        report['edge_tts'] = 'ok'
    except ImportError:
        report['edge_tts'] = 'missing'
        report['warnings'].append('edge_tts 未安装：旁白不可用，将仅生成 BGM')
    tools = {}
    for name in ['ffmpeg', 'ffprobe']:
        path = shutil.which(name)
        if not path:
            for d in ['C:/Program Files/ffmpeg/bin', 'C:/ffmpeg/bin', '/usr/bin', '/opt/homebrew/bin']:
                p = os.path.join(d, name + ('.exe' if os.name == 'nt' else ''))
                if os.path.isfile(p):
                    path = p
                    break
        tools[name] = path or 'missing'
        if not path:
            report['ok'] = False
            report['missing'].append(name)
    report['tools'] = tools
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import av_utils  # noqa: F401
        report['shared_helpers'] = 'ok'
    except Exception as e:
        report['shared_helpers'] = 'missing'
        report['ok'] = False
        report['missing'].append('scripts/av_utils.py: ' + repr(e))
    try:
        import render_frames as rf
        theme = rf.load_json(rf.DEFAULT_THEME)
        fonts = {k: rf.find_font_file(v) for k, v in theme.get('fonts', {}).items()}
        report['fonts'] = fonts
        for key, path in fonts.items():
            if not path:
                report['warnings'].append(f'字体组 {key} 未找到，将使用 PIL 默认字体（中文/emoji 可能显示异常）')
    except Exception as e:
        report['warnings'].append('字体检查失败: ' + repr(e))
    return report


if __name__ == '__main__':
    r = check()
    print(json.dumps(r, ensure_ascii=False, indent=2))
    print('\n核心依赖:', '齐全' if r['ok'] else '缺失 -> ' + ', '.join(r['missing']))
    for w in r['warnings']:
        print('提示:', w)
    sys.exit(0 if r['ok'] else 1)
