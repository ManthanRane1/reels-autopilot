"""Pick today's video from scripts.json and make it (India time)."""
import json, os, sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_video  # noqa: E402
import engine  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
IST = timezone(timedelta(hours=5, minutes=30))


def pick_index(today, n, cfg):
    forced = os.environ.get('FORCE_INDEX', '').strip()
    if forced:
        return int(forced) % n
    start = date.fromisoformat(cfg['start_date'])
    return max(0, (today - start).days) % n


def pick_style(today, n, cfg):
    forced = os.environ.get('FORCE_STYLE', '').strip()
    if forced:
        return forced
    order = cfg.get('styles') or engine.STYLE_ORDER
    start = date.fromisoformat(cfg['start_date'])
    d = max(0, (today - start).days)
    return order[(d + d // n) % len(order)]      # every 15-day cycle shifts the look, so a script never repeats its style


if __name__ == '__main__':
    cfg = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
    scripts = make_video.load_scripts()
    today = datetime.now(IST).date()
    idx = pick_index(today, len(scripts), cfg)
    style = pick_style(today, len(scripts), cfg)
    print(f'today (IST) {today} -> video #{idx} of {len(scripts)}, style {style}', flush=True)
    make_video.make(idx, 'out', today, style)
