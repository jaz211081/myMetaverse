// 全景 viewer（A-Frame）。專案裡只有 viewer/ 可以碰 AFRAME / THREE。
//
// 座標：資料一律是以全景圖為準的 image-space（docs/tour-schema.md）。
// A-Frame 的 a-sky（rotation 0）把圖片 yaw 90° 放在世界正前方（實測），
// 所以 世界 yaw = 圖片 yaw + SKY_YAW_OFFSET。世界 yaw 也是「向右為正」。
/* global THREE */
import './cjk-label.js';
import { panoUrl } from '../core/tour.js';

const SKY_YAW_OFFSET = -90;
const FOV = 75;                // 與 index.html 的 camera="fov: 75" 一致
const D2R = Math.PI / 180;
const EXIT_DIST = 2.0, INFO_DIST = 2.4, LABEL_DIST = 3.3;
const EXIT_ICON = {            // TODO：樓梯專用圖示
  door: 'assets/ui/door-icon.png',
  stairs: 'assets/ui/door-icon.png',
};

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

// 世界方向（度）→ 位置字串，與面向相機的旋轉
const worldYaw = imageYaw => imageYaw + SKY_YAW_OFFSET;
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
  let skyEl = null, skyTex = null, token = 0;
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

  function setView(view) {
    const lc = camera.components['look-controls'];
    const yaw = worldYaw((view && view.yaw) || 0), pitch = (view && view.pitch) || 0;
    if (lc && lc.yawObject) {
      lc.yawObject.rotation.y = -yaw * D2R;
      lc.pitchObject.rotation.x = pitch * D2R;
    } else {
      camera.setAttribute('rotation', `${pitch} ${-yaw} 0`);
    }
  }

  // 先顯示得出來的版本（已預載的高解析度，或先用 2k），之後背景換成高解析度
  async function loadPano(node, myToken) {
    const size = preferredSize();
    const cached = preload.get(node.pano);
    let img;
    if (cached && cached.complete && cached.naturalWidth) img = cached;
    else {
      const first = size === '4k' ? '2k' : size;
      img = await loadImage(panoUrl(tour, node.pano, first))
        .catch(() => loadImage(panoUrl(tour, node.pano, size)));
      if (first !== size) {
        loadImage(panoUrl(tour, node.pano, size)).then(hi => {
          if (myToken === token) setSkyTexture(makeTexture(hi));
        }).catch(e => console.warn('[viewer]', e.message));
      }
    }
    return img;
  }

  async function build(nodeId, view, myToken) {
    const node = tour.nodes[nodeId];
    world.innerHTML = '';          // 移除舊 entity（cjk-label 會在 remove() 釋放自己的資源）
    if (skyTex) { skyTex.dispose(); skyTex = null; }
    skyEl = null;
    opts.onLoadStart && opts.onLoadStart(node);

    const img = await loadPano(node, myToken);
    if (myToken !== token) return;
    // a-sky 直接給 .webp URL 會被 A-Frame 當成 video，所以自己建 texture 掛上去
    skyEl = el('a-sky', {});
    world.appendChild(skyEl);
    setSkyTexture(makeTexture(img));

    // 房間名稱：放在進房視角的正前上方
    const vYaw = worldYaw((view && view.yaw) || 0);
    world.appendChild(label(node.label, { position: posAt(vYaw, 25, LABEL_DIST), rotation: faceCam(vYaw, 25) }, 0.26));

    for (const ex of node.exits || []) {
      const w = worldYaw(ex.yaw), p = ex.pitch || 0;
      const door = el('a-image', {
        src: EXIT_ICON[ex.kind || 'door'],
        position: posAt(w, p + 6, EXIT_DIST), rotation: faceCam(w, p),
        width: 0.5, height: 0.875, class: 'hotspot', ...hoverScale(1.5),
      });
      door.addEventListener('click', () => opts.onExit && opts.onExit(ex));
      world.appendChild(door);
      const target = tour.nodes[ex.to];
      world.appendChild(label(target ? target.label : ex.to, { position: posAt(w, p - 11, EXIT_DIST), rotation: faceCam(w, p) }));
    }

    for (const info of node.infos || []) {
      const w = worldYaw(info.yaw);
      const g = el('a-entity', {
        position: posAt(w, info.pitch, INFO_DIST), rotation: faceCam(w, info.pitch),
        class: 'hotspot', ...hoverScale(1.4),
      });
      g.appendChild(el('a-circle', { radius: 0.09, color: '#1497b8', opacity: 0.9 }));
      g.appendChild(label('i', { position: '0 0 0.01' }, 0.13));
      g.addEventListener('click', () => opts.onInfo && opts.onInfo(info));
      world.appendChild(g);
    }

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
    // 換到 nodeId。zoom：穿門推進；first：第一次顯示（不做過場）
    async show(nodeId, { view, zoom, first } = {}) {
      const myToken = ++token;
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
  };
}
