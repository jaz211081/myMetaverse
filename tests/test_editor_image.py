"""編輯模式的資訊點圖片：上傳、預覽、更換、移除、復原、存檔，以及不能上傳時的畫面。

伺服器是真正的 tools/serve.py --edit，跑在暫存的網站副本上。
"""
import json

import pytest
from PIL import Image

from conftest import tour, two_way_pair, wait_node
from edit_server import EditServer, corner, encode, is_color, quad_image

TEXT = '測試說明'
PREVIEW = "(() => { const m = document.querySelector('#edImagePreview img'); return m ? m.naturalWidth : 0; })()"


@pytest.fixture(scope='module')
def server(tmp_path_factory):
    s = EditServer(tmp_path_factory.mktemp('edit') / 'app', '--edit')
    yield s
    s.close()


@pytest.fixture
def photo(tmp_path):
    """手機直拍的 JPG：像素是橫的，靠 EXIF 方向 6 轉正；帶 GPS。"""
    exif = Image.Exif()
    exif[0x0112] = 6
    exif.get_ifd(0x8825).update({1: 'N', 2: (25.0, 2.0, 1.0)})
    f = tmp_path / '家裡 的照片.JPG'
    f.write_bytes(encode(quad_image(200, 400).transpose(Image.Transpose.ROTATE_90), quality=95, exif=exif))
    return f


def start(page, s, **info):
    """寫好只有一個資訊點的 tour.json，打開編輯頁並選取它。"""
    t = tour()
    a, _ = two_way_pair(t)
    t['nodes'][a].update(initialView={'yaw': 0, 'pitch': 0}, infos=[{'type': 'text', 'yaw': 0, 'pitch': 0, 'text': TEXT, **info}])
    s.tour_file.write_text(json.dumps(t, ensure_ascii=False), encoding='utf-8')
    page.set_viewport_size({'width': 1280, 'height': 720})
    # 代替「另存新檔」視窗：寫回副本的 tour.json
    page.expose_function('pySave', lambda text: s.tour_file.write_text(text, encoding='utf-8', newline='\n') and None)
    page.add_init_script("""window.showSaveFilePicker = async () => ({ name: 'tour.json', createWritable: async () => {
      let t = ''; return { write: async x => { t += x; }, close: () => pySave(t) }; } })""")
    page.goto(f'{s.url}?edit=1&node={a}')
    wait_node(page, a)
    page.click('#editorPanel .ed-item:has-text("ⓘ")')
    return a


def upload(page, file):
    old = page.evaluate("document.querySelector('#edImagePreview img')?.src || ''")
    with page.expect_file_chooser() as fc:
        page.click('#edImageUpload')
    fc.value.set_files(file)
    page.wait_for_function("old => { const m = document.querySelector('#edImagePreview img'); return m && m.src !== old && m.naturalWidth; }", arg=old)


def save(page):
    page.click('text=💾 儲存')
    page.wait_for_selector('.ed-clean')


def saved_info(s, a):
    return json.loads(s.tour_file.read_text(encoding='utf-8'))['nodes'][a]['infos'][0]


def test_upload_preview_save_view(page, server, photo):
    a = start(page, server)
    upload(page, photo)
    assert '未儲存' in page.inner_text('.ed-head')
    save(page)
    info = saved_info(server, a)
    assert info['text'] == TEXT and list(info) == ['type', 'yaw', 'pitch', 'text', 'image']
    im = Image.open(server.images / f"{info['image']}.webp")
    assert im.size == (200, 400) and all(is_color(corner(im, c), c) for c in ('tl', 'tr', 'bl', 'br'))
    assert not im.getexif()

    # 一般模式看得到，也能展開到全螢幕
    page.goto(f'{server.url}?node={a}')
    wait_node(page, a)
    page.evaluate("document.querySelector('#world [data-kind=\"info\"]').emit('click')")
    page.wait_for_function("document.querySelector('.info-box img')?.offsetWidth > 0")
    assert TEXT in page.inner_text('.info-box')
    page.click('.info-image')
    page.wait_for_function("document.querySelector('#lightbox img').offsetWidth > 0")

    # 編輯器讀入再存檔不會弄丟圖片
    page.goto(f'{server.url}?edit=1&node={a}')
    wait_node(page, a)
    page.fill('#editorPanel .ed-field input[type=text]', '改個名字')
    page.keyboard.press('Enter')
    save(page)
    assert saved_info(server, a) == info
    assert page.errors == []


def test_replace_remove_undo_redo(page, server, photo):
    a = start(page, server)

    def image():
        text = page.evaluate("document.querySelector('#edImagePreview img')?.src || ''")
        return text.split('/')[-1]

    def expect_image(name):
        # 編輯面板在按鈕放開後的下一輪才重畫（見 editor.js 的 pressing），所以等到出現同樣的結果，逾時就算沒過
        page.wait_for_function("n => (document.querySelector('#edImagePreview img')?.src || '').split('/').pop() === n", arg=name, timeout=5000)
    upload(page, photo)
    first = image()
    upload(page, photo)
    second = image()
    assert first != second
    page.keyboard.press('Control+z')
    expect_image(first)
    page.keyboard.press('Control+Shift+z')
    expect_image(second)
    page.click('#edImageRemove')
    expect_image('')
    page.keyboard.press('Control+z')
    expect_image(second)
    page.keyboard.press('Control+z')
    page.keyboard.press('Control+z')
    expect_image('')
    page.keyboard.press('Control+y')
    expect_image(first)
    page.click('#edImageRemove')
    save(page)
    assert 'image' not in saved_info(server, a)
    assert (server.images / first).exists() and (server.images / second).exists(), '移除或更換不該刪硬碟上的檔案'
    assert page.errors == []


def test_image_only_and_click_right_after_typing(page, server, photo):
    """清空文字後直接按上傳：第一下就要有反應；存出來只有圖片，資料檢查沒有錯誤。"""
    a = start(page, server)
    page.fill('#edInfoText', '')
    upload(page, photo)
    assert '錯誤 0' in page.inner_text('#editorPanel')
    save(page)
    info = saved_info(server, a)
    assert 'text' not in info and info['image']
    # 圖片也拿掉的話，補回提示文字，資料仍然合法
    page.click('#edImageRemove')
    page.wait_for_function("document.querySelector('#edInfoText')?.value === '（請輸入說明）'", timeout=5000)   # 面板下一輪才重畫
    assert '錯誤 0' in page.inner_text('#editorPanel')
    assert page.errors == []


def test_bad_file_shows_reason(page, server, tmp_path):
    start(page, server)
    before = server.files()
    fake = tmp_path / 'fake.jpg'
    fake.write_text('not an image')
    with page.expect_file_chooser() as fc:
        page.click('#edImageUpload')
    fc.value.set_files(fake)
    page.wait_for_selector('#edImageError')
    assert '不是可以讀取的' in page.inner_text('#edImageError')
    assert server.files() == before
    assert page.is_enabled('#edImageUpload')


def test_deleted_while_uploading(page, server, photo):
    """上傳期間刪掉資訊點：圖片不會跑到別的資訊點上。"""
    start(page, server)
    held = []
    page.route('**/__edit/images*', lambda r: held.append(r))
    with page.expect_file_chooser() as fc:
        page.click('#edImageUpload')
    fc.value.set_files(photo)
    page.wait_for_function("document.querySelector('#edImageUpload').disabled")
    page.click('.ed-detail button.danger:has-text("刪除")')
    page.wait_for_timeout(200)
    held[0].continue_()
    page.wait_for_function("document.querySelector('#toast').textContent.includes('沒有套用')")
    page.keyboard.press('Control+z')
    page.click('#editorPanel .ed-item:has-text("ⓘ")')
    assert page.evaluate("!document.querySelector('#edImagePreview')")


def test_missing_image_preview(page, server):
    start(page, server, image='img_not_here')
    page.wait_for_function("document.querySelector('#edImagePreview')?.innerText.includes('圖片載不到')")
    assert page.is_visible('#edImageRemove') and page.is_visible('#edImageUpload')


def test_without_pillow(page, tmp_path, tmp_path_factory):
    """沒裝 Pillow：伺服器照常啟動，其他編輯功能照常，上傳處說明缺什麼。"""
    fake = tmp_path / 'fake' / 'PIL'
    fake.mkdir(parents=True)
    (fake / '__init__.py').write_text("raise ImportError('no Pillow')")
    s = EditServer(tmp_path / 'app', '--edit', env={'PYTHONPATH': str(fake.parent)})
    try:
        start(page, s)
        assert not page.query_selector('#edImageUpload')
        assert 'Pillow' in page.inner_text('#edImageHelp')
        page.fill('#edInfoText', '還是可以改文字')
        save(page)
        assert '還是可以改文字' in s.tour_file.read_text(encoding='utf-8')
    finally:
        s.close()


@pytest.mark.parametrize('image', [None, 'img_test'], ids=['沒有圖', '有圖'])
def test_static_server_has_no_upload(page, base_url, image):
    """公開網站（沒有上傳接口）就算加 ?edit=1，也沒有上傳按鈕；一般模式照樣看圖。"""
    t = tour()
    a, _ = two_way_pair(t)
    t['nodes'][a]['infos'] = [{'type': 'text', 'yaw': 0, 'pitch': 0, 'text': TEXT, **({'image': image} if image else {})}]
    page.route('**/tour.json*', lambda r: r.fulfill(content_type='application/json', body=json.dumps(t)))
    page.route('**/images/*.webp', lambda r: r.fulfill(content_type='image/webp', body=encode(quad_image(), 'WEBP')))
    page.goto(f'{base_url}?edit=1&node={a}')
    wait_node(page, a)
    page.click('#editorPanel .ed-item:has-text("ⓘ")')
    page.wait_for_selector('#edInfoText')
    assert not page.query_selector('#edImageUpload') and not page.query_selector('#edImageHelp')
    assert '上傳' not in page.inner_text('#editorPanel')
    if image:
        page.wait_for_function(PREVIEW)
        page.goto(f'{base_url}?node={a}')
        wait_node(page, a)
        page.evaluate("document.querySelector('#world [data-kind=\"info\"]').emit('click')")
        page.wait_for_function("document.querySelector('.info-box img')?.offsetWidth > 0")
    assert page.errors == []
