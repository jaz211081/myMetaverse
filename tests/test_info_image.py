"""說明框裡的圖片：晚載入仍完整入鏡、不搶視角、載不到有提示。"""
import pytest

from info_helpers import (ONLY_IMAGE, SHORT, WITH_TEXT, assert_closed, assert_on_anchor, assert_usable, box, click_icon,
                          close_btn, each_size, hittable, open_room, photo, rect, serve_image, settle, wait_loaded)


@each_size
@pytest.mark.parametrize('content', [WITH_TEXT, ONLY_IMAGE], ids=['文字加圖', '只有圖'])
def test_late_image_still_fits(page, base_url, size, content):
    """圖片晚載入、框變大：沒有自己轉過視角時，重新完整入鏡、中心對準。"""
    w, h = size
    release = serve_image(page, photo())
    open_room(page, base_url, size, [(w - 24, h / 2, content), (w / 2, h - 24, content)])
    click_icon(page, 0)
    small = rect(page, box(0))
    assert '載入中' in page.inner_text(box(0))
    assert_usable(page, size, 0)
    release()
    wait_loaded(page, 0)
    big = rect(page, box(0))
    assert big[3] - big[1] > small[3] - small[1]
    assert_on_anchor(page, 0)
    assert_usable(page, size, 0)
    page.click(close_btn(0))
    page.evaluate("T.icon(1).emit('click')")        # 已經有快取的圖也一樣
    wait_loaded(page, 1)
    assert_on_anchor(page, 1)
    assert_usable(page, size, 1)
    assert page.errors == []


@each_size
def test_late_image_does_not_take_view_back(page, base_url, size):
    w, h = size
    release = serve_image(page, photo(900, 1600))
    open_room(page, base_url, size, [(w / 2, h * 0.3, WITH_TEXT)])
    click_icon(page)
    page.mouse.move(w / 2, h * 0.85)
    page.mouse.down()
    page.mouse.move(w / 2 + 30, h * 0.85, steps=4)
    page.mouse.up()
    settle(page)
    view = page.evaluate("T.view()")
    release()
    wait_loaded(page)
    assert page.evaluate("T.view()") == view, '圖片載入把視角搶回來'
    assert_usable(page, size)                       # 原本看得到的框，變大後仍在畫面內、X 按得到


def test_late_image_of_older_box_does_not_turn(page, base_url):
    """先開的框晚載入圖片時，不為它轉視角（以剛點開的為準）。"""
    size = (1000, 600)
    release = serve_image(page, photo())
    open_room(page, base_url, size, [(120, 300, WITH_TEXT), (600, 300, SHORT)])
    click_icon(page, 0)
    click_icon(page, 1)
    view = page.evaluate("T.view()")
    release()
    wait_loaded(page, 0)
    assert page.evaluate("T.view()") == view
    assert hittable(page, close_btn(0)) and hittable(page, close_btn(1))


@each_size
def test_missing_image_shows_message(page, base_url, size):
    w, h = size
    serve_image(page, None)()
    open_room(page, base_url, size, [(w / 2, h * 0.35, WITH_TEXT), (w / 2, h * 0.7, ONLY_IMAGE)])
    for i in (0, 1):
        click_icon(page, i)
        page.wait_for_function("s => document.querySelector(s).innerText.includes('圖片載不到')", arg=box(i))
        settle(page)
        assert_usable(page, size, i)
        page.click(close_btn(i))
        assert_closed(page, i)
