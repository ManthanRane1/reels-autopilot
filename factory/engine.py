"""Hand-drawn black stick-man video engine (cream paper look).

Everything a video needs comes from one spec dict (see scripts/scripts.json):
  tag, podium, crown, cta_pill, lines[{hi,caps,pose,props}], cover{...}
"""
import json, math, subprocess
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.io import wavfile

W, H, FPS, S = 720, 1280, 24, 2          # scene units, fps, supersampling
ROOT = Path(__file__).resolve().parent.parent
MARK = str(ROOT / 'assets' / 'PermanentMarker.woff')
INTER = str(ROOT / 'assets' / 'Inter-Black.otf')

INK = (22, 18, 20)
GOLD = (255, 196, 50)
PALE = (255, 226, 140)
GREEN = (150, 205, 140)
CONF = [(255, 140, 50), (240, 90, 120), (60, 170, 170), (255, 196, 50), (120, 90, 200)]
ORBS = {'SURYA': (255, 190, 70), 'CHANDRA': (225, 232, 248), 'GURU': (255, 208, 120), 'RAHU': (120, 120, 145),
        'BUDH': (140, 205, 150), 'SHUKRA': (255, 190, 214), 'KETU': (178, 156, 210), 'SHANI': (160, 138, 115),
        'MANGAL': (240, 112, 92)}
MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']
FEET = 735


class G:            # per-process render state
    paper = None


def isI(ch):
    return ch in '1\u20b9'


_fc = {}


def FF(ch, size):
    key = (isI(ch), size)
    if key not in _fc:
        _fc[key] = ImageFont.truetype(INTER if isI(ch) else MARK, int(size * S * (1.12 if isI(ch) else 1)))
    return _fc[key]


def tw_(txt, size):
    return sum(G.d.textlength(ch, font=FF(ch, size)) for ch in txt) / S


def put(txt, x, y, size, fill, stroke=0, sc=(30, 8, 20)):
    cx = x * S
    for ch in txt:
        f = FF(ch, size)
        G.d.text((cx, y * S + (size * S * 0.06 if isI(ch) else 0)), ch, font=f, fill=fill,
                 stroke_width=int(stroke * S), stroke_fill=sc)
        cx += G.d.textlength(ch, font=f)


def text_c(txt, cx, y, size, fill=INK):
    put(txt, cx - tw_(txt, size) / 2, y, size, fill)


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def lerp(a, b, t):
    return a + (b - a) * t


# ---------------- hand-drawn primitives ----------------
def jit(a=1.0):
    return G.rng.normal(0, a * S, 2)


def sub(pts, closed=False, step=34, a=0.8):
    pts = list(pts)
    if closed:
        pts = pts + [pts[0]]
    out = []
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
        for i in range(n):
            f = i / n
            out.append((x0 + (x1 - x0) * f, y0 + (y1 - y0) * f))
    out.append(pts[-1])
    res = []
    for x, y in out:
        j = jit(a)
        res.append((x * S + j[0], y * S + j[1]))
    return res


def stroke(pts, w=8, closed=False, color=INK, a=0.8, step=34):
    p = sub(pts, closed, step, a)
    G.d.line(p, fill=color, width=int(w * S), joint='curve')
    r = w * S / 2
    for q in (p[0], p[-1]):
        G.d.ellipse((q[0] - r, q[1] - r, q[0] + r, q[1] + r), fill=color)


def blob(pts, fill, w=7, a=0.9, step=34):
    p = sub(pts, True, step, a)
    G.d.polygon(p, fill=fill)
    G.d.line(p + [p[0]], fill=INK, width=int(w * S), joint='curve')


def circ(cx, cy, r, fill=None, w=7, n=30):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        rr = r * (1 + G.rng.normal(0, 0.012))
        pts.append(((cx + rr * math.cos(t)) * S, (cy + rr * math.sin(t)) * S))
    if fill:
        G.d.polygon(pts, fill=fill)
    if w:
        G.d.line(pts + [pts[0]], fill=INK, width=int(w * S), joint='curve')


def heart_pts(cx, cy, size, n=60):
    return [(cx + size * 16 * math.sin(t) ** 3 / 16,
             cy - size * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 16)
            for t in (2 * math.pi * i / n for i in range(n))]


def star_pts(cx, cy, r):
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    return pts


# ---------------- styles ----------------
STYLE_ORDER = ['paper', 'chalk', 'outfit', 'whiteboard', 'kinetic']
STYLE_CAPTION = {'paper': 'box', 'chalk': 'box', 'outfit': 'box', 'whiteboard': 'write', 'kinetic': 'kinetic'}
OUTFITS = {'mulank': ['cape'], 'money': ['tophat', 'tie', 'glasses'], 'love': ['scarf', 'blush'],
           'motivation': ['headband', 'cape']}
CAPE_COL = {'mulank': (214, 60, 70), 'motivation': (60, 120, 210)}
_papers = {}


def get_paper(style):
    if style in _papers:
        return _papers[style]
    r0 = np.random.default_rng(1)
    if style == 'kinetic':
        y = np.linspace(0, 1, H * S)[:, None, None]
        top, bot = np.array([255, 205, 75.]), np.array([255, 120, 110.])
        base = np.broadcast_to(top + (bot - top) * y, (H * S, W * S, 3)).astype(np.float32).copy()
        grain, vstr = 1.4, 0.12
    else:
        col = {'paper': (246, 238, 218), 'chalk': (246, 238, 218), 'outfit': (252, 226, 208),
               'whiteboard': (250, 251, 253)}.get(style, (246, 238, 218))
        base = np.zeros((H * S, W * S, 3), np.float32)
        base[:] = col
        grain, vstr = (3.2, 0.10) if style != 'whiteboard' else (1.0, 0.04)
    noise = np.kron(r0.normal(0, grain, (H * S // 2, W * S // 2)).astype(np.float32), np.ones((2, 2), np.float32))
    fib = r0.normal(0, grain * 0.5, (H * S, W * S)).astype(np.float32)
    yy, xx = np.mgrid[0:H * S, 0:W * S]
    vig = 1 - vstr * (((xx - W * S / 2) / (W * S / 2)) ** 2 + ((yy - H * S / 2) / (H * S / 2)) ** 2) / 2
    base = (base + noise[..., None] + fib[..., None]) * vig[..., None]
    img = Image.fromarray(base.clip(0, 255).astype(np.uint8)).convert('RGB')
    if style == 'whiteboard':
        d = ImageDraw.Draw(img)
        d.rectangle((14 * S, 14 * S, (W - 14) * S, (H - 14) * S), outline=(150, 160, 178), width=14 * S)
        d.rectangle((26 * S, 26 * S, (W - 26) * S, (H - 26) * S), outline=(214, 220, 230), width=3 * S)
    _papers[style] = img
    return img


def finish(img):
    """Post-process a finished 1080x1920 RGB frame for the style (chalk = invert lightness, keep hue)."""
    if G.style != 'chalk':
        return img
    a = np.asarray(img).astype(np.int16)
    mx = a.max(axis=2, keepdims=True)
    mn = a.min(axis=2, keepdims=True)
    o = 255 - (mx + mn) + a + np.array([-6, 14, 10], dtype=np.int16)
    return Image.fromarray(np.clip(o, 0, 255).astype(np.uint8))


def fade_color():
    c = G.paper.crop((0, 0, 40, 40)).resize((1, 1)).convert('RGB')
    return finish(c).getpixel((0, 0))


# ---------------- setup ----------------
def init(spec, meta, wav_path, today, style='paper'):
    G.spec, G.today, G.style = spec, today, style
    G.lines, G.dur = meta['lines'], meta['duration']
    sr, aud = wavfile.read(str(wav_path))
    aud = aud.astype(np.float32) / 32768.0
    hop = sr // FPS
    n = max(1, len(aud) // hop)
    rms = np.array([np.sqrt(np.mean(aud[i * hop:(i + 1) * hop] ** 2) + 1e-9) for i in range(n)])
    rms = np.convolve(rms, np.ones(2) / 2, mode='same')
    G.amp_arr = np.clip(rms / (np.percentile(rms, 92) + 1e-6), 0, 1)
    G.props = [ln.get('props', []) for ln in spec['lines']]
    G.poses = [ln.get('pose', 'relax') for ln in spec['lines']]
    G.chunks = []
    for ln, m in zip(spec['lines'], G.lines):
        parts = [p.strip() for p in ln['caps'].split('|')]
        wt = [max(3, len(p.replace('*', ''))) for p in parts]
        tot = sum(wt)
        t0, t1 = m['start'] - 0.05, m['end'] + 0.25
        cur = t0
        for p, w in zip(parts, wt):
            d = (t1 - t0) * w / tot
            G.chunks.append((cur, cur + d, [(x.replace('*', ''), x.startswith('*')) for x in p.split()]))
            cur += d
    G.cta = G.lines[-1]['start'] + 0.2
    G.paper = get_paper(style)


def amp(t):
    return float(G.amp_arr[min(len(G.amp_arr) - 1, int(t * FPS))])


# ---------------- poses ----------------
def pose_angles(name, t):
    s = math.sin
    P = {
        'wave':        (25, 38, 100, 165 + 22 * s(t * 9)),
        'point_left':  (98, 100 + 4 * s(t * 3), 30, 45),
        'think_up':    (30, 42, 125, 150 + 5 * s(t * 2)),
        'calm':        (38 + 2 * s(t), 42, 38 + 2 * s(t), 42),
        'point_right': (30, 40, 100 + 4 * s(t * 3), 98),
        'open':        (104 + 3 * s(t * 2), 108, 104 + 3 * s(t * 2), 108),
        'cheer':       (132 + 6 * s(t * 5), 158, 132 + 6 * s(t * 5 + 1), 158),
        'flex':        (92, 168 + 4 * s(t * 4), 92, 168 + 4 * s(t * 4)),
        'viewer':      (30, 40, 70 + 4 * s(t * 3), 105),
        'sad':         (10, 6, 10, 6),
        'relax':       (28, 36, 28, 36),
    }
    return P.get(name, P['relax'])


def cur_index(t):
    idx = 0
    for k, m in enumerate(G.lines):
        if t >= m['start'] - 0.25:
            idx = k
    return idx


def cur_pose(t):
    i = cur_index(t)
    P = pose_angles(G.poses[i], t)
    if i > 0:
        w = ease((t - (G.lines[i]['start'] - 0.25)) / 0.55)
        Q = pose_angles(G.poses[i - 1], t)
        P = tuple(lerp(q, p, w) for q, p in zip(Q, P))
    return i, P


def arm(sx, sy, side, a1, a2, L1=64, L2=60):
    t1, t2 = math.radians(a1), math.radians(a2)
    ex, ey = sx + side * L1 * math.sin(t1), sy + L1 * math.cos(t1)
    hx, hy = ex + side * L2 * math.sin(t2), ey + L2 * math.cos(t2)
    return [(sx, sy), (ex, ey), (hx, hy)]


# ---------------- props ----------------
def bubble_shape(cx, cy, rx, ry, a):
    pts = [(cx + rx * a * math.cos(2 * math.pi * k / 30), cy + ry * a * math.sin(2 * math.pi * k / 30)) for k in range(30)]
    blob(pts, (255, 255, 252), w=6)
    circ(445, 395, 11 * a, fill=(255, 255, 252), w=5, n=12)
    circ(405, 425, 7 * a, fill=(255, 255, 252), w=4, n=10)


def coin(x, y, r):
    circ(x, y, r, fill=GOLD, w=6, n=22)
    circ(x, y, r * 0.72, fill=None, w=3, n=18)
    text_c('\u20b9', x, y - r * 0.62, int(r * 1.05))


def notes_stack(x, y, sc=1.0):
    for k in range(3):
        yy = y - k * 18 * sc
        blob([(x - 52 * sc, yy - 20 * sc), (x + 52 * sc, yy - 20 * sc), (x + 52 * sc, yy + 18 * sc), (x - 52 * sc, yy + 18 * sc)], GREEN, w=5, a=0.5, step=50)
        circ(x, yy, 11 * sc, fill=(210, 235, 200), w=3, n=14)


def sparkle(x, y, sz):
    stroke([(x - sz, y), (x + sz, y)], w=4, a=0.1)
    stroke([(x, y - sz), (x, y + sz)], w=4, a=0.1)


def p_coin(t, a, args, L):
    x, y = 560, 330 + 8 * math.sin(t * 2)
    coin(x, y, 62 * a)
    for k in range(6):
        ang = 2 * math.pi * k / 6 + t * 0.6
        stroke([(x + 82 * a * math.cos(ang), y + 82 * a * math.sin(ang)), (x + 100 * a * math.cos(ang), y + 100 * a * math.sin(ang))], w=5, color=(235, 140, 40), a=0.2)


def p_sun(t, a, args, L):
    x, y, r = 540, 300, 62 * a
    for k in range(14):
        ang = 2 * math.pi * k / 14 + t * 0.12
        stroke([(x + (r + 12) * math.cos(ang), y + (r + 12) * math.sin(ang)), (x + (r + 34) * math.cos(ang), y + (r + 34) * math.sin(ang))], w=6, color=(235, 140, 40))
    circ(x, y, r, fill=PALE, w=7)


def p_sunbig(t, a, args, L):
    r = 165 * a * (1 + 0.025 * math.sin(t * 2.2))
    x, y = 360, 441
    for k in range(14):
        ang = 2 * math.pi * k / 14 + t * 0.12
        stroke([(x + (r + 12) * math.cos(ang), y + (r + 12) * math.sin(ang)), (x + (r + 34) * math.cos(ang), y + (r + 34) * math.sin(ang))], w=6, color=(235, 140, 40))
    circ(x, y, r, fill=PALE, w=7)


def p_orb(t, a, args, L):
    name = args[0] if args else 'SURYA'
    col = ORBS.get(name, PALE)
    x, y = 545, 300
    r = 58 * a
    if name == 'SURYA':
        for k in range(12):
            ang = 2 * math.pi * k / 12 + t * 0.15
            stroke([(x + (r + 10) * math.cos(ang), y + (r + 10) * math.sin(ang)), (x + (r + 30) * math.cos(ang), y + (r + 30) * math.sin(ang))], w=6, color=(235, 140, 40))
    circ(x, y, r, fill=col, w=7)
    if name == 'CHANDRA':
        circ(x + 22 * a, y - 8 * a, r * 0.82, fill=(246, 238, 218), w=0)
        circ(x, y, r, fill=None, w=7)
    if name in ('SHANI',):
        stroke([(x - r * 1.5, y + 10), (x + r * 1.5, y - 10)], w=6, a=0.3)
    if a > 0.7:
        text_c(name, x, y + 78, 30)


def p_cloud(t, a, args, L):
    cx, cy = 360 + 6 * math.sin(t), 300
    for dx, dy, r in ((-70, 8, 46), (-18, -14, 58), (45, -2, 52), (88, 14, 38), (10, 20, 50)):
        circ(cx + dx * a, cy + dy * a, r * a, fill=(200, 208, 224), w=0, n=24)
    for dx, dy, r in ((-70, 8, 46), (-18, -14, 58), (45, -2, 52), (88, 14, 38)):
        circ(cx + dx * a, cy + dy * a, r * a, fill=None, w=6, n=24)
    for k in range(9):
        rx = cx - 90 + k * 22
        ry = cy + 60 + ((t * 260 + k * 47) % 110)
        stroke([(rx, ry), (rx - 6, ry + 20)], w=4, color=(70, 120, 200), a=0.2)


def p_bubble(t, a, args, L):
    bubble_shape(530, 290, 112, 76, a)
    if a > 0.6:
        txt = args[0] if args else '?'
        size = 58
        while tw_(txt, size) > 190 and size > 22:
            size -= 2
        text_c(txt, 530, 290 - size * 0.62, size)


def p_bubblenotes(t, a, args, L):
    bubble_shape(530, 290, 120, 82, a)
    if a > 0.6:
        notes_stack(500, 318, 0.8)
        coin(570, 300, 28)
        sp = 0.5 + 0.5 * math.sin(t * 4)
        sparkle(450, 235, 9 * sp)


def p_bubbleheart(t, a, args, L):
    bubble_shape(530, 290, 112, 76, a)
    if a > 0.6:
        pulse = 1 + 0.08 * math.sin(t * 4)
        blob(heart_pts(530, 292, 120 * pulse), (240, 90, 120), w=5, a=0.4, step=40)


def p_bigheart(t, a, args, L):
    pulse = 1 + 0.07 * math.sin(t * 3)
    blob(heart_pts(555, 320, 150 * a * pulse), (240, 100, 130), w=7, a=0.5, step=40)


def p_step(t, a, args, L):
    label = args[0] if args else 'STEP'
    w, h = 220 * a, 62 * a
    blob([(360 - w / 2, 170), (360 + w / 2, 170), (360 + w / 2, 170 + h), (360 - w / 2, 170 + h)], (255, 214, 70), w=6)
    if a > 0.7:
        text_c(label, 360, 176, 40)


def p_check(t, a, args, L):
    label = args[0] if args else 'KAAM'
    x0, y0, w, h = 470, 260, 190 * a, 150 * a
    blob([(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)], (255, 255, 250), w=6)
    if a > 0.7:
        text_c(label, x0 + w / 2, y0 + 10, 26 if len(label) <= 12 else 22)
        circ(x0 + 38, y0 + 92, 20, fill=(255, 255, 255), w=5, n=14)
        stroke([(x0 + 66, y0 + 94), (x0 + 168, y0 + 94)], w=5, a=0.3)
        stroke([(x0 + 66, y0 + 116), (x0 + 140, y0 + 116)], w=4, a=0.3)
        tk = ease((t - L['start'] - 1.2) / 0.4)
        if tk > 0:
            stroke([(x0 + 28, y0 + 92), (x0 + 36, y0 + 104), (x0 + 52, y0 + 78 + (1 - tk) * 20)], w=7, color=(40, 150, 80), a=0.2)


def p_balance(t, a, args, L):
    labs = args if len(args) >= 2 else ['SOCH', 'MEHNAT']
    for x, lab in ((160, labs[0]), (560, labs[1])):
        w, h = 200 * a, 80 * a
        blob([(x - w / 2, 290), (x + w / 2, 290), (x + w / 2, 290 + h), (x - w / 2, 290 + h)], (255, 238, 170), w=6)
        if a > 0.7:
            text_c(lab, x, 305, 40 if len(lab) <= 5 else 34)
    if a > 0.7:
        text_c('+', 360, 285, 90)


def p_chips(t, a, args, L):
    spec = [(150, 330, 0.28), (575, 330, 0.40), (140, 500, 0.52), (580, 500, 0.64)]
    dur = L['end'] - L['start']
    for (x, y, f), txt in zip(spec, args):
        tp = L['start'] + dur * f
        if t < tp:
            continue
        sc = ease((t - tp) / 0.25) * (1 + 0.12 * math.sin((t - tp) * 10) * max(0, 1 - (t - tp)))
        r = 52 * sc * (0.2 + 0.8 * a)
        if r < 4:
            continue
        yy = y + 4 * math.sin(t * 2 + x)
        circ(x, yy, r, fill=(255, 238, 170), w=6)
        if sc > 0.6:
            text_c(txt, x, yy - 24, 44 if len(txt) == 1 else 40)


def p_calendar(t, a, args, L):
    cx, cy = 118, 330
    w, h = 150 * a, 170 * a
    blob([(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)], (255, 255, 250), w=6)
    blob([(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy - h / 2 + 44 * a), (cx - w / 2, cy - h / 2 + 44 * a)], (235, 80, 80), w=6)
    if a > 0.7:
        text_c(MONTHS[G.today.month - 1], cx, cy - h / 2 + 4, 30, fill=(255, 255, 255))
        text_c(str(G.today.day), cx, cy - 22, 72)
        text_c(str(G.today.year), cx, cy + 50, 28)


def p_say(t, a, args, L):
    cx, cy = 520, 285
    rx, ry = 108 * a, 64 * a
    pts = [(cx + rx * math.cos(2 * math.pi * i / 28), cy + ry * math.sin(2 * math.pi * i / 28)) for i in range(28)]
    blob(pts, (255, 255, 252), w=6)
    blob([(p[0] * a + 360 * (1 - a), p[1] * a + 440 * (1 - a)) for p in [(420, 330), (400, 372), (460, 340)]], (255, 255, 252), w=6)
    if a > 0.6:
        txt = args[0] if args else '1'
        size = 96 if len(txt) <= 2 else 52 if len(txt) <= 6 else 38
        text_c(txt, cx, cy - (56 if size > 60 else 30), size, fill=(225, 90, 40))


def _particles(t, kind):
    rg = np.random.default_rng({'rain': 13, 'confetti': 9, 'hearts': 21, 'stars': 5}[kind])
    count = {'rain': 30, 'confetti': 34, 'hearts': 16, 'stars': 22}[kind]
    for k in range(count):
        x0 = rg.uniform(40, W - 40)
        sp = rg.uniform(120, 240)
        ph = rg.uniform(0, 6.28)
        delay = rg.uniform(0, 1.2)
        tt = t - delay
        if tt < 0:
            continue
        if kind == 'hearts':
            y = 900 - (tt * sp * 0.6) % 800
            x = x0 + 22 * math.sin(tt * 1.5 + ph)
            blob(heart_pts(x, y, 26 + 10 * (k % 3)), (240, 110, 140), w=4, a=0.2, step=30)
        elif kind == 'stars':
            x, y = x0, 140 + rg.uniform(0, 760)
            sz = 6 + 8 * abs(math.sin(t * 2 + ph))
            sparkle(x, y, sz)
        else:
            y = 130 + (tt * sp) % 800
            x = x0 + 18 * math.sin(tt * 2 + ph)
            if kind == 'rain' and k % 2 == 0:
                circ(x, y, 15, fill=GOLD, w=0, n=12)
                circ(x, y, 15, fill=None, w=3, n=12)
                continue
            ang = tt * 4 + ph
            w_, h_ = (22, 12) if kind == 'rain' else (11, 17)
            col = GREEN if kind == 'rain' else CONF[k % 5]
            pts = [(x + math.cos(ang) * w_ - math.sin(ang) * h_, y + math.sin(ang) * w_ + math.cos(ang) * h_),
                   (x - math.cos(ang) * w_ - math.sin(ang) * h_, y - math.sin(ang) * w_ + math.cos(ang) * h_),
                   (x - math.cos(ang) * w_ + math.sin(ang) * h_, y - math.sin(ang) * w_ - math.cos(ang) * h_),
                   (x + math.cos(ang) * w_ + math.sin(ang) * h_, y + math.sin(ang) * w_ - math.cos(ang) * h_)]
            G.d.polygon([(px * S, py * S) for px, py in pts], fill=col)


def p_rain(t, a, args, L): _particles(t, 'rain')
def p_confetti(t, a, args, L): _particles(t, 'confetti')
def p_hearts(t, a, args, L): _particles(t, 'hearts')
def p_stars(t, a, args, L): _particles(t, 'stars')


PROPS = {'coin': p_coin, 'sun': p_sun, 'sunbig': p_sunbig, 'orb': p_orb, 'cloud': p_cloud, 'bubble': p_bubble,
         'bubblenotes': p_bubblenotes, 'bubbleheart': p_bubbleheart, 'bigheart': p_bigheart, 'step': p_step,
         'check': p_check, 'balance': p_balance, 'chips': p_chips, 'calendar': p_calendar, 'say': p_say,
         'rain': p_rain, 'confetti': p_confetti, 'hearts': p_hearts, 'stars': p_stars}
BACK = {'sunbig', 'rain', 'confetti', 'hearts', 'stars'}


def parse(p):
    name, _, rest = p.partition(':')
    return name, (rest.split('|') if rest else [])


def draw_props(t, back):
    i = cur_index(t)
    now, prev = G.props[i], (G.props[i - 1] if i > 0 else [])
    start = G.lines[i]['start'] - 0.15
    tin = ease((t - start) / 0.4)
    tout = 1 - ease((t - start) / 0.3)
    jobs = []
    for p in now:
        jobs.append((p, 1.0 if p in prev else tin, G.lines[i]))
    if i > 0:
        for p in prev:
            if p not in now and tout > 0.04:
                jobs.append((p, tout, G.lines[i - 1]))
    for p, a, L in jobs:
        name, args = parse(p)
        if name not in PROPS or (name in BACK) != back or a <= 0.04:
            continue
        PROPS[name](t, a, args, L)


# ---------------- podium + figure ----------------
def draw_podium():
    col = tuple(G.spec.get('podium_color', PALE))
    blob([(230, FEET), (490, FEET), (490, 905), (230, 905)], col, w=8)
    ptxt = G.spec.get('podium', '1')
    if ptxt == 'heart':
        blob(heart_pts(360, FEET + 90, 105), (240, 90, 120), w=7, a=0.5, step=40)
    elif ptxt == 'star':
        blob(star_pts(360, FEET + 85, 70), GOLD, w=7, a=0.5, step=40)
    else:
        text_c(ptxt, 360, FEET + 12, 140)
    stroke([(80, 905), (640, 905)], w=7)
    stroke([(120, 925), (300, 925)], w=4, a=0.5)
    stroke([(420, 925), (600, 925)], w=4, a=0.5)


def draw_figure(t, pose_name, P, mouth=None, crown=None):
    crown = G.spec.get('crown', False) if crown is None else crown
    bob = 2.0 * math.sin(t * 2.6)
    neck = (360, FEET - 250 + bob)
    hip = (360, FEET - 125)
    sh = (360, neck[1] + 24)
    cat = G.spec.get('category', '')
    items = OUTFITS.get(cat, ['cape']) if G.style == 'outfit' else []
    if 'cape' in items:
        fl = 8 * math.sin(t * 3)
        blob([(sh[0] - 12, sh[1]), (sh[0] + 12, sh[1]), (sh[0] + 78 + fl, hip[1] + 6), (sh[0] - 78 + fl, hip[1] + 12)],
             CAPE_COL.get(cat, (214, 60, 70)), w=6, a=0.5, step=40)
    stroke([neck, hip], w=9)
    stroke([hip, (322, FEET)], w=9)
    stroke([hip, (398, FEET)], w=9)
    stroke([(322, FEET), (304, FEET)], w=9)
    stroke([(398, FEET), (416, FEET)], w=9)
    lu, lf, ru, rf = P
    stroke(arm(sh[0], sh[1], -1, lu, lf), w=9)
    stroke(arm(sh[0], sh[1], 1, ru, rf), w=9)
    if 'tie' in items:
        blob([(351, neck[1] + 8), (369, neck[1] + 8), (360, neck[1] + 62)], (60, 150, 90), w=5, a=0.3, step=40)
    if 'scarf' in items:
        stroke([(neck[0] - 28, neck[1] + 8), (neck[0] + 28, neck[1] + 8)], w=15, color=(240, 100, 140), a=0.2)
        stroke([(neck[0] + 20, neck[1] + 10), (neck[0] + 32, neck[1] + 56)], w=13, color=(240, 100, 140), a=0.2)
    hc = (360, neck[1] - 45 + (3 if pose_name == 'sad' else 0))
    circ(hc[0], hc[1], 44, fill=(252, 246, 232), w=8)
    ey = hc[1] - 6
    if 'glasses' in items:
        circ(hc[0] - 15, ey, 13, fill=None, w=4, n=16)
        circ(hc[0] + 15, ey, 13, fill=None, w=4, n=16)
        stroke([(hc[0] - 2, ey), (hc[0] + 2, ey)], w=3, a=0.1)
    if 'blush' in items:
        circ(hc[0] - 29, ey + 16, 7, fill=(250, 150, 170), w=0, n=12)
        circ(hc[0] + 29, ey + 16, 7, fill=(250, 150, 170), w=0, n=12)
    closed = pose_name == 'calm' or ((t % 3.7) < 0.14)
    for ex in (hc[0] - 15, hc[0] + 15):
        if closed:
            stroke([(ex - 7, ey + 1), (ex, ey + 5), (ex + 7, ey + 1)], w=4, a=0.2)
        else:
            circ(ex, ey, 5, fill=INK, w=0, n=12)
    if pose_name == 'sad':
        stroke([(hc[0] - 24, ey - 17), (hc[0] - 8, ey - 24)], w=4, a=0.2)
        stroke([(hc[0] + 24, ey - 17), (hc[0] + 8, ey - 24)], w=4, a=0.2)
    else:
        lift = 3 if pose_name in ('cheer', 'flex', 'open', 'viewer') else 0
        stroke([(hc[0] - 24, ey - 20 - lift), (hc[0] - 8, ey - 20 - lift)], w=4, a=0.2)
        stroke([(hc[0] + 8, ey - 20 - lift), (hc[0] + 24, ey - 20 - lift)], w=4, a=0.2)
    a = amp(t) if mouth is None else mouth
    mw, mh, my = 12 + 7 * a, 3 + 15 * a, hc[1] + 20
    G.d.ellipse(((hc[0] - mw) * S, (my - mh / 2) * S, (hc[0] + mw) * S, (my + mh / 2) * S), fill=INK)
    if 'headband' in items:
        fl = 6 * math.sin(t * 5)
        stroke([(hc[0] - 43, hc[1] - 18), (hc[0] + 43, hc[1] - 20)], w=9, color=(220, 50, 60), a=0.2)
        stroke([(hc[0] + 43, hc[1] - 20), (hc[0] + 70, hc[1] - 12 + fl)], w=6, color=(220, 50, 60), a=0.2)
        stroke([(hc[0] + 43, hc[1] - 20), (hc[0] + 66, hc[1] - 30 - fl)], w=6, color=(220, 50, 60), a=0.2)
    if 'tophat' in items:
        top = hc[1] - 40
        blob([(hc[0] - 26, top), (hc[0] - 26, top - 52), (hc[0] + 26, top - 52), (hc[0] + 26, top)], (45, 42, 52), w=6, a=0.4, step=40)
        stroke([(hc[0] - 40, top), (hc[0] + 40, top)], w=9, a=0.3)
        stroke([(hc[0] - 26, top - 10), (hc[0] + 26, top - 10)], w=7, color=GOLD, a=0.2)
    if crown:
        cb = hc[1] - 44 + 8
        pts = [(hc[0] - 34, cb), (hc[0] - 34, cb - 38), (hc[0] - 17, cb - 20), (hc[0], cb - 46), (hc[0] + 17, cb - 20), (hc[0] + 34, cb - 38), (hc[0] + 34, cb)]
        blob(pts, GOLD, w=6, a=0.5, step=60)
        for dx in (-17, 0, 17):
            circ(hc[0] + dx, cb - 11, 4.5, fill=(230, 70, 80), w=0, n=10)
        sp = 0.5 + 0.5 * math.sin(t * 4)
        sparkle(hc[0] + 52, cb - 50, 11 * sp)


def _caption_box(t, s_, e_, words):
    fa = ease((t - s_) / 0.15)
    size = 62
    text = ' '.join(w for w, _ in words)
    tw = tw_(text, size)
    if tw > W - 70:
        size = int(62 * (W - 70) / tw)
        tw = tw_(text, size)
    sp = tw_(' ', size)
    x, y = (W - tw) / 2, 960 + (1 - fa) * 12
    for w, yel in words:
        ww = tw_(w, size)
        if yel:
            G.d.rounded_rectangle(((x - 8) * S, (y + size * 0.18) * S, (x + ww + 8) * S, (y + size * 1.12) * S), radius=10 * S, fill=(255, 214, 70))
        put(w, x, y, size, INK)
        x += ww + sp


def _caption_write(t, s_, e_, words):
    size = 62
    text = ' '.join(w for w, _ in words)
    tw = tw_(text, size)
    if tw > W - 80:
        size = int(62 * (W - 80) / tw)
        tw = tw_(text, size)
    sp = tw_(' ', size)
    x0, y = (W - tw) / 2, 960
    p = ease((t - s_) / max(0.25, min(0.7, (e_ - s_) * 0.65)))
    BLUE, RED = (30, 70, 190), (220, 50, 60)
    tmp = G.img.copy()
    d0 = G.d
    G.d = ImageDraw.Draw(tmp)
    x = x0
    for w, yel in words:
        ww = tw_(w, size)
        put(w, x, y, size, RED if yel else BLUE)
        if yel:
            stroke([(x, y + size * 1.1), (x + ww, y + size * 1.12)], w=5, color=RED, a=0.4)
        x += ww + sp
    G.d = d0
    clipx = int((x0 - 10 + (tw + 20) * p) * S)
    box = (0, int((y - 8) * S), clipx, int((y + size * 1.32) * S))
    if clipx > 2:
        G.img.paste(tmp.crop(box), (box[0], box[1]))
    if p < 0.999:
        G.d.ellipse((clipx - 8 * S, (y + size * 0.55) * S - 8 * S, clipx + 8 * S, (y + size * 0.55) * S + 8 * S), fill=BLUE)


def _caption_kinetic(t, s_, e_, words):
    base = 108
    text = ' '.join(w for w, _ in words)
    tw = tw_(text, base)
    size = base if tw <= W - 60 else int(base * (W - 60) / tw)
    k = max(0.0, min(1.0, (t - s_) / 0.3))
    c1 = 1.70158
    scale = 0.5 + 0.5 * (1 + (c1 + 1) * (k - 1) ** 3 + c1 * (k - 1) ** 2)
    se = max(24, int(size * scale))
    tw2 = tw_(text, se)
    sp = tw_(' ', se)
    x = (W - tw2) / 2 + (1 - ease((t - s_) / 0.22)) * 60
    y = 935 + (size - se) * 0.5
    for w, yel in words:
        put(w, x, y, se, (255, 240, 70) if yel else (255, 255, 255), stroke=7, sc=(28, 10, 25))
        x += tw_(w, se) + sp


def draw_caption(t):
    mode = STYLE_CAPTION.get(G.style, 'box')
    for s_, e_, words in G.chunks:
        if s_ <= t < e_:
            {'box': _caption_box, 'write': _caption_write, 'kinetic': _caption_kinetic}[mode](t, s_, e_, words)
            return


def date_str():
    return G.today.strftime('%d/%m/%Y')


def render(fi):
    t = fi / FPS
    G.rng = np.random.default_rng(1000 + fi // 3)          # "boiling" lines at 8 fps
    img = G.paper.copy()
    G.img = img
    G.d = ImageDraw.Draw(img)
    i, P = cur_pose(t)
    draw_props(t, back=True)
    draw_props(t, back=False)
    draw_podium()
    draw_figure(t, G.poses[i], P)
    text_c(f"{G.spec['tag']}  \u2022  {date_str()}", 360, 92, 32)
    draw_caption(t)
    if t >= G.cta and G.spec.get('cta_pill'):
        G.d.rounded_rectangle((70 * S, 1062 * S, 650 * S, 1128 * S), radius=33 * S, fill=INK)
        text_c(G.spec['cta_pill'], 360, 1074, 32, fill=(255, 255, 255))
    out = finish(img.resize((1080, 1920), Image.LANCZOS))
    fa = min(1, t / 0.6) * min(1, (G.dur - t) / 0.8)
    if fa < 1:
        out = Image.blend(Image.new('RGB', (1080, 1920), fade_color()), out, max(0, fa))
    return out


# ---------------- cover ----------------
def make_cover(out_path):
    cv = G.spec['cover']
    G.rng = np.random.default_rng(41)
    img = G.paper.copy()
    G.d = ImageDraw.Draw(img)
    t = 6.0
    for p in cv.get('props', []):
        name, args = parse(p)
        if name in BACK and name in PROPS:
            PROPS[name](t, 1.0, args, {'start': 0, 'end': 3})
            if name in ('rain', 'confetti', 'hearts'):
                PROPS[name](t + 0.9, 1.0, args, {'start': 0, 'end': 3})
    draw_podium()
    G.spec_pose_amp = 0.45
    draw_figure(t, cv.get('pose', 'cheer'), pose_angles(cv.get('pose', 'cheer'), t), mouth=0.45)
    crop = img.crop((100 * S, 250 * S, 620 * S, 930 * S))
    sw = 900
    sh = int(crop.height * sw / crop.width)
    scene = crop.resize((sw, sh), Image.LANCZOS)
    out = G.paper.resize((1080, 1920), Image.LANCZOS).copy()
    m = np.ones((sh, sw), np.float32)
    fe = 70
    ramp = np.clip(np.arange(sw) / fe, 0, 1)
    ramp = np.minimum(ramp, ramp[::-1])
    m *= ramp[None, :]
    rv = np.clip(np.arange(sh) / fe, 0, 1)
    rv = np.minimum(rv, rv[::-1])
    m *= rv[:, None]
    out.paste(scene, (90, 490), Image.fromarray((m * 255).astype(np.uint8)))
    d = ImageDraw.Draw(out)

    def F(sz, I=False):
        return ImageFont.truetype(INTER if I else MARK, sz)

    def width(txt, sz):
        return sum(d.textlength(c, font=F(int(sz * (1.12 if isI(c) else 1)), isI(c))) for c in txt)

    def pt(txt, x, y, sz, fill):
        for c in txt:
            f = F(int(sz * (1.12 if isI(c) else 1)), isI(c))
            d.text((x, y + (sz * 0.06 if isI(c) else 0)), c, font=f, fill=fill)
            x += d.textlength(c, font=f)

    def fit(txt, sz, maxw):
        while width(txt, sz) > maxw and sz > 40:
            sz -= 4
        return sz

    tag = date_str().replace('/', ' / ')
    pt(tag, (1080 - width(tag, 40)) / 2, 205, 40, INK)
    l1, l2, sub_ = cv.get('l1', ''), cv['l2'], cv.get('sub', '')
    if l1:
        s1 = fit(l1, 135, 900)
        pt(l1, (1080 - width(l1, s1)) / 2, 262, s1, INK)
        s2 = fit(l2, 190, 900)
        w2 = width(l2, s2)
        x = (1080 - w2) / 2
        d.rounded_rectangle((x - 34, 430, x + w2 + 34, 640), radius=28, fill=(255, 214, 70))
        pt(l2, x, 412, s2, INK)
    else:
        s2 = fit(l2, 168, 900)
        w2 = width(l2, s2)
        x = (1080 - w2) / 2
        d.rounded_rectangle((x - 30, 270, x + w2 + 30, 475), radius=26, fill=(255, 214, 70))
        pt(l2, x, 262, s2, INK)
        if sub_:
            s3 = fit(sub_, 62, 880)
            w3 = width(sub_, s3)
            d.rounded_rectangle(((1080 - w3) / 2 - 34, 498, (1080 + w3) / 2 + 34, 590), radius=40, fill=(250, 244, 228), outline=INK, width=6)
            pt(sub_, (1080 - w3) / 2, 508, s3, INK)
    lab = cv.get('pill', '')
    if lab:
        s4 = fit(lab, 44, 860)
        w4 = width(lab, s4)
        pw = w4 + 110
        px = (1080 - pw) / 2
        d.rounded_rectangle((px, 1700, px + pw, 1800), radius=50, fill=INK)
        pt(lab, px + 55, 1718, s4, (255, 255, 255))
    finish(out).save(str(out_path), quality=94)


# ---------------- music + encode ----------------
def make_pad(path, dur, variant=0):
    sr = 44100
    t = np.arange(int(sr * dur)) / sr
    sets = [
        [[261.63, 329.63, 392.0], [196.0, 246.94, 293.66], [220.0, 261.63, 329.63], [174.61, 220.0, 261.63]],
        [[220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [261.63, 329.63, 392.0], [196.0, 246.94, 293.66]],
        [[196.0, 246.94, 293.66], [220.0, 277.18, 329.63], [174.61, 220.0, 261.63], [261.63, 329.63, 392.0]],
    ]
    chords = sets[variant % 3]
    idx = (t // 10.8).astype(int) % 4
    sig = np.zeros_like(t)
    for c, ch in enumerate(chords):
        m = idx == c
        for f in ch:
            for det in (0.997, 1.0, 1.003):
                sig[m] += np.sin(2 * np.pi * f * det * t[m])
    k = int(sr * 1.6)
    sig = np.convolve(sig, np.ones(k) / k, mode='same')
    sig *= 0.88 + 0.12 * np.sin(2 * np.pi * t / 6.5)
    sig = sig / np.abs(sig).max() * 0.5 * np.minimum(1, t / 3) * np.minimum(1, (dur - t) / 3)
    wavfile.write(str(path), sr, (sig * 32767).astype(np.int16))


def render_all(frames_dir, spec_total=None):
    frames_dir = Path(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    total = int(G.dur * FPS) + 1
    for i in range(total):
        render(i).save(str(frames_dir / f'f{i:05d}.jpg'), quality=92)
    return total


def encode(frames_dir, narration, pad, out_mp4, dur):
    fade_start = max(0, dur - 1.2)
    cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-framerate', str(FPS), '-i', str(Path(frames_dir) / 'f%05d.jpg'),
           '-i', str(narration), '-i', str(pad), '-filter_complex',
           f'[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.15[v];[2:a]aformat=channel_layouts=stereo,volume=0.13[m];'
           f'[v][m]amix=inputs=2:duration=first:normalize=0,afade=t=out:st={fade_start:.2f}:d=1.0[a]',
           '-map', '0:v', '-map', '[a]', '-vf', 'format=yuv420p', '-c:v', 'libx264', '-crf', '21', '-preset', 'medium',
           '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', '-shortest', str(out_mp4)]
    subprocess.run(cmd, check=True)
