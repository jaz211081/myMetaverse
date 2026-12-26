"""測試共用設定：在背景用 http.server 提供 site/，並啟動無頭 Chromium。

使用者正在用編輯模式調整空間（node 會改名、刪除），所以測試不寫死 node id，
一律用 tour() / two_way_pair() 從目前的 tour.json 挑。
"""
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parent.parent / 'site'


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


# 等同 python -m http.server，只把等待佇列從預設的 5 加大：瀏覽器同時抓多個 JS 模組、電腦又忙的時候，
# 佇列滿了 Windows 會直接拒絕連線（ERR_CONNECTION_REFUSED），頁面載不完，測試偶發失敗。
_SERVER = """
import sys, http.server as h
class Server(h.ThreadingHTTPServer):
    request_queue_size = 128
Server(('127.0.0.1', int(sys.argv[1])), h.SimpleHTTPRequestHandler).serve_forever()
"""


@pytest.fixture(scope='session')
def base_url():
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, '-c', _SERVER, str(port)],
        cwd=SITE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(('127.0.0.1', port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield f'http://127.0.0.1:{port}/'
    proc.terminate()


@pytest.fixture(scope='session')
def browser():
    with sync_playwright() as p:
        # 無 GPU 環境（CI）用軟體 WebGL
        b = p.chromium.launch(args=['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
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
