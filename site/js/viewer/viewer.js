// 全景 viewer（A-Frame）。專案裡只有 viewer/ 可以碰 AFRAME / THREE。
//
// 座標：資料一律是以全景圖為準的 image-space（docs/tour-schema.md）。
// A-Frame 的 a-sky（rotation 0）把圖片 yaw 90° 放在世界正前方（實測），
// 所以 世界 yaw = 圖片 yaw + SKY_YAW_OFFSET。世界 yaw 也是「向右為正」。
// 對外（回傳值、參數）一律用 image-space，世界座標只在本檔內部使用。
/* global THREE */
import './cjk-label.js';
import './hotspot-marker.js';
import './after-render.js';
import { panoUrl } from '../core/tour.js';
import { normYaw, round1 } from '../core/angle.js';

const SKY_YAW_OFFSET = -90;
const FOV = 75;                // 與 index.html 的 camera="fov: 75" 一致
const D2R = Math.PI / 180;
const EXIT_DIST = 2.0, INFO_DIST = 2.4;
const EXIT_RADIUS = 0.1, INFO_RADIUS = 0.11;   // 標記半徑（距離 2 公尺時約 5.7° 寬）
const EXIT_LABEL_BELOW = 6.5;  // 出口名稱在標記中心下方幾度
const EXIT_LABEL_HEIGHT = 0.12;
const TURN_MS = 260;           // 為了讓說明框完整入鏡而轉視角的時間

const wait = ms => new Promise(r => setTimeout(r, ms));
const ease = p => (p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2);
function tween(dur, fn) {
  return new Promise(res => {
    const t0 = performance.now();
    (function step() {
      const p = Math.min(1, (performance.now() - t0) / dur);
      fn(p);
      if (p < 1) requestAnimationFrame(step); else res();
    })();
  });
}

function el(tag, attrs, children) {
  const e = document.createElement(tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  (children || []).forEach(c => e.appendChild(c));
  return e;
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => img.decode().catch(() => {}).then(() => resolve(img));
    img.onerror = () => reject(new Error('載入失敗：' + url));
    img.src = url;
  });
}

function makeTexture(img) {
  const t = new THREE.Texture(img);
  t.colorSpace = THREE.SRGBColorSpace;
  t.needsUpdate = true;
  return t;
}

// image-space ↔ 世界座標
const toWorldYaw = imageYaw => imageYaw + SKY_YAW_OFFSET;
const toImageYaw = worldYaw => normYaw(worldYaw - SKY_YAW_OFFSET);

function posAt(wYaw, pitch, d) {
  const y = wYaw * D2R, p = (pitch || 0) * D2R;
  return [Math.sin(y) * Math.cos(p) * d, Math.sin(p) * d, -Math.cos(y) * Math.cos(p) * d]
    .map(v => v.toFixed(3)).join(' ');
}
const faceCam = (wYaw, pitch) => (pitch || 0) + ' ' + (-wYaw) + ' 0';

// hover 放大：A-Frame 1.x 的 animation 元件（<a-animation> 在 0.9 已移除）
function hoverScale(k) {
  return {
    'animation__enter': `property: scale; to: ${k} ${k} ${k}; dur: 150; startEvents: mouseenter`,
    'animation__leave': 'property: scale; to: 1 1 1; dur: 150; startEvents: mouseleave',
  };
}

function label(value, attrs, height) {
  const e = el('a-entity', attrs);
  e.setAttribute('cjk-label', { value, height: height || 0.14 });
  return e;
}

// opts: { scene, world, camera, fade, tour, labels, onExit(exit), onInfo(info, index), onLoadStart(node), onLoadEnd(node) }
//   labels：出口名稱 'hover'（滑鼠移上去才顯示，預設）或 'always'（觸控裝置、編輯模式）
export function createViewer(opts) {
  const { scene, world, camera, fade, tour } = opts;
  const alwaysLabels = opts.labels === 'always';
  let skyEl = null, skyTex = null, hotspotsEl = null, token = 0;
  let currentId = null, selection = null, hotspotsVisible = true;
  let preload = new Map();     // pano id → Image（只保留相鄰 node 的圖）
  let openInfos = new Set();   // 說明框開著的資訊點（infos 的索引）：圖示藏起來，位置讓給說明框
  let turning = null;          // 進行中的自動轉視角 { yaw, pitch }：還要不要繼續轉該軸
  let addedPitch = 0;          // 自動轉視角累計加了多少俯仰（弧度）
  let drags = 0;               // 使用者拖曳轉視角的次數（用來判斷視角是不是還停在自動轉到的地方）
  let lastPointer = '';        // 最後一次在畫面上按下的裝置：'mouse' | 'touch' | 'pen'

  // 使用者自己開始轉視角就讓出控制。A-Frame 的觸控拖曳只能左右轉，所以觸控只停左右，上下仍要轉到定位
  scene.canvas.addEventListener('pointerdown', e => {
    lastPointer = e.pointerType;
    const moved = m => {
      if (Math.hypot(m.clientX - e.clientX, m.clientY - e.clientY) < 4) return;
      drags++;
      stop();
    };
    const stop = () => {
      window.removeEventListener('pointermove', moved);
      for (const t of ['pointerup', 'pointercancel']) window.removeEventListener(t, stop);
    };
    window.addEventListener('pointermove', moved);
    for (const t of ['pointerup', 'pointercancel']) window.addEventListener(t, stop);
    if (!turning) return;
    turning.yaw = false;
    if (lastPointer !== 'touch') turning.pitch = false;
  });

  // 依裝置選解析度：顯示卡上限不到 4096 或記憶體很小的裝置用 2k
  function preferredSize() {
    const r = scene.renderer;
    const max = r && r.capabilities ? r.capabilities.maxTextureSize : 4096;
    const lowMem = navigator.deviceMemory && navigator.deviceMemory <= 2;
    return max >= 4096 && !lowMem ? '4k' : '2k';
  }

  function setSkyTexture(tex) {
    if (skyTex && skyTex !== tex) skyTex.dispose();
    skyTex = tex;
    const apply = () => {
      const mesh = skyEl && skyEl.getObject3D('mesh');
      if (mesh) { mesh.material.map = tex; mesh.material.needsUpdate = true; }
    };
    if (skyEl.hasLoaded) apply(); else skyEl.addEventListener('loaded', apply, { once: true });
  }

  function lookControls() {
    const lc = camera.components['look-controls'];
    return lc && lc.yawObject ? lc : null;
  }

  // 平滑轉動視角（弧度）。每步只加增量，可以和使用者的拖曳、手機陀螺儀疊加
  function turnBy(dYaw, dPitch) {
    const lc = lookControls();
    if (turning) turning.yaw = turning.pitch = false;
    if (!lc) return;
    const mine = turning = { yaw: true, pitch: true };
    let done = 0;
    tween(matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : TURN_MS, p => {
      const k = p >= 1 ? 1 : ease(p), step = k - done;
      done = k;
      if (mine.yaw) lc.yawObject.rotation.y += dYaw * step;
      if (mine.pitch) { lc.pitchObject.rotation.x += dPitch * step; addedPitch += dPitch * step; }
    });
  }

  const dirVector = ({ yaw, pitch }) => {
    const y = toWorldYaw(yaw) * D2R, p = (pitch || 0) * D2R;
    return new THREE.Vector3(Math.sin(y) * Math.cos(p), Math.sin(p), -Math.cos(y) * Math.cos(p));
  };

  // 目前（或指定旋轉 euler 時）某方向在螢幕上的位置（CSS px）。front：在鏡頭前方
  function project(dir, euler) {
    const cam = scene.camera, rect = scene.canvas.getBoundingClientRect();
    const v = dirVector(dir);
    if (euler) v.applyQuaternion(new THREE.Quaternion().setFromEuler(euler).invert());
    else { cam.updateWorldMatrix(true, false); v.transformDirection(cam.matrixWorldInverse); }
    const front = v.z < -0.01;
    v.applyMatrix4(cam.projectionMatrix);
    return { x: rect.left + (v.x + 1) / 2 * rect.width, y: rect.top + (1 - v.y) / 2 * rect.height, front };
  }

  // 要讓 dir 落在 points（螢幕座標）其中一點，視角最少要怎麼轉。
  // 回傳 { dYaw, dPitch, target, lands }：target 是選中的點，lands 是轉完後 dir 實際的位置；
  // 只有碰到俯仰角限制（±90°）轉不過去時，兩者才會不同。
  function planTurn(dir, points) {
    const lc = lookControls();
    if (!lc) return null;
    const cam = scene.camera, rect = scene.canvas.getBoundingClientRect();
    const cur = camera.object3D.rotation;                    // 含手機陀螺儀；順序 YXZ
    const q0 = new THREE.Quaternion().setFromEuler(cur), d = dirVector(dir);
    const wrap = a => Math.atan2(Math.sin(a), Math.cos(a));
    let best = null;
    for (const target of points) {
      // 該螢幕點在相機座標的方向 r；解 Ry(yaw)·Rx(pitch)·r = d
      const r = new THREE.Vector3(
        (target.x - rect.left) / rect.width * 2 - 1, 1 - (target.y - rect.top) / rect.height * 2, 0.5)
        .applyMatrix4(cam.projectionMatrixInverse).normalize().applyEuler(new THREE.Euler(0, 0, cur.z));
      const len = Math.hypot(r.y, r.z), phi = Math.atan2(r.z, r.y);
      const reachable = Math.abs(d.y) <= len;
      const a = Math.acos(Math.max(-1, Math.min(1, d.y / len)));
      for (const pitch of [a - phi, -a - phi]) {
        const want = lc.pitchObject.rotation.x + wrap(pitch - cur.x);
        const px = Math.max(-Math.PI / 2, Math.min(Math.PI / 2, want));
        const dPitch = px - lc.pitchObject.rotation.x, x = cur.x + dPitch;
        const yaw = Math.atan2(d.x, d.z) - Math.atan2(r.x, r.y * Math.sin(x) + r.z * Math.cos(x));
        const euler = new THREE.Euler(x, yaw, cur.z, 'YXZ');
        const exact = reachable && Math.abs(px - want) < 1e-6;
        const lands = exact ? target : project(dir, euler);
        if (!exact && !lands.front) continue;
        // 轉得到的優先，比轉動角度；都轉不到就挑差最少的
        const cost = exact ? q0.angleTo(new THREE.Quaternion().setFromEuler(euler))
          : 1000 + Math.hypot(lands.x - target.x, lands.y - target.y);
        if (!best || cost < best.cost) best = { cost, dYaw: wrap(yaw - cur.y), dPitch, target, lands };
      }
    }
    return best;
  }

  // 說明框開著的資訊點：藏起圖示、拿掉 hotspot（游標就點不到）
  function applyOpenInfos() {
    if (!hotspotsEl) return;
    hotspotsEl.querySelectorAll('[data-kind="info"]').forEach(m => {
      const open = openInfos.has(Number(m.dataset.index));
      m.setAttribute('visible', !open);
      m.classList.toggle('hotspot', !open);
    });
  }

  function setView(view) {
    if (turning) turning.yaw = turning.pitch = false;
    addedPitch = 0;
    const yaw = toWorldYaw((view && view.yaw) || 0), pitch = (view && view.pitch) || 0;
    const lc = lookControls();
    if (lc) {
      lc.yawObject.rotation.y = -yaw * D2R;
      lc.pitchObject.rotation.x = pitch * D2R;
    } else {
      camera.setAttribute('rotation', `${pitch} ${-yaw} 0`);
    }
  }

  function getView() {
    const lc = lookControls();
    const r = lc ? { y: lc.yawObject.rotation.y, x: lc.pitchObject.rotation.x } : camera.object3D.rotation;
    return { yaw: toImageYaw(-r.y / D2R), pitch: round1(r.x / D2R) };
  }

  // 先顯示得出來的版本（已預載的高解析度，或先用 2k），之後背景換成高解析度
  async function loadPano(node, myToken) {
    const size = preferredSize();
    const cached = preload.get(node.pano);
    if (cached && cached.complete && cached.naturalWidth) return cached;
    const first = size === '4k' ? '2k' : size;
    const img = await loadImage(panoUrl(tour, node.pano, first))
      .catch(() => loadImage(panoUrl(tour, node.pano, size)));
    if (first !== size) {
      loadImage(panoUrl(tour, node.pano, size)).then(hi => {
        if (myToken === token) setSkyTexture(makeTexture(hi));
      }).catch(e => console.warn('[viewer]', e.message));
    }
    return img;
  }

  const isSelected = (kind, i) => selection && selection.kind === kind && selection.index === i;

  // 只重建熱區（出口、資訊點），不動天空球。隱藏標示時整個不建（也就點不到）
  function buildHotspots() {
    if (hotspotsEl) hotspotsEl.parentNode.removeChild(hotspotsEl); // 元件會在 remove() 釋放自己的資源
    hotspotsEl = null;
    const node = currentId && tour.nodes[currentId];
    if (!node || !hotspotsVisible) return;
    hotspotsEl = el('a-entity', {});

    (node.exits || []).forEach((ex, i) => {
      const w = toWorldYaw(ex.yaw), p = ex.pitch || 0;
      const target = tour.nodes[ex.to];
      const name = label(target ? target.label : ex.to,
        { position: posAt(w, p - EXIT_LABEL_BELOW, EXIT_DIST), rotation: faceCam(w, p), visible: alwaysLabels },
        EXIT_LABEL_HEIGHT);
      const marker = el('a-entity', {
        position: posAt(w, p, EXIT_DIST), rotation: faceCam(w, p),
        class: 'hotspot', 'data-kind': 'exit', 'data-index': i, ...hoverScale(1.3),
      });
      marker.setAttribute('hotspot-marker', { icon: ex.kind === 'stairs' ? 'stairs' : 'door', radius: EXIT_RADIUS, selected: isSelected('exit', i) });
      marker.addEventListener('click', () => opts.onExit && opts.onExit(ex));
      if (!alwaysLabels) {
        marker.addEventListener('mouseenter', () => name.setAttribute('visible', true));
        marker.addEventListener('mouseleave', () => name.setAttribute('visible', false));
      }
      hotspotsEl.append(marker, name);
    });

    (node.infos || []).forEach((info, i) => {
      const w = toWorldYaw(info.yaw);
      const marker = el('a-entity', {
        position: posAt(w, info.pitch, INFO_DIST), rotation: faceCam(w, info.pitch),
        class: 'hotspot', 'data-kind': 'info', 'data-index': i, ...hoverScale(1.3),
      });
      marker.setAttribute('hotspot-marker', { icon: 'info', radius: INFO_RADIUS, selected: isSelected('info', i) });
      marker.addEventListener('click', () => opts.onInfo && opts.onInfo(info, i));
      hotspotsEl.appendChild(marker);
    });
    applyOpenInfos();
    world.appendChild(hotspotsEl);
  }

  async function build(nodeId, myToken) {
    const node = tour.nodes[nodeId];
    world.innerHTML = '';
    hotspotsEl = null;
    openInfos = new Set();
    if (skyTex) { skyTex.dispose(); skyTex = null; }
    skyEl = null;
    opts.onLoadStart && opts.onLoadStart(node);

    const img = await loadPano(node, myToken);
    if (myToken !== token) return;
    // a-sky 直接給 .webp URL 會被 A-Frame 當成 video，所以自己建 texture 掛上去
    skyEl = el('a-sky', {});
    world.appendChild(skyEl);
    setSkyTexture(makeTexture(img));

    currentId = nodeId;
    buildHotspots();

    // 預載相鄰 node 的全景圖（換房無感）
    const size = preferredSize(), next = new Map();
    for (const ex of node.exits || []) {
      const t = tour.nodes[ex.to];
      if (!t || next.has(t.pano)) continue;
      let im = preload.get(t.pano);
      if (!im) { im = new Image(); im.src = panoUrl(tour, t.pano, size); }
      next.set(t.pano, im);
    }
    preload = next;
    opts.onLoadEnd && opts.onLoadEnd(node);
  }

  return {
    // 換到 nodeId。zoom：穿門推進；first：不做過場（第一次顯示、編輯模式重新載入）
    async show(nodeId, { view, zoom, first } = {}) {
      const myToken = ++token;
      selection = null;
      if (!first) {
        const fwd = zoom ? tween(560, p => camera.setAttribute('camera', 'fov', FOV - 42 * ease(p))) : wait(360);
        fade.classList.add('on');
        await Promise.all([fwd, wait(340)]);
      }
      await build(nodeId, myToken);
      setView(view);
      if (!first) {
        if (zoom) await tween(420, p => camera.setAttribute('camera', 'fov', 33 + (FOV - 33) * ease(p)));
        else camera.setAttribute('camera', 'fov', FOV);
        fade.classList.remove('on');
      }
    },

    // 顯示／隱藏所有標示（想單純看照片時）
    setHotspotsVisible(v) {
      hotspotsVisible = !!v;
      buildHotspots();
    },
    get hotspotsVisible() { return hotspotsVisible; },

    // ---- 以下給說明框（ui/info.js）用：方向是 { yaw, pitch }，螢幕座標是 CSS px ----

    // 目前打開的資訊點（infos 的索引陣列）：這些藏起圖示，其他都是圖示
    setOpenInfos(indices) {
      openInfos = new Set(indices);
      applyOpenInfos();
      // 觸控拖曳不能上下轉：打開時自動加的俯仰要還回去，才不會卡在抬頭或低頭。
      // 還有別的框開著就先不還（畫面會突然轉走），等最後一個關掉再一次還
      if (!openInfos.size && lastPointer === 'touch' && addedPitch) turnBy(0, -addedPitch);
    },
    project: dir => project(dir),
    planTurn,
    turn: plan => turnBy(plan.dYaw, plan.dPitch),
    // 使用者之後有沒有自己轉視角：先 turnMark()，再用 turnedSince(mark) 問（拖曳，或手機轉動超過約 5°）
    turnMark() {
      const g = lookControls() ? lookControls().magicWindowDeltaEuler : { x: 0, y: 0 };
      return { drags, x: g.x, y: g.y };
    },
    turnedSince(mark) {
      const now = this.turnMark();
      return now.drags !== mark.drags || Math.hypot(now.x - mark.x, now.y - mark.y) > 5 * D2R;
    },
    // 每一幀畫完後呼叫 fn（和畫面用同一個相機狀態，跟著走的 HTML 才不會慢一拍）
    onFrame(fn) { scene.setAttribute('after-render', { fn }); },

    // ---- 以下給編輯模式用 ----

    get canvas() { return scene.canvas; },
    getView,
    setView,

    // 資料改了之後重畫熱區；sel = { kind: 'exit'|'info', index } 會以高亮顯示
    refresh(sel) {
      selection = sel || null;
      buildHotspots();
    },

    // 目前 node 換了全景圖：重新載入，保持目前視角
    async reload() {
      await this.show(currentId, { view: getView(), first: true });
    },

    // 螢幕座標 → { yaw, pitch }（image-space）與點到的熱區 { kind, index }
    pick(clientX, clientY) {
      const rect = scene.canvas.getBoundingClientRect();
      const ndc = new THREE.Vector2(
        ((clientX - rect.left) / rect.width) * 2 - 1,
        -((clientY - rect.top) / rect.height) * 2 + 1);
      const rc = new THREE.Raycaster();
      rc.setFromCamera(ndc, scene.camera);
      let hit = null;
      if (hotspotsEl) {
        const objs = [...hotspotsEl.querySelectorAll('.hotspot')].map(e => e.object3D);
        const hits = rc.intersectObjects(objs, true);
        let o = hits.length ? hits[0].object : null;
        while (o && !(o.el && o.el.classList.contains('hotspot'))) o = o.parent;
        if (o) hit = { kind: o.el.dataset.kind, index: Number(o.el.dataset.index) };
      }
      const d = rc.ray.direction;
      return {
        yaw: toImageYaw(Math.atan2(d.x, -d.z) / D2R),
        pitch: round1(Math.asin(Math.max(-1, Math.min(1, d.y))) / D2R),
        hit,
      };
    },
  };
}
