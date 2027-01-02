"""門洞裡的門簾（tour.json 的 spaces.<id>.curtains）：點了走過去，從門洞看到的地板照舊，別的東西的點法不變。

前半用程式產生的假房間（尺寸自編），最後用真的導覽資料，每一個門洞都點一次。
"""
import json

import pytest

from conftest import SITE, SKIP_DRAWING, tour, wait_node
from test_joystick import Fingers, middle, phone, stays                 # noqa: F401（phone 是 fixture）
from test_space3d import EYE, POS, STALL, enter, frames, make_tour

SIZES = [{'width': 390, 'height': 844}, {'width': 844, 'height': 390}]
both = pytest.mark.parametrize('size', SIZES, ids=['portrait', 'landscape'])
# 轉過去看著一點；把一點換算成螢幕位置
LOOK = """p => { const s = document.querySelector('a-scene'), e = s.camera.getWorldPosition(new THREE.Vector3()), l = s.camera.el.components['look-controls'];
  l.yawObject.rotation.y = Math.atan2(e.x - p[0], e.z - p[2]); l.pitchObject.rotation.x = Math.atan2(p[1] - e.y, Math.hypot(p[0] - e.x, p[2] - e.z)); }"""
SCREEN = """p => { const s = document.querySelector('a-scene'); s.camera.el.object3D.updateWorldMatrix(true, true);
  const v = new THREE.Vector3(...p).project(s.camera); return [(v.x + 1) / 2 * innerWidth, (1 - v.y) / 2 * innerHeight]; }"""
NEAR = "([x, z, d]) => { const p = document.querySelector('#camera').object3D.position; return Math.hypot(p.x - x, p.z - z) < d; }"


def curtain_room(page, base_url, at_end=False, infos=()):
    """a 在走道前面，正對掛著門簾的自動門；c 在隔間裡，正對盡頭掛著門簾的門洞。"""
    t, a, b, c, d = make_tour(eye=(0.5, EYE, -2), generator='test-h')
    t['nodes'][c].update(eye=[4.5, EYE, -2], infos=list(infos))
    t['nodes'][c]['exits'].append({'to': b, 'yaw': 90, 'at': [6.1, 1.4, -2]})
    t['spaces']['test-a'].update(autoDoors={'door_stall': {'at': [2.5, 0, -2], 'near': 1.2}}, curtains=[
        {'parts': ['prop_curtain_stall'], 'at': [2.5, 0, -2], 'min': [2.2, 0, -2.6], 'max': [2.4, 2.1, -1.4]},
        {'parts': ['prop_curtain_end'], 'at': [6.1, 0, -2], 'min': [5.9, 0, -2.6], 'max': [6.2, 2.1, -1.4]}])
    enter(page, base_url, t, c if at_end else a)
    page.wait_for_function("(() => { let n = 0; document.querySelector('a-scene').object3D.traverse(o => { if (o.name.startsWith('prop_curtain')) n++; }); return n === 3; })()")
    return t, a, b, c


def tap(page, point, look=(6, 1.5, -2)):
    page.evaluate(LOOK, list(look))
    frames(page)
    page.touchscreen.tap(*page.evaluate(SCREEN, list(point)))


@both
def test_tap_on_a_curtain_walks_to_the_door(phone, base_url, size):
    """點自動門前面的門簾：走過去，門自己開。"""
    page = phone(size)
    curtain_room(page, base_url)
    assert page.evaluate(STALL) == 0
    tap(page, (2.3, 1.85, -1.7))
    page.wait_for_function(f'{STALL} === -80')
    page.wait_for_function(NEAR, arg=[2.5, -2, 0.15])
    assert page.errors == []


@both
def test_tap_on_a_curtain_in_an_open_doorway(phone, base_url, size):
    """沒有門的門洞：點門簾走到門洞；門簾後面看得到地板的地方，走到點的那個位置。"""
    page = phone(size)
    curtain_room(page, base_url, at_end=True)
    tap(page, (5.95, 1.95, -1.65))
    page.wait_for_function(NEAR, arg=[6.1, -2, 0.15])
    stays(page)
    curtain_room(page, base_url, at_end=True)
    tap(page, (7.3, 0, -2.1))                       # 視線穿過門簾的下半部
    page.wait_for_function(NEAR, arg=[7.3, -2.1, 0.15])
    stays(page)
    assert page.errors == []


@both
@pytest.mark.parametrize('point', [(5.95, 1.7, -2.45), (6, 1.7, -1.45), (5.15, 1.6, -1.42)], ids=['behind furniture', 'wall', 'same name elsewhere'])
def test_blocked_or_beside_the_doorway(phone, base_url, size, point):
    """被家具擋住的門簾、門洞旁的牆、不在門洞裡的同一件布料：點了都不走。"""
    page = phone(size)
    curtain_room(page, base_url, at_end=True)
    was = page.evaluate(POS)
    tap(page, point, look=point)
    assert stays(page) == was


def test_too_far_away(phone, base_url):
    """離門簾超過 3 公尺：點不到。"""
    page = phone(SIZES[1])
    t, a, b, c = curtain_room(page, base_url)
    t['nodes'][c]['eye'] = [2.9, EYE, -2]
    enter(page, base_url, t, c)
    was = page.evaluate(POS)
    tap(page, (5.95, 1.95, -1.65))
    assert stays(page) == was


@both
def test_icons_in_the_doorway_still_work(phone, base_url, size):
    """門簾前面的資訊圖示、門口標記：照舊打開說明、換到隔壁，不會變成走過去。"""
    page = phone(size)
    spot = [5.9, 1.9, -1.65]
    t, a, b, c = curtain_room(page, base_url, at_end=True, infos=[{'type': 'text', 'yaw': 90, 'pitch': 0, 'at': spot, 'text': '測試說明'}])
    was = page.evaluate(POS)
    tap(page, spot)
    page.locator('.info-text', has_text='測試說明').wait_for()
    assert stays(page) == was
    curtain_room(page, base_url, at_end=True)
    tap(page, (6.1, 1.4, -2))
    wait_node(page, b)
    page.wait_for_function(NEAR, arg=[8.2, -2, 0.05])              # 換站：直接站在隔壁的站點
    assert page.errors == []


@both
def test_curtain_tap_while_pushing_the_joystick(phone, base_url, size):
    """推著搖桿時另一指點到門簾：放開搖桿就停，不會自己走過去。"""
    page = phone(size)
    curtain_room(page, base_url, at_end=True)
    page.evaluate(LOOK, [6, 1.5, -2])
    frames(page)
    x, y = middle(page)
    f = Fingers(page)
    f.press(1, x, y)
    f.move(1, x, y + 30)                            # 往後退
    page.wait_for_function(f'{POS}[0] < 4.4')
    f.press(2, *page.evaluate(SCREEN, [5.95, 1.95, -1.65]))
    f.lift(2)
    page.wait_for_timeout(100)
    f.lift(1)
    stays(page)
    assert page.evaluate(POS)[0] < 4.5
    page.touchscreen.tap(*page.evaluate(SCREEN, [5.95, 1.95, -1.65]))        # 沒推的時候，同一個位置點得到
    page.wait_for_function(NEAR, arg=[6.1, -2, 0.15])


# ---- 真的導覽資料 ----

BASE = SITE / 'tours' / tour()['id']
REAL = [(room, i) for room, s in tour()['spaces'].items() for i, _ in enumerate(s.get('curtains', []))]


def test_curtain_parts_are_in_the_model():
    """門簾的物件名稱，模型裡要真的有；門洞有自動門的，走過去的位置要和那扇門相同。"""
    spaces = tour()['spaces']
    doors = [d['at'] for s in spaces.values() for d in s.get('autoDoors', {}).values()]
    for room, i in REAL:
        c, data = spaces[room]['curtains'][i], (BASE / 'spaces' / room / 'props.glb').read_bytes()
        names = {n.get('name') for n in json.loads(data[20:20 + int.from_bytes(data[12:16], 'little')])['nodes']}
        assert set(c['parts']) <= names, f"{room} 的模型沒有 {sorted(set(c['parts']) - names)}：改名或拿掉的話，tour.json 的 curtains 要一起改"
        for at in doors:
            assert c['at'] == at or sum((p - q) ** 2 for p, q in zip(c['at'], at)) > 1, f'{room} 第 {i + 1} 個門簾和自動門同一個門洞，at 要相同'


@both
@pytest.mark.parametrize('room, i', REAL)
def test_every_real_curtain(phone, base_url, room, i, size):
    """每一個掛門簾的門洞：從最近的站點點得到門簾，而且走得到門洞。"""
    t = tour()
    c = t['spaces'][room]['curtains'][i]
    at, lo, hi = c['at'], c['min'], c['max']
    rooms = [room, *t['spaces'][room]['neighbors']]
    near = sorted((d, k) for k, n in t['nodes'].items() if n.get('space') in rooms and abs(n['eye'][1] - EYE - at[1]) < 0.6
                  and 0.5 < (d := ((n['eye'][0] - at[0]) ** 2 + (n['eye'][2] - at[2]) ** 2) ** 0.5) < 2.9)
    page = phone(size)
    page.add_init_script(SKIP_DRAWING)
    for _, node in near:
        page.goto(f'{base_url}?view=3d&quality=low&node={node}')
        wait_node(page, node)
        page.wait_for_function("performance.getEntriesByName('space3d:furnished').length", timeout=120000)
        page.evaluate("import('/js/core/events.js').then(m => m.emit('hotspots:visible', { visible: false }))")
        page.evaluate(LOOK, [(p + q) / 2 for p, q in zip(lo, hi)])
        frames(page)
        for v in (0.8, 0.65, 0.5):
            for u in (0.5, 0.35, 0.65):
                was = page.evaluate(POS)
                page.touchscreen.tap(*page.evaluate(SCREEN, [lo[0] + (hi[0] - lo[0]) * u, lo[1] + (hi[1] - lo[1]) * v, lo[2] + (hi[2] - lo[2]) * u]))
                page.wait_for_timeout(250)
                if page.evaluate(POS) != was:
                    page.wait_for_function(NEAR, arg=[at[0], at[2], 0.2], timeout=20000)
                    return
    pytest.fail(f'{room} 第 {i + 1} 個門簾，從 {[k for _, k in near]} 都點不到')
