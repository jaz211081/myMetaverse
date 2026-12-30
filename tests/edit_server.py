"""上傳測試用：在暫存資料夾做一份網站副本，跑真正的 tools/serve.py --edit。絕不寫進 repo 的 site/tours。"""
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image

from conftest import EXIT_WITH_PARENT, SITE, _free_port, two_way_pair

ROOT = SITE.parent


def copy_site(dst: Path) -> Path:
    """複製程式與 tour.json；全景圖只帶測試會進去的那個房間與隔壁。"""
    tour_id = json.loads((SITE / 'tours' / 'index.json').read_text(encoding='utf-8'))['default']
    t = json.loads((SITE / 'tours' / tour_id / 'tour.json').read_text(encoding='utf-8'))
    a = two_way_pair(t)[0]
    keep = {t['nodes'][n]['pano'] for n in [a, *(e['to'] for e in t['nodes'][a]['exits'])]}
    shutil.copytree(SITE, dst / 'site', ignore=lambda d, names: [
        n for n in names if n == 'images' or (Path(d).name == 'pano' and n.split('@')[0] not in keep)])
    shutil.copytree(ROOT / 'tools', dst / 'tools', ignore=shutil.ignore_patterns('__pycache__'))
    return dst / 'site'


# 跑真正的 serve.py，但測試被強制中斷時跟著結束
RUN_SERVE = EXIT_WITH_PARENT + """
import runpy, sys
from pathlib import Path
sys.argv = sys.argv[1:]
sys.path.insert(0, str(Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0], run_name='__main__')
"""


class EditServer:
    def __init__(self, folder: Path, *args, env=None):
        self.site = copy_site(folder)
        self.tour_id = json.loads((self.site / 'tours' / 'index.json').read_text(encoding='utf-8'))['default']
        self.tour_file = self.site / 'tours' / self.tour_id / 'tour.json'
        self.images = self.tour_file.parent / 'images'
        self.port = _free_port()
        self.url = f'http://localhost:{self.port}/'
        self.proc = subprocess.Popen(
            [sys.executable, '-c', RUN_SERVE, str(folder / 'tools' / 'serve.py'), '--no-browser', '--port', str(self.port), *args],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, **(env or {})})
        for _ in range(100):
            try:
                urllib.request.urlopen(self.url + 'tours/index.json', timeout=1).close()
                return
            except OSError:
                time.sleep(0.1)
        self.close()
        raise RuntimeError('serve.py 沒有啟動')

    def files(self):
        """整份網站副本的檔案（包含暫存檔），用來確認拒絕時硬碟沒有多出東西。"""
        root = self.site.parent.parent
        return sorted(str(p.relative_to(root)) for p in root.rglob('*') if p.is_file() and '__pycache__' not in p.parts)

    def close(self):
        self.proc.terminate()
        self.proc.wait(10)
        self.proc.stdin.close()


QUADS = {'tl': (220, 30, 30), 'tr': (30, 180, 30), 'bl': (30, 30, 220), 'br': (230, 210, 30)}


def quad_image(w=400, h=200):
    """四個角四種顏色，用來看方向有沒有轉對。"""
    im = Image.new('RGB', (w, h))
    for (x, y), c in {(0, 0): 'tl', (w // 2, 0): 'tr', (0, h // 2): 'bl', (w // 2, h // 2): 'br'}.items():
        im.paste(QUADS[c], (x, y, x + w // 2, y + h // 2))
    return im


def encode(im, fmt='JPEG', **kw):
    out = io.BytesIO()
    im.save(out, fmt, **kw)
    return out.getvalue()


def corner(im, name):
    im = im.convert('RGB')
    x = im.width // 4 if name[1] == 'l' else im.width * 3 // 4
    y = im.height // 4 if name[0] == 't' else im.height * 3 // 4
    return im.getpixel((x, y))


def is_color(rgb, name):
    return all(abs(a - b) < 40 for a, b in zip(rgb, QUADS[name]))
