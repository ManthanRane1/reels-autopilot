"""Make one finished video: voice -> frames -> mp4 + cover + caption.

  python factory/make_video.py --index 0 --out out
  python factory/make_video.py --index 3 --out out --date 2026-12-18
"""
import argparse, json, shutil, sys, tempfile
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine, voice  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def load_scripts():
    return json.loads((ROOT / 'scripts' / 'scripts.json').read_text(encoding='utf-8'))


def build_caption(spec, cfg):
    cat = spec.get('category', 'general')
    foot = cfg.get('footers', {}).get(cat, '')
    tags = cfg.get('hashtags', {}).get(cat, '') + ' ' + cfg.get('hashtags', {}).get('common', '')
    parts = [spec['caption'].strip()]
    if foot:
        parts.append(foot)
    parts.append(tags.strip())
    return '\n\n'.join(parts)


def make(index, out_dir, today, style='paper', keep_frames=False):
    cfg = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
    scripts = load_scripts()
    spec = scripts[index % len(scripts)]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='igap_'))
    print(f"[{spec['id']}] voice {spec.get('voice')}, style {style}", flush=True)
    wav, metaf = work / 'narration.wav', work / 'lines.json'
    meta = voice.synth(spec, wav, metaf)
    print(f"[{spec['id']}] duration {meta['duration']}s", flush=True)
    engine.init(spec, meta, wav, today, style)
    frames = work / 'frames'
    n = engine.render_all(frames)
    print(f'[{spec["id"]}] rendered {n} frames', flush=True)
    pad = work / 'pad.wav'
    engine.make_pad(pad, meta['duration'] + 2, variant=index)
    stamp = today.strftime('%Y%m%d')
    mp4 = out / f'reel-{stamp}.mp4'
    engine.encode(frames, wav, pad, mp4, meta['duration'])
    cover = out / f'cover-{stamp}.jpg'
    engine.make_cover(cover)
    cap = build_caption(spec, cfg)
    (out / f'caption-{stamp}.txt').write_text(cap, encoding='utf-8')
    info = {'id': spec['id'], 'index': index % len(scripts), 'video': str(mp4), 'cover': str(cover),
            'caption': cap, 'duration': meta['duration'], 'date': stamp, 'style': style}
    (out / 'meta.json').write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding='utf-8')
    if not keep_frames:
        shutil.rmtree(work, ignore_errors=True)
    print('done', json.dumps({k: info[k] for k in ('id', 'video', 'cover')}), flush=True)
    return info


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--index', type=int, required=True)
    ap.add_argument('--out', default='out')
    ap.add_argument('--date', default=None, help='YYYY-MM-DD (default: today)')
    ap.add_argument('--style', default='paper', help='paper | chalk | outfit | whiteboard | kinetic')
    a = ap.parse_args()
    d = datetime.strptime(a.date, '%Y-%m-%d').date() if a.date else date.today()
    make(a.index, a.out, d, a.style)
