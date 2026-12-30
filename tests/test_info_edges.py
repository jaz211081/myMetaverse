"""靠近畫面邊緣的資訊點：剛點開時整個框（含 X）看得到、按得到，也不壓到角落按鈕。"""
import math

import pytest

from info_helpers import (LONG, SHORT, assert_closed, assert_on_anchor, assert_usable, box, center, click_icon,
                          close_btn, each_size, frames, open_room, rect)

EDGES = {
    '左': lambda w, h: (24, h / 2), '右': lambda w, h: (w - 24, h / 2),
    '上': lambda w, h: (w / 2 + 20, 24), '下': lambda w, h: (w / 2, h - 24),
    '右上': lambda w, h: (w - 24, 24), '左下': lambda w, h: (24, h - 24),
}


@pytest.mark.parametrize('photos', [True, False], ids=['只有環景', '有 3D 切換鈕'])
@each_size
@pytest.mark.parametrize('text', [SHORT, LONG], ids=['短文', '長文'])
def test_edges_fit_on_open(page, base_url, size, text, photos):
    spots = {name: at(*size) for name, at in EDGES.items()}
    if not photos:                                # 直向手機的切換鈕（到 294 px）佔住上緣中間，那個圖示往右移到按鈕旁邊
        spots['上'] = (max(spots['上'][0], 322), 24)
    open_room(page, base_url, size, [(*at, text) for at in spots.values()], photos=photos)
    home = page.evaluate("T.view()")
    for i, name in enumerate(EDGES):
        page.evaluate("([y, p]) => { T.lc.yawObject.rotation.y = y * Math.PI / 180; T.lc.pitchObject.rotation.x = p * Math.PI / 180; }", home)
        frames(page)
        click_icon(page, i)
        assert math.dist(page.evaluate("T.view()"), home) > 0.1, f'{name}：應該要轉視角'
        assert_on_anchor(page, i)
        assert_usable(page, size, i)
        if text == LONG:                           # 內文捲動時 X 不動
            x0 = rect(page, close_btn(i))
            middle = center(rect(page, box(i)))
            page.mouse.move(*middle)
            page.mouse.wheel(0, 200)
            page.wait_for_function(f"document.querySelector('{box(i)} .info-content').scrollTop > 0")
            assert rect(page, close_btn(i)) == x0
        # 角落按鈕真的按得動
        page.click('#teleportBtn')
        assert page.is_visible('#teleportPanel')
        page.click('#teleportBtn')
        page.click('#aiBtn')
        assert page.is_visible('#aiWindow')
        page.click('#aiBtn')
        page.mouse.click(*center(rect(page, close_btn(i))))
        assert_closed(page, i)
    assert page.errors == []
