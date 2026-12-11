// 全景 viewer（A-Frame）。專案裡只有 viewer/ 可以碰 AFRAME / THREE。
//
// 座標：資料一律是以全景圖為準的 image-space（docs/tour-schema.md）。
// A-Frame 的 a-sky（rotation 0）把圖片 yaw 90° 放在世界正前方（實測），
// 所以 世界 yaw = 圖片 yaw + SKY_YAW_OFFSET。世界 yaw 也是「向右為正」。
// 對外（回傳值、參數）一律用 image-space，世界座標只在本檔內部使用。
/* global THREE */
import './cjk-label.js';
import './hotspot-marker.js';
import { panoUrl } from '../core/tour.js';
import { normYaw, round1 } from '../core/angle.js';

const SKY_YAW_OFFSET = -90;
const FOV = 75;                // 與 index.html 的 camera="fov: 75" 一致
const D2R = Math.PI / 180;
const EXIT_DIST = 2.0, INFO_DIST = 2.4;
const EXIT_RADIUS = 0.1, INFO_RADIUS = 0.11;   // 標記半徑（距離 2 公尺時約 5.7° 寬）
const EXIT_LABEL_BELOW = 6.5;  // 出口名稱在標記中心下方幾度
const EXIT_LABEL_HEIGHT = 0.12;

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

// opts: { scene, world, camera, fade, tour, labels, onExit(exit), onInfo(info), onLoadStart(node), onLoadEnd(node) }
//   labels：出口名稱 'hover'（滑鼠移上去才顯示，預設）或 'always'（觸控裝置、編輯模式）
export function createViewer(opts) {
  const { scene, world, camera, fade, tour } = opts;
  const alwaysLabels = opts.labels === 'always';
  let skyEl = null, skyTex = null, hotspotsEl = null, token = 0;
  let currentId = null, selection = null, hotspotsVisible = true;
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
      marker.addEventListener('click', () => opts.onInfo && opts.onInfo(info));
      hotspotsEl.appendChild(marker);
    });
    world.appendChild(hotspotsEl);
  }

  async function build(nodeId, myToken) {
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
