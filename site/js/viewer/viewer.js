// 全景 viewer（A-Frame）。專案裡只有 viewer/ 可以碰 AFRAME / THREE。
//
// 座標：資料一律是以全景圖為準的 image-space（docs/tour-schema.md）。
// A-Frame 的 a-sky（rotation 0）把圖片 yaw 90° 放在世界正前方（實測），
// 所以 世界 yaw = 圖片 yaw + SKY_YAW_OFFSET。世界 yaw 也是「向右為正」。
// 對外（回傳值、參數）一律用 image-space，世界座標只在本檔內部使用。
//
// 3D 空間（space3d/）：node 有 space 而且可以顯示時，用模型取代天空球。世界座標改成全屋座標，
// 世界 yaw = 圖片 yaw - node.panoYaw，其餘換算與標記、說明框的程式兩種模式共用。
/* global THREE */
import './phone-look.js';
import './cjk-label.js';
import './hotspot-marker.js';
import './after-render.js';
import { panoUrl } from '../core/tour.js';
import { download, loadModule } from '../core/download.js';
import { normYaw, round1 } from '../core/angle.js';
import { sameDirection } from '../core/photo-spots.js';

const SKY_YAW_OFFSET = -90;
const FOV = 75;                // 與 index.html 的 camera="fov: 75" 一致
const D2R = Math.PI / 180;
const EXIT_DIST = 2.0, INFO_DIST = 2.4;
const EXIT_RADIUS = 0.1, INFO_RADIUS = 0.11;   // 標記半徑（距離 2 公尺時約 5.7° 寬）
const MARKER_ORDER = 10001;                     // 3D 的標記最後畫（窗外漸層天空是 10000）
const EXIT_LABEL_BELOW = 6.5;  // 出口名稱在標記中心下方幾度
const EXIT_LABEL_HEIGHT = 0.12;
const WALK_NEAR = 0.05, WALK_FAR = 200;   // 3D 空間的相機近遠平面（公尺）；環景用 A-Frame 預設
const PANO_NEAR = 0.005, PANO_FAR = 10000;
const RESTORE_MS = 5000;       // 顯示卡重設後最多等多久；再久就改用環景
const SIGHT_MS = 150;          // 3D：多久檢查一次標記有沒有被牆擋住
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
    img.onload = async () => {
      // load 後已可交給瀏覽器繪製。decode 只用來提前解碼，計時包裝拋錯或卡住也不能擋住進房。
      let timer;
      try {
        const deadline = new Promise(done => {
          timer = setTimeout(() => {
            console.warn('[viewer] 全景圖解碼等待超過 8 秒，直接使用已載入的圖片');
            done();
          }, 8000);
        });
        await Promise.race([img.decode(), deadline]);
      } catch (e) {
        console.warn('[viewer] 全景圖預先解碼失敗', e);
      } finally {
        clearTimeout(timer);
        resolve(img);
      }
    };
    img.onerror = () => reject(new Error('載入失敗：' + url));
    img.src = url;
  });
}

async function showBlob(data) {
  const url = URL.createObjectURL(data);
  try { return await loadImage(url); } finally { URL.revokeObjectURL(url); }
}
// 下載圖片：停住會重抓（見 core/download.js）
const fetchImage = async (url, options) => showBlob(await download(url, options));

function makeTexture(img) {
  const t = new THREE.Texture(img);
  t.colorSpace = THREE.SRGBColorSpace;
  t.needsUpdate = true;
  return t;
}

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

// opts: { scene, world, camera, fade, tour, labels, viewMode, onExit(exit), onInfo(info, index), onLoadStart(node), onLoadEnd(node),
//         onStation(nodeId), onFallback(node), onNotice(text), quality }
//   labels：出口名稱 'hover'（滑鼠移上去才顯示，預設）或 'always'（觸控裝置、編輯模式）
//   viewMode：'3d' 能用 3D 的空間就用 3D，其他值一律環景（之後可以用 show() 的 mode 切換）
//   drafts：draft 空間也可以用 3D 顯示；省略＝只有 ready 的
//   onPhoto(nodeId)：點了 3D 地上的拍照點記號
//   onStation：在 3D 裡走到另一個站點；onFallback：3D 載不到，已改用環景；onNotice：短訊息
//   loadAll：3D 一進來就載入全部隔壁（驗收用）
//   quality：3D 的畫質 'high' | 'low' 固定，其他值＝自動
export function createViewer(opts) {
  const { scene, world, camera, fade, tour } = opts;
  const alwaysLabels = opts.labels === 'always';
  let skyEl = null, skyTex = null, hotspotsEl = null, token = 0;
  let currentId = null, selection = null, hotspotsVisible = true;
  let preload = new Map();     // pano id → { img, data, stop }（只保留相鄰 node 的圖，見 fetchEarly）
  let openInfos = new Set();   // 說明框開著的資訊點（infos 的索引）：圖示藏起來，位置讓給說明框
  let turning = null;          // 進行中的自動轉視角 { yaw, pitch }：還要不要繼續轉該軸
  let addedPitch = 0;          // 自動轉視角累計加了多少俯仰（弧度）
  let drags = 0;               // 使用者拖曳轉視角的次數（用來判斷視角是不是還停在自動轉到的地方）
  let lastPointer = '';        // 最後一次在畫面上按下的裝置：'mouse' | 'touch' | 'pen'
  let in3d = false;            // 目前這個 node 是用 3D 空間顯示
  let space3d = null;          // 第一次進 3D 才載入（見 loadSpace3d）
  let no3d = false;            // 顯示卡重設過：這次瀏覽都改用環景
  let stale3d = false;         // 沒在顯示 3D 時顯示卡重設過：載好的空間要重做
  let yawOffset = SKY_YAW_OFFSET;
  let leaned = false;          // 上一幀鏡頭還在拍照的位置（標記要跟著移）
  let mode = opts.viewMode === '3d' ? '3d' : 'pano';
  let sightAt = 0;
  let walkable = false;        // 3D：可以走動（過場中不行）
  const setWalkable = on => { walkable = on; if (space3d) space3d.setEnabled(on); };

  // image-space ↔ 世界座標
  const toWorldYaw = imageYaw => imageYaw + yawOffset;
  const toImageYaw = worldYaw => normYaw(worldYaw - yawOffset);

  // 這個 node 能不能用 3D 顯示。沒有 space 的 node 一律是環景
  const usable3d = id => mode === '3d' && has3d(id);
  const usableSpace = id => mode === '3d' && hasSpace(id);
  // 同上，但不管現在選的是照片還是 3D
  function has3d(id) {
    const n = tour.nodes[id];
    return !!(n && n.space && n.eye) && hasSpace(n.space);
  }
  function hasSpace(id) {
    const s = tour.spaces && tour.spaces[id];
    return !!s && !no3d && (s.status === 'ready' || !!opts.drafts);
  }

  // A-Frame 1.8 在 touchstart 會立即檢查命中，滑鼠則沿用上一幀。
  // 在它記下按下／放開的目標之前，依當下座標重算，避免兩幀之間點不到或拖離仍觸發。
  const mouseCursor = scene.querySelector('[cursor]');
  function updateMouseTarget(event) {
    const { cursor, raycaster } = mouseCursor.components;
    if (cursor.data.rayOrigin !== 'mouse' || !raycaster.data.enabled) return;
    cursor.onMouseMove(event);
    raycaster.checkIntersections();
  }
  scene.canvas.addEventListener('mousedown', updateMouseTarget, true);
  scene.canvas.addEventListener('mouseup', updateMouseTarget, true);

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
    if (lastPointer !== 'touch' || in3d) turning.pitch = false;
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

  // 3D：標記或說明框的位置（全屋座標）。有量過 at 就用它，否則從站點的眼睛沿著環景的方向放在 dist 公尺外
  function pointOf(item, dist) {
    if (item.at) return new THREE.Vector3(...item.at);
    const v = dirVector(item).multiplyScalar(dist);
    if (space3d.leaning) v.applyQuaternion(space3d.tilt).add(space3d.shift);     // 鏡頭還在拍照的位置：和照片裡同一個方向
    return v.add(new THREE.Vector3(...tour.nodes[currentId].eye));
  }
  // 從鏡頭看過去的方向（單位向量）。環景：固定方向；3D：會隨著走動改變
  const sightVector = dir => (in3d ? pointOf(dir, INFO_DIST).sub(camera.object3D.position).normalize() : dirVector(dir));

  // 目前（或指定旋轉 euler 時）某方向在螢幕上的位置（CSS px）。front：在鏡頭前方（3D 時還要沒被牆擋住）
  function project(dir, euler) {
    const cam = scene.camera, rect = scene.canvas.getBoundingClientRect();
    const v = sightVector(dir);
    if (euler) v.applyQuaternion(new THREE.Quaternion().setFromEuler(euler).invert());
    else { cam.updateWorldMatrix(true, false); v.transformDirection(cam.matrixWorldInverse); }
    const front = v.z < -0.01 && (!!euler || !in3d || !space3d.blocked(pointOf(dir, INFO_DIST)));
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
    const q0 = new THREE.Quaternion().setFromEuler(cur), d = sightVector(dir);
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

  // 3D：標記永遠面向鏡頭，靠近時縮小，看起來不會比照片裡大；中心被牆擋住就整個藏起來、也點不到，
  // 沒被擋住就畫在最前面，不會只露出一半
  function updateSight() {
    if (!hotspotsEl) return;
    const eye = camera.object3D.position, check = performance.now() - sightAt > SIGHT_MS;
    if (space3d.leaning || leaned) for (const m of hotspotsEl.children) if (m.spot) m.object3D.position.copy(m.spot());
    leaned = space3d.leaning;
    if (check) sightAt = performance.now();
    for (const m of hotspotsEl.children) {
      const o = m.object3D, dx = o.position.x - eye.x, dy = o.position.y - eye.y, dz = o.position.z - eye.z;
      o.rotation.set(Math.atan2(dy, Math.hypot(dx, dz)), Math.atan2(-dx, -dz), 0);
      const mesh = o.children[0];
      if (!mesh) continue;
      const size = Math.min(1, Math.hypot(dx, dy, dz) / (m.dataset.kind === 'info' ? INFO_DIST : EXIT_DIST));
      mesh.scale.setScalar(Math.max(size, 0.01));            // 只動 mesh：外層的 scale 給滑鼠移上去放大用
      if (!m.dataset.kind) mesh.position.y = EXIT_DIST * Math.tan(EXIT_LABEL_BELOW * D2R) * (1 - size);   // 門名稱跟著靠近圖示
      mesh.material.depthTest = false;
      mesh.renderOrder = MARKER_ORDER;
      if (!check) continue;
      mesh.visible = !space3d.blocked(o.position);          // 只動 mesh：外層的 visible 給說明框與門名稱用
      if (m.dataset.kind) {
        const open = m.dataset.kind === 'info' && openInfos.has(Number(m.dataset.index));
        m.classList.toggle('hotspot', mesh.visible && !open);
      }
    }
  }

  // 第一次要顯示 3D 時才下載程式
  async function loadSpace3d() {
    if (space3d) return space3d;
    const { createSpace3d } = await loadModule(new URL('space3d/index.js', import.meta.url));
    const lc = lookControls();
    if (!lc) throw new Error('look-controls 還沒準備好');
    space3d = createSpace3d({
      THREE, tour, startAtPhotoHeight: opts.startAtPhotoHeight,
      renderer: scene.renderer, scene: scene.object3D, canvas: scene.canvas,
      camera: () => scene.camera, rig: camera.object3D,
      look: { yaw: lc.yawObject, pitch: lc.pitchObject },
      usable: usable3d, usableSpace, quality: opts.quality, loadAll: opts.loadAll, onNotice: opts.onNotice,
      phone: matchMedia('(pointer: coarse)').matches,
      tapHotspot: (x, y) => !!pick(x, y).hit,
      onPhoto: opts.onPhoto,
      onStation(id) {
        currentId = id;
        yawOffset = -(tour.nodes[id].panoYaw || 0);
        opts.onStation && opts.onStation(id);
        buildHotspots();
      },
    });
    space3d.showMarks(hotspotsVisible);
    scene.setAttribute('after-render', {
      before(ms) {
        if (!in3d) return;
        const vr = scene.is('vr-mode');
        space3d.setVR(vr);
        if (vr) return;
        space3d.update(ms / 1000, walkable);
        updateSight();
      },
    });
    // 顯示卡重設（手機記憶體不足常見）：模型不重載，改用環景回到同一個 node
    scene.canvas.addEventListener('webglcontextlost', () => {
      if (!in3d) { stale3d = true; return; }              // 還沒顯示 3D：之後重做就好，見 prepare3d
      no3d = true;
      walkable = false;
      space3d.setEnabled(false);
    });
    scene.canvas.addEventListener('webglcontextrestored', () => {
      if (!in3d || !no3d) return;
      opts.onFallback && opts.onFallback(tour.nodes[currentId]);
      reload().catch(e => console.error(e));
    });
    return space3d;
  }

  // 切換 3D 與環景：A-Frame 的視角控制、相機遠近平面、鏡頭位置、色調
  function setMode(to3d) {
    if (to3d === in3d) return;
    in3d = to3d;
    camera.setAttribute('look-controls', 'enabled', !to3d);
    camera.setAttribute('camera', to3d ? { near: WALK_NEAR, far: WALK_FAR } : { near: PANO_NEAR, far: PANO_FAR });
    // 3D 用和 Blender 相同的 AgX（space3d/tonemap.js）；環景照片維持原色（標記與名稱的材質設了 toneMapped: false，兩種都不變）
    scene.renderer.toneMapping = to3d ? space3d.toneMapping : THREE.NoToneMapping;
    if (to3d) return;
    if (no3d) space3d.dispose(); else space3d.leave();       // 顯示卡重設過就全部釋放
    camera.object3D.position.set(0, 0, 0);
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

  // 視角在房子裡的方向：照片和 3D 共用，切換時保持不變。不四捨五入，來回切才不會越來越偏
  function rawView() {
    const lc = lookControls(), r = lc ? { y: lc.yawObject.rotation.y, x: lc.pitchObject.rotation.x } : camera.object3D.rotation;
    return { yaw: -r.y / D2R - yawOffset, pitch: r.x / D2R };
  }

  // 切換前先在背景載好另一邊，畫面留在原地；失敗會丟錯。onProgress(0～1)
  async function preloadView(nodeId, to, onProgress) {
    if (to === 'pano') {
      const { pano } = tour.nodes[nodeId], size = preferredSize();
      if (await early(pano)) return;
      const img = await fetchImage(panoUrl(tour, pano, size), { onProgress })
        .catch(e => { if (size === '2k') throw e; return fetchImage(panoUrl(tour, pano, '2k'), { onProgress }); });
      preload.get(pano)?.stop();
      preload.set(pano, { img, stop() {} });
      return;
    }
    // three.js 的檔案都經過這個管理員。總數會邊載邊增加，所以只往前不倒退
    const files = THREE.DefaultLoadingManager, before = files.onProgress;
    let done = 0;
    files.onProgress = (url, loaded, total) => { done = Math.max(done, Math.min(0.95, loaded / Math.max(total, 8))); onProgress(done); };
    try {
      await prepare3d(await loadSpace3d(), nodeId);
    } finally {
      files.onProgress = before;
    }
  }
  // 切換沒有成功或中途改去別間：放掉先載好的 3D
  function dropPreloaded() { if (space3d && !in3d) space3d.drop(); }

  // 背景先抓好的那張；還沒抓完就回傳 null。只留檔案，要用時才解開，不占記憶體
  async function early(pano) {
    const p = preload.get(pano);
    if (p && !p.img && p.data) p.img = await showBlob(p.data).catch(() => null);
    return p && p.img || null;
  }
  function fetchEarly(url) {
    const quit = new AbortController(), p = { img: null, data: null, stop: () => quit.abort() };
    p.coming = download(url, { quiet: true, signal: quit.signal }).then(data => p.data = data);
    p.coming.catch(() => {});             // 抓不到：真的走進去時會再抓
    return p;
  }
  // 正在背景抓的就等它，不重抓
  function fetchPano(pano, size) {
    const again = () => fetchImage(panoUrl(tour, pano, size), { quiet: true }), p = preload.get(pano);
    return p?.coming && size === preferredSize() ? p.coming.then(showBlob).catch(again) : again();
  }

  // 先顯示得出來的版本（已預載的高解析度，或先用 2k），之後背景換成高解析度
  async function loadPano(node, myToken) {
    const size = preferredSize();
    const cached = await early(node.pano);
    if (cached) return cached;
    const first = size === '4k' ? '2k' : size;
    const img = await fetchPano(node.pano, first)
      .catch(e => { if (first === size) throw e; return fetchPano(node.pano, size); });
    if (first !== size) {
      fetchPano(node.pano, size).then(hi => {
        if (myToken === token) setSkyTexture(makeTexture(hi));
      }).catch(e => console.warn('[viewer]', e.message));
    }
    return img;
  }

  // 標記的位置與面向（A-Frame 屬性字串）
  function placeAt(item, dist) {
    if (!in3d) {
      const w = toWorldYaw(item.yaw);
      return { position: posAt(w, item.pitch, dist), rotation: faceCam(w, item.pitch) };
    }
    return { position: pointOf(item, dist).toArray().map(v => v.toFixed(3)).join(' ') };   // 面向由 updateSight 每幀更新
  }
  function placeLabel(ex) {
    const p = ex.pitch || 0;
    if (!in3d) {
      const w = toWorldYaw(ex.yaw);
      return { position: posAt(w, p - EXIT_LABEL_BELOW, EXIT_DIST), rotation: faceCam(w, p) };
    }
    return { position: labelPoint(ex).toArray().map(n => n.toFixed(3)).join(' ') };
  }
  function labelPoint(ex) {
    const v = pointOf(ex, EXIT_DIST);
    v.y -= EXIT_DIST * Math.tan(EXIT_LABEL_BELOW * D2R);
    return v;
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
      const target = tour.nodes[ex.to];
      const name = label(target ? target.label : ex.to,
        { ...placeLabel(ex), visible: alwaysLabels },
        EXIT_LABEL_HEIGHT);
      const marker = el('a-entity', {
        ...placeAt(ex, EXIT_DIST),
        class: 'hotspot', 'data-kind': 'exit', 'data-index': i, ...hoverScale(1.3),
      });
      marker.setAttribute('hotspot-marker', { icon: ex.kind === 'stairs' ? 'stairs' : 'door', radius: EXIT_RADIUS, selected: isSelected('exit', i) });
      marker.addEventListener('click', () => opts.onExit && opts.onExit(ex));
      if (!alwaysLabels) {
        marker.addEventListener('mouseenter', () => name.setAttribute('visible', true));
        marker.addEventListener('mouseleave', () => name.setAttribute('visible', false));
      }
      if (in3d && !ex.at) { marker.spot = () => pointOf(ex, EXIT_DIST); name.spot = () => labelPoint(ex); }
      hotspotsEl.append(marker, name);
    });

    (node.infos || []).forEach((info, i) => {
      const marker = el('a-entity', {
        ...placeAt(info, INFO_DIST),
        class: 'hotspot', 'data-kind': 'info', 'data-index': i, ...hoverScale(1.3),
      });
      marker.setAttribute('hotspot-marker', { icon: 'info', radius: INFO_RADIUS, selected: isSelected('info', i) });
      marker.addEventListener('click', () => opts.onInfo && opts.onInfo(info, i));
      if (in3d && !info.at) marker.spot = () => pointOf(info, INFO_DIST);
      hotspotsEl.appendChild(marker);
    });
    applyOpenInfos();
    world.appendChild(hotspotsEl);
    sightAt = 0;
  }

  // 載入 nodeId 的空間。反射圖是在顯示卡上算出來的，重設後 three.js 不會補回，畫面會偏灰：
  // 所以等顯示卡恢復才載；載入途中或看環景時重設過，就全部重做一次
  async function prepare3d(s, nodeId) {
    const gl = scene.renderer.getContext();
    for (let i = 0; i < 2; i++) {
      for (const end = performance.now() + RESTORE_MS; gl.isContextLost();) {
        if (performance.now() > end) throw new Error('顯示卡重設後沒有恢復');
        await new Promise(done => setTimeout(done, 50));
      }
      if (stale3d) { stale3d = false; s.dispose(); }
      await s.prepare(nodeId);
      if (!stale3d && !gl.isContextLost()) return;
    }
    throw new Error('載入途中顯示卡一直重設');
  }

  // 用 3D 顯示 nodeId。回傳 false：載不到，改用環景；null：載入途中又換房了
  // at：站在這裡，不站到站點的位置（重試時留在原地）
  async function build3d(nodeId, myToken, at) {
    try {
      const s = await loadSpace3d();
      await prepare3d(s, nodeId);
      if (myToken !== token) return null;
      yawOffset = -(tour.nodes[nodeId].panoYaw || 0);
      const fromPhoto = !in3d && currentId === nodeId;       // 剛才看的就是這一站的照片
      setMode(true);
      s.enter(nodeId, fromPhoto, at);
      return true;
    } catch (e) {
      if (myToken !== token) return null;
      console.warn('[viewer] 3D 空間載入失敗，改用環景：', e);
      opts.onFallback && opts.onFallback(tour.nodes[nodeId]);
      return false;
    }
  }

  async function build(nodeId, myToken, at) {
    const node = tour.nodes[nodeId];
    if (hotspotsEl) hotspotsEl.remove();
    hotspotsEl = null;
    openInfos = new Set();
    opts.onLoadStart && opts.onLoadStart(node);

    const shown = usable3d(nodeId) && await build3d(nodeId, myToken, at);
    if (shown === null) return;
    const img = shown ? null : await loadPano(node, myToken);      // 新的到手才拆舊的：抓不到就留在原地
    if (myToken !== token) return;
    world.innerHTML = '';
    if (skyTex) { skyTex.dispose(); skyTex = null; }
    skyEl = null;
    if (!shown) {
      setMode(false);
      if (space3d && !no3d && mode === 'pano') space3d.park(node.space);      // 照片和 3D 不要一起占記憶體；還在同一個空間才留著
      yawOffset = SKY_YAW_OFFSET;
      // a-sky 直接給 .webp URL 會被 A-Frame 當成 video，所以自己建 texture 掛上去
      skyEl = el('a-sky', {});
      world.appendChild(skyEl);
      setSkyTexture(makeTexture(img));
    }

    currentId = nodeId;
    buildHotspots();

    // 預載相鄰 node 的全景圖（換房無感）。用 3D 顯示的不需要；人在 3D 裡也先不載，網路留給這間的家具與隔壁
    const size = preferredSize(), next = new Map();
    for (const ex of (!shown && node.exits) || []) {
      const t = tour.nodes[ex.to];
      if (!t || next.has(t.pano) || usable3d(ex.to)) continue;
      next.set(t.pano, preload.get(t.pano) || fetchEarly(panoUrl(tour, t.pano, size)));
    }
    for (const [pano, p] of preload) if (!next.has(pano) && pano !== node.pano) p.stop();      // 不再相鄰的不要占網路
    preload = next;
    opts.onLoadEnd && opts.onLoadEnd(node);
  }

  // 螢幕座標 → { yaw, pitch }（image-space）與點到的熱區 { kind, index }
  function pick(clientX, clientY) {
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
  }

  // 換到 nodeId。zoom：穿門推進；first：不做過場（第一次顯示、編輯模式重新載入）
  // to：'pano' | '3d' 換成照片或 3D；keep：保持現在看的方向（不用 view）；level：到了以後把視線轉回水平
  async function show(nodeId, { view, zoom, first, to, keep, level, at } = {}) {
    const myToken = ++token;
    selection = null;
    setWalkable(false);
    if (!first) {
      const fwd = zoom ? tween(560, p => camera.setAttribute('camera', 'fov', FOV - 42 * ease(p))) : wait(360);
      fade.classList.add('on');
      await Promise.all([fwd, wait(340)]);
    }
    const before = mode;
    if (to) mode = to;
    const seen = keep && currentId ? rawView() : null, from = tour.nodes[currentId];
    try {
      await build(nodeId, myToken, at);
    } catch (e) {
      if (myToken === token && currentId) {        // 留在原地：畫面、標記、走動都恢復
        mode = before;
        camera.setAttribute('camera', 'fov', FOV);
        fade.classList.remove('on');
        buildHotspots();
        setWalkable(in3d);
      }
      throw e;
    }
    setView(seen ? { yaw: sameDirection(seen.yaw, from, tour.nodes[nodeId]), pitch: seen.pitch } : view);
    if (!first) {
      if (zoom) await tween(420, p => camera.setAttribute('camera', 'fov', 33 + (FOV - 33) * ease(p)));
      else camera.setAttribute('camera', 'fov', FOV);
      fade.classList.remove('on');
    }
    setWalkable(in3d);
    if (level && !in3d) turnBy(0, -rawView().pitch * D2R);
  }

  // 目前 node 換了全景圖（或 3D 退回環景）：重新載入，保持目前視角
  const reload = () => show(currentId, { view: getView(), first: true });

  // 3D 有東西沒下載到：全部放掉再載一次，人留在原地（抓過的檔案還在瀏覽器快取裡）。樓梯上沒有站點，回到最近的站點
  async function retry3d() {
    if (!in3d || no3d) return;
    const { space, eye } = space3d.here, at = space === tour.nodes[currentId].space ? eye : null, mine = token;
    setWalkable(false);
    fade.classList.add('on');
    await wait(340);
    if (mine !== token) return;
    space3d.leave();
    space3d.drop();
    try { await show(currentId, { view: getView(), first: true, at }); } finally { fade.classList.remove('on'); }
  }

  return {
    show,
    retry3d,

    // 顯示／隱藏所有標示（想單純看照片時）
    setHotspotsVisible(v) {
      hotspotsVisible = !!v;
      if (space3d) space3d.showMarks(hotspotsVisible);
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
      if (!openInfos.size && lastPointer === 'touch' && !in3d && addedPitch) turnBy(0, -addedPitch);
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

    // 3D：立刻停下來（打開全螢幕圖片時，放開按鍵的事件收不到）
    halt() { if (space3d) space3d.halt(); },
    // 3D：搖桿（x 向右、y 向前，各 -1～1）
    steer(x, y) { if (space3d) space3d.steer(x, y); },
    get in3d() { return in3d; },

    // ---- 以下給照片／3D 切換用（ui/view-switch.js） ----

    get mode() { return mode; },                 // 選的是 'pano' 還是 '3d'；選 3D 時沒有 3D 的地方仍是照片，見 in3d
    has3d,
    get lost3d() { return no3d; },               // 顯示卡重設過，這次瀏覽不能再用 3D
    get here() { return in3d ? space3d.here : null; },   // 3D：{ space, eye }
    get touch() { return lastPointer === 'touch'; },
    preloadView,
    dropPreloaded,

    // ---- 以下給編輯模式用 ----

    get canvas() { return scene.canvas; },
    getView,
    setView,

    // 資料改了之後重畫熱區；sel = { kind: 'exit'|'info', index } 會以高亮顯示
    refresh(sel) {
      selection = sel || null;
      buildHotspots();
    },

    reload,

    pick,
  };
}
