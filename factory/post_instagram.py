"""Publish out/meta.json's reel to Instagram with the official API.

Needs env: IG_USER_ID, IG_TOKEN, GITHUB_REPOSITORY (owner/repo, for the public Pages URL).
Optional:  IG_API_BASE (default https://graph.instagram.com), IG_API_VERSION (default v21.0).
"""
import argparse, json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path
import requests

BASE = os.environ.get('IG_API_BASE', 'https://graph.instagram.com').rstrip('/')
VER = os.environ.get('IG_API_VERSION', 'v21.0')


def pages_url(filename):
    owner, repo = os.environ['GITHUB_REPOSITORY'].split('/')
    return f'https://{owner.lower()}.github.io/{repo}/{filename}'


def wait_public(url, minutes=8):
    """Instagram downloads the video itself, so it must be reachable on the web first."""
    end = time.time() + minutes * 60
    while time.time() < end:
        try:
            r = requests.head(url, timeout=20, allow_redirects=True)
            if r.status_code == 200:
                return True
        except requests.RequestException:
            pass
        time.sleep(15)
    return False


def api(method, path, token, **kw):
    r = requests.request(method, f'{BASE}/{VER}/{path}', headers={'Authorization': f'Bearer {token}'}, timeout=120, **kw)
    try:
        data = r.json()
    except ValueError:
        data = {'raw': r.text}
    if r.status_code >= 400 or 'error' in data:
        raise RuntimeError(f'API {method} {path} -> {r.status_code} {json.dumps(data)[:600]}')
    return data


def already_posted(ig_id, token, caption):
    try:
        data = api('GET', f'{ig_id}/media', token, params={'fields': 'timestamp,caption', 'limit': 6})
    except Exception as e:  # noqa: BLE001
        print('duplicate check skipped:', e)
        return False
    head = caption.strip()[:40]
    now = datetime.now(timezone.utc)
    for m in data.get('data', []):
        if (m.get('caption') or '').strip().startswith(head):
            ts = datetime.strptime(m['timestamp'].replace('+0000', '+00:00'), '%Y-%m-%dT%H:%M:%S%z')
            if (now - ts).total_seconds() < 20 * 3600:
                return True
    return False


def publish(video_url, cover_url, caption, ig_id, token):
    params = {'media_type': 'REELS', 'video_url': video_url, 'cover_url': cover_url,
              'caption': caption, 'share_to_feed': 'true', 'is_ai_generated': 'true'}
    c = None
    for attempt in range(3):
        try:
            c = api('POST', f'{ig_id}/media', token, data=params)
            break
        except RuntimeError as e:
            msg = str(e)
            dropped = False
            for key in ('is_ai_generated', 'cover_url'):
                if key in msg and key in params:
                    print(f'WARNING: Instagram rejected "{key}", retrying without it: {msg[:200]}')
                    params.pop(key)
                    dropped = True
                    break
            if not dropped:
                raise
    if c is None:
        raise RuntimeError('Could not create the Instagram media container')
    cid = c['id']
    print('container', cid, flush=True)
    for i in range(40):                                  # up to ~10 minutes
        st = api('GET', cid, token, params={'fields': 'status_code,status'})
        code = st.get('status_code')
        print('status', code, flush=True)
        if code == 'FINISHED':
            break
        if code in ('ERROR', 'EXPIRED'):
            raise RuntimeError(f'Instagram could not process the video: {st}')
        time.sleep(15)
    else:
        raise RuntimeError('Timed out waiting for Instagram to process the video')
    pub = api('POST', f'{ig_id}/media_publish', token, data={'creation_id': cid})
    media_id = pub['id']
    try:
        link = api('GET', media_id, token, params={'fields': 'permalink'}).get('permalink')
    except Exception:  # noqa: BLE001
        link = None
    return media_id, link


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--meta', default='out/meta.json')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    meta = json.loads(Path(a.meta).read_text(encoding='utf-8'))
    video_url = pages_url(Path(meta['video']).name)
    cover_url = pages_url(Path(meta['cover']).name)
    print('video :', video_url)
    print('cover :', cover_url)
    print('caption:\n' + meta['caption'])
    if a.dry_run:
        print('\nDRY RUN: nothing was posted to Instagram.')
        sys.exit(0)
    ig_id, token = os.environ['IG_USER_ID'], os.environ['IG_TOKEN']
    if not os.environ.get('SKIP_URL_WAIT') and not wait_public(video_url):
        sys.exit('The video is not reachable yet at the URL above. Check that GitHub Pages is enabled '
                 '(Settings > Pages > Deploy from branch "media").')
    if already_posted(ig_id, token, meta['caption']):
        sys.exit('Skipping: a reel with this caption was already posted in the last 20 hours.')
    media_id, link = publish(video_url, cover_url, meta['caption'], ig_id, token)
    print('PUBLISHED', media_id, link or '')
