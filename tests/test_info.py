"""資訊點說明框（單一個框）：在圖示的位置打開、跟著全景圖走、關掉變回圖示。"""
import json
import math

import pytest

from conftest import tour, two_way_pair, wait_node
from info_helpers import (HELPERS, LONG, SHORT, assert_closed, assert_on_anchor, assert_usable, box, center,
                          click_icon, click_scene, close_btn, each_size, frames, open_room, rect, settle)


@each_size
def test_opens_at_icon_and_follows(page, base_url, size):
    w, h = size
    open_room(page, base_url, size, [(w / 2, h / 2, SHORT)])
    assert_closed(page)
    before = page.evaluate("T.view()")
    click_icon(page)
    assert not page.evaluate("T.iconShown(0)"), '打開後圖示應該隱藏'
    assert page.text_content(box()) == SHORT
    assert page.evaluate("T.view()") == before, '放得下就不該動視角'
    assert_on_anchor(page)
    assert_usable(page, size)

    # 在框外拖曳：視角轉了，框跟著走，而且不會選取到文字
    old = center(rect(page, box()))
    page.mouse.move(w / 2, h * 0.8)
    page.mouse.down()
    page.mouse.move(w / 2 + 40, h * 0.8 - 30, steps=4)
    page.mouse.move(w / 2 + 60, h / 2, steps=4)     # 游標經過框上面也照樣拖
    page.mouse.up()
    frames(page)
    assert page.evaluate("T.view()") != before
    new = center(rect(page, box()))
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
    assert not page.evaluate("T.boxShown(0)")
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
    x, y = center(rect(page, close_btn()))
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
    gap = "(() => { const p = T.anchor(0), r = T.rect('.info-box'); return [(r[0] + r[2]) / 2 - p.x, (r[1] + r[3]) / 2 - p.y]; })()"
    g0 = page.evaluate(gap)
    assert math.hypot(*g0) > 5, '這個情境應該要推框'
    page.evaluate("T.lc.pitchObject.rotation.x -= 0.1; T.lc.yawObject.rotation.y += 0.1")
    frames(page)
    assert math.dist(g0, page.evaluate(gap)) <= 1.5, '轉視角後框跳動'
    assert page.errors == []


def test_mouse_click_between_frames(page, base_url):
    """移到圖示後立刻點擊，即使上一幀還指著空白處也要打開。"""
    open_room(page, base_url, (390, 844), [(195, 165, SHORT)])
    page.mouse.move(100, 420)
    frames(page)
    # 暫停下一幀，讓真實滑鼠事件都落在兩幀之間。不能依賴下一次 raycaster 更新。
    page.evaluate("T.scene.renderer.setAnimationLoop(null)")
    page.mouse.click(195, 165)
    assert page.evaluate("T.boxes()") == [0]
    assert page.errors == []


def test_mouse_leaves_icon_between_frames(page, base_url):
    """放開時要用當下的位置，避免拖離圖示仍打開。"""
    open_room(page, base_url, (390, 844), [(195, 420, SHORT)])
    page.mouse.move(195, 420)
    page.wait_for_function("document.querySelector('[cursor]').components.cursor.intersectedEl === T.icon(0)")
    page.evaluate("T.scene.renderer.setAnimationLoop(null)")
    page.mouse.down()
    page.mouse.move(195, 165)
    page.mouse.up()
    assert page.evaluate("T.boxes()") == [], '拖離圖示時不應打開'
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
        page.wait_for_selector(box())
        settle(page)
        assert_usable(page, size)
        assert page.evaluate("T.view()[1]") < -5
        page.touchscreen.tap(*center(rect(page, close_btn())))
        settle(page)
        assert_closed(page)
        assert abs(page.evaluate("T.view()[1]")) < 0.01
    finally:
        ctx.close()


@pytest.mark.parametrize('photos, y', [(True, 24), (False, 100)], ids=['只有環景', '有 3D 切換鈕'])   # 直向手機的切換鈕佔住上緣中間，圖示擺在它下面
@each_size
def test_resize_keeps_box_reachable(page, base_url, size, photos, y):
    """原本整個框看得到的，改視窗大小（手機轉向）後 X 也要按得到。"""
    w, h = size
    open_room(page, base_url, size, [(w / 2, y, LONG)], photos=photos)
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
