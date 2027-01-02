"""spaces.<id>.hides（站在這裡看不到、不用畫的隔壁物件）要跟著模型更新：站在規則範圍內走得到的每一點，往六面看，列進去的物件不可以其實看得到。

換過任何一間的模型，舊的規則就可能把看得到的東西藏掉（2026-12-31：和室的紙門、除濕機從走道看不見）。樓梯另外由 test_stairs_budget.py 的回頭看比對。"""
import collections
import json
import struct

import pytest

from conftest import SITE, tour

BASE = SITE / 'tours' / tour()['id']
SPACES = [s for s, v in tour().get('spaces', {}).items() if v.get('hides') and any(n.get('space') == s and n.get('eye') for n in tour()['nodes'].values())]
STEP = 0.4          # 每隔幾公尺看一次
SEEN = 1            # 512 點寬、90 度的畫面上，超過這麼多點就算看得到
EYE = 1.6           # 走路時眼睛離腳底多高，見 collision.js 的 BODY

# 從導覽點往外走（用網頁自己的碰撞），回傳腳下是這間的每一點
WALK = """async ([starts, want, step]) => {
  const THREE = await import('three'), { move } = window.__collision, out = [], seen = new Set(), queue = starts.map(p => new THREE.Vector3(...p));
  while (queue.length && out.length < 400) {
    const from = queue.shift();
    for (const [dx, dz] of [[step, 0], [-step, 0], [0, step], [0, -step]]) {
      const feet = from.clone(), r = move(feet, dx, dz), key = `${Math.round(feet.x / step)},${Math.round(feet.z / step)}`;
      if (r.ground !== want || r.moved < step / 2 || seen.has(key)) continue;
      seen.add(key); out.push(feet.toArray()); queue.push(feet);
    }
  }
  return out;
}"""

# 每個物件畫成一種顏色，讀回畫面看哪些出現。半透明、鏤空和門不算擋得住：看到一個拿掉一個，直到沒有新的。藏起來的物件也照畫
LOOK = """async ([points, wanted]) => {
  const THREE = await import('three'), scene = document.querySelector('a-scene'), { renderer } = scene, size = 512, items = [], world = new THREE.Scene();
  const target = new THREE.WebGLRenderTarget(size, size), cam = new THREE.PerspectiveCamera(90, 1, 0.05, 100), px = new Uint8Array(size * size * 4);
  world.background = new THREE.Color(0); world.matrixWorldAutoUpdate = false; cam.rotation.order = 'YXZ';
  const nameOf = o => { let p = o; while (!p.userData.name && /_\\d+$/.test(p.name) && p.parent.isGroup && p.parent.name) p = p.parent; return p.userData.name || p.name; };
  for (const g of scene.object3D.children) {
    if (!/^space:/.test(g.name)) continue;
    g.updateMatrixWorld(true);
    g.traverse(o => {
      if (!o.isMesh || !o.layers.test(scene.camera.layers)) return;
      for (let p = o; p !== g; p = p.parent) if (p.userData.backdrop || /^backdrop/.test(p.name)) return;
      const m = [o.material].flat()[0], n = items.length + 1, name = nameOf(o), soft = m.transparent || m.alphaTest > 0 || m.alphaHash || /door/i.test(name);
      const color = new THREE.Color().setRGB((n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255, THREE.LinearSRGBColorSpace);
      const copy = o.isInstancedMesh ? new THREE.InstancedMesh(o.geometry, null, o.count) : new THREE.Mesh(o.geometry);
      copy.material = new THREE.MeshBasicMaterial({ color, side: soft ? THREE.DoubleSide : m.side, toneMapped: false, fog: false });
      if (o.isInstancedMesh) copy.instanceMatrix = o.instanceMatrix;
      copy.matrixAutoUpdate = copy.matrixWorldAutoUpdate = false; copy.matrixWorld.copy(o.matrixWorld);
      world.add(copy); items.push({ copy, soft, key: `${g.name.slice(6)}|${name}` });
    });
  }
  const shot = () => { renderer.setRenderTarget(target); renderer.render(world, cam); renderer.readRenderTargetPixels(target, 0, 0, size, size, px);
    const n = new Map(); for (let i = 0; i < px.length; i += 4) { const v = px[i] << 16 | px[i + 1] << 8 | px[i + 2]; if (v) n.set(v - 1, (n.get(v - 1) || 0) + 1); } return n; };
  const out = [], hidden = new Set(wanted);
  for (const p of points) {
    const seen = {}, add = (i, k) => { const { key } = items[i]; if (hidden.has(key)) seen[key] = (seen[key] || 0) + k; };
    cam.position.fromArray(p);
    for (const [yaw, pitch] of [[0, 0], [Math.PI / 2, 0], [Math.PI, 0], [-Math.PI / 2, 0], [0, Math.PI / 2], [0, -Math.PI / 2]]) {
      cam.rotation.set(pitch, yaw, 0); cam.updateMatrixWorld(true);
      for (const i of items) i.copy.visible = !i.soft;
      shot().forEach((k, i) => add(i, k));
      for (const i of items) i.copy.visible = true;
      for (let round = 0; round < 8; round++) { let more = false; for (const [i, k] of shot()) if (items[i].soft) { add(i, k); items[i].copy.visible = false; more = true; } if (!more) break; }
    }
    out.push(seen);
    await new Promise(r => setTimeout(r));
  }
  renderer.setRenderTarget(null); target.dispose(); items.forEach(i => i.copy.material.dispose());
  return { out, loaded: [...new Set(items.map(i => i.key.split('|')[0]))] };
}"""


@pytest.mark.parametrize('space', SPACES)
def test_hidden_parts_cannot_be_seen(browser, base_url, space):
    t = tour()
    stations = [(k, n) for k, n in t['nodes'].items() if n.get('space') == space and n.get('eye')]
    rules = [(room, r) for room, rs in t['spaces'][space]['hides'].items() for r in (rs if isinstance(rs, list) else [rs])]
    context = browser.new_context(viewport={'width': 500, 'height': 400})
    try:
        page = context.new_page()
        source = (SITE / 'js/viewer/space3d/collision.js').read_text(encoding='utf-8')
        last = 'return { cast, ground, move, blocked, touches };'
        assert last in source
        page.route('**/space3d/collision.js', lambda r: r.fulfill(content_type='text/javascript', body=source.replace(last, last.replace('return', 'return window.__collision ='))))
        page.goto(f'{base_url}?view=3d&quality=low&node={stations[0][0]}', timeout=60000)
        page.wait_for_function("performance.getEntriesByName('space3d:furnished').length", timeout=120000)
        page.wait_for_function("""() => { const n = performance.getEntriesByType('resource').length; if (n !== window.__n) { window.__n = n; window.__t = performance.now(); } return performance.now() - window.__t > 3000; }""", timeout=120000)
        feet = page.evaluate(WALK, [[[n['eye'][0], n['eye'][1] - EYE, n['eye'][2]] for _, n in stations], space, STEP])
        assert feet, '走不出去，沒有檢查到任何一點'
        points = [[x, y + EYE, z] for x, y, z in feet] + [n[k] for _, n in stations for k in ('eye', 'photoEye') if n.get(k)]
        inside = lambda p, r: r['area'][0] <= p[0] <= r['area'][2] and r['area'][1] <= p[2] <= r['area'][3]
        points = [p for p in points if any(inside(p, r) for _, r in rules)]
        r = page.evaluate(LOOK, [points, sorted({f'{room}|{n}' for room, rule in rules for n in rule['parts']})])
        wrong = collections.defaultdict(int)
        for p, seen in zip(points, r['out']):
            for room, rule in rules:
                if inside(p, rule):
                    for n in rule['parts']:
                        wrong[room, n] = max(wrong[room, n], seen.get(f'{room}|{n}', 0))
        wrong = {k: v for k, v in wrong.items() if v > SEEN}
        print(f'{space}：{len(points)} 個位置、{len(rules)} 條規則，載著 {r["loaded"]}')
        assert not wrong, f'站在 {space} 其實看得到，卻列在 hides：' + '；'.join(f'{room} 的 {n}（最多 {v} 點）' for (room, n), v in sorted(wrong.items(), key=lambda x: -x[1]))
    finally:
        context.close()


def part_names(room):
    """這間模型檔裡所有物件的名字。"""
    names = set()
    for path in (BASE / 'spaces' / room).glob('*.glb'):
        data = path.read_bytes()
        size = struct.unpack('<I', data[12:16])[0]
        for node in json.loads(data[20:20 + size]).get('nodes', []):
            names |= {node.get('name'), (node.get('extras') or {}).get('name')}
    return names - {None}


def test_hidden_parts_exist_in_the_models():
    """hides 寫的名字在模型檔裡找不到，那條就默默失效、物件照畫（換過模型、物件改名時會發生）。"""
    missing, files = [], {}
    for space, v in tour().get('spaces', {}).items():
        for room, rules in (v.get('hides') or {}).items():
            names = files.setdefault(room, part_names(room))
            for rule in rules if isinstance(rules, list) else [rules]:
                missing += [f'{space} 的 {room}：{n}' for n in rule['parts'] if n not in names]
    assert not missing, f'hides 有 {len(missing)} 個名字在模型檔裡找不到：' + '；'.join(sorted(set(missing))[:40])
