"""關門那份光影什麼時候下載：平常開著的門，走進來不下載，拉上門才下載；追加多少逐扇門寫在 room_limits.json 的 doorClosed。"""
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


def test_every_light_file_is_listed():
    """光影檔都要寫在 space.json，而且關門那份只有一張：程式只抓最後一張，多放的永遠不會被下載。"""
    for room, s in tour()['spaces'].items():
        if s.get('status') != 'ready':
            continue
        lists = json.loads((BASE / 'spaces' / room / 'space.json').read_text(encoding='utf-8')).get('lightmaps') or {}
        assert len(lists.get('closed', [])) <= 1, f'{room} 的關門光影多放了'
        listed = set(lists.get('open', []) + lists.get('closed', []))
        assert {f.name for f in (BASE / 'spaces' / room).glob('lm_*')} == listed, room


AIM = """key => {
  const scene = document.querySelector('a-scene'), eye = scene.camera.getWorldPosition(new THREE.Vector3()), leaves = [];
  scene.object3D.traverse(o => { const n = (o.userData && o.userData.name) || o.name; if (n && n.replace(/_[^_]+$/, '') === key && !n.startsWith('col_')) leaves.push(o); });
  const at = leaves.map(o => new THREE.Box3().setFromObject(o).getCenter(new THREE.Vector3())).sort((a, b) => a.distanceTo(eye) - b.distanceTo(eye))[0];
  const look = scene.camera.el.components['look-controls'], d = at.clone().sub(eye);
  look.yawObject.rotation.y = Math.atan2(-d.x, -d.z);
  look.pitchObject.rotation.x = Math.atan2(d.y, Math.hypot(d.x, d.z));
  return d.length();
}"""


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
    assert page.evaluate(AIM, door.split('/')[1]) < 3, '離門太遠，點不到'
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
            page.evaluate(AIM, key)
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
