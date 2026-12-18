"""Hindi voiceover with Kokoro (free, runs locally). One clip per script line."""
import json, os, urllib.request
from pathlib import Path
import numpy as np
from scipy.io import wavfile

BASE = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/'
FILES = ['kokoro-v1.0.onnx', 'voices-v1.0.bin']
SR = 24000


def model_dir():
    d = Path(os.environ.get('KOKORO_DIR', Path.home() / '.cache' / 'ig-autopilot' / 'kokoro'))
    d.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        p = d / f
        if not p.exists() or p.stat().st_size < 1_000_000:
            print(f'downloading {f} ...', flush=True)
            urllib.request.urlretrieve(BASE + f, p)
    return d


def _trim(a, th=0.01):
    idx = np.where(np.abs(a) > th)[0]
    if len(idx) == 0:
        return a
    return a[max(0, idx[0] - int(0.03 * SR)):idx[-1] + int(0.08 * SR)]


def synth(spec, wav_out, meta_out, lead=0.6, gap=0.5, outro=1.2):
    from kokoro_onnx import Kokoro
    d = model_dir()
    k = Kokoro(str(d / 'kokoro-v1.0.onnx'), str(d / 'voices-v1.0.bin'))
    voice = spec.get('voice', 'hm_omega')
    speed = spec.get('speed', 1.06)
    parts = [np.zeros(int(lead * SR))]
    t = lead
    meta = []
    for ln in spec['lines']:
        s, r = k.create(ln['hi'], voice=voice, speed=speed, lang='hi')
        assert r == SR, r
        s = _trim(np.asarray(s, dtype=np.float64))
        meta.append({'start': round(t, 3), 'end': round(t + len(s) / SR, 3)})
        parts += [s, np.zeros(int(gap * SR))]
        t += len(s) / SR + gap
    parts.append(np.zeros(int((outro - gap) * SR)))
    t += outro - gap
    a = np.concatenate(parts)
    a = a / np.abs(a).max() * 0.9
    wavfile.write(str(wav_out), SR, (a * 32767).astype(np.int16))
    m = {'duration': round(len(a) / SR, 3), 'lines': meta}
    Path(meta_out).write_text(json.dumps(m, indent=1))
    return m
