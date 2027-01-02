"""關門那份光影什麼時候下載：平常開著的門，走進來不下載，拉上門才下載；追加多少逐扇門寫在 room_limits.json 的 doorClosed。"""
import functools
import itertools
import json
import time
from urllib.parse import unquote, urlsplit

import pytest

from conftest import SITE, SKIP_DRAWING, tour, wait_node
from test_first_download import LIMIT, QUIET, sent as sent_as
from test_room_weight import LIMITS, closed_light, sent, starts_closed
from test_space3d import frames, navigate

BASE = SITE / 'tours' / tour()['id']


def doors():
    """平常開著、有關門光影的門：{ 門: { 空間: [檔名] } }"""
    out = {}
    for room, s in tour()['spaces'].items():
        if s.get('status') != 'ready':
            continue
        files, door = closed_light(BASE, room)
        if door and not starts_closed(BASE, door):
            out.setdefault(door, {})[room] = sorted(files)
    return out


def test_closing_a_door_adds_no_more_than_recorded():
    allowed, bad = {k: v for k, v in LIMITS['doorClosed'].items() if k != 'note'}, []
    for door, rooms in doors().items():
        for room, files in rooms.items():
            size, top = sum(sent(BASE / 'spaces' / room / f) for f in files), allowed.get(door, {}).get(room, 0)
            print(f'拉上 {door}，{room} 追加 {size / 1e6:.3f} MB（登記 {top / 1e6:.3f}）')
            if size > top:
                bad.append(f'{door} 在 {room} 追加 {size} bytes，登記的是 {top}')
    assert not bad, '；'.join(bad)


def test_every_moving_door_is_recorded():
    """模型裡每一扇會動的門，都要在 doorClosed 和 doorTotal 登記。"""
    found = set()
    for room, s in tour()['spaces'].items():
        if s.get('status') == 'ready':
            data = (BASE / 'spaces' / room / 'props.glb').read_bytes()
            for n in json.loads(data[20:20 + int.from_bytes(data[12:16], 'little')]).get('nodes', []):
                if {'slide_axis', 'turn_at'} & set(n.get('extras', {})):
                    found.add(f"{room}/{n['name'].rsplit('_', 1)[0]}")
    for part in ('doorClosed', 'doorTotal'):
        assert set(LIMITS[part]) - {'note'} == found, part


def corners(j, i):
    """模型節點 i 的外框八個角，全屋座標。壓縮過的整數座標照 glTF 的規定換算。"""
    parents = {c: k for k, n in enumerate(j['nodes']) for c in n.get('children', [])}
    a = j['accessors'][j['meshes'][j['nodes'][i]['mesh']]['primitives'][0]['attributes']['POSITION']]
    lo, hi = (functools.reduce(lambda p, q: [f(u, v) for u, v in zip(p, q)],
                               [j['accessors'][m['attributes']['POSITION']][k] for m in j['meshes'][j['nodes'][i]['mesh']]['primitives']]) for f, k in ((min, 'min'), (max, 'max')))
    top = {5120: 127, 5121: 255, 5122: 32767, 5123: 65535}[a['componentType']] if a.get('normalized') else 1
    out = [[v / top for v in c] for c in itertools.product(*zip(lo, hi))]
    while i is not None:
        n = j['nodes'][i]
        assert 'matrix' not in n
        x, y, z, w = n.get('rotation', [0, 0, 0, 1])
        for p in out:
            q = [v * s for v, s in zip(p, n.get('scale', [1, 1, 1]))]
            t = [2 * (y * q[2] - z * q[1]), 2 * (z * q[0] - x * q[2]), 2 * (x * q[1] - y * q[0])]
            p[:] = [v + w * d + e + m for v, d, e, m in zip(q, t, (y * t[2] - z * t[1], z * t[0] - x * t[2], x * t[1] - y * t[0]), n.get('translation', [0, 0, 0]))]
        i = parents.get(i)
    return out


def test_the_whole_leaf_moves():
    """會動的門，看得到、會動的部分合起來要有一整片門那麼大。門板漏標、併進不會動的物件時，門一開只有門把轉走，門板還關著。"""
    bad = []
    for room, s in tour()['spaces'].items():
        if s.get('status') != 'ready':
            continue
        data, doors_ = (BASE / 'spaces' / room / 'props.glb').read_bytes(), {}
        j = json.loads(data[20:20 + int.from_bytes(data[12:16], 'little')])
        for i, n in enumerate(j.get('nodes', [])):
            if 'mesh' in n and {'slide_axis', 'turn_at'} & set(n.get('extras', {})):
                doors_.setdefault(n['name'].rsplit('_', 1)[0], []).append(corners(j, i))
        for door, leaves in doors_.items():
            # 每一片各自量（只有門把和小飾板的，合起來也不會像一片門）：高、寬取最大的那一片
            size = [max((max(c[a] for c in leaf) - min(c[a] for c in leaf) for leaf in leaves)) for a in range(3)]
            high, wide = size[1], max(size[0], size[2])
            print(f'{room}/{door}：會動的最大一片 寬 {wide:.2f}、高 {high:.2f} 公尺')
            if high < 1.6 or wide < 0.5:
                bad.append(f'{room}/{door} 寬 {wide:.2f}、高 {high:.2f} 公尺')
    assert not bad, '會動的部分不是一整片門，門板沒有跟著動：' + '；'.join(bad)


def test_every_light_file_is_listed():
    """光影檔都要寫在 space.json，而且關門那份只有一張：程式只抓最後一張，多放的永遠不會被下載。"""
    for room, s in tour()['spaces'].items():
        if s.get('status') != 'ready':
            continue
        lists = json.loads((BASE / 'spaces' / room / 'space.json').read_text(encoding='utf-8')).get('lightmaps') or {}
        assert len(lists.get('closed', [])) <= 1, f'{room} 的關門光影多放了'
        listed = set(lists.get('open', []) + lists.get('closed', []))
        assert {f.name for f in (BASE / 'spaces' / room).glob('lm_*')} == listed, room


# 和室紙門固定不動的那幾片，會擋在會動的門片前面。看起來是同一組拉門，點了也是拉同一扇門，所以也算點得到；只用在這兩站
PANELS = ('prop_shoji_paper', 'prop_wood_trim_washitsu_shoji_frame')
PANEL_STATIONS = {('2f-washitsu/door_shoji', 'hall2f'), ('2f-washitsu/door_shoji', 'room201')}
# 站著看，這扇門每一片的中心都被別的東西擋住，但旁邊還露出一大塊：只有這一站、這一扇門，中心都點不到時改看離中心最近、點得到的地方
BESIDE = {('1f-hall/door_glass', 'foyer')}        # 大廳的樹根擋在玻璃門中間
# 轉過去看著門片的中心，回傳距離。從鏡頭往中心的射線，先碰到的要是同一扇門，或 also 列的物件（空間/名稱）；每一片都不是就回傳 null
AIM = """([door, also, beside]) => {
  const scene = document.querySelector('a-scene'), eye = scene.camera.getWorldPosition(new THREE.Vector3()), meshes = [], leaves = [], [space, key] = door.split('/');
  const nameOf = o => (o.userData && o.userData.name) || o.name || '', leaf = n => n.startsWith('door_') && n.replace(/_[^_]+$/, '') === key;
  const shown = o => { for (; o; o = o.parent) if (!o.visible) return false; return true; };
  for (const g of scene.object3D.children.filter(o => o.name.startsWith('space:'))) g.traverse(o => {
    if (g.name === 'space:' + space && leaf(nameOf(o)) && !leaf(nameOf(o.parent))) leaves.push(o);
    if (o.isMesh && shown(o)) meshes.push(o);
  });
  const from = o => { while (o && !o.name.startsWith('space:')) o = o.parent; return o ? o.name.slice(6) : ''; };
  const ok = m => { for (let o = m; o; o = o.parent) if (leaves.includes(o) || also.includes(`${from(m)}/${nameOf(o)}`)) return true; return false; };
  const centres = leaves.map(o => new THREE.Box3().setFromObject(o).getCenter(new THREE.Vector3())).sort((a, b) => a.distanceTo(eye) - b.distanceTo(eye));
  const open = c => { const first = new THREE.Raycaster(eye, c.clone().sub(eye).normalize()).intersectObjects(meshes, false)[0]; return first && ok(first.object); };
  let at = centres.find(open);
  if (!at && beside) {                   // 每一片切成 20×20 格，上下左右也都點得到的才算
    const spots = leaves.flatMap(o => {
      const b = new THREE.Box3().setFromObject(o), c = b.getCenter(new THREE.Vector3()), s = b.getSize(new THREE.Vector3()), side = s.x > s.z ? 'x' : 'z';
      const point = (i, j) => { const p = c.clone(); p[side] += s[side] * (i / 20 - 0.5); p.y += s.y * (j / 20 - 0.5); return p; };
      const out = [];
      for (let i = 1; i < 20; i++) for (let j = 1; j < 20; j++) out.push({ far: point(i, j).distanceTo(c), around: [[0, 0], [1, 0], [-1, 0], [0, 1], [0, -1]].map(([a, b]) => point(i + a, j + b)) });
      return out;
    }).sort((a, b) => a.far - b.far);
    at = spots.find(p => p.around.every(open))?.around[0];
  }
  if (!at) return null;
  const look = scene.camera.el.components['look-controls'], d = at.clone().sub(eye);
  look.yawObject.rotation.y = Math.atan2(-d.x, -d.z);
  look.pitchObject.rotation.x = Math.atan2(d.y, Math.hypot(d.x, d.z));
  return d.length();
}"""


def aim(page, door, node):
    """看著這扇門點得到的那一片。一片都點不到就失敗，不可以改點別的門。"""
    room, key = door.split('/')
    also = [f'{room}/{p}' for p in PANELS] if (door, node) in PANEL_STATIONS else []
    spot = (tour()['spaces'][room].get('autoDoors', {}).get(key) or {}).get('at')
    also += [f'{r}/{p}' for r, s in tour()['spaces'].items() for c in s.get('curtains', []) if c['at'] == spot for p in c['parts']]       # 掛在自動門前面的門簾，點了也是走過去
    far = page.evaluate(AIM, [door, also, (door, node) in BESIDE])
    assert far is not None, f'{node} 站點不到 {door}：每一片的中心都被別的東西擋住'
    assert far < 3, f'{node} 站離 {door} 太遠（{far:.2f} 公尺），點不到'


def test_fixed_panels_are_in_the_model():
    """PANELS 的名稱，和室的模型裡要真的有：改名或拿掉時要回來改上面的名單。"""
    data = (BASE / 'spaces/2f-washitsu/props.glb').read_bytes()
    names = {n.get('name') for n in json.loads(data[20:20 + int.from_bytes(data[12:16], 'little')])['nodes']}
    assert set(PANELS) <= names, sorted(set(PANELS) - names)


def closing(page, base_url, node, door):
    """站上 node，等這間載完；回傳（走進來抓過的關門光影, 拉上門以後抓過的）。"""
    asked = []
    page.on('request', lambda r: 'lm_closed' in r.url and asked.append('/'.join(unquote(urlsplit(r.url).path).split('/')[-2:])))
    page.goto(f'{base_url}?view=3d&node={node}')
    wait_node(page, node)
    page.wait_for_function("performance.getEntriesByName('space3d:furnished').length", timeout=120000)
    for other in [k for k, n in tour()['nodes'].items() if n.get('space') in doors()[door] and k != node]:       # 走道、和室的每一站都走一遍
        navigate(page, other)
    navigate(page, node)
    page.wait_for_timeout(1500)
    before = sorted(set(asked))
    aim(page, door, node)
    frames(page)
    size = page.viewport_size
    page.mouse.click(size['width'] / 2, size['height'] / 2)
    page.wait_for_timeout(3000)
    return before, sorted(set(asked))


def test_closed_light_waits_for_the_door(page, base_url):
    """平常走進和室、二樓走道，關門那份都沒有下載；拉上門才下載，而且就是登記的那幾個檔。"""
    for door, rooms in doors().items():
        node = next(k for k, n in tour()['nodes'].items() if n.get('space') == door.split('/')[0])
        before, after = closing(page, base_url, node, door)
        assert before == [], f'還沒拉門就下載了 {before}'
        assert after == sorted(f'{room}/{f}' for room, files in rooms.items() for f in files)
        assert page.errors == []


# 門片的位置，用來看門有沒有動
POSE = """key => { let v = ''; document.querySelector('a-scene').object3D.traverse(o => { const n = (o.userData && o.userData.name) || o.name;
  if (n && n.replace(/_[^_]+$/, '') === key) v += [o.position.x, o.position.z, o.rotation.y].map(x => x.toFixed(2)) + ';'; }); return v; }"""
TOTAL = [(door, node) for door, nodes in LIMITS['doorTotal'].items() if door != 'note' for node in nodes]


@pytest.mark.parametrize('side', [0, 1], ids=['portrait', 'landscape'])
@pytest.mark.parametrize('door, node', TOTAL)
def test_total_after_using_the_door(browser, base_url, door, node, side):
    """站著載完，再點門：總下載不可超過登記的數字（算法和 test_first_download.py 相同）。再開關一次，不會又抓檔案。"""
    w, h = [(412, 915), (915, 412)][side]
    top = (LIMITS['doorTotal'][door][node] or [LIMIT, LIMIT])[side]
    context = browser.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2.625, has_touch=True, is_mobile=True)
    try:
        page = context.new_page()
        page.add_init_script(SKIP_DRAWING)
        flying, last, asked, failed = set(), [time.time()], [], []

        def begin(r):
            if r.url.startswith(base_url):
                flying.add(r)
                asked.append(unquote(urlsplit(r.url).path).lstrip('/') or 'index.html')
                last[0] = time.time()

        def end(r):
            flying.discard(r)
            last[0] = time.time()

        page.on('request', begin)
        page.on('requestfinished', end)
        page.on('requestfailed', lambda r: (end(r), failed.append(r.url)))

        def settle():
            limit = time.time() + 120
            while flying or time.time() - last[0] < QUIET:
                assert time.time() < limit, f'{node} 兩分鐘還沒載完'
                page.wait_for_timeout(200)
            return sum(sent_as(p) for p in set(asked) if (SITE / p).is_file())

        key = door.split('/')[1]

        def tap():
            was = page.evaluate(POSE, key)
            aim(page, door, node)
            page.wait_for_timeout(300)
            last[0] = time.time()
            page.touchscreen.tap(w / 2, h / 2)
            page.wait_for_function(f"was => ({POSE})({key!r}) !== was", arg=was)
            page.wait_for_timeout(1500)

        page.goto(f'{base_url}?view=3d&quality=high&node={node}', timeout=60000)
        page.wait_for_function("performance.getEntriesByName('space3d:furnished').length", timeout=120000)
        before = settle()
        tap()
        total = settle()
        print(f'{node} 點 {door}：{before / 1e6:.2f} → {total / 1e6:.2f} MB（上限 {top / 1e6:.2f}）')
        assert not failed, failed[:5]
        assert total <= top, f'{node} 點 {door} 以後共 {total} bytes，超過 {top}'
        if key not in tour()['spaces'][door.split('/')[0]].get('autoDoors', {}):        # 自動門點了是走過去，不能原地開關
            count = len(asked)
            tap()
            tap()
            settle()
            assert asked[count:] == [], '反覆開關又抓了檔案'
    finally:
        context.close()


# 朝 (x, z) 轉過去
TURN = """([x, z]) => { const scene = document.querySelector('a-scene'), eye = scene.camera.getWorldPosition(new THREE.Vector3()), look = scene.camera.el.components['look-controls'];
  look.yawObject.rotation.y = Math.atan2(eye.x - x, eye.z - z); look.pitchObject.rotation.x = 0; }"""
AT = "(([x, z]) => { const p = document.querySelector('a-scene').camera.getWorldPosition(new THREE.Vector3()); return Math.hypot(p.x - x, p.z - z); })"


def test_walk_into_the_stall_and_out(page, base_url):
    """四樓廁所的馬桶間：從洗手區走近，門自己開，走進去到馬桶旁，再走出來回到洗手區，走兩趟（門打開時和抽屜櫃之間只剩 0.36 公尺，出來最容易卡住）。身體只在馬桶間附近變小。"""
    page.add_init_script(SKIP_DRAWING)
    page.goto(f'{base_url}?view=3d&quality=low&node=wc4')
    wait_node(page, 'wc4')
    page.wait_for_function("performance.getEntriesByName('space3d:furnished').length", timeout=120000)
    shut = page.evaluate(POSE, 'door_stall')
    way_in, way_out = [(-1, -9.85), (-0.25, -9.85), (0.1, -9.67), (0.3, -9.67)], [(0.1, -9.67), (-0.25, -9.85), (-1, -9.85), (-1.82, -10.2), (-3.2, -10.1)]
    for spots in (way_in, way_out, [(-1.82, -10.2), *way_in], way_out):
        for spot in spots:
            page.evaluate(TURN, spot)
            page.keyboard.down('w')
            try:
                page.wait_for_function(f'(s) => {{ ({TURN})(s); return {AT}(s) < 0.12; }}', arg=spot, timeout=30000)
            finally:
                page.keyboard.up('w')
        if spots[-1] == way_in[-1]:
            assert page.evaluate(POSE, 'door_stall') != shut, '人在裡面，門應該開著'
        else:
            page.wait_for_function(f"was => ({POSE})('door_stall') === was", arg=shut, timeout=30000)      # 走遠會關
    radius = page.evaluate("""async id => { const { radiusAt, BODY } = await import('/js/viewer/space3d/collision.js'), tour = await (await fetch('/tours/' + id + '/tour.json')).json();
      const at = (x, z) => +radiusAt(tour.spaces['4f-wc'], { x, z }).toFixed(3); return [at(-2.07, -10.2), at(-1.55, -10.2), at(0, -9.67), BODY.radius]; }""", tour()['id'])
    assert radius == [0.22, 0.22, 0.15, 0.22], '洗手台前要維持原本的身體大小'
    assert page.errors == []
