"""3D 空間骨架：用程式產生的測試房間驗證載入、釋放、移動、碰撞、3D 與環景切換。

測試房間（site/js/viewer/space3d/test-room.js）的尺寸是自編的，和真實房子無關；
導覽資料在測試裡改（攔截 tour.json），不動使用者的檔案。
"""
import json
import struct
from pathlib import Path

import pytest

from conftest import photos_only, tour, two_way_pair, wait_node

EYE = 1.55
RADIUS = 0.22
POS = "document.querySelector('#camera').object3D.position.toArray()"
SPACES = "document.querySelector('a-scene').object3D.children.map(o => o.name).filter(n => n.startsWith('space:')).sort()"
SHOWN = "document.querySelector('a-scene').object3D.children.some(o => o.name.startsWith('space:') && o.visible)"
SKY = "!!document.querySelector('#world a-sky')"
MEMORY = "(() => { const m = document.querySelector('a-scene').renderer.info.memory; return [m.textures, m.geometries]; })()"
YAW = "document.querySelector('#camera').components['look-controls'].yawObject.rotation.y"
PITCH = "document.querySelector('#camera').components['look-controls'].pitchObject.rotation.x"
FRAME = "document.querySelector('a-scene').renderer.info.render.frame"


def frames(page, n=3):
    f = page.evaluate(FRAME)
    page.wait_for_function(f"{FRAME} >= {f + n}")


def make_tour(eye=(1.5, EYE, -2), yaw=90, pitch=0, status='draft', generator='test-a'):
    """a、c 是測試房間 A 的兩個站點，b 在 B；d 維持環景。yaw 90 = 朝 +x（門洞與箱子的方向）。"""
    t = photos_only()                  # 真的 3D 資料先拿掉：這裡只用測試房間，d 才真的是只有環景
    a, b = two_way_pair(t)
    c, d = [k for k in t['nodes'] if k not in (a, b)][:2]
    n = t['nodes']
    floor = n[a]['floor']
    t['spaces'] = {
        'test-a': {'floor': floor, 'status': status, 'generator': generator, 'neighbors': ['test-b']},
        'test-b': {'floor': floor, 'status': status, 'generator': 'test-b', 'neighbors': ['test-a']},
    }
    view = {'yaw': yaw, 'pitch': pitch}
    n[a].update(space='test-a', eye=list(eye), panoYaw=0, initialView=view, infos=[], exits=[
        {'to': b, 'yaw': 90, 'at': [6.1, 1.4, -2]}, {'to': d, 'yaw': 180}])
    n[b].update(space='test-b', eye=[8.2, EYE, -2], panoYaw=0, initialView=view, infos=[], exits=[
        {'to': a, 'yaw': -90, 'at': [6.1, 1.4, -2]}])
    n[c].update(space='test-a', eye=[5, EYE, -3.3], panoYaw=0, initialView=view, infos=[], exits=[{'to': a, 'yaw': -90}])
    n[d].update(infos=[], exits=[{'to': a, 'yaw': 0}])
    return t, a, b, c, d


def serve(page, t):
    page.route('**/tour.json*', lambda r: r.fulfill(content_type='application/json', body=json.dumps(t)))


def enter(page, base_url, t, node, view='3d', extra=''):
    serve(page, t)
    page.goto(f'{base_url}?node={node}' + (f'&view={view}' if view else '') + extra)
    wait_node(page, node)
    frames(page)


def navigate(page, to, via='teleport'):
    page.evaluate(f"import('/js/core/events.js').then(m => m.emit('navigate', {{ to: {to!r}, via: {via!r} }}))")
    wait_node(page, to)
    page.wait_for_function("!document.querySelector('#fade').classList.contains('on')")
    frames(page)


def rest(page):
    """等到不再移動，回傳眼睛位置。"""
    last = None
    while (now := page.evaluate(POS)) != last:
        last = now
        frames(page, 6)
    return now


def no_errors(page):
    assert page.errors == []


# ---- 沒有 3D 資料：和以前完全一樣 ----

@pytest.mark.parametrize('view', ['', '&view=3d', '&view=pano'], ids=['預設', '3d', 'pano'])
def test_room_without_space_never_loads_3d(page, base_url, view):
    seen = []
    page.on('request', lambda r: seen.append(r.url))
    t = photos_only()
    serve(page, t)
    page.goto(f"{base_url}?node={t['start']}{view}")
    wait_node(page, t['start'])
    frames(page)
    assert not [u for u in seen if '/space3d/' in u or 'three-mesh-bvh' in u or '/addons/' in u]
    assert page.evaluate(SKY) and page.evaluate(SPACES) == [] and page.evaluate(POS) == [0, 0, 0]
    page.keyboard.press('w')
    frames(page)
    assert page.evaluate(POS) == [0, 0, 0]
    no_errors(page)


@pytest.mark.parametrize('status, view, shown', [
    ('draft', None, False), ('draft', '3d', True), ('draft', 'pano', False), ('ready', None, False), ('ready', '3d', True), ('ready', 'pano', False)])
def test_view_param(page, base_url, status, view, shown):
    t, a, *_ = make_tour(status=status)
    enter(page, base_url, t, a, view)
    assert page.evaluate(SHOWN) is shown and page.evaluate(SKY) is not shown
    assert (f'view={view}' in page.url) if view else ('view=' not in page.url)


def test_edit_mode_stays_panorama(page, base_url):
    t, a, *_ = make_tour()
    serve(page, t)
    page.goto(f'{base_url}?node={a}&edit=1&view=3d')
    wait_node(page, a)
    assert page.evaluate(SKY) and page.evaluate(SPACES) == []


# ---- 移動與碰撞 ----

def test_enter_stands_at_station(page, base_url):
    t, a, *_ = make_tour()
    enter(page, base_url, t, a)
    assert page.evaluate(POS) == pytest.approx([1.5, EYE, -2], abs=0.01)
    assert page.evaluate("document.querySelectorAll('#world .hotspot[data-kind=\"exit\"]').length") >= 1
    no_errors(page)


@pytest.mark.parametrize('key', ['w', 'ArrowUp'])
def test_walk_stops_at_box(page, base_url, key):
    t, a, *_ = make_tour()
    enter(page, base_url, t, a)
    page.keyboard.down(key)
    x, y, z = rest(page)
    page.keyboard.up(key)
    assert (x, y, z) == pytest.approx((2.6 - RADIUS, EYE, -2), abs=0.03), '箱子前面要停住，不穿過去也不滑開'
    no_errors(page)


def test_step_up_but_not_ledge(page, base_url):
    t, a, *_ = make_tour(eye=(1.8, EYE, -3.5), yaw=-90)      # 朝 -x 的 0.15 m 平台
    enter(page, base_url, t, a)
    page.keyboard.down('w')
    x, y, _ = rest(page)
    page.keyboard.up('w')
    assert (x, y) == pytest.approx((RADIUS, EYE + 0.15), abs=0.03)
    t, a, *_ = make_tour(eye=(1.8, EYE, -0.5), yaw=-90)      # 0.5 m 高台上不去
    page.unroute('**/tour.json*')
    enter(page, base_url, t, a)
    page.keyboard.down('w')
    x, y, _ = rest(page)
    page.keyboard.up('w')
    assert (x, y) == pytest.approx((1 + RADIUS, EYE), abs=0.03)


def test_click_floor_walks_there(page, base_url):
    t, a, *_ = make_tour(eye=(1.2, EYE, -2.8), yaw=0, pitch=-60)   # 朝 -z 低頭看地板
    enter(page, base_url, t, a)
    page.mouse.click(500, 300)
    x, y, z = rest(page)
    assert (x, y, z) == pytest.approx((1.2, EYE, -2.8 - EYE / 3 ** 0.5), abs=0.1)
    no_errors(page)


def test_stops_when_image_opens(page, base_url):
    """全螢幕圖片會攔下鍵盤事件，放開按鍵收不到：打開時就要停下來。"""
    t, a, *_ = make_tour(eye=(5.5, EYE, -3), yaw=-90)
    enter(page, base_url, t, a)
    page.keyboard.down('w')
    page.wait_for_function(f"{POS}[0] < 5.4")
    page.evaluate("import('/js/core/events.js').then(m => m.emit('image:open', { url: 'x.webp', alt: '' }))")
    frames(page, 2)
    before = page.evaluate(POS)
    frames(page, 10)
    assert page.evaluate(POS) == before
    page.keyboard.up('w')


def test_touch_drag_and_tap(browser, base_url):
    """手機：單指拖曳左右、上下都能轉；點地板走過去。"""
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    try:
        t, a, *_ = make_tour(eye=(1.2, EYE, -2.8), yaw=0, pitch=-60)
        enter(page, base_url, t, a)
        page.touchscreen.tap(195, 422)
        assert rest(page)[2] < -3.4
        yaw, pitch = page.evaluate(YAW), page.evaluate(PITCH)
        cdp = ctx.new_cdp_session(page)
        for kind, x, y in [('touchStart', 195, 500), ('touchMove', 215, 530), ('touchMove', 255, 580), ('touchEnd', 0, 0)]:
            cdp.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': [] if kind == 'touchEnd' else [{'x': x, 'y': y}]})
        frames(page)
        assert page.evaluate(YAW) > yaw + 0.1 and page.evaluate(PITCH) > pitch + 0.1
    finally:
        ctx.close()


# ---- 站點、隔壁空間、網址 ----

def test_walk_to_other_station_replaces_url(page, base_url):
    t, a, b, c, d = make_tour(eye=(1.5, EYE, -3.3))
    enter(page, base_url, t, a)
    length = page.evaluate("history.length")
    page.keyboard.down('w')
    wait_node(page, c)
    page.keyboard.up('w')
    assert f'node={c}' in page.url and page.evaluate("history.length") == length
    no_errors(page)


def test_walk_through_door_to_next_space(page, base_url):
    t, a, b, c, d = make_tour(eye=(4.2, EYE, -2))
    enter(page, base_url, t, a)
    page.wait_for_function(f"{SPACES}.length === 2")          # 走近出口就先載入隔壁
    page.keyboard.down('w')
    wait_node(page, b)
    page.keyboard.up('w')
    assert f'node={b}' in page.url and page.evaluate(POS)[0] > 6
    page.go_back()                                            # 走進另一個空間：可以按上一頁
    wait_node(page, a)
    page.wait_for_function(f"Math.abs({POS}[0] - 4.2) < 0.01")
    no_errors(page)


def test_walk_into_space_without_station(page, base_url):
    """樓梯這種沒有站點、也沒有量過門口位置的隔壁：靠 neighbors 先載入，走得進去。"""
    t, a, b, c, d = make_tour(eye=(4.2, EYE, -2))
    for k in ('space', 'eye', 'panoYaw'):
        del t['nodes'][b][k]
    t['nodes'][a]['exits'] = [{'to': d, 'yaw': 180}]
    t['nodes'][c]['exits'] = [{'to': a, 'yaw': -90}]
    enter(page, base_url, t, a)
    page.wait_for_function(f"{SPACES}.length === 2")
    page.keyboard.down('w')
    page.wait_for_function(f"{POS}[0] > 7")
    page.keyboard.up('w')
    assert page.evaluate(SPACES) == ['space:test-a', 'space:test-b']
    no_errors(page)


def test_marker_behind_wall_not_clickable(page, base_url):
    t, a, b, *_ = make_tour()
    t['nodes'][a]['exits'] = [{'to': b, 'yaw': 90, 'at': [8, 1.4, -3.8]}]     # 在隔壁房間的牆後面
    enter(page, base_url, t, a)
    page.wait_for_function("document.querySelector('#world [data-kind=\"exit\"]') && !document.querySelector('#world [data-kind=\"exit\"]').classList.contains('hotspot')")


MARKER = """(() => {
  const s = document.querySelector('a-scene'), m = document.querySelector('#world [data-kind="exit"]'), g = m.object3D.children[0];
  const eye = s.camera.getWorldPosition(new THREE.Vector3()), at = g.getWorldPosition(new THREE.Vector3());
  const r = g.geometry.parameters.radius * g.getWorldScale(new THREE.Vector3()).x, c = at.clone().project(s.camera);
  const edge = at.clone().add(new THREE.Vector3(r, 0, 0).applyQuaternion(g.getWorldQuaternion(new THREE.Quaternion()))).project(s.camera);
  const box = s.canvas.getBoundingClientRect();
  return { angle: r / eye.distanceTo(at), x: box.left + (c.x + 1) / 2 * box.width, y: box.top + (1 - c.y) / 2 * box.height,
    px: Math.abs(edge.x - c.x) / 2 * box.width, hit: m.classList.contains('hotspot'), shown: g.visible };
})()"""


@pytest.mark.parametrize('dist', [.5, 1, 2, 3])
def test_near_marker_is_not_bigger_than_in_photo(page, base_url, dist):
    """站得近的圖示不比照片裡大（照片裡半徑 0.1、距離 2 公尺），點得到的範圍跟看到的圓一樣；遠的照舊變小。"""
    t, a, b, *_ = make_tour(eye=(4.8, EYE, -3.5), yaw=0)
    t['nodes'][a]['exits'] = [{'to': b, 'yaw': 180, 'at': [4.8, EYE, -3.5 + dist]}]
    t['nodes'][a]['initialView'] = {'yaw': 180, 'pitch': 0}
    enter(page, base_url, t, a)
    frames(page)
    m = page.evaluate(MARKER)
    assert m['shown'] and m['hit']
    assert m['angle'] == pytest.approx(.1 / max(dist, 2), rel=.02)
    hit = lambda k: page.evaluate("""([x, y]) => {
      const s = document.querySelector('a-scene'), b = s.canvas.getBoundingClientRect(), rc = new THREE.Raycaster();
      rc.setFromCamera(new THREE.Vector2((x - b.left) / b.width * 2 - 1, 1 - (y - b.top) / b.height * 2), s.camera);
      return rc.intersectObject(document.querySelector('#world [data-kind="exit"]').object3D, true).length;
    }""", [m['x'] + m['px'] * k, m['y']])
    assert hit(.9) and not hit(1.1)
    no_errors(page)


def test_marker_is_whole_or_hidden(page, base_url):
    """圖示半邊卡進牆裡也要整個畫出來：中心看得到就整個畫在最前面。"""
    t, a, b, *_ = make_tour(eye=(4.8, EYE, -2), yaw=0)
    t['nodes'][a]['exits'] = [{'to': b, 'yaw': 0, 'at': [4.8, 1.5, -3.9]}]
    enter(page, base_url, t, a)
    frames(page)
    assert page.evaluate("(() => { const g = document.querySelector('#world [data-kind=\"exit\"]').object3D.children[0]; return [g.visible, g.material.depthTest, g.renderOrder]; })()") == [True, False, 10001]


def test_info_box_follows_while_walking(page, base_url):
    t, a, *_ = make_tour(eye=(4.8, EYE, -0.6), yaw=0)
    t['nodes'][a]['infos'] = [{'type': 'text', 'text': '測試說明', 'yaw': 0, 'at': [4.8, 1.5, -3.9]}]
    enter(page, base_url, t, a)
    page.mouse.move(500, 310)
    frames(page)
    page.mouse.click(500, 310)
    page.wait_for_selector('.info-box')
    page.keyboard.down('a')                                    # 往左走，框要往右移
    page.wait_for_function(f"{POS}[0] < 4.5")
    page.keyboard.up('a')
    rest(page)
    x, want = page.evaluate("""() => {
      const s = document.querySelector('a-scene'), r = document.querySelector('.info-box').getBoundingClientRect();
      const v = new THREE.Vector3(4.8, 1.5, -3.9).project(s.camera);
      return [(r.left + r.right) / 2, (v.x + 1) / 2 * s.canvas.getBoundingClientRect().width];
    }""")
    assert want > 520 and abs(x - want) <= 1.5
    no_errors(page)


# ---- 3D 與環景切換、釋放 ----

def test_switch_to_panorama_and_back(page, base_url):
    t, a, b, c, d = make_tour()
    enter(page, base_url, t, a)
    navigate(page, d)
    assert page.evaluate(SKY) and not page.evaluate(SHOWN) and page.evaluate(POS) == [0, 0, 0]
    cam = page.evaluate("(() => { const c = document.querySelector('a-scene').camera; return [c.near, c.far, c.fov]; })()")
    assert cam == [0.005, 10000, 75]
    assert page.evaluate("document.querySelector('#camera').getAttribute('look-controls').enabled") is True
    page.keyboard.press('w')
    frames(page)
    assert page.evaluate(POS) == [0, 0, 0], '環景不能走動'
    page.go_back()
    wait_node(page, a)
    page.wait_for_function(SHOWN)
    assert not page.evaluate(SKY)
    no_errors(page)


def test_gpu_memory_stable_across_spaces(page, base_url):
    t, a, b, c, d = make_tour()
    enter(page, base_url, t, a)
    seen = []
    for _ in range(3):
        for node in (b, d, a):
            navigate(page, node)
        page.wait_for_timeout(1500)                           # 等環景背景換成高解析度
        seen.append((page.evaluate(MEMORY), page.evaluate(SPACES)))
    assert seen[-1] == seen[0], f'來回後 GPU 資源增加：{seen}'


def test_broken_space_falls_back_to_panorama(page, base_url):
    t, a, *_ = make_tour(generator='no-such-room')
    enter(page, base_url, t, a)
    assert page.evaluate(SKY) and page.evaluate(SPACES) == [] and page.evaluate(POS) == [0, 0, 0]
    assert '改用照片' in page.text_content('#toast')
    no_errors(page)


# ---- 讀 GLB（灰模會走這條路） ----

def glb(quads, **material):
    """最小的 GLB：一個 mesh，每個 quad 是 4 個 [x, y, z]。material：材質設定，不給就用預設。"""
    pos = b''.join(struct.pack('<3f', *p) for q in quads for p in q)
    idx = b''.join(struct.pack('<6H', *(i * 4 + k for k in (0, 1, 2, 0, 2, 3))) for i in range(len(quads)))
    pts = [p for q in quads for p in q]
    doc = {
        'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}, 'indices': 1}]}],
        'buffers': [{'byteLength': len(pos) + len(idx)}],
        'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': len(pos)}, {'buffer': 0, 'byteOffset': len(pos), 'byteLength': len(idx)}],
        'accessors': [
            {'bufferView': 0, 'componentType': 5126, 'count': len(pts), 'type': 'VEC3',
             'min': [min(p[k] for p in pts) for k in range(3)], 'max': [max(p[k] for p in pts) for k in range(3)]},
            {'bufferView': 1, 'componentType': 5123, 'count': len(quads) * 6, 'type': 'SCALAR'}],
    }
    if material:
        doc['materials'] = [material]
        doc['meshes'][0]['primitives'][0]['material'] = 0
    js = json.dumps(doc).encode()
    js += b' ' * (-len(js) % 4)
    data = pos + idx
    data += b'\0' * (-len(data) % 4)
    body = struct.pack('<2I', len(js), 0x4E4F534A) + js + struct.pack('<2I', len(data), 0x004E4942) + data
    return struct.pack('<3I', 0x46546C67, 2, 12 + len(body)) + body


def test_loads_glb_space(page, base_url):
    floor = [[0, 0, 0], [6, 0, 0], [6, 0, -4], [0, 0, -4]]
    wall = [[3, 0, 0], [3, 2.6, 0], [3, 2.6, -4], [3, 0, -4]]
    t, a, *_ = make_tour()
    del t['spaces']['test-a']['generator']
    page.route('**/spaces/test-a/*.glb', lambda r: r.fulfill(status=404) if 'props' in r.request.url
               else r.fulfill(content_type='model/gltf-binary', body=glb([floor, wall])))
    enter(page, base_url, t, a)
    assert page.evaluate(SPACES) == ['space:test-a'] and not page.evaluate(SKY)
    page.keyboard.down('w')
    x, *_ = rest(page)
    page.keyboard.up('w')
    assert x == pytest.approx(3 - RADIUS, abs=0.03)


PHOTO = """document.querySelector('a-scene').object3D.children.find(o => o.name === 'space:test-a').children.map(g => {
  let m = null; g.traverse(o => { if (o.isMesh) m = o.material; }); return m && [m.toneMapped, +m.color.r.toFixed(3)]; })"""


@pytest.mark.parametrize('found', [True, False], ids=['有檔案', '載不到'])
def test_photo_projection(page, base_url, found):
    """photo: true 多載 photo.glb：不做色調轉換；載不到時家具照樣顯示。"""
    floor = [[0, 0, 0], [6, 0, 0], [6, 0, -4], [0, 0, -4]]
    wall = [[3, 0, 0], [3, 2.6, 0], [3, 2.6, -4], [3, 0, -4]]
    asked = []

    def answer(r):
        name = r.request.url.split('/')[-1].split('?')[0]
        asked.append(name)
        r.fulfill(status=404) if name == 'photo.glb' and not found else r.fulfill(content_type='model/gltf-binary', body=glb([floor, wall]))

    t, a, b, c, d = make_tour()
    del t['spaces']['test-a']['generator']
    t['spaces']['test-a']['photo'] = True
    page.route('**/spaces/test-a/*.glb', answer)
    enter(page, base_url, t, a)
    page.wait_for_function(f'({PHOTO}).length === {3 if found else 2}')          # 外殼、家具、照片
    assert asked.count('photo.glb') == 1
    assert [m[0] for m in page.evaluate(PHOTO)].count(False) == (1 if found else 0)
    memory = page.evaluate(MEMORY)
    for _ in range(2):
        navigate(page, d)
        navigate(page, a)
        page.wait_for_function(f'({PHOTO}).length === {3 if found else 2}')
    assert page.evaluate(MEMORY)[1] <= memory[1], '來回後 GPU 資源增加'


def test_furniture_does_not_wait_for_photo(page, base_url):
    """照片投影還沒抓完：家具照樣先出來；抓完才加上去。"""
    quad = glb([[[0, 0, 0], [6, 0, 0], [6, 0, -4], [0, 0, -4]]])
    t, a, *_ = make_tour()
    del t['spaces']['test-a']['generator']
    t['spaces']['test-a']['photo'] = True
    held = []
    page.route('**/spaces/test-a/*.glb', lambda r: held.append(r) if r.request.url.split('?')[0].endswith('photo.glb') else r.fulfill(content_type='model/gltf-binary', body=quad))
    enter(page, base_url, t, a)
    page.wait_for_function(f'({PHOTO}).length === 2')          # 外殼、家具
    for _ in range(40):
        if held:
            break
        page.wait_for_timeout(100)
    assert len(held) == 1
    held[0].fulfill(content_type='model/gltf-binary', body=quad)
    page.wait_for_function(f'({PHOTO}).length === 3')


def test_photo_edges_keep_canvas_opaque(page, base_url):
    """照片剪影的邊緣反鋸齒：畫布的 alpha 要維持不透明，不然會透出頁面底色、變成白邊。"""
    wall = [[2, 0, -3], [4, 0, -3], [4, 2.6, -3], [2, 2.6, -3]]
    t, a, *_ = make_tour()
    del t['spaces']['test-a']['generator']
    t['spaces']['test-a']['photo'] = True
    floor = [[0, 0, 0], [6, 0, 0], [6, 0, -4], [0, 0, -4]]
    cut = {'alphaMode': 'MASK', 'alphaCutoff': 0.5}
    page.route('**/spaces/test-a/*.glb', lambda r: r.fulfill(content_type='model/gltf-binary', body=glb([floor, wall], **(cut if 'photo.glb' in r.request.url else {}))))
    enter(page, base_url, t, a)
    page.wait_for_function(f'({PHOTO}).length === 3')
    count = page.evaluate("""async () => {
      const T = await import('three'), s = document.querySelector('a-scene'), r = s.renderer, g = r.getContext();
      let mesh = null;
      s.object3D.children.find(o => o.name === 'space:test-a').traverse(o => { if (o.isMesh && o.material.alphaTest > 0) mesh = o; });
      const m = mesh.material, p = mesh.geometry.attributes.position, uv = new Float32Array(p.count * 2);
      for (let i = 0; i < p.count; i++) { uv[i * 2] = (p.getX(i) - 2) / 2; uv[i * 2 + 1] = p.getY(i) / 2.6; }
      mesh.geometry.setAttribute('uv', new T.BufferAttribute(uv, 2));
      // 一格一格漸變的剪影：很多像素落在切邊上
      const n = 64, d = new Uint8Array(n * n * 4).map((_, i) => 127 + 127 * Math.sin((i >> 2) % n) * Math.cos((i >> 2) / n | 0));
      m.alphaMap = Object.assign(new T.DataTexture(d, n, n), { needsUpdate: true, magFilter: T.LinearFilter });
      m.side = T.DoubleSide;
      m.needsUpdate = true;
      const c = new T.PerspectiveCamera(60, 1, 0.05, 50), z = r.getSize(new T.Vector2());
      c.position.set(3, 1.3, -1); c.lookAt(3, 1.3, -3); c.updateMatrixWorld(true);
      const look = () => {
        r.render(s.object3D, c);
        const w = g.drawingBufferWidth, h = g.drawingBufferHeight, b = new Uint8Array(w * h * 4);
        g.readPixels(0, 0, w, h, g.RGBA, g.UNSIGNED_BYTE, b);
        return b.filter((v, i) => i % 4 === 3 && v < 250).length;
      };
      const now = look();
      m.blending = T.NormalBlending;          // 對照：沒有這項處理時真的會透
      return [now, look()];
    }""")
    assert count[0] == 0 and count[1] > 0, count


def test_photo_projection_follows_view_light(page, base_url):
    """從隔壁看過來要變暗時，照片投影的面也一起變暗。"""
    quad = glb([[[0, 0, 0], [6, 0, 0], [6, 0, -4], [0, 0, -4]]])
    t, a, b, *_ = make_tour()
    del t['spaces']['test-a']['generator']
    t['spaces']['test-a']['photo'] = True
    t['spaces']['test-b']['viewLight'] = {'test-a': 0.5}
    page.route('**/spaces/test-a/*.glb', lambda r: r.fulfill(content_type='model/gltf-binary', body=quad))
    enter(page, base_url, t, b)
    page.wait_for_function(f"{SPACES}.includes('space:test-a')")
    page.wait_for_function(f'({PHOTO}).some(m => m && !m[0] && m[1] === 0.5)')


def test_wall_top_below_is_not_another_floor(page, base_url):
    """樓下的牆頂和樓上的地板同高：踩過去不可以變成站在樓下的站點，樓上也不可以被收掉。"""
    up, down = [[0, 3, 0], [6, 3, 0], [6, 3, -4], [0, 3, -4]], [[0, 0, 0], [6, 0, 0], [6, 0, -4], [0, 0, -4]]
    top = [[2, 3.01, 0], [3, 3.01, 0], [3, 3.01, -4], [2, 3.01, -4]]
    t, a, b, *_ = make_tour(eye=(1.5, 3 + EYE, -2))
    n = t['nodes']
    n[a]['exits'], n[b]['exits'] = [{'to': b, 'yaw': 180}], [{'to': a, 'yaw': 0}]
    n[b]['eye'] = [2.5, EYE, -2]
    for s in ('test-a', 'test-b'):
        del t['spaces'][s]['generator']
    page.route('**/spaces/test-*/*.glb', lambda r: r.fulfill(status=404) if 'props' in r.request.url
               else r.fulfill(content_type='model/gltf-binary', body=glb([up] if 'test-a' in r.request.url else [down, top])))
    enter(page, base_url, t, a)
    page.wait_for_function(f"{SPACES}.length === 2")
    page.keyboard.down('w')
    page.wait_for_function(f"{POS}[0] > 2.4 && {POS}[1] > 4.555")          # 踩在樓下的牆頂上
    page.wait_for_function(f"{POS}[0] > 4")
    page.keyboard.up('w')
    assert page.evaluate('document.documentElement.dataset.node') == a
    assert page.evaluate(SPACES) == ['space:test-a', 'space:test-b']


# ---- 烘好的空間：拉門、光影圖、反射（測試房間 C、D，尺寸自編） ----

DOOR = """(n => { let x = null; document.querySelector('a-scene').object3D.traverse(o => { if (o.name === n) x = o.position.x; }); return x; })"""
LOADS = "import('/js/viewer/space3d/test-room.js').then(m => m.testRoom.loads)"
HIGH, LOW = '&quality=high', '&quality=low'


def make_door_tour(eye=(3.2, EYE, -1), yaw=0, pitch=0):
    """a 在有反射地板的 C，b 在拉門另一邊的 D；c 也在 C；d 維持環景。"""
    t, a, b, c, d = make_tour()
    floor = t['nodes'][a]['floor']
    t['spaces'] = {'test-c': {'floor': floor, 'status': 'draft', 'generator': 'test-c', 'neighbors': ['test-d']},
                   'test-d': {'floor': floor, 'status': 'draft', 'generator': 'test-d', 'neighbors': ['test-c']}}
    n = t['nodes']
    view = {'yaw': yaw, 'pitch': pitch}
    n[a].update(space='test-c', eye=list(eye), initialView=view, exits=[{'to': b, 'yaw': 0, 'pitch': 40, 'at': [3.2, 2.2, -2.1]}, {'to': d, 'yaw': 180}])
    n[b].update(space='test-d', eye=[3.2, EYE, -4], initialView=view, exits=[{'to': a, 'yaw': 180, 'pitch': 40, 'at': [3.2, 2.2, -2.1]}])
    n[c].update(space='test-c', eye=[6.3, EYE, -1], initialView=view, exits=[{'to': a, 'yaw': -90}])
    return t, a, b, c, d


def door_ready(page):
    page.wait_for_function(f"{SPACES}.length === 2 && {DOOR}('door_paper_l') !== null")
    frames(page)


BACKDROP = """(() => { let v = null; document.querySelector('a-scene').object3D.traverse(o => { if (o.name === 'backdrop_test-d') v = o.visible; }); return v; })()"""


def test_backdrop_until_visible_neighbor_loads(page, base_url):
    """離門口很遠：沒列在 sees 就不載隔壁、用替身墊著；列了就一進來載，載好換掉替身。"""
    t, a, *_ = make_door_tour(eye=(6.8, EYE, -0.3))
    enter(page, base_url, t, a, extra=HIGH)
    frames(page)
    assert page.evaluate(SPACES) == ['space:test-c'] and page.evaluate(BACKDROP) is True
    t['spaces']['test-c']['sees'] = ['test-d']
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    assert page.evaluate(BACKDROP) is False
    no_errors(page)


def test_backdrop_never_covers_what_is_right_in_front_of_it(page, base_url):
    """替身凸到窗戶前面不到 4 公分：還是畫窗戶。隔更遠就照實擋住。"""
    t, a, *_ = make_door_tour(eye=(6.8, EYE, -0.3))
    enter(page, base_url, t, a, extra=HIGH)
    frames(page)
    red = """gap => { const s = document.querySelector('a-scene'), { renderer: r, camera } = s; let b = null; s.object3D.traverse(o => { if (o.name === 'backdrop_test-d') b = o; });
      const mesh = b.isMesh ? b : b.getObjectByProperty('isMesh', true), box = new THREE.Box3().setFromObject(mesh), c = box.getCenter(new THREE.Vector3()), scene = new THREE.Scene(), eye = new THREE.PerspectiveCamera(50, 1, 0.05, 100);
      const wall = new THREE.Mesh(new THREE.PlaneGeometry(9, 9), new THREE.MeshBasicMaterial({ color: '#f00', side: THREE.DoubleSide, toneMapped: false })), stand = new THREE.Mesh(mesh.geometry, mesh.material);
      stand.applyMatrix4(mesh.matrixWorld); wall.position.copy(c); wall.position.z -= gap; eye.position.copy(c); eye.position.z += 2; scene.add(wall, stand);
      const t = new THREE.WebGLRenderTarget(4, 4), px = new Uint8Array(4); r.setRenderTarget(t); r.render(scene, eye); r.readRenderTargetPixels(t, 2, 2, 1, 1, px); r.setRenderTarget(null);
      t.dispose(); wall.geometry.dispose(); wall.material.dispose(); return px[0] > 150; }"""
    assert page.evaluate(red, 0.02) is True and page.evaluate(red, 0.1) is False
    no_errors(page)


DARK, SKY_COLOR = '1c1a18', 'a6bfdd'
BACKGROUND = "document.querySelector('a-scene').object3D.background.getHexString()"
SKY_VISIBLE = "document.querySelector('a-scene').object3D.getObjectByName('window-sky').visible"
FAR = "document.querySelector('a-scene').object3D.children.filter(o => o.name.startsWith('far:')).map(o => [o.name.slice(4), o.visible]).sort()"
PIECES = """(() => { const v = {}; document.querySelector('a-scene').object3D.traverse(o => { if (/^backdrop_/.test(o.name)) v[o.name.slice(9)] = o.visible; }); return v; })()"""


def far_glb(page):
    page.route('**/far/*.glb', lambda r: r.fulfill(content_type='model/gltf-binary', body=glb([[[0, 0, -30], [9, 0, -30], [9, 9, -30], [0, 9, -30]]])))
    page.route('**/materials/materials.json', lambda r: r.fulfill(json={}))


@pytest.mark.parametrize('lost', [False, True], ids=['貼圖正常', '貼圖抓不到'])
def test_room_keeps_cutout_leaves(page, base_url, lost):
    """房間裡的樹葉（檔案標 MASK）照貼圖透明度去背、邊緣磨平；貼圖抓不到就不畫，不會變成一片片方塊。沒標的不受影響。"""
    floor, leaf = [[0, 0, 0], [6, 0, 0], [6, 0, -4], [0, 0, -4]], [[3, 0, -2], [4, 0, -2], [4, 1, -2], [3, 1, -2]]
    t, a, *_ = make_tour()
    del t['spaces']['test-a']['generator']
    t['spaces']['test-a']['baked'] = True
    page.route('**/spaces/test-a/space.json', lambda r: r.fulfill(json={'range': 8, 'materials': {'shell': ['M_solid'], 'props': ['M_leaf']}, 'bytes': {'first': 1, 'shape': 1, 'detail': 1}, 'bounds': {'min': [0, 0, -4], 'max': [6, 3, 0]}}))
    page.route('**/spaces/test-a/*.glb', lambda r: r.fulfill(content_type='model/gltf-binary', body=glb([leaf], name='M_leaf', alphaMode='MASK', doubleSided=True)
               if 'props' in r.request.url else glb([floor], name='M_solid')))
    page.route('**/materials/materials.json', lambda r: r.fulfill(json={'M_leaf': {'basecolor': 'leaf.ktx2', 'average': {'basecolor': [86, 89, 59, 200]}}}))
    picture = next((Path(__file__).parents[1] / 'site/tours').glob('*/materials/M_street_leaf_basecolor@*.ktx2')).read_bytes()
    page.route('**/materials/leaf.ktx2', lambda r: r.fulfill(status=404) if lost else r.fulfill(body=picture, content_type='image/ktx2'))
    enter(page, base_url, t, a, extra=HIGH)
    look = """() => { const v = {}; document.querySelector('a-scene').object3D.traverse(o => { const m = o.material; if (o.isMesh && /^M_(leaf|solid)$/.test(m.name)) v[m.name] = [m.visible, m.alphaTest, m.alphaToCoverage, m.transparent, !!m.map?.isCompressedTexture]; }); return v; }"""
    want = {'M_leaf': [not lost, 0.5, True, False, not lost], 'M_solid': [True, 0, False, False, False]}
    page.wait_for_function(f"want => JSON.stringify(Object.entries(({look})()).sort()) === JSON.stringify(Object.entries(want).sort())", arg=want)


def test_far_pack_keeps_cutout_leaves(page, base_url):
    """遠景的樹葉照貼圖的透明度去背：檔案標 MASK 的材質，換成網站的材質後裁切值要留著；沒標的不裁。"""
    t, a, *_ = make_door_tour()
    t['spaces']['test-c'].update(sees=['test-d'], far=['far-leaf', 'far-solid'])
    quad = [[0, 0, -30], [9, 0, -30], [9, 9, -30], [0, 9, -30]]
    page.route('**/far/*.glb', lambda r: r.fulfill(content_type='model/gltf-binary',
               body=glb([quad], name='M_leaf', alphaMode='MASK') if 'far-leaf' in r.request.url else glb([quad], name='M_solid')))
    page.route('**/materials/materials.json', lambda r: r.fulfill(json={}))
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    page.wait_for_function(f"{FAR}.length === 2")
    cut = """(() => { const v = {}; for (const g of document.querySelector('a-scene').object3D.children) if (/^far:/.test(g.name)) g.traverse(o => { if (o.isMesh) v[o.material.name] = o.material.alphaTest; }); return v; })()"""
    assert page.evaluate(cut) == {'M_leaf': 0.5, 'M_solid': 0}
    no_errors(page)


def test_far_pack_loads_last_and_stays(page, base_url):
    """窗外遠景：這間和看得到的隔壁載好後才載；只在看得到的空間顯示；離開再回來不重載；對街的替身跟著藏。"""
    t, a, b, c, d = make_door_tour()
    t['spaces']['test-c'].update(sees=['test-d'], far=['far-street'])
    far_glb(page)
    asked = []
    page.on('request', lambda r: asked.append(r.url) if '/far/' in r.url else None)
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    page.wait_for_function(f"{FAR}.length === 1")
    frames(page)
    assert page.evaluate(FAR) == [['far-street', True]]
    assert page.evaluate(PIECES) == {'test-d': False, 'outside': True, 'far-street': False}
    assert page.evaluate(BACKGROUND) == SKY_COLOR
    assert page.evaluate(SKY_VISIBLE)
    page.evaluate("document.querySelector('a-scene').addState('vr-mode')")
    frames(page)
    assert not page.evaluate(SKY_VISIBLE) and page.evaluate(BACKGROUND) == SKY_COLOR
    page.evaluate("document.querySelector('a-scene').removeState('vr-mode')")
    frames(page)
    assert page.evaluate(SKY_VISIBLE)
    navigate(page, b)
    assert page.evaluate(BACKGROUND) == DARK
    assert not page.evaluate(SKY_VISIBLE)
    assert page.evaluate(FAR) == [['far-street', False]], '隔壁看不到對街，不用畫'
    navigate(page, d)
    assert not page.evaluate(SKY_VISIBLE)
    navigate(page, a)
    frames(page)
    assert page.evaluate(SKY_VISIBLE)
    assert page.evaluate(FAR) == [['far-street', True]] and len(asked) == 1


def test_simple_version_until_real_space_loads(page, base_url):
    """有顏色的簡化版：真的那間沒載時顯示，並換掉素色替身；真的載好就藏；全程只下載一次。"""
    t, a, b, c, d = make_door_tour(eye=(6.8, EYE, -0.3))        # 離門口很遠，隔壁還不會載
    t['spaces']['test-c'].update(simple=['test-d'])
    far_glb(page)
    asked = []
    page.on('request', lambda r: asked.append(r.url) if '/far/' in r.url else None)
    enter(page, base_url, t, a, extra=HIGH)
    page.wait_for_function(f"{FAR}.length === 1")
    frames(page)
    assert page.evaluate(SPACES) == ['space:test-c'] and page.evaluate(FAR) == [['far-test-d', True]]
    assert page.evaluate(PIECES)['test-d'] is False, '精細的已經在，素色的不能再出現'
    navigate(page, b)
    navigate(page, c)
    door_ready(page)
    assert page.evaluate(FAR) == [['far-test-d', False]], '真的那間在，簡化版要藏'
    assert page.evaluate(PIECES)['test-d'] is False and len(asked) == 1
    assert page.evaluate(BACKGROUND) == DARK, '只有簡化版的空間看不到屋外，背景不是天空'
    no_errors(page)


def test_simple_version_waits_for_its_place(page, base_url):
    """只在某個地點附近才看得到的簡化版（simpleNear）：站得遠不下載，走近才抓；還沒到之前素色替身留著。
    真的隔壁什麼時候載好由測試決定（window.letGo），電腦快慢、多走幾步都不影響結果。"""
    t, a, *_ = make_door_tour(eye=(6.8, EYE, -0.3))
    t['spaces']['test-c'].update(simple=['test-d'], simpleNear={'test-d': [4.8, 0, -0.3]})
    far_glb(page)
    asked = []
    page.on('request', lambda r: asked.append(r.url) if '/far/' in r.url else None)
    page.add_init_script("window.slow = new Promise(r => { window.letGo = r; }); window.addEventListener('DOMContentLoaded', () => import('/js/viewer/space3d/test-room.js').then(m => { m.testRoom.slow = window.slow; }))")
    enter(page, base_url, t, a, extra=HIGH)
    page.wait_for_timeout(1500)
    frames(page)
    assert asked == [] and page.evaluate(PIECES)['test-d'] is True
    page.keyboard.down('a')
    page.wait_for_function(f"{FAR}.length === 1")
    page.wait_for_function(f"{SPACES}.includes('space:test-d')")          # 走到真的隔壁也開始載（外殼到了，家具還被擋著）
    page.keyboard.up('a')
    frames(page)
    assert page.evaluate(FAR) == [['far-test-d', True]] and page.evaluate(PIECES)['test-d'] is False and len(asked) == 1, '真的隔壁還沒載好：一定要看到簡化版'
    page.evaluate('window.letGo()')
    real = "document.querySelector('a-scene').object3D.children.find(o => o.name === 'space:test-d').visible"
    page.wait_for_function(f"{real} && !{FAR}[0][1]")
    assert page.evaluate(PIECES)['test-d'] is False and len(asked) == 1
    no_errors(page)


def test_simple_version_stays_until_furniture_arrives(page, base_url):
    """隔壁的門窗在家具檔：外殼先到時不能換掉簡化版，不然會先看到沒有門窗的空房間。走進去就一定畫真的。"""
    t, a, b, c, d = make_door_tour()
    t['spaces']['test-c'].update(sees=['test-d'], simple=['test-d'])
    far_glb(page)
    page.add_init_script("window.slow = new Promise(r => { window.letGo = r; }); window.addEventListener('DOMContentLoaded', () => import('/js/viewer/space3d/test-room.js').then(m => { m.testRoom.slow = window.slow; }))")
    enter(page, base_url, t, a, extra=HIGH)
    page.wait_for_function(f"{SPACES}.includes('space:test-d')")
    frames(page)
    real = "document.querySelector('a-scene').object3D.children.find(o => o.name === 'space:test-d').visible"
    assert page.evaluate(real) is False and page.evaluate(FAR) == [['far-test-d', True]], '家具還沒到，仍畫簡化版'
    page.evaluate('window.letGo()')
    page.wait_for_function(f"{real} && !{FAR}[0][1]")
    no_errors(page)


@pytest.mark.parametrize('lost', [[], ['stain', 'checker']], ids=['貼圖正常', '貼圖抓不到'])
def test_stain_is_hidden_when_its_texture_fails(page, base_url, lost):
    """污漬是疊在牆上的透明薄片：底色圖抓不到時整層不畫，不能變成實心黑塊。其他材質照舊畫素色。"""
    t, a, *_ = make_door_tour()
    page.add_init_script("window.addEventListener('DOMContentLoaded', () => import('/js/viewer/space3d/test-room.js').then(m => { m.testRoom.stain = true; m.testRoom.lost = %s; }))" % json.dumps(lost))
    enter(page, base_url, t, a, extra=HIGH)
    seen = page.evaluate("""() => { const v = {}; document.querySelector('a-scene').object3D.traverse(o => { if (o.isMesh && /^T_(stain|floor)$/.test(o.material.name)) v[o.material.name] = o.material.visible; }); return v; }""")
    assert seen == {'T_stain': not lost, 'T_floor': True}


def test_simple_version_comes_before_visible_neighbor(page, base_url):
    """看得到的隔壁也列了簡化版：簡化版先到，隔壁才開始載，深色擋板不會停太久。擋板是米色的暗處，不是近黑。"""
    t, a, *_ = make_door_tour()
    t['spaces']['test-c'].update(sees=['test-d'], simple=['test-d'])
    far_glb(page)
    held = []
    page.route('**/far/*.glb', lambda r: held.append(r))
    enter(page, base_url, t, a, extra=HIGH)
    for _ in range(40):
        if held:
            break
        page.wait_for_timeout(100)
    page.wait_for_timeout(500)
    assert len(held) == 1 and page.evaluate(SPACES) == ['space:test-c']
    held[0].fulfill(status=404)                # 載不到也算結束，隔壁不能一直等
    page.wait_for_function(f"{SPACES}.includes('space:test-d')")
    fill = """(() => { let c = null; document.querySelector('a-scene').object3D.traverse(o => { if (o.isMesh && !c) for (let p = o; p; p = p.parent) if (/^backdrop_/.test(p.name)) c = [o.material.color.getHexString(), o.material.vertexColors, o.material.toneMapped]; }); return c; })()"""
    assert page.evaluate(fill) == ['5a5145', False, False]


def test_simple_version_listed_by_a_space_without_station(page, base_url):
    """樓梯沒有站點，走上去之後目前空間還是上一間：樓梯自己列的簡化版也要載入並顯示。"""
    t, a, b, *_ = make_door_tour()
    for k in ('space', 'eye'):
        del t['nodes'][b][k]
    t['nodes'][a]['exits'] = [e for e in t['nodes'][a]['exits'] if e['to'] != b]
    t['spaces']['test-a'] = {'floor': t['spaces']['test-c']['floor'], 'status': 'draft', 'generator': 'test-a'}
    t['spaces']['test-d']['simple'] = ['test-a']
    far_glb(page)
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    assert page.evaluate(FAR) == []
    page.keyboard.down('w')
    page.wait_for_function(f"{FAR}.some(([k, shown]) => k === 'far-test-a' && shown)")
    page.keyboard.up('w')
    no_errors(page)


def test_plain_piece_stays_where_far_pack_is_not_listed(page, base_url):
    """遠景包在別間載過，但這間沒列就不會畫：替身要留著，不能變成空的。"""
    t, a, b, *_ = make_door_tour()
    t['spaces']['test-d'].update(far=['far-street'])
    far_glb(page)
    enter(page, base_url, t, b, extra=HIGH)
    door_ready(page)
    page.wait_for_function(f"{FAR}.length === 1")
    navigate(page, a)
    frames(page)
    assert page.evaluate(FAR) == [['far-street', False]] and page.evaluate(PIECES)['far-street'] is True
    no_errors(page)


PANELS = """(() => { const v = {}; document.querySelector('a-scene').object3D.traverse(o => { if (/^door_paper_f[lr]$/.test(o.name)) v[o.name.slice(12)] = o.visible; }); return v; })()"""


def test_blocked_objects_are_not_drawn_inside_area(page, base_url):
    """hides：站在範圍裡，隔壁列出的物件不畫、沒列的照畫；走出範圍（還沒離開這間）就畫回來，走回去又不畫；走進隔壁一定要畫。"""
    t, a, b, c, d = make_door_tour(eye=(2.4, EYE, -1), yaw=90)
    t['spaces']['test-c'].update(sees=['test-d'], hides={'test-d': {'parts': ['door_paper_fl'], 'area': [0, -2, 3.2, 0]}})
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    page.wait_for_function(f"Object.keys({PANELS}).length === 2")
    frames(page)
    assert page.evaluate(PANELS) == {'l': False, 'r': True}
    triangles = "(() => { let n = 0; const s = document.querySelector('a-scene').object3D; s.traverseVisible(o => { if (o.isMesh) n += (o.geometry.index || o.geometry.attributes.position).count / 3; }); return n; })()"
    few = page.evaluate(triangles)
    page.keyboard.down('w')
    page.wait_for_function("document.querySelector('#camera').object3D.position.x > 3.3")
    page.keyboard.up('w')
    frames(page)
    assert page.evaluate(PANELS) == {'l': True, 'r': True} and page.evaluate(triangles) > few
    page.keyboard.down('s')
    page.wait_for_function("document.querySelector('#camera').object3D.position.x < 3")
    page.keyboard.up('s')
    frames(page)
    assert page.evaluate(PANELS) == {'l': False, 'r': True}
    navigate(page, b)
    frames(page)
    assert page.evaluate(PANELS) == {'l': True, 'r': True}
    no_errors(page)


# 各空間材質實際送進著色器的亮度倍率（不重複的值）
BRIGHTNESS = """(() => { const v = {}; const r = document.querySelector('a-scene').renderer;
  document.querySelector('a-scene').object3D.children.filter(o => o.name.startsWith('space:')).forEach(g => { const s = new Set();
    g.traverseVisible(o => { const u = o.material && r.properties.get(o.material).uniforms; if (u && u.spaceLight) s.add(u.spaceLight.value); }); v[g.name.slice(6)] = [...s]; });
  return v; })()"""


def test_fixed_station_only_turns_and_room_is_dimmed_from_outside(page, base_url):
    """fixed：眼睛停在 eye 的高度，按鍵、搖桿、點地板都不能走，還能轉頭與點標記離開。outsideLight：人不在這間時才壓暗。"""
    t, a, b, c, d = make_door_tour(pitch=-25)       # 往下看：門另一邊和自己的地板都要在畫面裡，畫過才讀得到亮度
    low = [3.2, 0.9, -4]
    t['spaces']['test-c']['sees'] = ['test-d']
    t['spaces']['test-d'].update(fixed=True, outsideLight=0.25)
    t['nodes'][b]['eye'] = low
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    frames(page)
    outside = page.evaluate(BRIGHTNESS)
    assert outside['test-d'] == [0.25] and outside['test-c'] == [1]
    navigate(page, b)
    frames(page)
    assert page.evaluate(BRIGHTNESS)['test-d'] == [1]
    assert page.evaluate(POS) == pytest.approx(low, abs=1e-3)
    page.keyboard.down('w')
    page.evaluate("import('/js/core/events.js').then(m => m.emit('walk', { x: 1, y: 0 }))")
    page.wait_for_timeout(500)
    page.keyboard.up('w')
    page.mouse.click(640, 700)
    page.wait_for_timeout(300)
    assert page.evaluate(POS) == pytest.approx(low, abs=1e-3)
    before = page.evaluate(YAW)
    page.mouse.move(600, 400)
    page.mouse.down()
    page.mouse.move(700, 400, steps=4)
    page.mouse.up()
    assert page.evaluate(YAW) != before
    navigate(page, a)
    frames(page)
    assert page.evaluate(BRIGHTNESS)['test-d'] == [0.25]
    x = page.evaluate(POS)[0]
    page.keyboard.down('d')
    page.wait_for_function(f"Math.abs({POS}[0] - {x}) > 0.2")
    page.keyboard.up('d')
    no_errors(page)


def test_hides_list_uses_each_area(page, base_url):
    """hides 給清單：每一組各看自己的範圍，範圍可以重疊。"""
    t, a, *_ = make_door_tour(eye=(2.4, EYE, -1), yaw=90)
    t['spaces']['test-c'].update(sees=['test-d'], hides={'test-d': [{'parts': ['door_paper_fl'], 'area': [0, -2, 3.2, 0]}, {'parts': ['door_paper_fr'], 'area': [0, -2, 2.8, 0]}]})
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    page.wait_for_function(f"Object.keys({PANELS}).length === 2")
    frames(page)
    assert page.evaluate(PANELS) == {'l': False, 'r': False}
    for x, want in ((2.9, {'l': False, 'r': True}), (3.3, {'l': True, 'r': True})):
        page.keyboard.down('w')
        page.wait_for_function(f"document.querySelector('#camera').object3D.position.x > {x}")
        page.keyboard.up('w')
        frames(page)
        assert page.evaluate(PANELS) == want
    no_errors(page)


# 兩片離得很遠的面合成一個物件：包圍球包住鏡頭，長方體卻全在背後
CULL = """async () => {
  const THREE = await import('three'), { cullByBox } = await import('/js/viewer/space3d/culling.js');
  const cam = new THREE.PerspectiveCamera(75, 2, 0.05, 100), g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute([-20, 0, 1, -19, 0, 1, -20, 9, 1, 20, 0, 6, 19, 0, 6, 20, 9, 6], 3));
  const mesh = new THREE.Mesh(g), other = new THREE.Mesh(g), out = {};
  cam.updateMatrixWorld();
  const f = new THREE.Frustum().setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse));
  out.sphere = f.intersectsObject(mesh);
  cullByBox(THREE, mesh); cullByBox(THREE, mesh);
  out.behind = f.intersectsObject(mesh); out.untouched = f.intersectsObject(other);
  mesh.position.z = -10; mesh.updateMatrixWorld();
  out.moved = f.intersectsObject(mesh);
  return out;
}"""


def test_big_merged_object_behind_camera_is_not_drawn(page, base_url):
    page.goto(f'{base_url}/')
    assert page.evaluate(CULL) == {'sphere': True, 'behind': False, 'untouched': True, 'moved': True}


def test_missing_far_pack_keeps_backdrop(page, base_url):
    t, a, *_ = make_door_tour()
    t['spaces']['test-c'].update(sees=['test-d'], far=['far-street'])
    asked = []
    page.route('**/far/*.glb', lambda r: (asked.append(1), r.fulfill(status=404)))
    page.route('**/materials/materials.json', lambda r: r.fulfill(json={}))
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    for _ in range(40):                    # 電腦忙的時候，遠景要等隔壁都載完才去要
        if asked:
            break
        page.wait_for_timeout(250)
    page.wait_for_timeout(1000)
    assert page.evaluate(FAR) == [] and len(asked) == 1, '載不到不要一直重試'
    assert page.evaluate(PIECES)['far-street'] is True


def test_tinted_material_shares_texture(page, base_url):
    """變色版（extras.texture）：和原本的材質用同一個 Texture 物件，保留自己的顏色。"""
    t, a, *_ = make_door_tour()
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    m = page.evaluate("""(() => { const m = {}; document.querySelector('a-scene').object3D.traverse(o => { if (o.isMesh) m[o.material.name] = o.material; });
      const a = m.T_floor, b = m.T_floor_red; return [!!a.map, a.map === b.map, a.color.getHexString(), b.color.getHexString()]; })()""")
    assert m == [True, True, 'ffffff', 'ff8080']
    assert page.evaluate("performance.getEntriesByType('resource').filter(e => e.name.includes('/pano/')).length") == 0, '3D 裡不要預載環景圖，網路留給房間'
    no_errors(page)


LEND = """window.addEventListener('DOMContentLoaded', () => import('/js/viewer/space3d/test-room.js').then(m => {
  window.room = m.testRoom; m.testRoom.lend = { material: 'T_floor', space: 'test-c' }; }))"""


def test_material_borrows_probe_of_another_space(page, base_url):
    """材質 extras 的 probe：用別間的反射圖和範圍，同一張只載一次。"""
    t, a, b, *_ = make_door_tour(yaw=35, pitch=-35)               # 兩種地板都要在畫面裡，著色器才會編好
    page.add_init_script(LEND)
    enter(page, base_url, t, b, extra=HIGH)
    door_ready(page)
    m = page.evaluate("""(() => { const m = {}, s = document.querySelector('a-scene'); s.object3D.traverse(o => { if (o.isMesh) m[o.material.name] = o.material; });
      const box = x => s.renderer.properties.get(x).uniforms.probeMax.value.map(v => v.toArray());
      return [m.T_floor.envMap === m.T_mirror.envMap, m.T_floor.envMap === m.T_floor_red.envMap, box(m.T_floor), box(m.T_floor_red),
        window.room.loads.filter(f => f === 'test-c/probe').length]; })()""")
    assert m == [True, False, [[3.5, 2.5, 0], [7, 2.5, 0]], [[6, 2.5, -2.2]], 1]
    no_errors(page)


def test_material_follows_light_of_another_space(page, base_url):
    """材質 extras 的 lightAs：站在別間看時，標了的跟指定空間一樣亮，沒標的跟自己這間一起壓暗。"""
    t, a, b, *_ = make_door_tour(yaw=0, pitch=-35)
    t['spaces']['test-c']['viewLight'] = {'test-d': 0.25}
    page.add_init_script(LEND.replace('m.testRoom.lend = {', 'm.testRoom.follow = {'))
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    light = """(() => { const out = {}, s = document.querySelector('a-scene'); s.object3D.children.find(o => o.name === 'space:test-d').traverse(o => {
      const u = o.isMesh && s.renderer.properties.get(o.material).uniforms; if (u && u.spaceLight) out[o.material.name] = u.spaceLight.value; }); return out; })()"""
    page.wait_for_function(f"'T_floor' in {light}")
    page.wait_for_function(f"Object.values({light}).includes(0.25)")
    m = page.evaluate(light)
    assert m['T_floor'] == 1 and set(v for k, v in m.items() if k != 'T_floor') == {0.25}
    no_errors(page)


def test_furniture_shows_average_color_until_texture_arrives(page, base_url):
    """家具的貼圖還沒到：先用平均色、已經能走；到了整組換掉，不用重編著色器。"""
    t, a, b, *_ = make_door_tour()
    page.add_init_script("window.hold = new Promise(r => { window.letGo = r; }); window.addEventListener('DOMContentLoaded', () => import('/js/viewer/space3d/test-room.js').then(m => { m.testRoom.hold = window.hold; }))")
    enter(page, base_url, t, b, extra=HIGH)
    door_ready(page)
    paper = """(() => { let m = null; document.querySelector('a-scene').object3D.traverse(o => { if (o.material && o.material.name === 'T_paper') m = o.material; });
      return [m.map.image.width, [...m.map.image.data.slice(0, 4)], m.version, m.map.colorSpace]; })()"""
    marks = "['walk', 'furnished'].map(n => performance.getEntriesByName('space3d:' + n).length)"
    before = page.evaluate(paper)
    assert before[:2] == [1, [236, 229, 214, 206]] and page.evaluate(marks) == [1, 0]
    page.evaluate('letGo()')
    page.wait_for_function(f'{marks}[1] === 1')
    frames(page)
    after = page.evaluate(paper)
    assert after[0] == 8 and after[2:] == before[2:], '只換貼圖'
    no_errors(page)


def test_nearer_transparent_object_draws_last(page, base_url):
    """前後兩層半透明（門簾前的蕾絲）：不管哪個先載入，近的都要後畫。"""
    page.goto(base_url)
    page.wait_for_function("document.documentElement.dataset.node && document.querySelector('a-scene').renderer")
    assert page.evaluate("""() => new Promise(done => {
      const scene = document.querySelector('a-scene'), group = new THREE.Group(), order = [];
      for (const [name, z] of [['near', -1], ['far', -2]]) {
        const m = new THREE.Mesh(new THREE.PlaneGeometry(9, 9), new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.5, side: 2 }));
        m.position.z = z; m.onBeforeRender = () => order.push(name); group.add(m);
      }
      scene.camera.add(group);
      const wait = () => { if (order.length < 2) return requestAnimationFrame(wait); group.removeFromParent(); done(order.slice(0, 2)); };
      wait();
    })""") == ['far', 'near']


METAL = """async () => {
  const { createSpaceMaterials } = await import('/js/viewer/space3d/materials.js');
  const defs = { mixed: { arm: 'a.png', metal: true }, plain: { arm: 'b.png' } }, textures = { has: () => true, acquire: async () => new THREE.Texture(), release: () => {} };
  const materials = createSpaceMaterials({ THREE, defs, meta: {}, textures, mirror: false }), root = new THREE.Group();
  for (const name of ['mixed', 'plain']) root.add(new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshStandardMaterial({ name })));
  await materials.dress(root);
  return root.children.map(o => [!!o.material.metalnessMap && o.material.metalnessMap === o.material.roughnessMap, o.material.metalness]);
}"""


def test_metal_is_read_only_where_texture_has_it(page, base_url):
    """鏡子、門把和別的東西畫在同一張貼圖：金屬度照貼圖；沒有金屬的材質不讀，壓縮雜訊才不會變成金屬。"""
    page.goto(base_url)
    page.wait_for_function('window.THREE')
    assert page.evaluate(METAL) == [[True, 1], [False, 0]]


MINOR = """async () => {
  const THREE = await import('three'), { createSpaceMaterials } = await import('/js/viewer/space3d/materials.js');
  const asked = [], def = f => ({ basecolor: f, bytes: 1e6, average: { basecolor: [9, 9, 9], arm: [255, 128, 0] } });
  const materials = createSpaceMaterials({ THREE, defs: { M_wall: def('wall'), M_strip: def('strip') }, meta: {},
    textures: { has: () => false, acquire: async f => { asked.push(f); return new THREE.Texture(); }, release() {} } });
  const mesh = (name, w, z) => { const o = new THREE.Mesh(new THREE.PlaneGeometry(w, w), new THREE.MeshStandardMaterial({ name })); o.position.z = z; return o; };
  const root = new THREE.Group(), at = new THREE.Vector3(), eye = { position: () => at.clone(), lead: () => 1.5 };
  root.add(mesh('M_wall', 3, -8), mesh('M_strip', 0.3, -8));
  await materials.dress(root, false, eye);
  const far = [...asked], plain = root.children[1].material.map?.image?.width;
  materials.approach(eye); const still = asked.length;
  at.z = -4; materials.approach(eye); const near = [...asked];
  return { far, plain, still, near };
}"""


def test_barely_visible_neighbor_textures_wait(page, base_url):
    """隔壁外殼上小到看不出來的材質先用平均色，走近前才抓；大面的照樣馬上抓。"""
    page.goto(base_url)
    page.wait_for_function('window.THREE')
    assert page.evaluate(MINOR) == {'far': ['wall'], 'plain': 1, 'still': 1, 'near': ['wall', 'strip']}


SOFT = """async () => {
  const THREE = await import('three'), { createSpaceMaterials } = await import('/js/viewer/space3d/materials.js');
  const held = [], released = [], defs = { M_wall: { basecolor: 'big', small: 'small', normal: 'bumps', bytes: 1e5 }, M_plain: { basecolor: 'only', bytes: 1e5 } };
  const sizes = { big: 1024, small: 256, bumps: 512, only: 512 }, later = {};
  const textures = { has: () => false, release: f => released.push(f), acquire: f => {
    held.push(f);
    const t = Object.assign(new THREE.Texture({ width: sizes[f], height: sizes[f] }), { name: f });
    return f === 'big' ? new Promise(r => { later.big = () => r(t); }) : Promise.resolve(t); } };
  const at = new THREE.Vector3(), eye = { position: () => at.clone(), lead: () => 0.5, sharp: () => 800 };
  const make = async eye => {
    const m = createSpaceMaterials({ THREE, defs, meta: {}, textures, eye }), root = new THREE.Group();
    ['M_wall', 'M_plain'].forEach(name => { const o = new THREE.Mesh(new THREE.PlaneGeometry(3, 3), new THREE.MeshStandardMaterial({ name })); o.position.z = -14; root.add(o); });
    const done = m.dress(root, false, eye);
    if (!eye) { await new Promise(r => setTimeout(r, 0)); later.big(); }
    await done;
    return { m, name: () => root.children[0].material.map.name };
  };
  const wait = () => new Promise(r => setTimeout(r, 0)), out = {};
  const a = await make(eye);
  out.far = [a.name(), [...held]];
  a.m.approach(eye); await wait();
  out.still = held.length;
  eye.hidden = () => true; at.z = -10.5; a.m.approach(eye); await wait();
  out.hidden = held.length;
  eye.hidden = null; at.z = -10.2; a.m.approach(eye); await wait();
  out.asked = [held.at(-1), a.name(), released.length];
  later.big(); await wait(); await wait();
  out.near = [a.name(), [...released]];
  a.m.dispose();
  out.left = held.filter(f => !released.includes(f));
  at.z = 0;
  const b = await make(eye);
  b.m.approach(null); await wait(); later.big(); await wait(); await wait();
  out.inside = b.name();
  const n = held.length, c = await make(null);
  out.first = [c.name(), held.slice(n).includes('small')];
  return out;
}"""


GLANCE = """async () => {
  const THREE = await import('three'), { createSpaceMaterials } = await import('/js/viewer/space3d/materials.js');
  const asked = [], average = { basecolor: [9, 9, 9], arm: [255, 128, 0] }, textures = { has: () => false, release() {}, acquire: async f => { asked.push(f); return new THREE.Texture(); } };
  const defs = { M_photos: { basecolor: 'photos', small: 'photos-small', arm: 'photos-arm', bytes: 4e5, average }, M_tiny: { basecolor: 'tiny', small: 'tiny-small', bytes: 4e5, average },
    M_light: { basecolor: 'light', bytes: 3e4, average }, M_heavy: { basecolor: 'heavy', bytes: 4e5, average } };
  const at = new THREE.Vector3(), eye = { position: () => at.clone(), lead: () => 0, sharp: () => 1 };
  const materials = createSpaceMaterials({ THREE, defs, meta: {}, textures, eye }), root = new THREE.Group();
  for (const [name, w] of [['M_photos', 1], ['M_tiny', 0.05], ['M_light', 1], ['M_heavy', 1]]) {
    const o = new THREE.Mesh(new THREE.PlaneGeometry(w, w), new THREE.MeshStandardMaterial({ name })); o.position.z = -5; root.add(o);
  }
  await materials.dress(root, true);
  const before = [...asked];
  materials.glance(); materials.glance();
  const seen = [...asked];
  await materials.showDetail(new THREE.PerspectiveCamera());
  return { before, seen: seen.sort(), rest: asked.slice(seen.length).sort() };
}"""


def test_visible_neighbor_pictures_are_not_blank(page, base_url):
    """站在門口看得到的隔壁：掛畫、匾額先貼小圖，不是一整塊灰。小到看不出來的、只有大圖的等走近。同一張底色只抓一次。"""
    page.goto(base_url)
    page.wait_for_function('window.THREE')
    assert page.evaluate(GLANCE) == {'before': [], 'seen': ['light', 'photos-small'], 'rest': ['heavy', 'photos-arm', 'tiny-small']}


def test_neighbor_uses_small_color_until_close(page, base_url):
    """隔壁的底色先用小圖，看得出糊之前才換大圖；大圖到了才換。走進去、或一開始就站在裡面的一律用大圖。只縮底色。"""
    page.goto(base_url)
    page.wait_for_function('window.THREE')
    r = page.evaluate(SOFT)
    assert r['far'][0] == 'small' and sorted(r['far'][1]) == ['bumps', 'only', 'small'], '沒有小圖的用原圖'
    assert r['still'] == 3 and r['hidden'] == 3, '列在 hides 的走近也不抓'
    assert r['asked'] == ['big', 'small', 0], '大圖還沒到，先維持小圖'
    assert r['near'] == ['big', ['small']]
    assert r['left'] == [], '貼圖都要還'
    assert r['inside'] == 'big' and r['first'] == ['big', False]


AHEAD = """async () => {
  const { createAhead } = await import('/js/viewer/space3d/ahead.js');
  const box = (x0, x1, y0, y1, first, detail) => ({ meta: { bounds: { min: [x0, y0, 0], max: [x1, y1, 2] } }, defs: {}, cost: { first, shape: 0, detail } });
  const all = { hall: box(0, 4, 0, 5.5, 0, 0), room: box(0, 4, 0, 2.5, 0, 0), seen: box(4, 8, 0, 2.5, 5e6, 2e6), closed: box(-9, -5, 0, 2.5, 1e6, 0), up: box(0, 4, 3, 5.5, 5e6, 0) };
  const spaces = { hall: { neighbors: ['closed', 'seen', 'up', 'grey'], sees: ['seen', 'up'] }, room: { neighbors: ['up'], sees: ['up'] } };
  const loader = { hint: async id => all[id] ? { ...all[id], meta: { ...all[id].meta, id } } : null, cost: m => all[m.id].cost };
  const a = createAhead({ tour: { spaces }, loader, usableSpace: () => true, speed: 1.4 }), at = (x, y) => ({ x, y, z: 1 });
  a.first('hall', at(1, 0)); a.detail('seen', at(1, 0)); a.knows('grey'); a.first('room', at(1, 0));
  await new Promise(r => setTimeout(r, 0));
  a.step('hall', at(1, 0));
  const out = { far: [a.first('hall', at(1, 0)), a.detail('seen', at(1, 0))], near: a.detail('seen', at(2, 0)), door: a.first('hall', at(-3.8, 0)),
    climbing: a.first('hall', at(1, 0.5)), grey: a.knows('grey') };
  a.step('stairs', at(1, 2.9)); a.step('hall', at(1, 2.9));
  const top = a.first('hall', at(1, 2.9)), loft = a.first('room', at(1, 0));
  a.arrive(at(-3.8, 0)); a.step('hall', at(-3.8, 0));
  const standing = a.first('hall', at(-3.8, 0));
  a.step('hall', at(-3.4, 0));
  const moved = a.first('hall', at(-3.8, 0)), left = [];
  for (const [id, y] of [['room', 3], ['hall', 3], ['hall', 1.5], ['hall', 1.3], ['hall', 1.7], ['hall', 1.9], ['hall', 1.3], ['room', 0], ['room', 3]]) { a.step(id, at(1, y)); left.push(a.leftFloor()); }
  return { ...out, top, loft, standing, moved, left };
}"""


def test_neighbors_start_loading_just_in_time(page, base_url):
    """看得到的先抓外殼、家具貼圖走近才抓；看不到的走近才抓；樓梯另一頭等往那邊走，但從房間看得到的夾層馬上抓。距離由下載量推算。"""
    page.goto(base_url)
    r = page.evaluate(AHEAD)
    assert r['far'] == [['seen'], False], '2 MB 要提早 2.7 公尺，離 3 公尺還不用'
    assert r['near'] is True
    assert r['door'] == ['seen', 'closed']
    assert r['climbing'] == ['seen', 'up']
    assert 'up' in r['top'] and r['grey'] is False
    assert r['loft'] == ['up']
    assert ('closed' in r['standing'], 'closed' in r['moved']) == (False, True), '剛站上、還沒走動：看不到的隔壁不抓'
    assert r['left'] == [False, False, False, True, True, False, True, False, False], '樓梯上離開出發那層 1.6 公尺才算，往回走 0.4 公尺才取消；房間裡不算'


def test_open_door_can_be_walked_through(page, base_url):
    t, a, b, *_ = make_door_tour()
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    page.keyboard.down('w')
    wait_node(page, b)
    page.keyboard.up('w')
    assert not [x for x in page.evaluate(LOADS) if 'closed' in x], '沒碰門就不該載「關上」的光影'
    no_errors(page)                                            # 著色器編譯失敗也會出現在主控台


def test_door_can_start_closed(page, base_url):
    """slide_start: closed 的門一開始就關著、擋得住人；開過以後離開再回來，要維持打開。"""
    t, a, *_ = make_door_tour()
    enter(page, base_url, t, a)
    got = page.evaluate("""async () => {
      const THREE = await import('three'), { createDoors } = await import('/js/viewer/space3d/doors.js');
      const doors = createDoors({ THREE, touches: () => false, onChange() {} }), key = 'x/door_glass', out = [];
      const root = (name, start) => { const g = new THREE.Group(), o = new THREE.Mesh(new THREE.BoxGeometry(1, 2, .1)); o.name = name;
        o.userData = { slide_axis: 'x', slide_open: 1.2, slide_closed: 0, ...(start && { slide_start: 'closed' }) }; o.position.x = 1.2; g.add(o); return g; };
      const enter = start => { doors.addBlocks('x', root('col_door_glass_a')); const g = root('door_glass_a', start); doors.addLeaves('x', g);
        out.push([g.children[0].position.x, doors.ratio(key), doors.colliders()[0].offset.x]); };
      enter(true); doors.start(key, 1, true); doors.update(1, new THREE.Vector3()); out.push(doors.ratio(key));
      doors.remove('x'); enter(true);
      const plain = createDoors({ THREE, touches: () => false, onChange() {} }); plain.addLeaves('x', root('door_glass_a')); out.push(plain.ratio(key));
      return out; }""")
    assert got == [[0, 0, pytest.approx(-1.2)], 1, [pytest.approx(1.2), 1, 0], 1]


def gate_tour(eye):
    """a 在有轉軸門的 E，b 在門外的 B：平常關著，走近才開；人在 B 就一直開著。"""
    t, a, b, c, d = make_tour(eye=eye, generator='test-e')
    t['spaces']['test-a']['autoDoors'] = {'door_gate': {'at': [6.1, 0, -2], 'near': 1.2, 'openFrom': ['test-b'], 'behind': ['test-b']}}
    return t, a, b


GATE = "(() => { let r = null; document.querySelector('a-scene').object3D.traverse(o => { if (o.name === 'door_gate_a') r = +(o.rotation.y * 180 / Math.PI).toFixed(1); }); return r; })()"


def test_auto_door_opens_on_approach(page, base_url):
    """屋裡的站點門是關的、門外不載入；走近才開、才載入，走得出去；走遠就關。"""
    t, a, b = gate_tour((3.8, EYE, -2))
    enter(page, base_url, t, a)
    page.wait_for_function(f"{GATE} === 0")
    page.wait_for_timeout(600)
    assert page.evaluate(SPACES) == ['space:test-a'], '門關著，門外不該載入'
    page.keyboard.down('w')
    wait_node(page, b)
    page.wait_for_function(f"{GATE} === -80")
    page.wait_for_function(f"{POS}[0] > 8")                   # 離門超過 1.7 公尺，人在門外：還是開著
    page.keyboard.up('w')
    assert page.evaluate(GATE) == -80
    page.keyboard.down('s')
    page.wait_for_function(f"{POS}[0] < 4")
    page.keyboard.up('s')
    page.wait_for_function(f"{GATE} === 0")                   # 走回屋裡、離開門口：關上
    no_errors(page)


def test_auto_door_state_follows_station(page, base_url):
    """站點離門不到 1.2 公尺：先關著，轉頭或往屋裡走都不開，往門走近才開。門外的站點一進去就開著。"""
    t, a, b = gate_tour((5.2, EYE, -2))
    enter(page, base_url, t, a)
    page.wait_for_function(f"{GATE} === 0")
    page.keyboard.down('s')
    page.wait_for_function(f"{POS}[0] < 5")
    page.keyboard.up('s')
    page.wait_for_timeout(300)
    assert page.evaluate(GATE) == 0
    page.keyboard.down('w')
    page.wait_for_function(f"{GATE} === -80 && {POS}[0] > 6.5")
    page.keyboard.up('w')
    enter(page, base_url, t, b)
    page.wait_for_function(f"{GATE} === -80")
    navigate(page, a)
    wait_node(page, a)
    page.wait_for_function(f"{GATE} === 0")
    no_errors(page)


def stall_tour(eye=(0.5, EYE, -2), auto=True):
    """a 在窄走道，c 在隔間裡，b 在盡頭的門外。同一個空間有兩扇自動門：隔間的門往人這邊開，另一扇通到隔壁空間。"""
    t, a, b, c, d = make_tour(eye=eye, generator='test-f')
    t['nodes'][c]['eye'] = [4.6, EYE, -2]
    t['nodes'][c]['exits'].append({'to': b, 'yaw': 90, 'at': [6.1, 1.4, -2]})
    if auto:
        t['spaces']['test-a']['autoDoors'] = {'door_stall': {'at': [2.5, 0, -2], 'near': 1.2},
                                              'door_gate': {'at': [6.1, 0, -2], 'near': 1.2, 'openFrom': ['test-b'], 'behind': ['test-b']}}
    return t, a, b, c


STALL = GATE.replace('door_gate_a', 'door_stall_a')


def walk_stall(page, base_url):
    """走進隔間、走到底、再走出來，兩扇門各開各的。"""
    t, a, b, c = stall_tour()
    enter(page, base_url, t, a)
    page.wait_for_function(f"{STALL} === 0 && {GATE} === 0")
    page.keyboard.down('w')
    page.wait_for_function(f"{STALL} === -80 && {POS}[0] > 3.2")     # 走近會開，走得進去
    assert page.evaluate(GATE) == 0, '只開走近的那一扇'
    page.wait_for_function(f"{POS}[0] > 4.3")
    page.keyboard.up('w')
    page.wait_for_function(f"{STALL} === 0")                          # 走遠會關
    page.keyboard.down('w')
    wait_node(page, b)                                                # 同一個空間的另一扇門照樣開
    page.keyboard.up('w')
    assert page.evaluate(STALL) == 0
    enter(page, base_url, t, c)                                       # 一開始就在隔間裡：門關著，走出來會開
    page.wait_for_function(f"{STALL} === 0")
    page.keyboard.down('s')
    page.wait_for_function(f"{STALL} === -80 && {POS}[0] < 1.5")
    page.wait_for_function(f"{POS}[0] < 0.7")
    page.keyboard.up('s')
    page.wait_for_function(f"{STALL} === 0")
    no_errors(page)


def test_two_auto_doors_in_one_space(page, base_url):
    walk_stall(page, base_url)


def test_auto_doors_on_phone(browser, base_url):
    """手機寬度：同樣走一遍；點門片會走過去，門自己開。"""
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True)
    try:
        phone = ctx.new_page()
        phone.errors = []
        phone.on('pageerror', lambda e: phone.errors.append(str(e)))
        phone.on('console', lambda m: phone.errors.append(m.text) if m.type == 'error' else None)
        walk_stall(phone, base_url)
        t, a, *_ = stall_tour()
        enter(phone, base_url, t, a)
        phone.wait_for_function(f"{STALL} === 0")
        phone.touchscreen.tap(195, 422)
        phone.wait_for_function(f"{STALL} === -80 && {POS}[0] > 2.3")
        no_errors(phone)
    finally:
        ctx.close()


def test_slim_area_only_there(page, base_url):
    """slim：身體半徑只在那一小塊改小，外面維持原值，進出慢慢變。"""
    t, a, *_ = make_tour()
    enter(page, base_url, t, a)
    got = page.evaluate("""async () => {
      const { radiusAt, BODY } = await import('/js/viewer/space3d/collision.js');
      const s = { slim: { area: [2, -3, 4, -1], radius: 0.15 } }, at = (x, z) => +radiusAt(s, { x, z }).toFixed(3);
      return { base: BODY.radius, inside: [at(2, -2), at(3, -1), at(4, -3)], blend: at(1.875, -2), outside: [at(1.75, -2), at(0, -2), at(3, -0.7)],
        plain: radiusAt(undefined, { x: 3, z: -2 }), own: +radiusAt({ bodyRadius: 0.18 }, { x: 3, z: -2 }).toFixed(3) };
    }""")
    assert got == {'base': 0.22, 'inside': [0.15] * 3, 'blend': 0.185, 'outside': [0.22] * 3, 'plain': 0.22, 'own': 0.18}


@pytest.mark.parametrize('slim', [False, True], ids=['原本', '改小'])
def test_slim_area_lets_through_narrow_gap(page, base_url, slim):
    """隔間裡 0.34 公尺寬的縫：沒設定走不過去，設定了才過得去，走得出來；外面照原本的距離貼牆。"""
    t, a, b, c = stall_tour()
    t['spaces']['test-a']['generator'] = 'test-g'
    if slim:
        t['spaces']['test-a']['slim'] = {'area': [3.6, -2.6, 4.8, -1.4], 'radius': 0.15}
    t['nodes'][a]['eye'] = [0.5, EYE, -1.57]
    enter(page, base_url, t, a)
    page.wait_for_function(f"{STALL} === 0")
    page.keyboard.down('w')
    page.wait_for_function(f"{POS}[0] > 1")
    assert page.evaluate(f"{POS}[2]") == pytest.approx(-1.62, abs=0.01), '外面要維持原本的身體大小'
    if not slim:
        page.wait_for_timeout(4000)
        page.keyboard.up('w')
        assert rest(page)[0] < 3.95
        return
    page.wait_for_function(f"{POS}[0] > 5")
    page.keyboard.up('w')
    page.keyboard.down('s')
    page.wait_for_function(f"{POS}[0] < 1")
    page.keyboard.up('s')
    no_errors(page)


def test_closed_turning_door_blocks(page, base_url):
    """關著的轉軸門走不過去。"""
    t, a, *_ = stall_tour(auto=False)
    enter(page, base_url, t, a)
    page.wait_for_function(f"{STALL} === 0")
    page.keyboard.down('w')
    page.wait_for_function(f"{POS}[0] > 2.2")
    page.wait_for_timeout(800)
    page.keyboard.up('w')
    assert page.evaluate(f"{POS}[0]") < 2.3
    no_errors(page)


def test_opening_door_does_not_trap(page, base_url):
    """站在門片掃過的角落（牆和打開的門片中間）：門開的時候人不被推走、走得出來；離開後門片照樣擋人。"""
    t, a, *_ = stall_tour(eye=(1.9, EYE, -2.37))
    enter(page, base_url, t, a)
    page.wait_for_function(f"{STALL} === 0")
    page.keyboard.down('w')
    page.wait_for_function(f"{STALL} < 0")
    page.keyboard.up('w')
    page.wait_for_function(f"{STALL} === -80")
    before = rest(page)
    page.evaluate(f"() => {{ window.side = 0; (function f() {{ window.side = Math.max(window.side, Math.abs({POS}[2] - {before[2]})); requestAnimationFrame(f); }})(); }}")
    page.keyboard.down('s')
    page.wait_for_function(f"{POS}[0] < 1.2")
    page.keyboard.up('s')
    assert page.evaluate('window.side') < 0.05, '往後走時被門片推到旁邊'
    assert page.evaluate(STALL) == -80
    page.keyboard.down('w')
    page.wait_for_timeout(1500)
    page.keyboard.up('w')
    assert rest(page)[0] < 1.5, '離開過以後，打開的門片要擋得住人'
    no_errors(page)


def test_close_door_blocks_and_loads_second_light(page, base_url):
    t, a, b, *_ = make_door_tour(eye=(2.4, EYE, -1.2))         # 面對打開時停在左邊的門片
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    assert page.evaluate(f"{DOOR}('door_paper_l')") == pytest.approx(2.1)
    page.mouse.click(500, 300)
    page.wait_for_function(f"{DOOR}('door_paper_l') === 2.6 && {DOOR}('door_paper_r') === 3.19")
    assert sorted(x for x in page.evaluate(LOADS) if 'closed' in x) == ['test-c/lm_closed', 'test-d/lm_closed']
    page.keyboard.down('d')
    page.wait_for_function(f"{POS}[0] > 3.1")
    page.keyboard.up('d')
    page.keyboard.down('w')
    z = rest(page)[2]
    page.keyboard.up('w')
    assert z == pytest.approx(-2.055 + RADIUS, abs=0.09), '關上的門走不過去'
    page.mouse.click(500, 300)
    page.wait_for_function(f"{DOOR}('door_paper_l') === 2.1")
    no_errors(page)


def test_light_follows_door(page, base_url):
    """關門後同一面牆要變暗（測試房間的兩組光影亮度不同）。"""
    t, a, *_ = make_door_tour(eye=(2.4, EYE, -1.2))
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    clip = {'x': 60, 'y': 380, 'width': 60, 'height': 60}
    before = page.screenshot(clip=clip)
    page.mouse.click(500, 300)
    page.wait_for_function(f"{DOOR}('door_paper_l') === 2.6")
    frames(page)
    assert brightness(page.screenshot(clip=clip)) < brightness(before) * 0.8


def closed_light_case(page, base_url, setup):
    """面對和式門，先照 setup 改測試房間。回傳 (站點, 量牆面亮度的函式)。"""
    page.add_init_script("window.closedLight = new Promise(r => { window.letGo = r; }); window.addEventListener('DOMContentLoaded', () => import('/js/viewer/space3d/test-room.js').then(({ testRoom }) => { %s }))" % setup)
    t, a, b, c, d = make_door_tour(eye=(2.4, EYE, -1.2))
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    return a, d, lambda: brightness(page.screenshot(clip={'x': 60, 'y': 380, 'width': 60, 'height': 60}))


def toggle(page, x):
    page.mouse.click(500, 300)
    page.wait_for_function(f"{DOOR}('door_paper_l') === {x}", timeout=10000)
    frames(page)


def closed_loads(page):
    return sorted(x for x in page.evaluate(LOADS) if 'closed' in x)


def test_toggling_again_downloads_nothing(page, base_url):
    """同一扇門反覆開關：關門的光影只抓一次。"""
    closed_light_case(page, base_url, '')
    for _ in range(3):
        toggle(page, 2.6)
        toggle(page, 2.1)
    assert closed_loads(page) == ['test-c/lm_closed', 'test-d/lm_closed']
    no_errors(page)


def test_door_works_without_closed_light(page, base_url):
    """關門的光影載不到：門照樣開關，牆面維持開門時的亮度，不會變黑。"""
    *_, wall = closed_light_case(page, base_url, "testRoom.lost = ['lm_closed'];")
    before = wall()
    for _ in range(2):
        toggle(page, 2.6)
        assert wall() == pytest.approx(before, rel=0.05)
        toggle(page, 2.1)
    assert wall() == pytest.approx(before, rel=0.05)
    no_errors(page)


def test_door_works_while_closed_light_is_slow(page, base_url):
    """關門的光影一直沒到：門還是會動，離開再回來也進得去，畫面不變黑；到了以後牆面才變暗。"""
    a, d, wall = closed_light_case(page, base_url, 'testRoom.holdClosed = window.closedLight;')
    before = wall()
    toggle(page, 2.6)
    assert wall() == pytest.approx(before, rel=0.05)
    toggle(page, 2.1)
    toggle(page, 2.6)
    navigate(page, d)
    navigate(page, a)
    door_ready(page)
    assert page.evaluate(f"{DOOR}('door_paper_l')") == pytest.approx(2.6)
    assert wall() == pytest.approx(before, rel=0.05)
    page.evaluate('window.letGo()')
    page.wait_for_timeout(500)
    frames(page)
    assert wall() < before * 0.8, '晚到的光影要補上'
    no_errors(page)


def brightness(png):
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert('L')
    return sum(im.getdata()) / (im.width * im.height)


def test_door_state_survives_leaving(page, base_url):
    t, a, b, c, d = make_door_tour(eye=(2.4, EYE, -1.2))
    enter(page, base_url, t, a, extra=HIGH)
    door_ready(page)
    page.mouse.click(500, 300)
    page.wait_for_function(f"{DOOR}('door_paper_l') === 2.6")
    navigate(page, d)
    navigate(page, a)
    door_ready(page)
    assert page.evaluate(f"{DOOR}('door_paper_l')") == pytest.approx(2.6)
    no_errors(page)


def test_marked_furniture_is_in_the_mirror(page, base_url):
    """家具平常不進地板倒影；節點 extras 寫 mirror 的才畫（固定打開的門片擋在亮窗前，倒影裡少了它會太亮）。"""
    t, a, *_ = make_door_tour()
    page.goto(base_url + 'tours/index.json')
    page.add_init_script("import('/js/viewer/space3d/test-room.js').then(m => { m.testRoom.leaf = true; })")
    enter(page, base_url, t, a, extra=HIGH)
    layers = "(() => { const v = {}; document.querySelector('a-scene').object3D.traverse(o => { if (/^prop_(leaf|box)$/.test(o.name)) v[o.name] = o.layers.isEnabled(3); }); return v; })()"
    page.wait_for_function(f"Object.keys({layers}).length === 2")
    assert page.evaluate(layers) == {'prop_leaf': True, 'prop_box': False}
    no_errors(page)


def test_mirror_floor_only_on_desktop(browser, page, base_url):
    mirror = """(() => { let n = 0; document.querySelector('a-scene').object3D.traverse(o => { if (o.isMesh && o.material.defines && 'MIRROR' in o.material.defines) n++; }); return n; })()"""
    t, a, *_ = make_door_tour()
    enter(page, base_url, t, a, extra=HIGH)
    assert page.evaluate(mirror) == 1
    no_errors(page)
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True)
    try:
        phone = ctx.new_page()
        enter(phone, base_url, t, a, extra=HIGH)
        assert phone.evaluate(mirror) == 0
    finally:
        ctx.close()


@pytest.mark.parametrize('lend', [False, True], ids=['一般', '借反射圖'])
def test_baked_spaces_release_gpu_memory(page, base_url, lend):
    t, a, b, c, d = make_door_tour()
    if lend:
        page.add_init_script(LEND)
    enter(page, base_url, t, a, extra=LOW)
    seen = []
    for _ in range(3):
        for node in (b, d, a):
            navigate(page, node)
        page.wait_for_timeout(1500)
        seen.append((page.evaluate(MEMORY), page.evaluate(SPACES)))
    assert seen[-1] == seen[0], f'來回後 GPU 資源增加：{seen}'


@pytest.mark.parametrize('when', ['載入途中', '看環景時'])
def test_reflections_survive_graphics_reset(page, base_url, when):
    """顯示卡重設時還沒在看 3D：恢復後反射圖要重做，不能少了反射光而變暗。"""
    lose = "(() => { const x = window.X ||= document.querySelector('a-scene').renderer.getContext().getExtension('WEBGL_lose_context'); x.loseContext(); setTimeout(() => x.restoreContext(), 600); })()"
    ready = "!document.querySelector('a-scene').renderer.getContext().isContextLost()"
    t, a, b, c, d = make_door_tour(pitch=-30)
    enter(page, base_url, t, d, extra=LOW)
    navigate(page, a)
    clip = {'x': 300, 'y': 250, 'width': 300, 'height': 250}
    page.wait_for_timeout(1000)                               # 等高畫質光影圖換上
    normal = brightness(page.screenshot(clip=clip))
    if when == '載入途中':
        enter(page, base_url, t, d, extra=LOW)
    else:
        navigate(page, d)
    page.evaluate(lose)
    page.wait_for_function('!' + ready)
    if when == '看環景時':
        page.wait_for_function(ready)
    navigate(page, a)
    page.wait_for_function(ready)
    page.wait_for_timeout(1000)
    assert page.evaluate(SHOWN), '應該回到 3D，不是退回環景'
    assert page.evaluate("!!document.querySelector('a-scene').object3D.getObjectByName('window-sky')"), '窗外的天空也要放回場景'
    assert brightness(page.screenshot(clip=clip)) == pytest.approx(normal, rel=0.02)


def test_panorama_look_is_restored(page, base_url):
    """3D 用 AgX 與自己的解析度；回到環景要完全還原。"""
    look = "(() => { const r = document.querySelector('a-scene').renderer; return [r.toneMapping, r.getPixelRatio(), r.domElement.width, document.querySelector('a-scene').object3D.background?.getHexString() ?? null]; })()"
    t, a, b, c, d = make_door_tour()
    enter(page, base_url, t, d, extra=HIGH)
    before = page.evaluate(look)
    navigate(page, a)
    during = page.evaluate(look)
    assert during[0] == page.evaluate("import('three').then(T => T.CustomToneMapping)"), '3D 用 space3d/tonemap.js 的公式'
    assert during[3] == DARK, '看不到屋外的空間用暗色，接縫才不會透白'
    navigate(page, d)
    assert page.evaluate(look) == before


@pytest.mark.parametrize('table', [True, False, None], ids=['有表', '載不到', '沒有回應'])
def test_tone_curve_in_the_dark(page, base_url, table):
    """全黑就是黑；灰階越亮越亮、不偏色；很暗的暖色仍是紅 ≥ 綠 ≥ 藍（曾經變成紅底、角落發藍）。"""
    if not table:                                              # 查色表載不到，或一直沒有回應（等 8 秒，這裡縮短）：改用公式
        page.route('**/agx-33.bin', lambda r: r.abort() if table is False else None)
        page.add_init_script("{ const later = setTimeout; window.setTimeout = (fn, ms, ...a) => later(fn, ms === 8000 ? 50 : ms, ...a); }")
    page.goto(base_url)
    page.wait_for_function("document.documentElement.dataset.node")
    draw = """async colors => {
      const T = await import('three'), { blenderAgX } = await import('/js/viewer/space3d/tonemap.js');
      const r = new T.WebGLRenderer({ preserveDrawingBuffer: true }), gl = r.getContext(), out = [], tone = blenderAgX(T);
      await tone.ready;
      r.setSize(4, 4); r.toneMapping = tone.toneMapping; r.toneMappingExposure = 1;
      const m = new T.MeshBasicMaterial(), g = new T.PlaneGeometry(2, 2), s = new T.Scene(), c = new T.OrthographicCamera(-1, 1, 1, -1, 0, 2);
      c.position.z = 1; s.add(new T.Mesh(g, m));
      for (const k of colors) {
        m.color.setRGB(...k, T.LinearSRGBColorSpace); r.render(s, c);
        const p = new Uint8Array(4); gl.readPixels(1, 1, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, p); out.push([...p].slice(0, 3));
      }
      m.dispose(); g.dispose(); r.dispose(); r.forceContextLoss(); return out;
    }"""
    levels = [0, .0002, .0005, .001, .002, .004, .008, .015, .03, .06, .07, .08, .12, .25, .5, 1]
    grey = page.evaluate(draw, [[v] * 3 for v in levels])
    assert grey[0] == [0, 0, 0]
    assert all(max(c) - min(c) <= 2 for c in grey), grey
    assert all(b[1] >= a[1] for a, b in zip(grey, grey[1:])) and grey[-1][1] > 150, grey
    warm = page.evaluate(draw, [[v, v * .55, v * .2] for v in levels[:9]])
    assert all(r >= g >= b for r, g, b in warm), warm
    if table:                                                  # 和 Blender 5.3 轉出來的一樣：木門（公式會偏紅）
        assert page.evaluate(draw, [[.2189, .0477, .0106]])[0] == pytest.approx([126, 56, 9], abs=3)


# ---- 自動降畫質、搖桿 ----

def test_quality_steps(page, base_url):
    page.goto(base_url + 'tours/index.json')
    r = page.evaluate("""async () => {
      const { createQuality } = await import('/js/viewer/space3d/quality.js');
      const run = (q, fps, s) => { let n = 0; for (let i = 0; i < fps * s; i++) if (q.tick(1 / fps)) n++; return n; };
      const pc = createQuality({ phone: false, ratio: 2 }), out = {};
      out.start = pc.now; out.fast = run(pc, 60, 10); out.first = run(pc, 40, 2.1); out.dpr = pc.now;
      out.second = run(pc, 40, 2.1); out.mirror = pc.now; out.bottom = run(pc, 10, 20);
      out.raised = pc.enterSpace(); run(pc, 40, 2.1); out.again = pc.enterSpace(); out.last = pc.level;
      const ph = createQuality({ phone: true, ratio: 3 });
      out.phone = [ph.now, run(ph, 30, 10), run(ph, 20, 2.1), ph.now];
      const fixed = createQuality({ phone: false, ratio: 1, fixed: 'high' });
      out.fixed = run(fixed, 5, 20);
      return out;
    }""")
    assert r['start'] == {'dpr': 1.5, 'mirror': True} and r['fast'] == 0
    assert (r['first'], r['dpr']) == (1, {'dpr': 1, 'mirror': True})
    assert (r['second'], r['mirror'], r['bottom']) == (1, {'dpr': 1, 'mirror': False}, 0)
    assert (r['raised'], r['again'], r['last']) == (True, False, 2), '升了又撐不住，就不再升'
    assert r['phone'] == [{'dpr': 1.5, 'mirror': False}, 0, 1, {'dpr': 1, 'mirror': False}]
    assert r['fixed'] == 0


def test_joystick_off_by_default(browser, base_url):
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    try:
        t, a, b, c, d = make_tour(yaw=0)
        enter(page, base_url, t, a)
        assert not page.is_visible('#joystick')
        page.click('#teleportBtn')
        page.check('#stickToggle input')
        page.click('#teleportBtn')
        r = page.locator('#joystick').bounding_box()
        x, y = r['x'] + r['width'] / 2, r['y'] + r['height'] / 2
        cdp = ctx.new_cdp_session(page)
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y}]})
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x, 'y': y - 40}]})
        page.wait_for_function(f"{POS}[2] < -2.5")
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
        z = rest(page)[2]
        frames(page, 10)
        assert page.evaluate(POS)[2] == z, '放開就要停'
        navigate(page, d)
        assert not page.is_visible('#joystick'), '環景不需要搖桿'
    finally:
        ctx.close()


def test_eye_never_above_body(page, base_url):
    page.goto(base_url)      # 要從網站首頁：collision.js 靠它的 importmap 找 three-mesh-bvh
    body = page.evaluate("import('/js/viewer/space3d/collision.js').then(m => m.BODY)")
    assert body['height'] == 1.6 and body['eye'] == EYE <= body['height']


# ---- 光影圖補不到的：凹凸的明暗、透光的紙 ----

LIT = """(name => { let m = null; document.querySelector('a-scene').object3D.traverse(o => { if (o.material && o.material.name === name) m = o.material; });
  return m && { lamps: m.defines.LAMPS ?? 0, paper: 'PAPER' in m.defines }; })"""


def test_relief_and_paper_shaders(page, base_url):
    """有燈的房間：標了 relief 的地板、有 paper 的紙門用自己的著色器，而且編譯得過（出錯會寫在主控台）。"""
    t, a, b, *_ = make_door_tour()
    enter(page, base_url, t, b, extra=HIGH)
    door_ready(page)
    frames(page)
    assert page.evaluate(f"{LIT}('T_floor')") == {'lamps': 1, 'paper': False}
    assert page.evaluate(f"{LIT}('T_paper')") == {'lamps': 0, 'paper': True}
    assert page.evaluate(f"{LIT}('T_mirror')") == {'lamps': 0, 'paper': False}, '沒標的材質不要多花運算'
    no_errors(page)


NARROW = """async () => {
  const THREE = window.THREE, { BODY, createCollider, createCollision } = await import('/js/viewer/space3d/collision.js');
  const make = (id, ...boxes) => { const out = [];
    for (const [x0, x1, y0, y1, z0, z1] of boxes) { const g = new THREE.BoxGeometry(x1 - x0, y1 - y0, z1 - z0).translate((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2).toNonIndexed(); out.push(...g.attributes.position.array); g.dispose(); }
    return { id, collider: createCollider(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(out, 3))) }; };
  // 寬的房間 z 0～4、窄的房間 z -4～0，中間是 0.6 m 的門；窄的那間裡有一條 0.3 m 寬的走道（z -3～-1.5），兩側是 0.9 m 高的箱子
  const wide = make('wide', [-2, 2, -0.1, 0, 0, 4], [-2, -0.3, 0, 2, 0, 0.1], [0.3, 2, 0, 2, 0, 0.1], [2, 2.1, 0, 2, 0, 4]);
  const tight = make('tight', [-2, 2, -0.1, 0, -4, 0], [-2, -0.15, 0, 0.9, -3, -1.5], [0.15, 2, 0, 0.9, -3, -1.5], [-2, 2, 0, 2, -4.1, -4]);
  const walk = radii => {
    const c = createCollision({ THREE, colliders: () => [wide, tight], radiusOf: id => radii[id] || BODY.radius });
    const feet = new THREE.Vector3(0.05, 0, 2), out = { jump: 0 };
    const go = (dx, dz, n) => { for (let i = 0; i < n; i++) { const p = feet.clone(); c.move(feet, dx, dz); out.jump = Math.max(out.jump, p.distanceTo(feet)); } };
    go(0, -0.03, 250); out.far = feet.z;
    go(0, 0.03, 250); out.back = feet.z;
    go(0.03, 0, 100); out.wall = 2 - feet.x;      // 回到寬的房間貼牆：距離沒有變小
    return out;
  };
  const r = [walk({}), walk({ tight: 0.13 })];
  for (const m of [wide, tight]) m.collider.dispose();
  return r;
}"""


def test_narrow_room_has_its_own_body_radius(page, base_url):
    """bodyRadius：堆滿東西的房間裡 30 公分的走道走得過去、走得回來；別間的牆仍離 22 公分，過門不會跳位。"""
    page.goto(base_url)
    wait_node(page, tour()['start'])
    normal, small = page.evaluate(NARROW)
    assert normal['far'] > -1.5, '沒有設定時，30 公分的走道本來就過不去'
    assert small['far'] == pytest.approx(-3.87, abs=0.01)
    assert small['back'] > 3
    assert small['wall'] == pytest.approx(0.22, abs=0.005)
    assert small['jump'] < 0.05, '每步 3 公分，不能突然跳開'


def test_camera_does_not_cut_through_walls_at_smallest_radius(page, base_url):
    """鏡頭最近可視距離的四個角落，要比最小的身體半徑（13 公分）近：貼牆轉一圈不會看穿。"""
    t, a, *_ = make_tour()
    page.set_viewport_size({'width': 932, 'height': 400})       # 橫拿的手機，角落最遠
    enter(page, base_url, t, a)
    corner = page.evaluate("""(() => { const c = document.querySelector('a-scene').camera, h = Math.tan(c.fov * Math.PI / 360);
      return c.near * Math.hypot(1, h, h * c.aspect); })()""")
    assert corner < 0.12
