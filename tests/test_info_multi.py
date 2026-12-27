"""同時開多個說明框：各自關閉、疊放順序、X 都按得到、換房與隱藏標示全部收起。"""

from conftest import wait_node
from info_helpers import (LONG, SHORT, assert_closed, assert_on_anchor, assert_usable, box, center, click_icon,
                          close_btn, each_size, frames, hittable, open_room, rect, settle)

OTHER = '第二段測試'


def boxes(page):
    return page.evaluate("T.boxes()")


def on_top(page, i):
    """兩個框重疊時，重疊區中央是第 i 個框。"""
    a, b = rect(page, box(0)), rect(page, box(1))
    x, y = (max(a[0], b[0]) + min(a[2], b[2])) / 2, (max(a[1], b[1]) + min(a[3], b[3])) / 2
    return page.evaluate("([x, y, s]) => document.querySelector(s).contains(document.elementFromPoint(x, y))", [x, y, box(i)])


def assert_all_closable(page):
    for i in boxes(page):
        assert hittable(page, close_btn(i)), f'第 {i} 個框的 X 被蓋住'
    page.wait_for_timeout(100)


@each_size
def test_open_several_close_each(page, base_url, size):
    w, h = size
    open_room(page, base_url, size, [(w / 2, h * 0.35, SHORT), (w / 2, h * 0.7, OTHER)])
    click_icon(page, 0)
    click_icon(page, 1)
    assert boxes(page) == [0, 1]
    assert page.evaluate("[T.iconShown(0), T.iconShown(1)]") == [False, False]
    for i, text in enumerate([SHORT, OTHER]):
        assert page.text_content(box(i)) == text
        assert_on_anchor(page, i)
    assert_all_closable(page)
    view = page.evaluate("T.view()")
    page.click(close_btn(0))
    assert_closed(page, 0)
    assert_on_anchor(page, 1)
    settle(page)
    assert page.evaluate("T.view()") == view, '還有別的框開著，視角不該動'
    page.click(close_btn(1))
    assert_closed(page, 1)
    click_icon(page, 0)                             # 可以再開
    assert boxes(page) == [0]
    assert page.errors == []


@each_size
def test_latest_or_clicked_is_on_top(page, base_url, size):
    w, h = size
    open_room(page, base_url, size, [(w / 2, h * 0.45, LONG), (w / 2 + 10, h * 0.5, LONG)])
    for i in (0, 1):
        page.evaluate(f"T.icon({i}).emit('click')")
    settle(page)
    assert on_top(page, 1)
    assert_all_closable(page)
    page.click(f'.info-tab[data-index="0"] .info-label') # 被蓋住的框：點名稱叫到最上層
    frames(page)
    assert on_top(page, 0)
    assert_all_closable(page)
    # 點露出來的框本身，也會移到最上層
    b0, b1 = rect(page, box(0)), rect(page, box(1))
    page.mouse.click(b1[2] - 1 if b1[2] > b0[2] else b1[0] + 1, (b1[1] + b1[3]) / 2)
    frames(page)
    assert on_top(page, 1)
    assert page.errors == []


@each_size
def test_fully_covered_boxes_can_be_closed(page, base_url, size):
    """三個資訊點疊在同一位置，兩個小框整個被大框蓋住：每個 X 都真的按得到。"""
    w, h = size
    spot = (w / 2, h / 2)
    open_room(page, base_url, size, [(*spot, SHORT), (*spot, OTHER), (*spot, LONG)])
    for order in ([0, 1, 2], [1, 0, 2]):
        for i in (0, 1, 2):
            page.evaluate(f"T.icon({i}).emit('click')")
        settle(page)
        big = rect(page, box(2))
        for i in (0, 1):
            r = rect(page, box(i))
            assert big[0] <= r[0] and big[1] <= r[1] and r[2] <= big[2] and r[3] <= big[3], '情境應該是整個蓋住'
        assert_all_closable(page)
        left = {0, 1, 2}
        for i in order:
            page.mouse.click(*center(rect(page, close_btn(i))))
            left.discard(i)
            assert set(boxes(page)) == left, '關到別的框'
            frames(page)
            assert_all_closable(page)
    assert page.errors == []


@each_size
def test_covered_close_buttons_follow_view(page, base_url, size):
    """轉視角的每個角度，看得到的框都關得掉。"""
    w, h = size
    open_room(page, base_url, size, [(w / 2, h / 2, SHORT), (w / 2 + 30, h / 2, LONG)])
    for i in (0, 1):
        page.evaluate(f"T.icon({i}).emit('click')")
    settle(page)
    for _ in range(8):
        page.evaluate("T.lc.yawObject.rotation.y += 0.04")
        frames(page)
        for i in (0, 1):
            assert_on_anchor(page, i)
            l, t, r, b = rect(page, box(i))
            if 50 < r < w:                          # X 的位置還在畫面內
                assert hittable(page, close_btn(i))


@each_size
def test_room_change_and_hide_close_all(page, base_url, size):
    w, h = size
    a, b = open_room(page, base_url, size, [(w / 2, h * 0.35, SHORT), (w / 2, h * 0.7, OTHER)])

    def open_both():
        click_icon(page, 0)
        click_icon(page, 1)
        assert boxes(page) == [0, 1]

    def all_icons():
        assert boxes(page) == []
        assert_closed(page, 0)
        assert_closed(page, 1)

    open_both()
    page.keyboard.press('h')                        # 隱藏標示：全部收掉
    assert boxes(page) == []
    page.click('#hideBtn')
    frames(page)
    all_icons()

    open_both()                                     # 進 VR／全螢幕：全部關閉
    page.evaluate("T.scene.emit('enter-vr')")
    all_icons()

    open_both()
    page.evaluate("document.querySelector('#world .hotspot[data-kind=\"exit\"]').emit('click')")
    assert boxes(page) == []
    page.evaluate("T.icon(1).emit('click')")        # 過場中還點得到舊房間的圖示
    wait_node(page, b)
    assert boxes(page) == [], '舊房間的說明框被帶到新房間'
    page.go_back()
    wait_node(page, a)
    all_icons()
    assert page.errors == []


@each_size
def test_turns_and_refits_for_latest(page, base_url, size):
    """自動轉視角以剛點開的為準；改視窗大小後，最上層且原本看得到的框仍完整入鏡。"""
    w, h = size
    open_room(page, base_url, size, [(w / 2, h / 2, SHORT), (w - 24, h / 2, LONG)])
    click_icon(page, 0)
    click_icon(page, 1)
    assert_usable(page, size, 1)
    assert_on_anchor(page, 0)
    assert_on_anchor(page, 1)
    page.set_viewport_size({'width': h, 'height': w})
    settle(page)
    assert_usable(page, (h, w), 1)
    assert_on_anchor(page, 0)
    assert_on_anchor(page, 1)


def test_touch_pitch_returns_after_last_close(browser, base_url):
    """觸控：自動加的俯仰等最後一個框關掉才還回去，中途關一個畫面不會突然轉走。"""
    size = (844, 390)
    ctx = browser.new_context(viewport={'width': size[0], 'height': size[1]}, has_touch=True)
    page = ctx.new_page()
    try:
        open_room(page, base_url, size, [(300, size[1] - 24, LONG), (600, size[1] - 60, SHORT)])
        for i in (1, 0):
            p = page.evaluate(f"T.anchor({i})")
            page.touchscreen.tap(p['x'], p['y'])
            page.wait_for_selector(box(i))
            settle(page)
        tilted = page.evaluate("T.view()")
        assert tilted[1] < -5
        page.touchscreen.tap(*center(rect(page, close_btn(0))))
        settle(page)
        assert page.evaluate("T.view()") == tilted
        page.touchscreen.tap(*center(rect(page, close_btn(1))))
        settle(page)
        assert abs(page.evaluate("T.view()[1]")) < 0.01
    finally:
        ctx.close()
