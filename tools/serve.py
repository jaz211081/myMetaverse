"""本機伺服器：提供 site/，並用瀏覽器打開。編輯模式的捷徑是根目錄的「編輯.bat」。

用法：
    python tools/serve.py              # 一般瀏覽
    python tools/serve.py --edit       # 編輯模式（?edit=1）
    python tools/serve.py --port 9000 --no-browser

和 `python -m http.server` 的差別：
- 只開放本機（127.0.0.1），區網的其他人連不進來。
- 不讓瀏覽器快取：編輯器存檔後重新整理，一定拿到最新的 tour.json。
- 明確指定 .js 等的 MIME 類型（有些 Windows 登錄檔把 .js 設成 text/plain，ES modules 會載入失敗）。
- 預設連接埠被占用時自動往後找。
"""
import argparse
import functools
import http.server
import json
import socket
import sys
import threading
import webbrowser
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / 'site'


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        '.js': 'text/javascript',
        '.json': 'application/json',
        '.css': 'text/css',
        '.webp': 'image/webp',
        '.glb': 'model/gltf-binary',
    }

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def log_message(self, fmt, *args):  # 只印錯誤，不洗版
        if args and str(args[1]).startswith(('4', '5')):
            sys.stderr.write('  ' + (fmt % args) + '\n')


def tour_ids() -> list:
    try:
        return [t['id'] for t in json.loads((SITE / 'tours' / 'index.json').read_text(encoding='utf-8'))['tours']]
    except (OSError, ValueError, KeyError):
        return ['<導覽 id>']


def port_in_use(port: int) -> bool:
    # 光試 bind 不夠：Windows 上別的程式綁在 0.0.0.0／:: 時，仍可以再綁 127.0.0.1 的同一個埠，
    # 結果兩個伺服器搶同一個網址。所以先試著連線，有人回應就算占用。
    for host in ('127.0.0.1', '::1'):
        try:
            socket.create_connection((host, port), timeout=0.3).close()
            return True
        except OSError:
            pass
    with socket.socket() as s:
        try:
            s.bind(('127.0.0.1', port))
            return False
        except OSError:
            return True


def free_port(start: int) -> int:
    for port in range(start, start + 50):
        if not port_in_use(port):
            return port
    sys.exit(f'{start}～{start + 49} 的連接埠都被占用了')


def main() -> None:
    ap = argparse.ArgumentParser(description='提供 site/ 的本機伺服器')
    ap.add_argument('--edit', action='store_true', help='打開編輯模式')
    ap.add_argument('--port', type=int, default=8765, help='起始連接埠（預設 8765）')
    ap.add_argument('--no-browser', action='store_true', help='不要自動打開瀏覽器')
    args = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # 輸出導到檔案時也立刻寫出

    port = free_port(args.port)
    if port != args.port:
        print(f'  連接埠 {args.port} 已被占用（可能已經開過一次），改用 {port}。')
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', port), functools.partial(Handler, directory=str(SITE)))
    url = f'http://localhost:{port}/' + ('?edit=1' if args.edit else '')

    print()
    print(f'  網站已啟動：{url}')
    if args.edit:
        print('  編輯模式建議用 Chrome 或 Edge（可以直接存回 tour.json；其他瀏覽器會改成下載）。')
        for tour_id in tour_ids():
            print(f'  第一次存檔請選：{SITE / "tours" / tour_id / "tour.json"}')
    print('  結束：關閉這個視窗，或按 Ctrl+C。')
    print()
    if not args.no_browser:
        threading.Timer(0.6, webbrowser.open, [url]).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('已關閉伺服器。')


if __name__ == '__main__':
    main()
