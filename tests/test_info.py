"""資訊點說明框：在圖示的位置打開、跟著全景圖走、關掉變回圖示。

資訊點與門的位置在測試裡自己排（攔截 tour.json 改掉），說明文字一律是自編的，
這樣不受使用者改資料影響，也不會把真實說明文字印進測試輸出。
"""
import json
import math

import pytest

from conftest import tour, two_way_pair, wait_node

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
  boxShown: () => document.querySelector('#infoWindow').checkVisibility({ visibilityProperty: true }),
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


def open_room(page, base_url, size, infos, door=None):
    """進到一個只有指定資訊點的房間。infos：[(x, y, 文字)]；door：門的螢幕位置（預設在背後）。回傳 (房間, 隔壁)。"""
    t = tour()
    a, b = two_way_pair(t)
    node = t['nodes'][a]
    node['initialView'] = {'yaw': 0, 'pitch': 0}
    node['infos'] = [{'type': 'text', 'text': text, **direction(size, x, y)} for x, y, text in infos]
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
    """等自動轉視角（含改視窗大小後的延遲）結束。"""
    page.wait_for_timeout(500)
    last = None
    while (now := page.evaluate("T.view()")) != last:
        last = now
        frames(page)


def click_scene(page, x, y):
    """點 3D 畫面：A-Frame 每一幀才更新游標指到什麼，所以移過去後要等一下再按。"""
    page.mouse.move(x, y)
    frames(page)
    page.mouse.click(x, y)


def click_icon(page, i=0):
    p = page.evaluate(f"T.anchor({i})")
    click_scene(page, p['x'], p['y'])
    page.wait_for_selector('#infoWindow.open', timeout=5000)
    settle(page)


def center(rect):
    return (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2


def assert_on_anchor(page, i=0):
    p, rect = page.evaluate(f"[T.anchor({i}), T.rect('#infoWindow')]")
    x, y = center(rect)
    assert p['front'] and page.evaluate("T.boxShown()")
    assert abs(x - p['x']) <= 1.5 and abs(y - p['y']) <= 1.5, f'框中心 {(x, y)}，資訊點 {(p["x"], p["y"])}'


def assert_usable(page, size):
    """整個框在畫面內，X 與角落按鈕都點得到。"""
    l, t, r, b = page.evaluate("T.rect('#infoWindow')")
    assert l >= 0 and t >= 0 and r <= size[0] and b <= size[1], f'框超出畫面：{(l, t, r, b)}'
    xl, xt, xr, xb = page.evaluate("T.rect('#infoClose')")
    assert l <= xl and t <= xt and xr <= r and xb <= b, 'X 不在框內'
    for sel in ['#infoClose', '#teleportBtn', '#hideBtn', '#aiBtn']:
        assert page.evaluate(f"T.hittable('{sel}')"), f'{sel} 被擋住'
    for sel in ['#teleportBtn', '#hideBtn', '#aiBtn']:
        bl, bt, br, bb = page.evaluate(f"T.rect('{sel}')")
        assert r <= bl or l >= br or b <= bt or t >= bb, f'框壓到 {sel}'


def assert_closed(page, i=0):
    assert not page.evaluate("T.boxShown()")
    assert page.evaluate(f"T.iconShown({i})")


@each_size
def test_opens_at_icon_and_follows(page, base_url, size):
    w, h = size
    open_room(page, base_url, size, [(w / 2, h / 2, SHORT)])
    assert_closed(page)
    before = page.evaluate("T.view()")
    click_icon(page)
    assert not page.evaluate("T.iconShown(0)"), '打開後圖示應該隱藏'
    assert page.text_content('#infoContent') == SHORT
    assert page.evaluate("T.view()") == before, '放得下就不該動視角'
    assert_on_anchor(page)
    assert_usable(page, size)

    # 在框外拖曳：視角轉了，框跟著走，而且不會選取到文字
    old = center(page.evaluate("T.rect('#infoWindow')"))
    page.mouse.move(w / 2, h * 0.8)
    page.mouse.down()
    page.mouse.move(w / 2 + 40, h * 0.8 - 30, steps=4)
    page.mouse.move(w / 2 + 60, h / 2, steps=4)     # 游標經過框上面也照樣拖
    page.mouse.up()
    frames(page)
    assert page.evaluate("T.view()") != before
    new = center(page.evaluate("T.rect('#infoWindow')"))
    assert math.dist(old, new) > 20, '框黏在螢幕上'
    assert_on_anchor(page)
    assert page.evaluate("String(getSelection())") == ''

    # 縮放視野
    page.evaluate("document.querySelector('#camera').setAttribute('camera', 'fov', 55)")
    frames(page)
    assert_on_anchor(page)
    page.evaluate("document.querySelector('#camera').setAttribute('camera', 'fov', 75)")

    # 改視窗大小、手機轉向
    for nw, nh in [(h, w), (w - 60, h - 40)]:
        page.set_viewport_size({'width': nw, 'height': nh})
        page.wait_for_function(f"T.scene.canvas.clientWidth === {nw} && T.scene.canvas.clientHeight === {nh}")
        settle(page)
        assert_on_anchor(page)

    # 轉到背後不顯示，轉回來還在
    page.evaluate("T.lc.yawObject.rotation.y += Math.PI")
    frames(page)
    assert not page.evaluate("T.boxShown()")
    page.evaluate("T.lc.yawObject.rotation.y -= Math.PI")
    frames(page)
    assert_on_anchor(page)
    assert page.errors == []


@each_size
def test_close_does_not_click_door_behind(page, base_url, size):
    w, h = size
    # 先量 X 的位置，再把門排在它正後方
    open_room(page, base_url, size, [(w / 2, h / 2, SHORT)])
    click_icon(page)
    x, y = center(page.evaluate("T.rect('#infoClose')"))
    page.unroute('**/tour.json*')
    a, b = open_room(page, base_url, size, [(w / 2, h / 2, SHORT)], door=(x, y))
    for _ in range(2):                             # 關掉後可以再點開
        click_icon(page)
        page.mouse.click(x, y)
        page.wait_for_timeout(1200)
        assert page.evaluate("document.documentElement.dataset.node") == a, '按 X 穿透到後面的門'
        assert_closed(page)
    # 對照：框關掉後點同一個位置，真的會走進那扇門
    click_scene(page, x, y)
    wait_node(page, b)
    assert page.errors == []


@each_size
def test_one_at_a_time_room_change_and_hide(page, base_url, size):
    w, h = size
    a, b = open_room(page, base_url, size, [(w / 2, h * 0.3, SHORT), (w / 2, h * 0.7, '第二段測試')])
    click_icon(page, 0)
    click_icon(page, 1)
    assert page.evaluate("[T.iconShown(0), T.iconShown(1)]") == [True, False]
    assert page.text_content('#infoContent') == '第二段測試'
    assert_on_anchor(page, 1)

    page.keyboard.press('h')                       # 隱藏標示：框一起收掉
    assert not page.evaluate("T.boxShown()")
    page.click('#hideBtn')
    frames(page)
    assert_closed(page, 0)
    assert_closed(page, 1)

    click_icon(page, 0)
    page.evaluate("document.querySelector('#world .hotspot[data-kind=\"exit\"]').emit('click')")
    assert not page.evaluate("T.boxShown()")
    page.evaluate("T.icon(1).emit('click')")       # 過場中還點得到舊房間的圖示
    wait_node(page, b)
    assert not page.evaluate("T.boxShown()"), '舊房間的說明框被帶到新房間'
    page.go_back()
    wait_node(page, a)
    assert_closed(page, 0)
    assert_closed(page, 1)
    assert page.errors == []


EDGES = {
    '左': lambda w, h: (24, h / 2), '右': lambda w, h: (w - 24, h / 2),
    '上': lambda w, h: (w / 2 + 20, 24), '下': lambda w, h: (w / 2, h - 24),
    '右上': lambda w, h: (w - 24, 24), '左下': lambda w, h: (24, h - 24),
}


@each_size
@pytest.mark.parametrize('text', [SHORT, LONG], ids=['短文', '長文'])
def test_edges_fit_on_open(page, base_url, size, text):
    open_room(page, base_url, size, [(*at(*size), text) for at in EDGES.values()])
    home = page.evaluate("T.view()")
    for i, name in enumerate(EDGES):
        page.evaluate("([y, p]) => { T.lc.yawObject.rotation.y = y * Math.PI / 180; T.lc.pitchObject.rotation.x = p * Math.PI / 180; }", home)
        frames(page)
        click_icon(page, i)
        assert math.dist(page.evaluate("T.view()"), home) > 0.1, f'{name}：應該要轉視角'
        assert_on_anchor(page, i)
        assert_usable(page, size)
        if text == LONG:                           # 內文捲動時 X 不動
            x0 = page.evaluate("T.rect('#infoClose')")
            box = center(page.evaluate("T.rect('#infoContent')"))
            page.mouse.move(*box)
            page.mouse.wheel(0, 200)
            page.wait_for_function("document.querySelector('#infoContent').scrollTop > 0")
            assert page.evaluate("T.rect('#infoClose')") == x0
        # 角落按鈕真的按得動
        page.click('#teleportBtn')
        assert page.is_visible('#teleportPanel')
        page.click('#teleportBtn')
        page.click('#aiBtn')
        assert page.is_visible('#aiWindow')
        page.click('#aiBtn')
        page.mouse.click(*center(page.evaluate("T.rect('#infoClose')")))
        assert_closed(page, i)
    assert page.errors == []


@each_size
def test_pitch_limit_pushes_box_inward(page, base_url, size):
    """手機往下傾 30° 時，手動俯仰最多只能抬到 60°：轉不過去才把框往內推，之後仍跟著走。"""
    page.set_viewport_size({'width': size[0], 'height': size[1]})
    t = tour()
    a, _ = two_way_pair(t)
    t['nodes'][a].update(initialView={'yaw': 0, 'pitch': 90}, infos=[{'type': 'text', 'text': LONG, 'yaw': 0, 'pitch': 85}])
    page.route('**/tour.json*', lambda r: r.fulfill(content_type='application/json', body=json.dumps(t)))
    page.goto(f'{base_url}?node={a}')
    wait_node(page, a)
    page.evaluate(HELPERS)
    page.evaluate("T.lc.magicWindowDeltaEuler.x = -Math.PI / 6")
    frames(page)
    click_icon(page)
    assert_usable(page, size)
    assert page.evaluate("T.view()[1]") <= 90.001
    gap = "(() => { const p = T.anchor(0), r = T.rect('#infoWindow'); return [(r[0] + r[2]) / 2 - p.x, (r[1] + r[3]) / 2 - p.y]; })()"
    g0 = page.evaluate(gap)
    assert math.hypot(*g0) > 5, '這個情境應該要推框'
    page.evaluate("T.lc.pitchObject.rotation.x -= 0.1; T.lc.yawObject.rotation.y += 0.1")
    frames(page)
    assert math.dist(g0, page.evaluate(gap)) <= 1.5, '轉視角後框跳動'
    assert page.errors == []


def test_touch_open_and_close_restores_pitch(browser, base_url):
    """觸控：點得開、按 X 關得掉。觸控拖曳不能上下轉，所以自動加的俯仰關閉時要還回去。"""
    size = (844, 390)
    ctx = browser.new_context(viewport={'width': size[0], 'height': size[1]}, has_touch=True)
    page = ctx.new_page()
    try:
        open_room(page, base_url, size, [(size[0] / 2, size[1] - 24, LONG)])
        p = page.evaluate("T.anchor(0)")
        page.touchscreen.tap(p['x'], p['y'])
        page.wait_for_selector('#infoWindow.open')
        settle(page)
        assert_usable(page, size)
        assert page.evaluate("T.view()[1]") < -5
        page.touchscreen.tap(*center(page.evaluate("T.rect('#infoClose')")))
        settle(page)
        assert_closed(page)
        assert abs(page.evaluate("T.view()[1]")) < 0.01
    finally:
        ctx.close()


@each_size
def test_resize_keeps_box_reachable(page, base_url, size):
    """原本整個框看得到的，改視窗大小（手機轉向）後 X 也要按得到。"""
    w, h = size
    open_room(page, base_url, size, [(w / 2, 24, LONG)])
    click_icon(page)
    page.set_viewport_size({'width': h, 'height': w})
    settle(page)
    assert_on_anchor(page)
    assert_usable(page, (h, w))


def test_edit_mode_does_not_open(page, base_url):
    a, _ = two_way_pair()
    t = tour()
    t['nodes'][a].update(initialView={'yaw': 0, 'pitch': 0}, infos=[{'type': 'text', 'text': SHORT, 'yaw': 0, 'pitch': 0}])
    page.route('**/tour.json*', lambda r: r.fulfill(content_type='application/json', body=json.dumps(t)))
    page.goto(f'{base_url}?edit=1&node={a}')
    wait_node(page, a)
    page.evaluate(HELPERS)
    frames(page)
    p = page.evaluate("T.anchor(0)")
    click_scene(page, p['x'], p['y'])
    page.wait_for_timeout(500)
    assert_closed(page)
    assert page.errors == []
