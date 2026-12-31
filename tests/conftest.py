"""測試共用設定：在背景用 http.server 提供 site/，並啟動無頭 Chromium。

使用者正在用編輯模式調整空間（node 會改名、刪除），所以測試不寫死 node id，
一律用 tour() / two_way_pair() 從目前的 tour.json 挑。
"""
import functools
import json
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parent.parent / 'site'


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


# 放在測試用伺服器程式的最前面：測試被強制中斷時，伺服器也跟著結束，不會留在背景。
# 測試程序握著伺服器 stdin 的另一端，不管怎麼結束，系統都會把它關掉，這裡就讀到結尾。啟動時要給 stdin=PIPE
EXIT_WITH_PARENT = """
import os, threading
def _watch():
    while os.read(0, 1):
        pass
    os._exit(0)
threading.Thread(target=_watch, daemon=True).start()
"""

# 等同 python -m http.server，只把等待佇列從預設的 5 加大：瀏覽器同時抓多個 JS 模組、電腦又忙的時候，
# 佇列滿了 Windows 會直接拒絕連線（ERR_CONNECTION_REFUSED），頁面載不完，測試偶發失敗。
_SERVER = """
import sys, http.server as h
class Server(h.ThreadingHTTPServer):
    request_queue_size = 128
class Handler(h.SimpleHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'          # 連線重複使用，理由見 tools/serve.py
    disable_nagle_algorithm = True
Server(('127.0.0.1', int(sys.argv[1])), Handler).serve_forever()
"""


@pytest.fixture(scope='session')
def base_url():
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, '-c', EXIT_WITH_PARENT + _SERVER, str(port)],
        cwd=SITE, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                socket.create_connection(('127.0.0.1', port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        yield f'http://127.0.0.1:{port}/'
    finally:                       # 提早收尾（例如別的腳本借用這個 fixture 後呼叫 close()）也要關
        proc.terminate()
        proc.wait(10)
        proc.stdin.close()


@pytest.fixture(scope='session')
def browser():
    with sync_playwright() as p:
        # 由 ANGLE 選用軟體繪圖。直接指定 --use-gl=swiftshader 會讓新版
        # Chromium 在啟動時重選後端，空白 WebGL2 畫布也可能遺失上下文。
        b = p.chromium.launch(args=['--use-gl=angle', '--use-angle=swiftshader',
                                    '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        yield b
        b.close()


@pytest.fixture
def page(browser):
    ctx = browser.new_context(viewport={'width': 1000, 'height': 600})
    pg = ctx.new_page()
    pg.errors = []
    pg.on('pageerror', lambda e: pg.errors.append(str(e)))
    pg.on('console', lambda m: pg.errors.append(m.text) if m.type == 'error' else None)
    yield pg
    ctx.close()


def tour():
    """預設導覽目前的 tour.json（工作目錄裡的版本，也就是測試伺服器提供的版本）。"""
    tour_id = json.loads((SITE / 'tours' / 'index.json').read_text(encoding='utf-8'))['default']
    return json.loads((SITE / 'tours' / tour_id / 'tour.json').read_text(encoding='utf-8'))


def photos_only():
    """現在的導覽拿掉 3D 資料：只有環景的房子。"""
    t = tour()
    t.pop('spaces', None)
    for n in t['nodes'].values():
        for k in ('space', 'eye', 'panoYaw', 'photoEye', 'photoUp'):
            n.pop(k, None)
        for e in n.get('exits', []):
            e.pop('at', None)
    return t


def two_way_pair(t=None):
    """找一對互相有出口的 node (a, b)：a 有通往 b 的出口，b 也有通往 a 的出口。"""
    t = t or tour()
    nodes = t['nodes']
    for a, n in nodes.items():
        for ex in n.get('exits', []):
            b = ex['to']
            if b != a and b in nodes and any(e['to'] == a for e in nodes[b].get('exits', [])):
                return a, b
    pytest.skip('tour.json 裡沒有互相連通的兩個 node')


def wait_node(pg, node_id, timeout=20000):
    """等到 main.js 標記已進入 node_id。"""
    pg.wait_for_function(f"document.documentElement.dataset.node === {node_id!r}", timeout=timeout)


def apart(fn, *args, **kw):
    """在另一條執行緒跑會自己開瀏覽器的工具：同一條執行緒裡，整套測試共用的瀏覽器開著時不能再開一個。"""
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(fn, *args, **kw).result()


def own_browser(test):
    """整個測試搬到另一條執行緒：給測試裡自己開瀏覽器、又呼叫很多次的用（見 apart）。"""
    @functools.wraps(test)
    def run(*args, **kw):
        return apart(test, *args, **kw)
    return run


# 只看下載了什麼、算面數的測試用：WebGL 照常載入模型和貼圖，但「畫到螢幕上」的指令直接略過。
# 軟體繪圖畫一幀整棟房子要好幾秒，這些測試不看畫面；three.js 自己數的面數和次數不受影響。
# 畫到離屏的（環境反射圖、地板倒影）照畫。要看畫面的那一段先設 window.drawing = true。
SKIP_DRAWING = """for (const c of [window.WebGL2RenderingContext, window.WebGLRenderingContext]) if (c) {
  const bind = c.prototype.bindFramebuffer;
  c.prototype.bindFramebuffer = function (target, buffer) { if (target !== 0x8CA8) this.offscreen = !!buffer; bind.call(this, target, buffer); };       // 0x8CA8 是只讀的那一個
  for (const k of ['drawElements', 'drawArrays', 'drawElementsInstanced', 'drawArraysInstanced', 'drawRangeElements']) {
    const draw = c.prototype[k];
    if (draw) c.prototype[k] = function (...a) { if (window.drawing || this.offscreen) draw.apply(this, a); };
  }
}"""
