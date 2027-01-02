// 3D 空間：載入、釋放、移動、判斷站在哪個站點。
// 這個資料夾只用傳進來的 { THREE, renderer, scene, … }，不可引用 AFRAME（以後拿掉 A-Frame 也不用改）。
//
// 座標是全屋座標（公尺，Y 朝上，-Z 朝屋內），見 docs/tour-schema.md「3D 空間」。
import { createLoader } from './loader.js';
import { createCollision, radiusAt } from './collision.js';
import { createControls, WALK } from './controls.js';
import { createAhead } from './ahead.js';
import { createDoors } from './doors.js';
import { createAutoDoors } from './auto-doors.js';
import { createCurtains } from './curtains.js';
import { createReflection } from './reflection.js';
import { createQuality } from './quality.js';
import { blenderAgX } from './tonemap.js';
import { createSky } from './sky.js';
import { createViewLight } from './view-light.js';
import { cullByBox } from './culling.js';
import { createPhotoMarks } from './photo-marks.js';

const STATION_MARGIN = 0.5;    // 別的站點要近這麼多才換過去，才不會在兩點之間來回跳
const SAME_LEVEL = 1;          // 站點高低差在這以內才算同一層：樓下的牆頂和樓上的地板同高，腳下可能算成樓下的空間
const PRELOAD_DIST = 3;        // 離通往隔壁的出口這麼近就先載入隔壁（不知道隔壁多大時才用，見 ahead.js）
const DOOR_REACH = 3;          // 離門這麼近才點得到（更遠就當作點地板）
const LOADING = 'loading';
const DOOR_HOLD_MS = 1500;     // 關門的光影最多等這麼久，還沒到門就先動，到了再補上
const DOOR_WAIT_MS = 400;      // 關門的光影要下載這麼久以上才提示

// tour：導覽資料；usable(nodeId)：這個 node 現在能不能用 3D 顯示；usableSpace(spaceId)：這個空間能不能走進去
// tapHotspot(x, y)：螢幕上這一點是不是標記（是的話不走過去）；onStation(nodeId)：走到另一個站點
// onPhoto(nodeId)：點了地上的拍照點記號
// phone：手機或平板（不做平面反射）；quality：'high' | 'low' 固定畫質，其他值 = 自動；onNotice(文字)：短訊息；loadAll：隔壁全部馬上載（驗收用）
export function createSpace3d({ THREE, renderer, scene, camera, rig, look, canvas, tour, usable, usableSpace, tapHotspot, onStation, onPhoto, phone, quality: fixed, loadAll, onNotice, startAtPhotoHeight }) {
  const loaded = new Map();    // space id → 空間
  const loading = new Map();   // space id → Promise
  // VR 保留原本的淡藍底，無遠景的空間用暗色，模型接縫才不會透出白點。
  const SKY = new THREE.Color('#a6bfdd'), DARK = new THREE.Color('#1c1a18'), panoBackground = scene.background;
  const wanted = new Set();    // 目前要留著的 space id
  const far = new Map();       // 遠景包 id → { group, dispose }、LOADING 或 null（載不到）。載過就留著
  let life = 0;                // dispose 過就加 1：之前要的遠景不要再放進場景
  let active = false, node = null, space = null, previous = null, stood = null;      // stood：腳踩的空間，換了要重算替身
  let gone = false;            // 樓梯上已經離開出發的那一層（見 resting）

  const doors = createDoors({
    THREE,
    touches: (feet, list) => collision.touches(feet, list),
    onChange(key, ratio) { for (const s of loaded.values()) if (s.lights && s.lights.door === key) s.lights.mix(ratio); },
  });
  const auto = createAutoDoors({ spaces: tour.spaces, doors });
  const curtains = createCurtains({ spaces: tour.spaces, loaded });
  const collision = createCollision({
    THREE, colliders: () => [...[...loaded].map(([id, s]) => ({ id, collider: s.collider })), ...doors.colliders()],
    radiusOf: (id, feet) => radiusAt(tour.spaces[id], feet),
  });
  const tone = blenderAgX(THREE);
  const sky = createSky(THREE);       // enter() 才放進場景：dispose() 之後（顯示卡重設）還會再用
  const exposure = createViewLight(tour.spaces);
  let vr = false, marksOn = true;
  let photoFirst = false;      // 這次進來是不是從同一站的照片切過來的
  const loader = createLoader({ THREE, renderer, tour, doors, phone });
  const ahead = createAhead({ tour, loader, usableSpace, speed: WALK, loadAll });
  // 隔壁外殼上看不出來的貼圖晚點抓、底色先用小圖，見 materials.js
  const eye = {
    position: () => camera().getWorldPosition(new THREE.Vector3()), lead: ahead.lead,
    sharp: () => renderer.domElement.height / 2 / Math.tan(camera().fov * Math.PI / 360),
  };
  const reflection = createReflection({ THREE, renderer, scene });
  const panoRatio = renderer.getPixelRatio();       // 離開 3D 時還原
  const quality = createQuality({ phone, ratio: panoRatio, fixed });
  const applyQuality = () => {
    if (renderer.getPixelRatio() !== quality.now.dpr) renderer.setPixelRatio(quality.now.dpr);
    if (!quality.now.mirror) reflection.dispose();
  };
  const marks = createPhotoMarks({ THREE, scene });
  const MARK_HEIGHT = new THREE.Vector3(0, 0.1, 0);
  const caster = new THREE.Raycaster();
  let mouse = null;            // 滑鼠停在哪裡（拖曳中不算）：移到拍照點記號上時亮一點
  canvas.addEventListener('pointermove', e => { mouse = e.pointerType === 'mouse' && !e.buttons ? { x: e.clientX, y: e.clientY } : null; });
  canvas.addEventListener('pointerleave', () => { mouse = null; });
  const markAt = (x, y, floor) => marks.pick(x, y, camera(), canvas.getBoundingClientRect(), floor, p => !collision.blocked(rig.position, p.clone().add(MARK_HEIGHT)));
  // 已載入的空間裡，每個有照片的站點正下方的地面
  function photoFloors() {
    return Object.entries(tour.nodes).filter(([, n]) => n.pano && loaded.has(n.space)).flatMap(([id, n]) => {
      const hit = collision.cast(new THREE.Vector3(...n.eye), new THREE.Vector3(0, -1, 0), 3);
      return hit ? [{ id, at: hit.point.clone() }] : [];
    });
  }
  function updateMarks() {
    marks.update([...loaded.keys()].join(), photoFloors, rig.position);
    const over = mouse && !vr ? markAt(mouse.x, mouse.y, null) : null;
    marks.hover(over);
    canvas.style.cursor = over ? 'pointer' : '';
  }
  // 點到什麼：{ door: 門 }、{ floor: 走到哪裡 }、{ through: 門洞的地面 }，都不是就是 null。hit：射線先碰到的牆、地板或家具
  function touched(ray, hit = collision.cast(ray.ray.origin, ray.ray.direction, 30)) {
    const near = t => t && t.distance < DOOR_REACH && (!hit || t.distance < hit.distance + 0.15);
    const door = doors.pick(ray);
    if (near(door)) return { door: door.key };
    if (hit && Math.abs(hit.normal.y) > 0.6 && hit.point.y < rig.position.y) return { floor: hit.point };     // 從門洞看到的地板：點哪裡走到哪裡
    const curtain = curtains.pick(ray);
    return near(curtain) ? { through: curtain.at } : null;
  }
  const controls = createControls({
    THREE, canvas, rig, look, collision,
    onTap(x, y) {
      if (tapHotspot(x, y)) return null;
      const r = canvas.getBoundingClientRect();
      caster.setFromCamera(new THREE.Vector2((x - r.left) / r.width * 2 - 1, 1 - (y - r.top) / r.height * 2), camera());
      const hit = collision.cast(caster.ray.origin, caster.ray.direction, 30);
      const mark = markAt(x, y, hit && Math.abs(hit.normal.y) > 0.6 ? hit.point : null);
      if (mark) { if (onPhoto) onPhoto(mark); return null; }
      const on = touched(caster, hit);
      if (!on) return null;
      const spot = on.door ? auto.spot(on.door) : on.through;        // 自動門、門簾：走過去，自動門走近就會開
      if (spot) return new THREE.Vector3(spot[0], controls.feet.y, spot[2]);
      if (on.door) toggleDoor(on.door);
      return on.floor || null;
    },
  });

  // 開關門。「關上」那組光影第一次碰門才下載，先等一下讓門和光一起變；太慢或載不到門也照樣動，光影到了才換
  const soon = job => Promise.race([job, new Promise(r => setTimeout(r, DOOR_HOLD_MS))]);
  const opening = new Set();
  async function toggleDoor(key) {
    if (opening.has(key)) return;
    opening.add(key);
    const wait = setTimeout(() => onNotice && onNotice('門的光影載入中…'), DOOR_WAIT_MS);
    try {
      await soon(Promise.all([...loaded.values()].map(s => s.lights && s.lights.door === key && s.lights.prepare())));
    } finally {
      clearTimeout(wait);
      opening.delete(key);
    }
    doors.start(key, doors.next(key), matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  // 剛載入的空間：門如果是關著的，光影要一致
  async function matchDoor(s) {
    if (!s.lights) return;
    if (doors.needsClosed(s.lights.door) || opening.has(s.lights.door)) await soon(s.lights.prepare());
    s.lights.mix(doors.ratio(s.lights.door));
  }

  // 家具：第一間要先能走動才開始抓，不和牆面搶網路。隔壁先放形狀（平均色），走近門口才抓貼圖，走進去才抓高品質光影圖。
  // 網路排隊：最先看得到的隔壁（外殼與家具形狀）→ 這間的家具貼圖 → 其他隔壁 → 高品質光影圖（最大又最不明顯）。
  // 一進來就直接走過去，才不會看到空房間。
  // 時間記號給驗收工具用
  let walking = false;
  function furnish(id, s) {
    if (!walking) return;
    s.approach(id === space ? null : eyeOf(id));
    if (id === space && loadSimple()) return;       // 家具檔大（可到 1 MB），解壓也慢：門洞外先有東西看，再輪到它
    if (!s.shaping) s.shaping = s.shape().then(() => { cullByBox(THREE, s.group); s.done = true; showBackdrops(); });
    // 站在這裡就看得到的隔壁：這間的家具都有貼圖以後，隔壁的掛畫、匾額先貼小圖，不用等人走近
    if (id !== space && s.done && loaded.get(space)?.dressed && [space, controls.ground].some(h => (tour.spaces[h]?.sees || []).includes(id))) s.glance();
    if (s.sharpening || (id !== space && !ahead.detail(id, controls.feet))) return;
    if (s.done && !s.projecting) s.projecting = s.project().then(() => cullByBox(THREE, s.group));      // 照片投影：家具出來以後才抓，不用等隔壁
    const near = nearbySpaces();
    if (id === space && near.length && !settled(near[0])) return;
    s.dressing ||= s.detail(camera()).then(() => { s.dressed = true; });
    if ((id !== space && !loadAll) || !s.done || !near.every(settled)) return;       // 高品質光影圖：走進去才抓
    s.sharpening = s.detail().then(() => s.sharpen()).then(() => { performance.mark(`space3d:detail:${id}`); if (id === space) performance.mark('space3d:furnished'); });
  }

  function load(id) {
    if (loaded.has(id)) return Promise.resolve();
    if (!loading.has(id)) {
      loading.set(id, loader.load(id, tour.spaces[id], walking, id !== space && !loadAll ? eyeOf(id) : null).then(async s => {
        if (wanted.has(id)) await matchDoor(s);
        if (!wanted.has(id)) { s.dispose(); return; }        // 載入途中已經離開
        loaded.set(id, s);
        furnish(id, s);
        if (s.lights) { s.lights.mix(doors.ratio(s.lights.door)); if (doors.needsClosed(s.lights.door)) matchDoor(s); }   // 等待時門又動了
        cullByBox(THREE, s.group);
        s.group.userData.hideFrom = hideBlocked(id, s);       // 放在 userData：驗收工具把鏡頭擺到別的位置時也要呼叫
        scene.add(s.group);
        showBackdrops();
      }).finally(() => loading.delete(id)));
    }
    return loading.get(id);
  }

  function release(id) {
    wanted.delete(id);
    const s = loaded.get(id);
    if (!s) return;
    loaded.delete(id);
    scene.remove(s.group);
    s.dispose();
    showBackdrops();
  }

  // 墊底模型：真的那間還沒載好才顯示；對街那塊（backdrop_far-street）等遠景包。兩個空間都有同一間的替身時，只用目前空間的。
  // 有顏色的簡化版（simple 清單，檔案 far/far-<空間 id>.glb，全棟共用一份）：真的那間沒載時顯示，載好就換成真的。
  // 門窗在家具檔，比外殼晚到：家具到齊才換，不然會先看到沒有門窗的空房間。
  // 人已經走進去的一定畫真的；家具還沒到時簡化版也一起畫，家具才不會在踏進去時消失（簡化版往後讓，見 loader.js 的 INSIDE，不會蓋住真的牆）
  // 樓梯沒有站點，走到另一頭以前 space 都還是出發的那間，樓上樓下會同時畫。離開那層後，樓梯看不到的房間改畫簡化版；
  // 真的留在記憶體，折返時馬上換回來，不用重載
  // 已經走到另一頭時，上一間（留著方便折返）不是這間的隔壁，也一樣。
  const resting = id => {
    const here = controls.ground || space, { sees = [], neighbors = [] } = tour.spaces[here] || {};
    return (gone || here === space && id === previous) && id !== space && id !== here && ![...sees, ...neighbors].includes(id);
  };
  function showBackdrops() {
    const shown = new Set();
    const simple = simples();
    const here = controls.ground || space;
    const bare = id => id !== space && id !== here && loaded.has(id) && (!loaded.get(id).done || resting(id)) && simple.includes(`far-${id}`) && hasFar(`far-${id}`);
    const unfurnished = id => (id === space || id === here) && loaded.has(id) && !loaded.get(id).done;
    for (const [id, f] of far) if (hasFar(id)) f.giveWay(unfurnished(id.slice(4)));
    for (const [id, s] of loaded) s.group.visible = active && !bare(id);
    for (const [id, f] of far) if (hasFar(id)) f.group.visible = active && (farOf(space).includes(id) || unfurnished(id.slice(4)) || simple.includes(id) && (!loaded.has(id.slice(4)) || bare(id.slice(4))));
    const covered = id => [...farOf(space), ...simple].some(f => hasFar(f) && (f === id || f === `far-${id}`));       // 這間沒列的不會畫，替身要留著
    for (const [id, s] of [...loaded].sort(([a], [b]) => (b === space) - (a === space))) {
      for (const b of s.backdrops) {
        b.object.visible = b.space ? !loaded.has(b.space) && !covered(b.space) && !shown.has(b.space) : (tour.spaces[id].neighbors || []).some(n => !loaded.has(n));
        if (b.space && b.object.visible) shown.add(b.space);
      }
    }
  }

  // 站在（腳下的空間）hides 寫的範圍裡時，隔壁的這些物件整個被牆擋住（例如從屋裡看樓上的外牆）：不畫，省面數。
  // 範圍要離看得到的位置（門口）遠一點：走到看得到的地方之前就已經畫回來。資料格式見 docs/tour-schema.md
  function hideBlocked(id, s) {
    let hidden = [], key = '', count = 0;
    return ({ x, z }) => {
      const here = controls.ground || space;                 // 樓梯沒有站點，space 還是上一間，所以看腳下
      const rules = [active && ((tour.spaces[here] || {}).hides || {})[id] || []].flat();
      const now = rules.map(({ area: [x0, z0, x1, z1] }) => x >= x0 && x <= x1 && z >= z0 && z <= z1), mark = `${here} ${now}`;
      if (mark === key && count === s.group.children.length) return;       // 家具比外殼晚到，到了要再找一次
      const parts = rules.filter((r, i) => now[i]).flatMap(r => r.parts);
      s.group.traverse(o => {
        const name = o.userData.name || o.name;
        if (parts.includes(name)) o.visible = false;
        else if (hidden.includes(name)) o.visible = true;
      });
      hidden = parts;
      key = mark;
      count = s.group.children.length;
    };
  }

  // 給材質用：id 這間的物件，在現在站的位置是不是列在 hides（不畫）
  function hiddenIn(id) {
    let parts = new Set(), key = '';
    return o => {
      const here = controls.ground || space, { x, z } = rig.position, mark = `${here} ${x} ${z}`;
      if (mark !== key) {
        key = mark;
        const rules = [((tour.spaces[here] || {}).hides || {})[id] || []].flat();
        parts = new Set(rules.filter(({ area: [x0, z0, x1, z1] }) => x >= x0 && x <= x1 && z >= z0 && z <= z1).flatMap(r => r.parts));
      }
      for (let p = o; parts.size && p; p = p.parent) if (parts.has(p.userData.name || p.name)) return true;
      return false;
    };
  }
  const eyes = new Map();
  const eyeOf = id => { if (!eyes.has(id)) eyes.set(id, { ...eye, hidden: hiddenIn(id) }); return eyes.get(id); };

  // 只留目前、上一個，以及（站在出口附近時）隔壁
  function trim() {
    const near = new Set(nearbySpaces());
    for (const id of [...wanted]) if (id !== space && id !== previous && !near.has(id)) release(id);
  }

  // 窗外遠景：這間和看得到的隔壁都載好（含家具與高品質光影圖）才載，一次一包。只顯示目前空間看得到的
  const hasFar = id => !!far.get(id) && far.get(id) !== LOADING;
  const farOf = id => (tour.spaces[id] || {}).far || [];
  const simpleOf = id => ((tour.spaces[id] || {}).simple || []).map(s => `far-${s}`);
  const simples = () => [...new Set([space, controls.ground || space].flatMap(simpleOf))];       // 樓梯沒有站點，space 還是上一間：腳下那間列的也要
  const settled = id => (loaded.has(id) ? !!loaded.get(id).done : wanted.has(id) ? !loading.has(id) : !nearbySpaces().includes(id));     // 載不到的、還不用載的也算結束
  function loadFar() {
    if (loading.size || farOf(space).some(f => far.get(f) === LOADING)) return;
    const id = farOf(space).find(f => !far.has(f));
    if (id && [space, ...(tour.spaces[space].sees || []).filter(usableSpace)].every(settled)) fetchFar(id);
  }
  // 只在某個地點附近才看得到的簡化版（simpleNear）：走近那裡才抓。腳下那間也列了、沒寫地點的，照樣馬上抓
  const due = id => [space, controls.ground || space].some(h => {
    const { simpleNear = {} } = tour.spaces[h] || {}, at = simpleNear[id.slice(4)];
    return simpleOf(h).includes(id) && (!at || ahead.reaches(at, controls.feet));
  });
  // 簡化版很小（一份約 0.1 MB）：能走動就一起抓，抓完這間的家具和隔壁才開始載，免得搶網路，讓深色擋板停太久。真的那間已經載好的不用抓。
  // 回傳還有沒有在抓的
  function loadSimple() {
    if (!walking) return false;
    const ids = simples().filter(id => far.has(id) || due(id));
    for (const id of ids) if (!far.has(id) && (!loaded.has(id.slice(4)) || resting(id.slice(4)))) fetchFar(id);
    return ids.some(id => far.get(id) === LOADING);
  }
  function fetchFar(id) {
    const mine = life;
    far.set(id, LOADING);
    loader.loadFar(id).then(f => {
      if (mine !== life) { f.dispose(); return; }
      far.set(id, f);
      scene.add(f.group);
      showFar();
    }).catch(e => { if (mine === life) far.set(id, null); console.warn(`[space3d] 窗外遠景 ${id} 載入失敗`, e); });
  }
  // 要進去的這間自己的簡化版：和外殼一起抓，從照片切過來或跳到不相鄰的房間時，家具到齊前先頂著
  const allSimple = new Set(Object.keys(tour.spaces).flatMap(simpleOf));
  function fetchCover(id) {
    const cover = `far-${id}`;
    if (allSimple.has(cover) && !far.has(cover) && !loaded.get(id)?.done) fetchFar(cover);
  }
  function dropFar() {
    life++;
    for (const [id, f] of far) if (hasFar(id)) { scene.remove(f.group); f.dispose(); }
    far.clear();
  }
  function showFar() {
    if (active) {
      scene.background = farOf(space).length ? SKY : DARK;
      sky.visible = !vr && scene.background === SKY;
    }
    showBackdrops();
  }

  function setSpace(id) {
    if (id === space) return;
    previous = space;
    space = id;
    wanted.add(id);
    trim();
    showFar();
    if (quality.enterSpace()) applyQuality();
  }

  const spaceOf = id => tour.nodes[id].space;
  // 拍照時的鏡頭：位置 photoEye；photoUp 是真正的「上」在照片裡的方向 [右, 前, 上]，換成相機歪多少。沒量過就是 null
  function lensOf(n) {
    if (!n.photoEye) return null;
    const tilt = new THREE.Quaternion(), UP = new THREE.Vector3(0, 1, 0);
    if (n.photoUp) {
      const [right, front, up] = n.photoUp;
      tilt.setFromUnitVectors(new THREE.Vector3(right, up, -front).normalize().applyAxisAngle(UP, (n.panoYaw || 0) * Math.PI / 180), UP);
    }
    return { at: new THREE.Vector3(...n.photoEye), tilt };
  }

  // 腳下這個空間的隔壁裡，沒有任何出口量過位置的（樓梯、直接相通的空間）：不知道多近才算近，一進來就載
  function openNeighbors() {
    const here = controls.ground, s = tour.spaces[here];
    const measured = new Set(Object.values(tour.nodes).filter(n => n.space === here)
      .flatMap(n => (n.exits || []).filter(e => e.at && usable(e.to)).map(e => spaceOf(e.to))));
    return ((s && s.neighbors) || []).filter(id => !measured.has(id) && usableSpace(id));
  }

  // 該先載入哪些隔壁：沒有門擋住、看得到的（sees）最先，再來是走近的。
  // 知道隔壁多大、在哪裡的（烘好的空間）由 ahead.js 算要多早開始；其他的看出口（有量過位置 at 的）與 openNeighbors
  function nearbySpaces() {
    if (!active || !node) return [];
    const here = controls.ground || space;
    ahead.step(here, controls.feet);
    const known = [...new Set([space, here].flatMap(id => ahead.first(id, controls.feet)))].filter(id => id !== space);
    const sees = (tour.spaces[space].sees || []).filter(id => usableSpace(id) && !ahead.knows(id));
    return known.concat(sees, [...new Set(farther())].filter(id => !ahead.knows(id))).filter(id => !auto.shuts(id, here));
  }
  function farther() {
    return [].concat(openNeighbors(), (tour.nodes[node].exits || [])
      .filter(e => e.at && usable(e.to) && spaceOf(e.to) !== space
        && Math.hypot(e.at[0] - rig.position.x, e.at[2] - rig.position.z) < PRELOAD_DIST)
      .map(e => spaceOf(e.to)));
  }

  function checkStation() {
    const here = controls.ground;
    let best = null;
    for (const [id, n] of Object.entries(tour.nodes)) {
      if (n.space !== here || !usable(id) || Math.abs(n.eye[1] - controls.stand.y) > SAME_LEVEL) continue;
      const d = Math.hypot(n.eye[0] - controls.stand.x, n.eye[1] - controls.stand.y, n.eye[2] - controls.stand.z);
      if (!best || d < best.d) best = { id, d };
      if (id === node) best.current = d;
    }
    if (!best || best.id === node) return;
    const e = tour.nodes[node].eye;
    const now = Math.hypot(e[0] - controls.stand.x, e[1] - controls.stand.y, e[2] - controls.stand.z);
    if (here === space && now - best.d < STATION_MARGIN) return;
    setSpace(here);
    node = best.id;
    onStation(node);
  }

  return {
    toneMapping: tone.toneMapping,
    setVR(on) {
      if (vr === on) return;
      vr = on;
      if (on && active && !photoFirst) controls.standUp();        // 眼鏡裡照站立高度，不停在拍照的位置
      if (on) marks.show(false); else marks.show(marksOn);        // 眼鏡裡點不到，不要畫
      sky.visible = active && !vr && scene.background === SKY;
      // VR 暫停更新倒影，上一幀留透明的部分要改回原本的淡藍底。
      const floor = loaded.get(space)?.floor;
      if (floor) floor.uniforms.mirrorVR.value = vr;
    },

    // 載入 nodeId 所在的空間。失敗會丟錯，由呼叫端退回環景
    async prepare(nodeId) {
      const id = spaceOf(nodeId);
      wanted.add(id);
      fetchCover(id);
      try {
        await Promise.all([load(id), tone.ready]);
        if (!loaded.has(id)) { wanted.add(id); await load(id); }   // 載入途中被取消過：再載一次
      } catch (e) {
        if (id !== space && id !== previous) wanted.delete(id);
        throw e;
      }
    },

    // 站到 nodeId（要先 prepare）。鏡頭先停在拍照的位置，和照片同一個畫面，一開始走才回到站立高度（眼鏡裡直接站著）
    // fromPhoto：從同一站的照片切過來。at：站在這裡 [x, y, z]，不站到站點的位置（重試時留在原地）
    enter(nodeId, fromPhoto = false, at = null) {
      active = true;
      node = nodeId;
      photoFirst = fromPhoto;
      scene.add(sky);
      applyQuality();
      controls.place(new THREE.Vector3(...(at || tour.nodes[nodeId].eye)), spaceOf(nodeId), !!tour.spaces[spaceOf(nodeId)].fixed, (fromPhoto || startAtPhotoHeight && !at) && !vr ? lensOf(tour.nodes[nodeId]) : null);   // 先站好：setSpace 要看腳下是哪個空間
      ahead.arrive(controls.feet);
      auto.arrive(controls.ground || spaceOf(nodeId), controls.feet);
      setSpace(spaceOf(nodeId));
      exposure?.enter(space);
      showFar();
    },

    // 換回環景：藏起來並停用移動。最近一個空間留著，馬上走回來不用重載
    leave() {
      active = walking = false;
      controls.setEnabled(false);
      for (const id of [...wanted]) if (id !== space) release(id);
      previous = null;
      for (const s of loaded.values()) s.group.visible = false;
      for (const [id, f] of far) if (hasFar(id)) f.group.visible = false;
      marks.clear();
      canvas.style.cursor = '';
      scene.background = panoBackground;
      sky.visible = false;
      reflection.dispose();
      renderer.setPixelRatio(panoRatio);
    },

    setEnabled(on) {
      controls.setEnabled(on);
      if (!on || walking) return;
      walking = true;
      performance.mark('space3d:walk');
    },
    halt: () => controls.halt(),
    showMarks(on) { marksOn = on; marks.show(on && !vr); },

    // 眼睛的位置與腳下的空間（樓梯沒有站點，所以不能只看目前的 node）
    get here() { return { space: controls.ground || space, eye: controls.stand.toArray() }; },
    // 鏡頭還在拍照的位置時，沒有量過位置的標記也跟著移
    get leaning() { return controls.leaning; },
    get shift() { return controls.shift; },
    get tilt() { return controls.tilt; },

    // 切到照片後（已經 leave）：只留 keep 這個空間，馬上切回來不用重載；隔壁已經在 leave() 釋放，遠景在這裡釋放
    park(keep) {
      if (active) return;
      if (space !== keep) this.drop(); else dropFar();
    },
    // 沒在顯示 3D 時，釋放所有空間與遠景（包括先載好還沒走進去的）。解碼器留著：正在載的要靠它載完才能釋放
    drop() {
      if (active) return;
      for (const id of [...loaded.keys(), ...wanted]) release(id);
      space = previous = null;
      dropFar();
    },
    steer: (x, y) => controls.steer(x, y),

    // 每一幀畫之前呼叫（dt：秒）
    update(dt, canMove) {
      if (!active) return;
      controls.update(dt);
      if (controls.ground !== stood) { stood = controls.ground; showBackdrops(); }      // 踏上樓梯：換成樓梯那份簡化版清單
      auto.update(controls.ground || space, controls.feet, matchMedia('(prefers-reduced-motion: reduce)').matches);
      doors.update(dt, controls.feet);
      if (exposure) {
        exposure.update(controls.ground || space, dt);
        sky.material.uniforms.skyGain.value = exposure.sky();
        for (const [id, f] of far) if (f?.group?.visible) {
          f.brightness(farOf(space).includes(id) ? exposure.sky() : exposure.room(id.slice(4)), farOf(space).includes(id) ? undefined : exposure.tint(id.slice(4)));
        }
      }
      for (const [id, s] of loaded) {
        s.group.userData.hideFrom(rig.position);
        s.brightness(exposure ? exposure.room(id) : id === space ? 1 : tour.spaces[id].outsideLight ?? 1, exposure?.tint(id), exposure);
        if (exposure && s.floor) s.floor.uniforms.skyGain.value = exposure.sky();
        if (exposure) for (const b of s.backdrops) {
          if (b.space) b.brightness(farOf(space).includes(b.space) ? exposure.sky() : exposure.room(b.space), farOf(space).includes(b.space) ? undefined : exposure.tint(b.space));
        }
      }
      for (const [id, s] of loaded) if (s.floor) reflection.render(camera(), s.floor, quality.now.mirror && id === space, sky.visible);
      if (canMove) {
        if (quality.tick(dt)) applyQuality();
        checkStation();
      } else quality.restart();
      if (ahead.leftFloor() !== gone) { gone = !gone; showBackdrops(); }
      const simpler = loadSimple();
      for (const [id, s] of loaded) furnish(id, s);
      for (const id of nearbySpaces()) {
        if (wanted.has(id) || !walking || simpler) continue;
        if (loading.size || [...loaded].some(([k, s]) => k !== space && !s.done)) break;      // 一次載一間（含家具形狀），先看得到的先載
        wanted.add(id);
        load(id).catch(e => { console.warn(`[space3d] 隔壁 ${id} 載入失敗`, e); });   // 留在 wanted：不要每一幀重試
      }
      loadFar();
      updateMarks();
    },

    // 從眼睛看 point（THREE.Vector3）有沒有被牆或家具擋住
    blocked: point => collision.blocked(rig.position, point),

    dispose() {
      this.leave();
      scene.remove(sky);
      sky.geometry.dispose();
      sky.material.dispose();
      this.drop();
      loader.dispose();
    },
  };
}
