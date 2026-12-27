"""圖片上傳接口（tools/serve.py --edit）：正常轉檔，以及各種該拒絕的要求（拒絕時硬碟不能多出檔案）。"""
import http.client
import io
import json
import re
import socket
import struct
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image

from edit_server import QUADS, ROOT, EditServer, corner, encode, is_color, quad_image

sys.path.insert(0, str(ROOT / 'tools'))
import image_upload  # noqa: E402


@pytest.fixture(scope='module')
def server(tmp_path_factory):
    s = EditServer(tmp_path_factory.mktemp('edit') / 'app', '--edit')
    yield s
    s.close()


def post(s, body, tour=None, path=None, headers=None, drop=()):
    """送一個上傳要求；headers 覆蓋預設標頭，drop 拿掉某些標頭。"""
    h = {'Host': f'localhost:{s.port}', 'Origin': f'http://localhost:{s.port}', 'Content-Length': str(len(body)), **(headers or {})}
    c = http.client.HTTPConnection('127.0.0.1', s.port, timeout=60)
    c.putrequest('POST', path or f'/__edit/images?tour={s.tour_id if tour is None else tour}', skip_host=True, skip_accept_encoding=True)
    for k, v in h.items():
        if k not in drop:
            c.putheader(k, v)
    c.endheaders()
    c.send(body)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, json.loads(data)


def upload_ok(s, body, **kw):
    status, j = post(s, body, **kw)
    assert status == 200, j
    f = s.images / f"{j['image']}.webp"
    im = Image.open(f)
    im.load()
    assert im.format == 'WEBP' and f.stat().st_size <= 1024 * 1024
    return f, im


def assert_rejected(s, before, result, *statuses):
    status, j = result
    assert status in statuses, (status, j)
    assert j['error'] and 'image' not in j
    assert s.files() == before, '拒絕了卻留下檔案'


@pytest.mark.parametrize('orientation', range(1, 9))
def test_phone_photo_is_upright_and_clean(server, orientation):
    """帶方向與 GPS 的 JPG：轉完方向正確，而且完全沒有中繼資料。"""
    want = quad_image()
    # 做出「照這個方向值轉正後會等於 want」的原始像素
    T = Image.Transpose
    inverse = {1: None, 2: T.FLIP_LEFT_RIGHT, 3: T.ROTATE_180, 4: T.FLIP_TOP_BOTTOM,
               5: T.TRANSPOSE, 6: T.ROTATE_90, 7: T.TRANSVERSE, 8: T.ROTATE_270}[orientation]
    raw = want.transpose(inverse) if inverse is not None else want
    exif = Image.Exif()
    exif[0x0112] = orientation
    exif[0x010F] = 'SecretCamera'
    exif.get_ifd(0x8825).update({1: 'N', 2: (25.0, 2.0, 1.0), 3: 'E', 4: (121.0, 30.0, 1.0)})
    body = encode(raw, quality=95, exif=exif, comment=b'SecretComment')
    assert Image.open(io.BytesIO(body)).getexif().get_ifd(0x8825), '測試圖本身應該帶 GPS'
    f, im = upload_ok(server, body)
    assert im.size == (400, 200)
    for name in QUADS:
        assert is_color(corner(im, name), name), f'方向 {orientation}：{name} 角顏色不對'
    data = f.read_bytes()
    assert not im.getexif() and not {'exif', 'xmp', 'icc_profile'} & set(im.info)
    assert not any(tag in data for tag in (b'EXIF', b'XMP ', b'ICCP', b'Secret'))


def test_formats_and_sizes(server):
    f, im = upload_ok(server, encode(quad_image(6000, 3000), quality=80))
    assert im.size == (2048, 1024)
    _, im = upload_ok(server, encode(quad_image(), 'WEBP', xmp=b'<x>Secret</x>', exif=b'Exif\0\0Secret'))
    assert not {'exif', 'xmp'} & set(im.info)
    clear = quad_image().convert('RGBA')
    clear.putpixel((0, 0), (0, 0, 0, 0))
    _, im = upload_ok(server, encode(clear, 'PNG'))
    assert im.mode == 'RGBA'
    for mode in ('L', 'P', '1', 'LA', 'I;16'):
        upload_ok(server, encode(quad_image().convert('L').convert(mode) if mode == 'I;16' else quad_image().convert(mode), 'PNG'))
    upload_ok(server, encode(quad_image().convert('CMYK')))
    noise = Image.effect_noise((3000, 3000), 120).convert('RGB')     # 最難壓縮的內容也要在 1MB 內
    upload_ok(server, encode(noise, quality=95))


def test_same_name_never_overwrites(server):
    first, _ = upload_ok(server, encode(quad_image()))
    kept = first.read_bytes()
    with ThreadPoolExecutor(4) as ex:                                # 同時上傳同一張
        names = {f.name for f, _ in ex.map(lambda _: upload_ok(server, encode(quad_image())), range(6))}
    assert len(names) == 6 and first.name not in names
    assert first.read_bytes() == kept


def test_name_collision_and_interrupted_write(tmp_path, monkeypatch):
    """剛好產生同樣的檔名：換一個名字；寫到一半失敗：不留下任何檔案。"""
    ids = iter(['img_a', 'img_a', 'img_b'])
    monkeypatch.setattr(image_upload, 'new_id', lambda: next(ids))
    assert image_upload.write_new(tmp_path, b'one') == 'img_a'
    assert image_upload.write_new(tmp_path, b'two') == 'img_b'
    assert (tmp_path / 'img_a.webp').read_bytes() == b'one'

    def broken(_):
        raise OSError('disk full')
    monkeypatch.setattr(image_upload.os, 'fsync', broken)
    with pytest.raises(OSError):
        image_upload.write_new(tmp_path, b'three')
    assert sorted(p.name for p in tmp_path.iterdir()) == ['img_a.webp', 'img_b.webp']


def test_rejects_other_origins_and_hosts(server):
    body, before, p = encode(quad_image()), server.files(), server.port
    for origin in ['https://evil.example', 'null', '', f'http://localhost:{p + 1}', f'https://localhost:{p}',
                   f'http://localhost:{p}.evil.example', f'http://evil.example:{p}']:
        assert_rejected(server, before, post(server, body, headers={'Origin': origin}), 403)
    assert_rejected(server, before, post(server, body, drop=['Origin']), 403)
    # DNS rebinding：網域指到 127.0.0.1，Origin 與 Host 都是攻擊者的網域
    for host in [f'evil.example:{p}', 'localhost', f'localhost:{p + 1}', '']:
        assert_rejected(server, before, post(server, body, headers={'Host': host}), 403)
        assert_rejected(server, before, post(server, body, headers={'Host': host, 'Origin': f'http://{host}'}), 403)
    c = http.client.HTTPConnection('127.0.0.1', p, timeout=10)       # 讀取也一樣（資料夾清單會列出沒公開的照片）
    c.request('GET', '/tours/index.json', headers={'Host': f'evil.example:{p}'})
    assert c.getresponse().status == 403


def test_only_listens_on_loopback(server):
    addresses = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)} - {'127.0.0.1'}
    for a in addresses:
        with pytest.raises(OSError):
            socket.create_connection((a, server.port), timeout=1).close()


def test_rejects_fake_and_broken_images(server):
    before, jpg, png = server.files(), encode(quad_image()), encode(quad_image(), 'PNG')
    for bad in [b'just text, renamed to .jpg', b'\x00' * 500, jpg[:len(jpg) // 2], png[:len(png) // 2],
                b'\xff\xd8\xff' + b'x' * 200, encode(quad_image(), 'GIF'), encode(quad_image(), 'BMP'),
                b'<svg xmlns="http://www.w3.org/2000/svg"></svg>']:
        assert_rejected(server, before, post(server, bad), 415)


def huge_png(w, h):
    """檔案很小、宣告的像素很大的 PNG（解壓縮炸彈）。"""
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b'\0' * 1000)) + chunk(b'IEND', b''))


def test_rejects_too_large(server):
    before = server.files()
    for w, h in [(12000, 10000), (60000, 60000)]:
        assert_rejected(server, before, post(server, huge_png(w, h)), 413)
    # 只宣告很大、不真的送：要立刻拒絕而不是等著收
    s = socket.create_connection(('127.0.0.1', server.port), timeout=20)
    s.sendall((f'POST /__edit/images?tour={server.tour_id} HTTP/1.1\r\nHost: localhost:{server.port}\r\n'
               f'Origin: http://localhost:{server.port}\r\nContent-Length: {image_upload.MAX_BYTES + 1}\r\n\r\n').encode())
    s.shutdown(socket.SHUT_WR)
    assert b' 413 ' in s.recv(200)
    s.close()
    assert_rejected(server, before, post(server, b'x' * (image_upload.MAX_BYTES + 1)), 413)
    # 沒有長度、長度不合理、沒傳完
    for headers, drop in [({}, ['Content-Length']), ({'Content-Length': '-5'}, []), ({'Content-Length': 'abc'}, []), ({}, [])]:
        assert_rejected(server, before, post(server, b'', headers=headers, drop=drop), 411)
    s = socket.create_connection(('127.0.0.1', server.port), timeout=20)
    s.sendall((f'POST /__edit/images?tour={server.tour_id} HTTP/1.1\r\nHost: localhost:{server.port}\r\n'
               f'Origin: http://localhost:{server.port}\r\nContent-Length: 5000\r\n\r\n').encode() + encode(quad_image())[:900])
    s.shutdown(socket.SHUT_WR)
    assert b' 400 ' in s.recv(200)
    s.close()
    assert server.files() == before


def test_rejects_path_escape(server):
    body, before, good = encode(quad_image()), server.files(), server.tour_id
    for tour in ['', '..', '.', '../tours/' + good, '..%2f..', '%2e%2e%5c%2e%2e', '..%5c' + good, '%252e%252e%252f', 'C:', 'C:%5cWindows',
                 '%2fetc', good + '%2f..%2f' + good, good + '%5cpano', good + '%00', good + '.', good + '%20', good + ':x',
                 'con', 'NUL', 'com1', 'aux.txt', good.upper(), 'no-such-tour', good + '&tour=' + good]:
        assert_rejected(server, before, post(server, body, tour=tour), 400)
    for path in ['/__edit/../__edit/images', f'/tours/{good}/images/x.webp', f'/tours/{good}/tour.json', '/__edit/images/..%5cx', '/']:
        assert_rejected(server, before, post(server, body, path=f'{path}?tour={good}'), 404)
    # 客戶端給的檔名完全不採用
    f, _ = upload_ok(server, body, path=f'/__edit/images?tour={good}&name=..%5c..%5cevil.webp', headers={'X-File-Name': '../../evil'})
    assert re.fullmatch(r'img_\d{8}-\d{6}_[0-9a-f]{6}\.webp', f.name)
    assert sorted(set(server.files()) - set(before)) == [str(f.relative_to(server.site.parent.parent))]


def test_rejects_linked_images_folder(tmp_path):
    """images 是指到別處的連結時不寫。"""
    site, outside = tmp_path / 'site', tmp_path / 'outside'
    (site / 'tours' / 't1').mkdir(parents=True)
    (site / 'tours' / 't1' / 'tour.json').write_text('{}')
    outside.mkdir()
    link = site / 'tours' / 't1' / 'images'
    if sys.platform == 'win32':
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(outside)], check=True, capture_output=True)
    else:
        link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(image_upload.UploadError):
        image_upload.save_upload(site, 't1', ['t1'], encode(quad_image()))
    assert list(outside.iterdir()) == []


def test_closed_without_edit_flag(tmp_path):
    s = EditServer(tmp_path / 'app')
    try:
        before = s.files()
        assert_rejected(s, before, post(s, encode(quad_image())), 404)
        c = http.client.HTTPConnection('localhost', s.port, timeout=10)
        c.request('HEAD', '/tours/index.json')
        assert c.getresponse().getheader('X-Edit-Upload') is None
    finally:
        s.close()


def test_new_folder_visible_to_git():
    """新圖要能被 git 看到：不可以被 .gitignore 或本機的 .git/info/exclude 排除；上傳中的暫存檔則要排除。"""
    def ignored(name):
        r = subprocess.run(['git', 'check-ignore', '-v', f'site/tours/any-tour/images/{name}'], cwd=ROOT, capture_output=True, text=True)
        if r.returncode not in (0, 1):
            pytest.skip('沒有 git')
        return r.stdout
    assert ignored('img_20260101-000000_abcdef.webp') == ''
    assert ignored('.0123456789abcdef.part')
