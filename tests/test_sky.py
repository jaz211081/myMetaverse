"""程式產生的天空與平面反射，不載入導覽資料。"""
from pathlib import Path

from tools.build3d.sky_sun import direction

SCENE = Path(__file__).with_name('sky_scene.js').read_text(encoding='utf-8')


def test_sun_coordinates():
    import pytest
    for az, el, expected in [(0, 0, (0, 0, -1)), (90, 0, (1, 0, 0)), (0, 90, (0, 1, 0))]:
        assert direction(f'SUN = ({az}, {el}, 5000, 1)') == pytest.approx(expected)


def render(page, base_url, before=False, shots=False):
    page.route('**/sky-test', lambda r: r.fulfill(content_type='text/html', body='<!doctype html>'))
    page.goto(base_url + 'sky-test')
    result = page.evaluate(SCENE, {'before': before, 'shots': shots})
    assert not page.errors, '\n'.join(page.errors)
    return result


def test_sky_and_reflection(page, base_url):
    c = render(page, base_url)['colors']
    print(c)
    assert c['high'][2] > c['high'][0] + 30
    assert sum(c['high']) < sum(c['middle']) < sum(c['low'])
    assert max(c['low']) - min(c['low']) < 25
    assert sum(c['sun']) > sum(c['away']) + 30
    # VR 暫停更新倒影時，沿用舊底色經金屬地板和 AgX 後的輸出。
    assert max(abs(a - b) for a, b in zip(c['vrFloor'], [160, 172, 185])) < 5
    for direct, mirror in [('sun', 'reflected'), ('away', 'back')]:
        assert max(abs(a - b) for a, b in zip(c[direct], c[mirror])) < 10, c
