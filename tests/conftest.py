"""測試共用設定：在背景用 http.server 提供 site/，並啟動無頭 Chromium。"""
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


@pytest.fixture(scope='session')
def base_url():
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, '-m', 'http.server', str(port), '--bind', '127.0.0.1'],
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


def wait_node(pg, node_id, timeout=20000):
    """等到 main.js 標記已進入 node_id。"""
    pg.wait_for_function(f"document.documentElement.dataset.node === {node_id!r}", timeout=timeout)
