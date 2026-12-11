// 全景 viewer（A-Frame）。專案裡只有 viewer/ 可以碰 AFRAME / THREE。
//
// 座標：資料一律是以全景圖為準的 image-space（docs/tour-schema.md）。
// A-Frame 的 a-sky（rotation 0）把圖片 yaw 90° 放在世界正前方（實測），
// 所以 世界 yaw = 圖片 yaw + SKY_YAW_OFFSET。世界 yaw 也是「向右為正」。
// 對外（回傳值、參數）一律用 image-space，世界座標只在本檔內部使用。
/* global THREE */
import './cjk-label.js';
import { panoUrl } from '../core/tour.js';
import { normYaw, round1 } from '../core/angle.js';

const SKY_YAW_OFFSET = -90;
const FOV = 75;                // 與 index.html 的 camera="fov: 75" 一致
const D2R = Math.PI / 180;
const EXIT_DIST = 2.0, INFO_DIST = 2.4, LABEL_DIST = 3.3;
const EXIT_LABEL_BELOW = 17;   // 出口名稱在門中心下方幾度
const EXIT_ICON = {            // TODO：樓梯專用圖示
  door: 'assets/ui/door-icon.png',
  stairs: 'assets/ui/door-icon.png',
};
const SELECTED_TINT = '#ffd54f';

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

// opts: { scene, world, camera, fade, tour, onExit(exit), onInfo(info), onLoadStart(node), onLoadEnd(node) }
export function createViewer(opts) {
  const { scene, world, camera, fade, tour } = opts;
  let skyEl = null, skyTex = null, hotspotsEl = null, token = 0;
  let currentId = null, entryView = null, selection = null;
  let preload = new Map();     // pano id → Image（只保留相鄰 node 的圖）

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

  function setView(view) {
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

  // 只重建熱區（出口、資訊點、名稱），不動天空球
  function buildHotspots() {
    if (hotspotsEl) hotspotsEl.parentNode.removeChild(hotspotsEl); // cjk-label 會在 remove() 釋放資源
    hotspotsEl = el('a-entity', {});
    const node = tour.nodes[currentId];

    // 房間名稱：放在進房視角的正前上方
    const vYaw = toWorldYaw((entryView && entryView.yaw) || 0);
    hotspotsEl.appendChild(label(node.label, { position: posAt(vYaw, 25, LABEL_DIST), rotation: faceCam(vYaw, 25) }, 0.26));

    (node.exits || []).forEach((ex, i) => {
      const w = toWorldYaw(ex.yaw), p = ex.pitch || 0;
      const door = el('a-image', {
        src: EXIT_ICON[ex.kind || 'door'],
        position: posAt(w, p, EXIT_DIST), rotation: faceCam(w, p),
        width: 0.5, height: 0.875, class: 'hotspot', 'data-kind': 'exit', 'data-index': i,
        ...hoverScale(1.5),
      });
      if (isSelected('exit', i)) door.setAttribute('color', SELECTED_TINT);
      door.addEventListener('click', () => opts.onExit && opts.onExit(ex));
      hotspotsEl.appendChild(door);
      const target = tour.nodes[ex.to];
      hotspotsEl.appendChild(label(target ? target.label : ex.to,
        { position: posAt(w, p - EXIT_LABEL_BELOW, EXIT_DIST), rotation: faceCam(w, p) }));
    });

    (node.infos || []).forEach((info, i) => {
      const w = toWorldYaw(info.yaw);
      const g = el('a-entity', {
        position: posAt(w, info.pitch, INFO_DIST), rotation: faceCam(w, info.pitch),
        class: 'hotspot', 'data-kind': 'info', 'data-index': i, ...hoverScale(1.4),
      });
      g.appendChild(el('a-circle', {
        radius: isSelected('info', i) ? 0.12 : 0.09,
        color: isSelected('info', i) ? '#ef2d5e' : '#1497b8', opacity: 0.9,
      }));
      g.appendChild(label('i', { position: '0 0 0.01' }, 0.13));
      g.addEventListener('click', () => opts.onInfo && opts.onInfo(info));
      hotspotsEl.appendChild(g);
    });
    world.appendChild(hotspotsEl);
  }

  async function build(nodeId, view, myToken) {
    const node = tour.nodes[nodeId];
    world.innerHTML = '';
    hotspotsEl = null;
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
    entryView = view || null;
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
      await build(nodeId, view, myToken);
      setView(view);
      if (!first) {
        if (zoom) await tween(420, p => camera.setAttribute('camera', 'fov', 33 + (FOV - 33) * ease(p)));
        else camera.setAttribute('camera', 'fov', FOV);
        fade.classList.remove('on');
      }
    },

    // ---- 以下給編輯模式用 ----

    get canvas() { return scene.canvas; },
    getView,
    setView,

    // 資料改了之後重畫熱區；sel = { kind: 'exit'|'info', index } 會以高亮顯示
    refresh(sel) {
      selection = sel || null;
      if (currentId && tour.nodes[currentId]) buildHotspots();
    },

    // 目前 node 換了全景圖：重新載入，保持目前視角
    async reload() {
      const view = getView();
      const keepEntry = entryView;
      await this.show(currentId, { view, first: true });
      entryView = keepEntry;
      buildHotspots();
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
