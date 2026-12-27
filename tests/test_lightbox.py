"""全螢幕圖片：完整顯示、三種關法、開著時後面的場景與鍵盤都不能操作。"""
import pytest

from info_helpers import (OPEN, SHORT, WITH_TEXT, box, center, click_icon, close_btn, each_size, frames, hittable,
                          open_room, photo, rect, serve_image, settle, wait_loaded)


def test_lightbox_missing_image(page, base_url):
    """說明框載到了、全螢幕時卻載不到（例如斷線）：顯示提示，X 仍按得到。"""
    size = (390, 844)
    open_room(page, base_url, size, [(195, 422, SHORT)])
    serve_image(page, None)()
    page.evaluate("import('/js/core/events.js').then(m => m.emit('image:open', { url: 'tours/x/images/none.webp', alt: '' }))")
    page.wait_for_function("document.querySelector('.lightbox-note').textContent.includes('圖片載不到')")
    page.mouse.click(*center(rect(page, '#lightbox .close-button')))
    assert not page.evaluate(OPEN)


def open_lightbox(page, i=0):
    page.click(f'{box(i)} .info-image')
    page.wait_for_function("(() => { const m = document.querySelector('#lightbox img'); return m.naturalWidth && m.offsetWidth; })()")


@each_size
@pytest.mark.parametrize('shape', [(1600, 900), (600, 1600), (200, 100)], ids=['橫圖', '直圖', '小圖'])
def test_lightbox_shows_whole_image_and_closes(page, base_url, size, shape):
    w, h = size
    serve_image(page, photo(*shape))()
    open_room(page, base_url, size, [(w / 2, h * 0.4, WITH_TEXT), (w / 2, h * 0.75, SHORT)])
    click_icon(page, 1)
    click_icon(page, 0)
    wait_loaded(page)

    def state():
        return page.evaluate("[T.view(), T.boxes(), T.rect('.info-box[data-index=\"0\"]'), T.rect('.info-box[data-index=\"1\"]')]")
    before = state()
    closers = [
        lambda: page.mouse.click(*center(rect(page, '#lightbox .close-button'))),
        lambda: page.keyboard.press('Escape'),
        lambda: page.mouse.click(5, h - 5),         # 圖片外的空白處
    ]
    for close in closers:
        open_lightbox(page)
        assert rect(page, '#lightbox') == [0, 0, w, h], '沒有蓋滿視窗'
        l, t, r, b = rect(page, '#lightbox img')
        assert l >= 0 and t >= 0 and r <= w and b <= h, '圖片被裁切'
        assert abs((r - l) / (b - t) - shape[0] / shape[1]) < 0.03, '圖片變形'
        assert w - (r - l) <= 26 or h - (b - t) <= 26, '沒有盡量放大'
        assert hittable(page, '#lightbox .close-button')
        page.mouse.click((l + r) / 2, (t + b) / 2)  # 點圖片本身不會關
        assert page.evaluate(OPEN)
        close()
        page.wait_for_function(f"!{OPEN}")
        frames(page)
        assert state() == before
    assert page.errors == []


@each_size
def test_lightbox_blocks_everything_behind(page, base_url, size):
    w, h = size
    serve_image(page, photo())()
    a, _ = open_room(page, base_url, size, [(w / 2, h * 0.4, WITH_TEXT)], door=(w / 2, h * 0.9))
    click_icon(page)
    wait_loaded(page)
    before = page.evaluate("[T.view(), T.boxes(), T.scene.camera.fov]")
    open_lightbox(page)
    for sel in ['#teleportBtn', '#hideBtn', '#aiBtn', close_btn(0)]:
        assert not hittable(page, sel), f'{sel} 還點得到'
    # 拖曳：空白處、圖片上
    for y in (h - 6, h / 2):
        page.mouse.move(w / 2, y)
        page.mouse.down()
        page.mouse.move(w / 2 - 80, y - 40, steps=4)
        page.mouse.up()
        assert page.evaluate(OPEN), '拖曳不該關掉圖片'
    page.mouse.wheel(0, 300)
    page.evaluate("window.keysBehind = 0; for (const t of ['keydown', 'keyup']) document.addEventListener(t, () => keysBehind++)")
    for key in ['h', 'H', 'w', 'a', 's', 'd', 'f', 'ArrowLeft', 'ArrowUp', 'Delete']:
        page.keyboard.press(key)
    assert page.evaluate("keysBehind") == 0
    settle(page)
    assert page.evaluate("[T.view(), T.boxes(), T.scene.camera.fov]") == before
    assert page.text_content('#hideBtn') == '隱藏標示'
    page.keyboard.press('Escape')
    page.wait_for_function(f"!{OPEN}")
    assert page.evaluate("T.boxes()") == [0] and page.evaluate("document.documentElement.dataset.node") == a
    page.keyboard.press('h')                         # 關掉後鍵盤恢復正常
    assert page.evaluate("T.boxes()") == []


def test_lightbox_on_touch(browser, base_url):
    size = (390, 844)
    ctx = browser.new_context(viewport={'width': size[0], 'height': size[1]}, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    try:
        serve_image(page, photo())()
        open_room(page, base_url, size, [(195, 422, WITH_TEXT)])
        p = page.evaluate("T.anchor(0)")
        page.touchscreen.tap(p['x'], p['y'])
        wait_loaded(page)
        view = page.evaluate("T.view()")
        for target in [lambda: center(rect(page, '#lightbox .close-button')), lambda: (195, 800)]:
            page.touchscreen.tap(*center(rect(page, f'{box()} .info-image')))
            page.wait_for_function("document.querySelector('#lightbox img').offsetWidth > 0")
            page.touchscreen.tap(*target())
            page.wait_for_function(f"!{OPEN}")
        assert page.evaluate("T.view()") == view and page.evaluate("T.boxes()") == [0]
    finally:
        ctx.close()


def test_back_button_closes_lightbox(page, base_url):
    """看圖時按上一頁：換房前先關掉全螢幕圖。"""
    size = (1000, 600)
    serve_image(page, photo())()
    a, b = open_room(page, base_url, size, [(500, 300, WITH_TEXT)])
    page.evaluate(f"import('/js/core/events.js').then(m => m.emit('navigate', {{ to: '{b}', via: 'teleport' }}))")
    page.wait_for_function(f"document.documentElement.dataset.node === '{b}'")
    page.evaluate(f"import('/js/core/events.js').then(m => m.emit('navigate', {{ to: '{a}', via: 'teleport' }}))")
    page.wait_for_function(f"document.documentElement.dataset.node === '{a}'")
    frames(page)
    click_icon(page)
    wait_loaded(page)
    open_lightbox(page)
    page.go_back()
    page.wait_for_function(f"document.documentElement.dataset.node === '{b}'")
    assert not page.evaluate(OPEN) and page.evaluate("T.boxes()") == []
