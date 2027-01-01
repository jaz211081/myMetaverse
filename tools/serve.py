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
- --edit 時多一個圖片上傳接口（POST /__edit/images?tour=<導覽 id>，處理在 tools/image_upload.py）。
  只接受本機編輯頁送來的要求：檢查 Host（擋 DNS rebinding）與 Origin（擋其他網站）。
"""
import argparse
import functools
import http.server
import json
import socket
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

import image_upload

SITE = Path(__file__).resolve().parent.parent / 'site'


class Handler(http.server.SimpleHTTPRequestHandler):
    edit = False                   # --edit 才開放上傳
    timeout = 60                   # 送到一半不動的連線不要一直占著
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
        if self.edit:              # 編輯頁靠這個標頭知道能不能上傳（公開網站沒有，就不顯示上傳按鈕）
            self.send_header('X-Edit-Upload', 'ready' if image_upload.READY else 'no-pillow')
            self.send_header('X-Edit-Upload-Max', str(image_upload.MAX_BYTES))
        super().end_headers()

    def local_names(self) -> set:
        port = self.server.server_address[1]
        return {f'localhost:{port}', f'127.0.0.1:{port}'}

    def host_ok(self) -> bool:
        # DNS rebinding：別的網域可以把自己指到 127.0.0.1，但 Host 會是那個網域
        hosts = self.headers.get_all('Host') or []
        return len(hosts) == 1 and hosts[0].lower() in self.local_names()

    def do_GET(self):
        if self.host_ok():
            super().do_GET()
        else:
            self.send_error(403)

    def do_HEAD(self):
        if self.host_ok():
            super().do_HEAD()
        else:
            self.send_error(403)

    def do_POST(self):
        self.unread = 0
        try:
            status, body = 200, {'image': self.upload()}
        except image_upload.UploadError as e:
            status, body = e.status, {'error': str(e)}
        except OSError as e:
            sys.stderr.write(f'  圖片寫入失敗：{e}\n')
            status, body = 500, {'error': '圖片存不進專案資料夾（磁碟滿了，或檔案被其他程式占用）'}
        self.drain()
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def upload(self) -> str:
        fail = image_upload.UploadError
        lengths = self.headers.get_all('Content-Length') or []
        if len(lengths) == 1 and lengths[0].isascii() and lengths[0].isdigit():
            self.unread = int(lengths[0])
        url = urllib.parse.urlsplit(self.path)
        if not self.edit or url.path != '/__edit/images':
            raise fail(404, '沒有這個功能')
        origins = self.headers.get_all('Origin') or []
        if not self.host_ok() or len(origins) != 1 or origins[0] not in {f'http://{n}' for n in self.local_names()}:
            raise fail(403, '只接受本機編輯頁的上傳')
        if not image_upload.READY:
            raise fail(503, '這台電腦的 Python 沒有圖片處理套件 Pillow（或版本太舊），不能上傳')
        if self.headers.get('Transfer-Encoding') or not self.unread:
            raise fail(411, '沒有收到圖片')
        if self.unread > image_upload.MAX_BYTES:
            raise fail(413, f'檔案太大（上限 {image_upload.MAX_BYTES // 1024 // 1024} MB）')
        tours = urllib.parse.parse_qs(url.query).get('tour', [])
        tour_id = tours[0] if len(tours) == 1 else ''
        image_upload.images_dir(SITE, tour_id, tour_ids())     # 先確認導覽，再收檔案
        size = self.unread
        try:
            data = self.rfile.read(size)
        except OSError:            # 傳到一半斷線或停住
            data = b''
        self.unread = 0
        if len(data) != size:
            raise fail(400, '圖片沒有傳完，請再試一次')
        return image_upload.save_upload(SITE, tour_id, tour_ids(), data)

    def drain(self):
        # 沒讀完就關連線，瀏覽器會收到「連線中斷」而不是錯誤訊息；太大的就不等了
        left = min(self.unread, 2 * image_upload.MAX_BYTES)
        try:
            while left > 0:
                chunk = self.rfile.read(min(left, 1 << 16))
                if not chunk:
                    break
                left -= len(chunk)
        except OSError:
            pass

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
    Handler.edit = args.edit
    http.server.ThreadingHTTPServer.request_queue_size = 128  # 預設 5：電腦忙時會拒絕連線，頁面少了程式檔就開不起來
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', port), functools.partial(Handler, directory=str(SITE)))
    url = f'http://localhost:{port}/' + ('?edit=1' if args.edit else '')

    print()
    print(f'  網站已啟動：{url}')
    if args.edit:
        if not image_upload.READY:
            print('  注意：這個 Python 沒有圖片處理套件 Pillow（或版本太舊），資訊點不能上傳圖片（其他功能照常）。')
            print(f'  安裝方式："{sys.executable}" -m pip install --upgrade Pillow，裝好後重開。')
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
