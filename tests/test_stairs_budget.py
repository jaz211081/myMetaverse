"""走樓梯時的面數和繪製次數不可超過手機上限（35 萬面、150 次），寬螢幕和手機寬度都要過。

樓梯沒有站點，走到另一頭以前「目前空間」都還是出發的那間，最容易樓上樓下同時畫。這裡在真的房子裡走每一座樓梯，
下樓、上樓都走，每 0.3 公尺原地看一圈，用算的（不用真的畫）。超過時不要調高上限，先減檔案、早點換簡化版或加 hides。
"""
import base64
import json
import os
from pathlib import Path

import pytest

from conftest import SITE, SKIP_DRAWING, tour

TRIANGLES, DRAWS = 350_000, 150
SCREENS = {'wide': dict(viewport={'width': 1600, 'height': 900}),
           'phone': dict(viewport={'width': 412, 'height': 915}, device_scale_factor=2.625, has_touch=True, is_mobile=True)}


def bounds(space):
    found = next(SITE.glob(f'tours/*/spaces/{space}/space.json'), None)
    return found and json.loads(found.read_text(encoding='utf-8')).get('bounds')


def stairs():
    """[(樓梯, 樓上的站, 樓下的站)]：沒有站點、比一層樓高的空間；站點要在樓梯兩頭的外面，不是旁邊。"""
    t, out = tour(), []
    spaces = t.get('spaces', {})
    stations = {k: n for k, n in t['nodes'].items() if spaces.get(n.get('space'), {}).get('status') == 'ready'}
    for s, v in spaces.items():
        b = bounds(s) if v.get('status') == 'ready' and not any(n['space'] == s for n in stations.values()) else None
        if not b or b['max'][1] - b['min'][1] < 4.5:
            continue
        ends = {True: [], False: []}               # 樓上、樓下各有哪些站：(離樓梯多遠, 站, 在哪一頭)
        for k, n in stations.items():
            x, y, z = n['eye']
            beyond = max(b['min'][2] - z, z - b['max'][2])
            if n['space'] in v.get('neighbors', []) and beyond > 0:
                ends[y - b['min'][1] > 3].append((beyond + max(b['min'][0] - x, 0, x - b['max'][0]), k, z < b['min'][2]))
        pairs = [(up[0] + low[0], up[1], low[1]) for up in ends[True] for low in ends[False] if up[2] != low[2]]
        if pairs:
            out.append((s, *min(pairs)[1:]))
    return out


WALK = """async ([points]) => {
  const { emit } = await import('/js/core/events.js'), THREE = await import('three');
  const scene = document.querySelector('a-scene'), el = document.querySelector('#camera'), look = el.components['look-controls'], pos = el.object3D.position, { renderer, camera } = scene;
  const real = renderer.render.bind(renderer), aim = new THREE.PerspectiveCamera(), frustum = new THREE.Frustum(), matrix = new THREE.Matrix4();
  renderer.render = (...a) => { if (a[0] !== scene.object3D) real(...a); };        // 只算不畫，走得才順
  const rooms = () => scene.object3D.children.filter(o => /^space:/.test(o.name) && o.visible).map(o => o.name.slice(6));
  aim.rotation.order = 'YXZ';
  const count = () => {        // 12 個方向，平視和低頭；裁切方式和 three.js 一樣，雙面的半透明物件畫兩次
    const list = [], top = { triangles: 0, draws: 0 };
    scene.object3D.traverseVisible(o => { if (o.isMesh && o.layers.test(camera.layers)) list.push([o, (o.geometry.index || o.geometry.attributes.position).count / 3 * (o.isInstancedMesh ? o.count : 1),
      o.material.transparent && o.material.side === THREE.DoubleSide && !o.material.forceSinglePass ? 2 : 1]); });
    Object.assign(aim, { fov: camera.fov, aspect: camera.aspect, near: camera.near, far: camera.far });
    aim.updateProjectionMatrix();
    aim.position.copy(pos);
    for (let i = 0; i < 12; i++) for (const pitch of [0, -0.35]) {
      aim.rotation.set(pitch, i / 6 * Math.PI, 0);
      aim.updateMatrixWorld(true);
      frustum.setFromProjectionMatrix(matrix.multiplyMatrices(aim.projectionMatrix, aim.matrixWorldInverse));
      let triangles = 0, draws = 0;
      for (const [o, n, times] of list) if (!o.frustumCulled || frustum.intersectsObject(o)) { triangles += n * times; draws += times; }
      top.triangles = Math.max(top.triangles, Math.round(triangles)); top.draws = Math.max(top.draws, draws);
    }
    return { ...top, at: pos.toArray().map(v => +v.toFixed(2)), rooms: rooms() };
  };
  const log = [], last = new THREE.Vector3(0, Infinity, 0);
  let next = 0, best = Infinity, since = performance.now();
  await new Promise(done => {
    const tick = () => {
      if (!(last.distanceTo(pos) < 0.3)) { last.copy(pos); log.push(count()); }
      let [x, z] = points[next], d = Math.hypot(x - pos.x, z - pos.z);
      if (d < 0.18) { if (++next === points.length) { done(); return; } [x, z] = points[next]; d = Math.hypot(x - pos.x, z - pos.z); best = Infinity; }
      if (d < best - 0.03) { best = d; since = performance.now(); }
      if (performance.now() - since > 8000) { done(); return; }
      look.yawObject.rotation.y = Math.atan2(pos.x - x, pos.z - z);
      emit('walk', { x: 0, y: d < 0.5 ? 0.5 : 1 });
      requestAnimationFrame(tick);
    };
    tick();
  });
  emit('walk', { x: 0, y: 0 });
  for (let n = -1, still = 0; still < 8;) { await new Promise(r => setTimeout(r, 250)); const m = performance.getEntriesByType('resource').length; still = m === n ? still + 1 : 0; n = m; }
  log.push(count());
  renderer.render = real;
  return { log, arrived: next === points.length };
}"""


@pytest.mark.parametrize('screen', SCREENS)
@pytest.mark.parametrize('down', [True, False], ids=['down', 'up'])
@pytest.mark.parametrize('stair,top,bottom', stairs(), ids=lambda v: v)
def test_stairs_stay_within_phone_limits(browser, base_url, stair, top, bottom, down, screen):
    t, b = tour(), bounds(stair)
    start, end = (top, bottom) if down else (bottom, top)
    middle = round((b['min'][0] + b['max'][0]) / 2, 2)
    outside = lambda k: round(b['min'][2] - .3 if t['nodes'][k]['eye'][2] < b['min'][2] else b['max'][2] + .3, 2)
    goal = t['nodes'][end]['eye']
    points = [[middle, outside(start)], [middle, outside(end)], [goal[0], goal[2]]]
    context = browser.new_context(**SCREENS[screen])
    try:
        page = context.new_page()
        page.add_init_script(SKIP_DRAWING)                # 載入和走路時不用真的畫
        page.goto(f'{base_url}?view=3d&quality=high&node={start}', timeout=60000)
        page.wait_for_function("performance.getEntriesByName('space3d:furnished').length", timeout=120000)
        page.evaluate('() => performance.setResourceTimingBufferSize(20000)')
        r = page.evaluate(WALK, [points])
        worst = max(r['log'], key=lambda v: v['triangles'])
        busy = max(r['log'], key=lambda v: v['draws'])
        print(f"{stair} {'下' if down else '上'} {screen} {worst['triangles']:,} 面、{busy['draws']} 次，最重在 {worst['at']}：{worst['rooms']}")
        assert r['arrived'], f"沒走到，停在 {r['log'][-1]['at']}"
        assert worst['triangles'] <= TRIANGLES, f"{worst['triangles']:,} 面，在 {worst['at']}，載著 {worst['rooms']}"
        assert busy['draws'] <= DRAWS, f"{busy['draws']} 次，在 {busy['at']}，載著 {busy['rooms']}"
    finally:
        context.close()


TURN = """async ([points, drop, limit, whole]) => {
  const { emit } = await import('/js/core/events.js'), THREE = await import('three');
  const scene = document.querySelector('a-scene'), el = document.querySelector('#camera'), look = el.components['look-controls'], pos = el.object3D.position, { renderer, camera } = scene;
  const real = renderer.render.bind(renderer), wait = ms => new Promise(r => setTimeout(r, ms));
  let quiet = true;
  renderer.render = (...a) => { if (!quiet || a[0] !== scene.object3D) real(...a); };
  const groups = kind => scene.object3D.children.filter(o => o.name.startsWith(kind));
  const hidden = () => groups('space:').filter(o => !o.visible).map(o => o.name.slice(6));
  // 走到 points 走完，或 stop() 成立。回傳最長的一幀（毫秒）
  const go = (points, stop) => new Promise((done, fail) => {
    let next = 0, best = Infinity, since = performance.now(), before = since, slow = 0;
    const tick = () => {
      const now = performance.now();
      slow = Math.max(slow, now - before); before = now;
      let [x, z] = points[next], d = Math.hypot(x - pos.x, z - pos.z);
      if (d < 0.18 && ++next < points.length) { [x, z] = points[next]; d = Math.hypot(x - pos.x, z - pos.z); best = Infinity; }
      if (next === points.length || stop()) { emit('walk', { x: 0, y: 0 }); done(slow); return; }
      if (d < best - 0.03) { best = d; since = now; }
      if (now - since > 8000) { fail(new Error(`卡在 ${pos.toArray().map(v => v.toFixed(2))}`)); return; }
      look.yawObject.rotation.y = Math.atan2(pos.x - x, pos.z - z);
      emit('walk', { x: 0, y: d < 0.5 ? 0.5 : 1 });
      requestAnimationFrame(tick);
    };
    tick();
  });
  const top = pos.y;
  await go(points, () => top - pos.y > drop);
  for (let i = 0; i < 40 && !hidden().length; i++) await wait(250);         // 簡化版到了才換
  await wait(1000);
  const resting = hidden(), eye = pos.clone();
  // 同一個位置轉一圈、抬頭看：現在的畫面，和把真的房間換回來的畫面比
  const N = 1000, cv = Object.assign(document.createElement('canvas'), { width: N, height: N }), c2 = cv.getContext('2d', { willReadFrequently: true });
  const aim = new THREE.PerspectiveCamera(75, renderer.domElement.width / renderer.domElement.height, camera.near, camera.far);
  aim.layers.mask = camera.layers.mask;
  aim.rotation.order = 'YXZ';
  aim.position.copy(eye);
  const shoot = () => { window.drawing = true; real(scene.object3D, aim); window.drawing = false; c2.drawImage(renderer.domElement, 0, 0, N, N); return c2.getImageData(0, 0, N, N); };
  // 不同的點連成的塊（斜的也算連著），大到小：{ share, box: [左, 上, 右, 下] }
  const blocks = bad => {
    const out = [], stack = [];
    for (let s = 0; s < bad.length; s++) {
      if (!bad[s]) continue;
      let n = 0, x0 = N, y0 = N, x1 = 0, y1 = 0;
      bad[s] = 0; stack.push(s);
      while (stack.length) {
        const k = stack.pop(), x = k % N, y = (k - x) / N;
        n++; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
        for (let v = Math.max(0, y - 1); v <= Math.min(N - 1, y + 1); v++) for (let u = Math.max(0, x - 1); u <= Math.min(N - 1, x + 1); u++) if (bad[v * N + u]) { bad[v * N + u] = 0; stack.push(v * N + u); }
      }
      out.push({ share: n / bad.length, box: [x0, y0, x1, y1] });
    }
    return out.sort((a, b) => b.share - a.share);
  };
  const marked = (image, list) => {
    c2.putImageData(image, 0, 0); c2.strokeStyle = 'red'; c2.lineWidth = 3;
    for (const { box: [x0, y0, x1, y1] } of list) c2.strokeRect(x0 - 5, y0 - 5, x1 - x0 + 10, y1 - y0 + 10);
    return cv.toDataURL('image/jpeg', 0.9);
  };
  const views = [];
  const swap = on => { for (const id of resting) for (const g of scene.object3D.children) { if (g.name === `space:${id}`) g.visible = on; if (g.name === `far:far-${id}`) g.visible = !on; } };
  // 兩張只差在換掉的那幾間。先用單色畫一次：換掉的（正式檔和簡化版一起）塗白、其他塗黑，白的範圍外兩張一定一樣，不用重畫
  // （軟體繪圖一整張要十幾秒）。半透明、鏤空的：換掉的當成實心，其他的當成擋不住
  const { width: W, height: H } = renderer.getSize(new THREE.Vector2()), flat = new THREE.Scene(), sides = {};
  flat.background = new THREE.Color(0); flat.matrixWorldAutoUpdate = false;
  const plain = (white, side) => (sides[`${white}${side}`] ||= new THREE.MeshBasicMaterial({ color: white ? 0xffffff : 0, side, toneMapped: false, fog: false, polygonOffset: !!white, polygonOffsetFactor: -8, polygonOffsetUnits: -64 }));       // 和別的面貼在一起時，算換掉的在前面
  const shown = (o, g) => { for (; o !== g; o = o.parent) if (!o.visible) return false; return true; };
  for (const g of scene.object3D.children) {
    const white = resting.some(id => g.name === `space:${id}` || g.name === `far:far-${id}`);
    if (!white && !g.visible) continue;
    g.updateMatrixWorld(true);
    g.traverse(o => {
      if (!o.isMesh || !o.layers.test(camera.layers) || !shown(o, g)) return;
      const m = [o.material].flat()[0], soft = m.transparent || m.alphaTest > 0 || m.alphaHash || !m.depthWrite;
      if (soft && !white) return;
      const q = o.isInstancedMesh ? new THREE.InstancedMesh(o.geometry, plain(white, m.side), o.count) : new THREE.Mesh(o.geometry, plain(white, soft ? THREE.DoubleSide : m.side));
      if (o.isInstancedMesh) q.instanceMatrix = o.instanceMatrix;
      q.matrixAutoUpdate = q.matrixWorldAutoUpdate = q.frustumCulled = false; q.matrixWorld.copy(o.matrixWorld);
      flat.add(q);
    });
  }
  const region = () => {
    window.drawing = true; real(flat, aim); window.drawing = false;
    c2.drawImage(renderer.domElement, 0, 0, N, N);
    const d = c2.getImageData(0, 0, N, N).data;
    let x0 = N, y0 = N, x1 = -1, y1 = -1;
    for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) if (d[(y * N + x) * 4]) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
    if (x1 < 0) return null;
    x0 = Math.max(0, Math.floor((x0 - 2) / N * W)); x1 = Math.min(W, Math.ceil((x1 + 3) / N * W)); y0 = Math.max(0, Math.floor((y0 - 2) / N * H)); y1 = Math.min(H, Math.ceil((y1 + 3) / N * H));
    return [x0, H - y1, x1 - x0, y1 - y0];        // setScissor 從左下角算起
  };
  const both = part => {                                      // [現在, 全部正式檔]
    renderer.setScissor(...(part || [0, 0, W, H])); renderer.setScissorTest(true);
    const now = shoot();
    swap(true);
    const full = shoot();
    swap(false);
    renderer.setScissorTest(false);
    return [now, full];
  };
  // 整張比（LOOK_BACK_FULL=1）：數範圍外有幾點不同。顯示卡把同一個畫面畫兩次，半透明的紗簾上也會有幾點差 1 階，那種另外數
  const beyond = (part, [now, full]) => {
    const [x0, y0, w, h] = part || [0, 0, 0, 0], p = now.data, q = full.data, out = { outside: 0, noise: 0 };
    for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
      const u = (x + 0.5) / N * W, v = (1 - (y + 0.5) / N) * H, k = (y * N + x) * 4;
      if (u >= x0 && u <= x0 + w && v >= y0 && v <= y0 + h) continue;
      const d = Math.max(Math.abs(p[k] - q[k]), Math.abs(p[k + 1] - q[k + 1]), Math.abs(p[k + 2] - q[k + 2]));
      if (d > 1) out.outside++; else if (d) out.noise++;
    }
    return out;
  };
  const turn = (yaw, pitch) => { aim.rotation.set(pitch, yaw * Math.PI / 180, 0); aim.updateMatrixWorld(true); aim.updateProjectionMatrix(); };
  for (let i = 0; i < 12; i++) for (const pitch of [0, 0.5, 1]) {
    const v = { yaw: i * 30, pitch, share: 0, block: 0, big: [] }, part = (turn(v.yaw, pitch), region());
    views.push(v);
    if (whole) Object.assign(v, { part, ...beyond(part, both()) });
    if (!part && !whole) continue;
    const [now, full] = both(whole ? null : part), bad = new Uint8Array(N * N), p = now.data, q = full.data;
    let n = 0;
    for (let k = 0; k < bad.length; k++) { const j = k * 4; if (Math.max(Math.abs(p[j] - q[j]), Math.abs(p[j + 1] - q[j + 1]), Math.abs(p[j + 2] - q[j + 2])) > 24) { bad[k] = 1; n++; } }
    const all = blocks(bad);
    Object.assign(v, { share: n / bad.length, block: all[0]?.share || 0, big: all.filter(b => b.share > limit) });
  }
  // 超過的每一張都留圖；都沒超過就留最不像的那張。留的圖整張重畫
  const over = views.filter(v => v.big.length);
  Object.values(sides).forEach(m => m.dispose());
  for (const v of over.length ? over : [views.reduce((a, b) => (b.share > a.share ? b : a))]) {
    turn(v.yaw, v.pitch);
    const [now, full] = both();
    Object.assign(v, { now: marked(now, v.big), full: marked(full, v.big) });
  }
  // 馬上折返：還在樓梯上就要全部換回來
  performance.clearResourceTimings();
  let back = null;
  const slow = await go([points[0]], () => { if (back === null && !hidden().length) back = pos.toArray(); return false; });
  quiet = false; window.drawing = true;
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  renderer.render = real;
  return { resting, views, back, slow, again: performance.getEntriesByType('resource').map(e => decodeURI(e.name)).filter(n => resting.some(id => n.includes(`/spaces/${id}/`) && n.endsWith('.glb'))), at: pos.toArray(), eye: eye.toArray() };
}"""

# 總召 2026-12-31 定的，超過時不要放寬：存圖給總召看
CHANGED, BLOCK = 0.005, 0.0005      # 回頭看，明顯不同的畫素最多 0.5%，連成一塊的最多 0.05%（1000×1000 裡約 22×22）
SLOW = 250                          # 折返時一幀最久幾毫秒
WHOLE = bool(os.environ.get('LOOK_BACK_FULL'))      # 平常只比換掉的那幾間在畫面上的範圍；設了就整張比，並確認範圍外一點都沒變


@pytest.mark.parametrize('screen', SCREENS)
@pytest.mark.parametrize('stair,top,bottom', stairs(), ids=lambda v: v)
def test_look_back_and_turn_back_on_stairs(browser, base_url, tmp_path, stair, top, bottom, screen):
    """下樓走到一半停下，回頭往上看：和真的房間都在時一樣，沒有破洞、沒有換樣。馬上折返：走出樓梯前正式檔已經換回來，不重抓、不卡。"""
    t, b = tour(), bounds(stair)
    middle, low = round((b['min'][0] + b['max'][0]) / 2, 2), t['nodes'][top]['eye'][2] < b['min'][2]
    points = [[middle, z] for z in ([b['min'][2] - .3, b['max'][2] + .3] if low else [b['max'][2] + .3, b['min'][2] - .3])]
    context = browser.new_context(**SCREENS[screen])
    try:
        page = context.new_page()
        page.add_init_script(SKIP_DRAWING)                # 載入和走路時不用真的畫；比畫面的那一段照畫
        page.goto(f'{base_url}?view=3d&quality=high&node={top}', timeout=60000)
        page.wait_for_function("performance.getEntriesByName('space3d:furnished').length", timeout=120000)
        r = page.evaluate(TURN, [points, 1.75, BLOCK, WHOLE])
        shots = Path(os.environ.get('STAIR_SHOTS') or tmp_path)
        worst, block = max(r['views'], key=lambda v: v['share']), max(r['views'], key=lambda v: v['block'])
        over = [v for v in r['views'] if v['big']]
        (shots / f'{stair}_{screen}_各方向.json').write_text(json.dumps([{k: v[k] for k in ('yaw', 'pitch', 'share', 'block', 'part', 'outside', 'noise') if k in v} for v in r['views']]), encoding='utf-8')
        for v in over or [worst]:                       # 左右兩張同位置，紅框是超過的塊
            for k, label in (('now', '現在'), ('full', '全部正式檔')):
                (shots / f"{stair}_{screen}_回頭看_方向{v['yaw']}_仰{v['pitch']}_{label}.jpg").write_bytes(base64.b64decode(v[k].split(',')[1]))
        page.screenshot(path=shots / f'{stair}_{screen}_折返到門口.png')
        print(f"{stair} {screen} 換成簡化版：{r['resting']}；回頭看差 {worst['share']:.2%}、最大一塊 {block['block']:.3%}；換回來在 {r['back']}；最久一幀 {r['slow']:.0f} 毫秒；圖在 {shots}")
        assert not any(v.get('outside') for v in r['views']), f"只比範圍會漏掉：{[(v['yaw'], v['pitch'], v['outside']) for v in r['views'] if v.get('outside')]}"
        assert r['resting'], '離開那層後，沒有房間改畫簡化版'
        assert not over, f"回頭看有成塊的不同，圖在 {shots}：{[(v['yaw'], v['pitch'], v['big'][:3]) for v in over]}"
        assert worst['share'] <= CHANGED, f"回頭看有 {worst['share']:.2%} 的畫面變了，圖在 {shots}"
        assert r['back'], '折返走到門口，正式檔還沒換回來'
        assert b['min'][2] <= r['back'][2] <= b['max'][2], f"走出樓梯才換回來：{r['back']}"
        assert not r['again'], f"折返時重抓了：{r['again']}"
        assert r['slow'] <= SLOW, f"折返時卡了 {r['slow']:.0f} 毫秒"
    finally:
        context.close()
