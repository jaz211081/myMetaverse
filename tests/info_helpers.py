"""資訊點說明框測試的共用工具（test_info*.py、test_lightbox.py）。

資訊點與門的位置在測試裡自己排（攔截 tour.json 改掉），說明文字一律是自編的，
這樣不受使用者改資料影響，也不會把真實說明文字印進測試輸出。
"""
import json
import math

import pytest

from conftest import photos_only, tour, two_way_pair, wait_node
from edit_server import encode, quad_image

SIZES = [(1000, 600), (390, 844), (844, 390)]
each_size = pytest.mark.parametrize('size', SIZES, ids=['桌面', '手機直向', '手機橫向'])
TAN = math.tan(math.radians(75 / 2))             # 垂直視野 75°
SHORT = '測試說明'
LONG = '這是一段測試用的長說明。' * 60

# 測試頁內的量測工具：投影自己算（用相機矩陣），不靠被測的程式
HELPERS = """
window.T = {
  scene: document.querySelector('a-scene'),
  lc: document.querySelector('#camera').components['look-controls'],
  icon: i => document.querySelector(`#world [data-kind="info"][data-index="${i}"]`),
  anchor(i) {
    const v = T.icon(i).object3D.getWorldPosition(new THREE.Vector3());
    const cam = T.scene.camera, r = T.scene.canvas.getBoundingClientRect();
    const front = v.clone().applyMatrix4(cam.matrixWorldInverse).z < 0;
    v.project(cam);
    return { x: r.left + (v.x + 1) / 2 * r.width, y: r.top + (1 - v.y) / 2 * r.height, front };
  },
  iconShown: i => T.icon(i).object3D.visible && T.icon(i).classList.contains('hotspot'),
  rect(sel) { const r = document.querySelector(sel).getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; },
  boxShown: i => !!document.querySelector(`.info-box[data-index="${i}"]`)?.checkVisibility({ visibilityProperty: true }),
  boxes: () => [...document.querySelectorAll('.info-box')].map(b => Number(b.dataset.index)).sort(),
  // 每個元素中心點到的是不是它自己
  hittable(sel) {
    const e = document.querySelector(sel), r = e.getBoundingClientRect();
    return e.contains(document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2));
  },
  view: () => [T.lc.yawObject.rotation.y, T.lc.pitchObject.rotation.x].map(v => v * 180 / Math.PI),
};
"""


def direction(size, x, y):
    """進房視角是 yaw 0 / pitch 0 時，螢幕上 (x, y) 對應的全景圖方向。"""
    w, h = size
    dx, dy = (2 * x / w - 1) * TAN * w / h, (1 - 2 * y / h) * TAN
    return {'yaw': math.degrees(math.atan(dx)), 'pitch': math.degrees(math.atan2(dy, math.hypot(1, dx)))}


def open_room(page, base_url, size, infos, door=None, photos=False):
    """進到一個只有指定資訊點的房間。infos：[(x, y, 文字或欄位 dict)]；door：門的螢幕位置（預設在背後）；photos：拿掉 3D 資料，沒有切換按鈕。回傳 (房間, 隔壁)。"""
    t = photos_only() if photos else tour()
    a, b = two_way_pair(t)
    node = t['nodes'][a]
    node['initialView'] = {'yaw': 0, 'pitch': 0}
    node['infos'] = [{'type': 'text', **(c if isinstance(c, dict) else {'text': c}), **direction(size, x, y)} for x, y, c in infos]
    back = next(e for e in node['exits'] if e['to'] == b)
    node['exits'] = [{**back, **(direction(size, *door) if door else {'yaw': 180, 'pitch': 0})}]
    t['nodes'][b]['infos'] = []
    page.route('**/tour.json*', lambda r: r.fulfill(content_type='application/json', body=json.dumps(t)))
    page.set_viewport_size({'width': size[0], 'height': size[1]})
    page.goto(f'{base_url}?node={a}')
    wait_node(page, a)
    page.evaluate(HELPERS)
    frames(page)
    return a, b


def frames(page, n=3):
    f = page.evaluate("T.scene.renderer.info.render.frame")
    page.wait_for_function(f"T.scene.renderer.info.render.frame >= {f + n}")


def settle(page):
    """等自動轉視角（含改視窗大小後的延遲）結束。

    網頁改大小後過 150 毫秒才開始轉。電腦忙時網頁的計時會晚到，所以用網頁自己的時鐘等：
    先確定網頁收到改大小（畫過幾幀），再排一個更晚的計時，它到了，前面那個一定已經跑過。"""
    frames(page)
    page.evaluate("() => new Promise(done => setTimeout(done, 500))")
    frames(page)
    last = None
    while (now := page.evaluate("T.view()")) != last:
        last = now
        frames(page)


def click_scene(page, x, y):
    """模擬滑鼠先移到目標、停留幾幀再按下。兩幀之間的快速點擊另有測試。"""
    page.mouse.move(x, y)
    frames(page)
    page.mouse.click(x, y)


def box(i=0):
    return f'.info-box[data-index="{i}"]'


def close_btn(i=0):
    return f'.info-tab[data-index="{i}"] .close-button'


def rect(page, sel):
    return page.evaluate("s => T.rect(s)", sel)


def hittable(page, sel):
    return page.evaluate("s => T.hittable(s)", sel)


def click_icon(page, i=0):
    p = page.evaluate(f"T.anchor({i})")
    click_scene(page, p['x'], p['y'])
    page.wait_for_selector(box(i), timeout=5000)
    settle(page)


def center(rect):
    return (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2


def assert_on_anchor(page, i=0):
    p, r = page.evaluate("([i, s]) => [T.anchor(i), T.rect(s)]", [i, box(i)])
    x, y = center(r)
    assert p['front'] and page.evaluate(f"T.boxShown({i})")
    assert abs(x - p['x']) <= 1.5 and abs(y - p['y']) <= 1.5, f'框中心 {(x, y)}，資訊點 {(p["x"], p["y"])}'


def assert_usable(page, size, i=0):
    """整個框在畫面內，X 與角落按鈕都點得到。"""
    l, t, r, b = rect(page, box(i))
    assert l >= 0 and t >= 0 and r <= size[0] and b <= size[1], f'框超出畫面：{(l, t, r, b)}'
    xl, xt, xr, xb = rect(page, close_btn(i))
    assert l <= xl and t <= xt and xr <= r and xb <= b, 'X 不在框內'
    buttons = ['#teleportBtn', '#hideBtn', '#aiBtn'] + ['#viewBtn'] * page.is_visible('#viewBtn')
    for sel in [close_btn(i), *buttons]:
        assert hittable(page, sel), f'{sel} 被擋住'
    for sel in buttons:
        bl, bt, br, bb = rect(page, sel)
        assert r <= bl or l >= br or b <= bt or t >= bb, f'框壓到 {sel}'


def assert_closed(page, i=0):
    assert not page.evaluate(f"T.boxShown({i})")
    assert page.evaluate(f"T.iconShown({i})")


# ---- 圖片（程式產生的假圖） ----

IMAGE = 'test_image'
WITH_TEXT = {'text': SHORT, 'image': IMAGE}
ONLY_IMAGE = {'image': IMAGE}
LOADED = "i => { const m = document.querySelector(`.info-box[data-index=\"${i}\"] img`); return m && m.naturalWidth > 0 && m.offsetWidth > 0; }"
OPEN = "document.querySelector('#lightbox').open"


def serve_image(page, body=None):
    """body=None：找不到圖。回傳 release()：呼叫前圖片一直載不完。"""
    held, state = [], {'open': False}

    def handler(route):
        if state['open']:
            answer(route)
        else:
            held.append(route)

    def answer(route):
        if body is None:
            route.fulfill(status=404, body='')
        else:
            route.fulfill(content_type='image/webp', body=body)

    def release():
        state['open'] = True
        for r in held:
            answer(r)
        held.clear()
    page.unroute('**/images/*.webp')
    page.route('**/images/*.webp', handler)
    return release


def photo(w=1600, h=900):
    return encode(quad_image(w, h), 'WEBP')


def wait_loaded(page, i=0):
    page.wait_for_function(LOADED, arg=i)
    settle(page)
