# -*- coding: utf-8 -*-
"""Export key frames from spec.json to PNG for visual confirmation."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render_frames as rf


def main():
    ap = argparse.ArgumentParser(description='Preview key frames of a spec')
    ap.add_argument('spec', help='path to spec.json')
    ap.add_argument('--out', help='preview directory (default: <spec dir>/_preview)')
    ap.add_argument('--per-scene', type=int, default=3, help='frames per scene (default: 3)')
    args = ap.parse_args()
    spec = rf.load_json(args.spec)
    ctx = rf.build_context(spec)
    ctx['spec_dir'] = os.path.dirname(os.path.abspath(args.spec))
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.spec)), '_preview')
    os.makedirs(out, exist_ok=True)
    n = max(1, args.per_scene)
    count = 0
    for i, sc in enumerate(spec.get('scenes', [])):
        start = float(sc.get('start', 0))
        end = float(sc.get('end', ctx['DURATION']))
        for j in range(n):
            frac = (j + 0.5) / n
            t = start + (end - start) * frac
            path = os.path.join(out, f'scene{i:02d}_{j:02d}_{t:05.1f}s.png')
            rf.render_frame(ctx, t).save(path)
            print('saved', path)
            count += 1
    print('total', count, 'frames ->', out)


if __name__ == '__main__':
    main()
