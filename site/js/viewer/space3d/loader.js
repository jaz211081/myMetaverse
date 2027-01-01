// 載入與釋放一個空間。順序：外殼＋碰撞＋共用材質＋反射圖＋預覽光影圖＋墊底模型（這時就能走）→ 背景補家具（貼圖沒到前先用平均色）與高品質光影圖。
//
// 灰模（tour.json 沒有 baked）只有 shell.glb、props.glb、col.glb，用模型自己的材質。
// 烘好的空間多了 space.json、光影圖、反射圖，材質照名稱套用全屋共用的 materials.json。格式見 docs/tour-schema.md。
import { download, downloadJSON, loadModule, missing } from '../../core/download.js';
import { farUrl, materialUrl, spaceUrl } from '../../core/tour.js';
import { createCollider, positionsOf } from './collision.js';
import { isDoor } from './doors.js';
import { createSpaceMaterials, fadePlain, lightPlain, MAX_PROBES, softCut } from './materials.js';
import { MIRROR_LAYER } from './reflection.js';
import { addTone } from './tonemap.js';

const VENDOR = new URL('../../../vendor/three-0.184.0/addons/', import.meta.url);
const IN_MIRROR = /^(door_|prop_(lamp|curtain|lace))/;       // 倒影裡要有的家具：門、燈、窗簾，加上半透明的（門簾、窗紗）。少了窗簾，後面的窗會亮得刺眼。外殼全部都有。
// 其他要進倒影的（例如固定打開、擋在亮窗前的門片）在 GLB 節點寫 extras.mirror = true

// 全屋共用資源的引用計數：最後一個使用者歸還時才釋放
export function createPool() {
  const items = new Map();
  return {
    get size() { return items.size; },
    has: key => items.has(key),
    acquire(key, create) {
      let it = items.get(key);
      if (!it) items.set(key, it = { value: create(), users: 0 });
      it.users++;
      return it.value;
    },
    release(key) {
      const it = items.get(key);
      if (!it || --it.users > 0) return;
      items.delete(key);
      Promise.resolve(it.value).then(v => v && v.dispose());
    },
  };
}

// 灰模的牆面常和隔壁正式模型貼在同一平面：往後讓一點，才不會搶著顯示變成亮線
function pushBack(root) {
  root.traverse(o => { if (o.isMesh) Object.assign(o.material, { polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 100 }); });
}

// 替身常常就貼在窗戶、門片後面 1 公釐，壓縮時又把 3 公分內的點併在一起，會有一小塊凸到前面。
// 所以判斷誰擋住誰時，一律當作比實際遠 BEHIND 公尺；畫面上的位置和形狀不變
const BEHIND = 0.04;
// 站在裡面、家具還沒到時，簡化版和真的外殼一起畫：簡化時牆面會歪幾公分，要讓得更多，才不會凸到真的牆前面
const INSIDE = 0.12;
const keepBehind = shader => pushBehind(shader, { value: BEHIND });
function pushBehind(shader, far) {
  const at = '#include <project_vertex>';
  if (!shader.vertexShader.includes(at)) throw new Error('three.js 的頂點著色器和預期不同，space3d/loader.js 的 keepBehind 要重新對照');
  shader.uniforms.behind = far;
  shader.vertexShader = 'uniform float behind;\n' + shader.vertexShader.replace(at, `${at}
	if ( behind > 0.0 && gl_Position.w > behind ) {
		vec4 farther = projectionMatrix * vec4( mvPosition.xyz + normalize( mvPosition.xyz ) * behind, 1.0 );
		gl_Position.z = farther.z / farther.w * gl_Position.w;
	}`);
  addTone(shader);
}

// 墊底模型：隔壁載好之前放在門洞外，免得看到一片空白。顏色一律是屋裡米色牆的暗處（螢幕上的顏色，不受色調轉換影響）：
// 跟著各間模型算會變成近黑，像破了一個大洞。
const FILL = 0x5a5145;
// 遠景和墊底模型使用不受燈光影響的材質。保留原色，避免倍率反覆相乘的誤差。
const WHITE = [1, 1, 1];

// tint：紅、綠、藍的色偏，沒變時是同一個陣列
function colorGain(meshes) {
  let gain = 1, tone = WHITE, colors;
  return (value, tint = WHITE) => {
    if (value === gain && tint === tone) return;
    gain = value;
    tone = tint;
    colors ||= meshes.map(o => o.material.color.clone());
    meshes.forEach((o, i) => o.material.color.copy(colors[i]).multiplyScalar(value).multiply({ r: tint[0], g: tint[1], b: tint[2] }));
  };
}

// 節點 backdrop_<空間 id> 是那一間的替身，那間載好就藏起來；其他名稱的要等所有隔壁都載好。回傳 [{ object, space }]
function dressBackdrop(THREE, root) {
  const out = [];
  root.traverse(o => {
    if (!o.isMesh) return;
    let top = o;
    while (top.parent !== root) top = top.parent;
    const old = o.material;
    o.material = new THREE.MeshBasicMaterial({ name: old.name, color: FILL, side: old.side, toneMapped: false });
    o.material.onBeforeCompile = keepBehind;
    old.dispose();
    o.layers.enable(MIRROR_LAYER);
    let part = out.find(x => x.object === top);
    if (!part) {
      const m = /^backdrop_(.+)$/.exec(top.userData.name || top.name);
      const meshes = [];
      part = { object: top, space: m ? m[1] : null, meshes, brightness: colorGain(meshes) };
      out.push(part);
    }
    part.meshes.push(o);
  });
  return out;
}

// 釋放 root 底下的 geometry、材質與貼圖；shared 裡的材質不歸這裡管
export function disposeTree(root, shared = new Set()) {
  root.traverse(o => {
    if (o.geometry) o.geometry.dispose();
    for (const m of [o.material].flat()) {
      if (!m || shared.has(m)) continue;
      for (const v of Object.values(m)) if (v && v.isTexture) { v.dispose(); if (v.image && v.image.close) v.image.close(); }
      m.dispose();
    }
  });
}

// doors：見 doors.js；phone：手機（不做平面反射）
export function createLoader({ THREE, renderer, tour, doors, phone }) {
  const pool = createPool();
  let decoders = null, ktx2 = null, pmrem = null, shared = null;

  // 檔案自己下載（停住會重抓，見 core/download.js），three.js 只負責解開。照樣登記給它的管理員：切換鈕的進度看那裡
  async function fetchFile(url) {
    const files = THREE.DefaultLoadingManager;
    files.itemStart(url);
    try { return await (await download(url)).arrayBuffer(); } finally { files.itemEnd(url); }
  }
  // 貼圖解碼程式也自己下載：抓好以後換成記憶體裡的網址交給 KTX2Loader。第一張貼圖要解開時才抓。
  // 抓不到就全部貼圖一起放棄，不要每一批各等半分鐘；按了重試（missing 清掉）才再抓
  function ownTranscoder(ktx2, files) {
    const start = ktx2.init.bind(ktx2), dir = new URL('libs/basis/', VENDOR).href;
    const names = ['basis_transcoder.js', 'basis_transcoder.wasm'];
    let ready = null;
    ktx2.setTranscoderPath(dir).init = () => ready ||= (async () => {
      if (names.some(n => missing.has(dir + n))) throw new Error('貼圖解碼程式沒有下載到');
      const blobs = await Promise.all(names.map(n => download(dir + n)));
      const urls = new Map(names.map((n, i) => [dir + n, URL.createObjectURL(blobs[i])]));
      files.setURLModifier(url => urls.get(url) || url);
      try { await start(); } finally { urls.forEach(u => URL.revokeObjectURL(u)); }
    })().catch(e => { ready = null; throw e; });
    return ktx2;
  }

  // 解碼器只有真的要讀 GLB 或 KTX2 時才下載
  function loaders() {
    return decoders ||= (async () => {
      const [{ GLTFLoader }, { KTX2Loader }, { MeshoptDecoder }] = await Promise.all([
        loadModule('three/addons/loaders/GLTFLoader.js'),
        loadModule('three/addons/loaders/KTX2Loader.js'),
        loadModule('three/addons/libs/meshopt_decoder.module.js'),
      ]);
      const files = new THREE.LoadingManager();
      ktx2 = ownTranscoder(new KTX2Loader(files), files).detectSupport(renderer);
      return { gltf: new GLTFLoader().setKTX2Loader(ktx2).setMeshoptDecoder(MeshoptDecoder), ktx2 };
    })().catch(e => { decoders = null; throw e; });
  }

  // 網站上都是 .ktx2；.png 只有在本機看還沒壓縮的素材時會用到
  async function loadTexture(url, srgb) {
    if (url.endsWith('.ktx2')) {
      const { ktx2 } = await loaders(), data = await fetchFile(url);
      return new Promise((done, fail) => ktx2.parse(data, done, fail));
    }
    const t = await new THREE.TextureLoader().loadAsync(url);
    t.flipY = false;
    if (srgb) t.colorSpace = THREE.SRGBColorSpace;
    return t;
  }

  const loadModel = async (gltf, url) => (await gltf.parseAsync(await fetchFile(url), THREE.LoaderUtils.extractUrlBase(url))).scene;

  // ---- 來源：{ scene(name) → Promise<Object3D>, meta, defs, texture(file, srgb), shared(file, srgb) }

  const materialDefs = () => shared ||= downloadJSON(materialUrl(tour, 'materials.json')).catch(e => { shared = null; throw e; });

  // 還沒載入的空間先看它的 space.json：多大、在哪裡。灰模與測試房間沒有，回傳 null
  const metas = new Map();
  function peek(id, def) {
    if (!def.baked) return Promise.resolve(null);
    if (!metas.has(id)) metas.set(id, downloadJSON(spaceUrl(tour, id, 'space.json')).catch(e => { metas.delete(id); throw e; }));
    return metas.get(id);
  }

  // 這個空間各階段還要下載多少 bytes（已經載好的共用貼圖不算）：first 能走進去、shape 家具形狀、detail 家具貼圖與照片投影（高品質光影圖走進去才抓，不算）
  function cost(meta, defs, def = {}) {
    const need = names => (names || []).reduce((sum, m) => {
      const d = defs[m] || {};
      return sum + (d.basecolor && !pool.has(d.basecolor) ? d.bytes || 0 : 0);
    }, 0);
    const { bytes, materials } = meta;
    return { first: bytes.first + need(materials.shell), shape: bytes.shape, detail: (def.photo && bytes.photo || 0) + need(materials.props.filter(m => !materials.shell.includes(m))) };
  }

  async function fromFiles(id, def) {
    const url = f => spaceUrl(tour, id, f), { gltf } = await loaders();
    const scene = name => loadModel(gltf, url(`${name}.glb`));
    if (!def.baked) return { scene, meta: null };
    const [meta, defs] = await Promise.all([peek(id, def), materialDefs()]);
    return {
      scene, meta, defs,
      texture: (f, srgb) => loadTexture(url(f), srgb),
      shared: (f, srgb) => loadTexture(materialUrl(tour, f), srgb),
    };
  }

  // 程式產生的測試房間：不需要任何素材檔，和真的空間走同一條路
  const generated = async name => (await import('./test-room.js')).testRoom({ THREE, name });

  // 等距圓柱圖 → three.js 的反射圖。圖的第一列是最下面（KTX2 不能翻轉，所以壓縮時就先翻好）
  async function loadProbe(src, file) {
    const t = await src.texture(file, true);
    t.mapping = THREE.EquirectangularReflectionMapping;
    pmrem ||= new THREE.PMREMGenerator(renderer);
    const target = pmrem.fromEquirectangular(t);
    t.dispose();
    return target;
  }
  // 別的空間也可能借用（材質 extras 的 probe），所以放在 pool：同一張只載一次。keys：用完要歸還的
  function loadProbes(id, src, keys) {
    return Promise.all((src.meta.probes || []).slice(0, MAX_PROBES).map(p => {
      const key = `${id}/${p.file}`;
      keys.push(key);
      return pool.acquire(key, () => loadProbe(src, p.file));
    }));
  }
  // 借別的空間的反射圖（大門朝外的那一面要映出騎樓）。借不到回傳 null，改用自己的
  async function borrowProbes(id, keys) {
    try {
      const def = tour.spaces[id], src = await (def.generator ? generated(def.generator) : fromFiles(id, def));
      const targets = await loadProbes(id, src, keys);
      return { textures: targets.map(t => t.texture), boxes: src.meta.probes.slice(0, MAX_PROBES), range: src.meta.range };
    } catch (e) { console.warn(`[space3d] 借不到 ${id} 的反射圖`, e); return null; }
  }

  // 光影圖：取樣第二組 UV。檔案清單由低畫質到高畫質
  async function loadLight(src, file) {
    const t = await src.texture(file, true);
    t.channel = 1;
    return t;
  }

  // together：外殼和家具形狀一起抓（隔壁用；第一間要先讓外殼載完才能走）。eye：隔壁用，外殼上看不出來的貼圖晚點抓
  async function load(id, def, together, eye) {
    const src = await (def.generator ? generated(def.generator) : fromFiles(id, def));
    const meta = src.meta || {}, group = new THREE.Group(), trash = [], probeKeys = [];
    let gone = false;
    const materials = src.meta && createSpaceMaterials({
      THREE, defs: src.defs, meta, mirror: !phone, eye, borrowProbes: from => borrowProbes(from, probeKeys),
      textures: {
        has: f => pool.has(f),
        // 少一張貼圖不影響走動：顯示素色並在主控台提醒
        acquire: (f, srgb) => pool.acquire(f, () => src.shared(f, srgb).then(t => {
          t.wrapS = t.wrapT = THREE.RepeatWrapping;
          t.anisotropy = Math.min(phone ? 4 : 8, renderer.capabilities.getMaxAnisotropy());
          return t;
        }).catch(e => { console.warn(`[space3d] 貼圖 ${f} 載入失敗`, e); return null; })),
        release: f => pool.release(f),
      },
    });
    const dispose = () => {
      if (gone) return;
      gone = true;
      doors.remove(id);
      disposeTree(group, materials ? materials.all : undefined);
      if (materials) materials.dispose();
      trash.forEach(t => t.dispose());
      probeKeys.splice(0).forEach(k => pool.release(k));
    };

    try {
      const props = together ? src.scene('props') : null;
      if (props) props.catch(() => {});                 // 沒有家具：由 shape() 處理
      const wants = [src.scene('shell'), src.scene('col'), materials ? loadProbes(id, src, probeKeys) : [], meta.lightmaps ? loadLight(src, meta.lightmaps.open[0]) : null,
        meta.backdrop ? src.scene('backdrop') : null];
      const [shell, col, probes, light, backdrop] = (await Promise.allSettled(wants)).map((r, i) => {
        if (r.status === 'fulfilled') return r.value;
        if (i < 2) return null;
        console.warn(`[space3d] ${id}：${['反射圖', '光影圖', '墊底模型'][i - 2]}載入失敗`, r.reason);
        return i === 2 ? [] : null;
      });
      if (shell) group.add(shell);
      if (backdrop) group.add(backdrop);
      if (light) materials.setLight(light);
      if (!shell || !col) { if (col) disposeTree(col); await wants[shell ? 1 : 0]; }     // 丟出原本的錯誤

      doors.addBlocks(id, col);
      const collider = createCollider(positionsOf(THREE, col, isDoor));
      trash.push(collider);
      disposeTree(col);

      let floor = null;
      if (materials) {
        materials.setProbes(probes.map(p => p.texture));
        await materials.dress(shell, false, eye);
        shell.traverse(o => {
          if (!o.isMesh) return;
          if (!meta.mirror || o.material.name !== meta.mirror) { o.layers.enable(MIRROR_LAYER); return; }
          floor ||= { box: new THREE.Box3(), uniforms: materials.uniforms };
          floor.box.expandByObject(o);
        });
      }

      const plainGain = !materials && (def.outsideLight > 1 || Object.values(tour.spaces).some(s => s.viewLight?.[id])) ? { light: { value: 1 }, tint: { value: WHITE } } : null;
      async function dressPlain(root) {
        await fadePlain(THREE, root, trash, () => gone);
        if (plainGain) lightPlain(root, plainGain);
      }
      if (!materials) { pushBack(shell); await dressPlain(shell); }

      // 剩下的在背景補上，失敗也不影響走動。什麼時候開始由呼叫端決定：
      //   shape()：家具的形狀，貼圖先用平均色；project()：照片投影；detail()：家具的貼圖；sharpen()：高品質光影圖
      let shaped = null, projected = null, detailed = null, lit = null;
      // 照片投影的面（photo.glb）：貼圖就是現場照片，已經含現場光線，所以不乘光影圖、不做色調轉換
      const photoMeshes = [], photoGain = colorGain(photoMeshes);
      let shade = [1, WHITE];
      async function addPhoto() {
        const photo = await src.scene('photo');
        if (gone) { disposeTree(photo); return; }
        photo.traverse(o => {
          if (!o.isMesh) return;
          const m = o.material;
          m.toneMapped = false;
          if (m.map) m.map.anisotropy = Math.min(phone ? 4 : 8, renderer.capabilities.getMaxAnisotropy());
          softCut(THREE, m);
          o.layers.enable(MIRROR_LAYER);
          photoMeshes.push(o);
        });
        photoGain(...shade);
        group.add(photo);
      }
      const shape = () => shaped ||= (async () => {
        if (gone && !props) return;
        const furniture = await (props || src.scene('props'));
        if (!gone) {
          if (materials) await materials.dress(furniture, true);
          else await dressPlain(furniture);
        }
        if (gone) { disposeTree(furniture, materials ? materials.all : undefined); return; }
        for (const o of furniture.children) {
          const whole = IN_MIRROR.test(o.name) || o.userData.mirror === true;
          o.traverse(c => { if (whole || c.material?.transparent) c.layers.enable(MIRROR_LAYER); });
        }
        group.add(furniture);
        doors.addLeaves(id, furniture);
      })().catch(e => console.warn(`[space3d] ${id}：沒有家具（props.glb），只顯示外殼`, e.message));
      const project = () => projected ||= shape().then(() => def.photo && !gone && addPhoto())
        .catch(e => console.warn(`[space3d] ${id}：照片投影的模型（photo.glb）載入失敗`, e.message));
      const detail = camera => detailed ||= shape().then(() => materials && !gone && materials.showDetail(camera));
      const better = async () => {
        if (gone || !light || meta.lightmaps.open.length < 2) return;
        const t = await loadLight(src, meta.lightmaps.open.at(-1));
        if (gone) t.dispose(); else materials.setLight(t);
      };
      const sharpen = () => lit ||= better().catch(e => console.warn(`[space3d] ${id}：高品質光影圖載入失敗`, e));

      let closed = null, ratio = 1;         // ratio：門現在開多少，關門的光影晚到時要照這個補上
      return {
        group, collider, shape, project, detail, sharpen, floor, dispose,
        approach: e => materials && materials.approach(e),
        glance: () => materials && materials.glance(),
        brightness(v, tint = WHITE, levels = null) {
          shade = [v, tint];
          if (photoMeshes.length) photoGain(v, tint);
          if (materials) materials.setBrightness(v, tint, levels);
          else if (plainGain) { plainGain.light.value = v; plainGain.tint.value = tint; }
        },
        backdrops: backdrop ? dressBackdrop(THREE, backdrop) : [],
        // 拉門的兩組光影。沒有就是 null
        lights: light && meta.door && meta.lightmaps.closed ? {
          door: meta.door,
          // 「關上」那組第一次用到才下載；載不到就維持打開那組
          prepare: () => closed ||= loadLight(src, meta.lightmaps.closed.at(-1)).then(t => {
            if (gone) { t.dispose(); return; }
            materials.setClosedLight(t);
            materials.setMix(1 - ratio);
          }).catch(e => { closed = null; console.warn(`[space3d] ${id}：關門的光影圖載入失敗`, e); }),
          mix: r => { ratio = r; materials.setMix(1 - r); },
          get ready() { return materials.hasClosedLight; },
        } : null,
      };
    } catch (e) {
      dispose();
      throw e;
    }
  }

  // 窗外遠景（全屋共用）：不受光，亮度 = 貼圖 × 頂點顏色 × 節點 extras 的 color_scale。回傳 { group, dispose }
  async function loadFar(id) {
    const [{ gltf }, defs] = await Promise.all([loaders(), materialDefs()]);
    const group = await loadModel(gltf, farUrl(tour, id)), files = [], meshes = [], behind = { value: 0 };
    group.name = `far:${id}`;
    group.traverse(o => { if (o.isMesh) meshes.push(o); });
    await Promise.all(meshes.map(async o => {
      const old = o.material, file = (defs[old.name] || {}).basecolor;
      let map = null, scale = 1;
      for (let p = o; p && scale === 1; p = p.parent) scale = p.userData.color_scale || 1;
      if (file) {
        files.push(file);
        map = await pool.acquire(file, () => loadTexture(materialUrl(tour, file), true).catch(e => { console.warn(`[space3d] 貼圖 ${file} 載入失敗`, e); return null; }));
      } else console.warn(`[space3d] ${id}：materials.json 沒有 ${old.name} 的貼圖`);
      o.material = new THREE.MeshBasicMaterial({ name: old.name, map, color: old.color, vertexColors: !!o.geometry.attributes.color, side: old.side, alphaTest: old.alphaTest });      // alphaTest：樹葉這種照貼圖透明度去背的
      o.material.color.multiplyScalar(scale);
      o.material.onBeforeCompile = shader => pushBehind(shader, behind);
      o.layers.enable(MIRROR_LAYER);
      old.dispose();
    }));
    group.updateMatrixWorld(true);
    return {
      group,
      brightness: colorGain(meshes),
      giveWay(on) { behind.value = on ? INSIDE : 0; },      // 和真的外殼一起畫：讓真的在前面
      dispose() {
        for (const o of meshes) { o.geometry.dispose(); o.material.dispose(); }      // 貼圖兩包共用，由 pool 釋放
        files.forEach(f => pool.release(f));
      },
    };
  }

  return {
    pool, loadFar, cost,
    // 隔壁的大小與範圍，加上共用材質的設定。沒有這些資料就回傳 null
    async hint(id) {
      const def = tour.spaces[id], meta = await peek(id, def);
      return meta && meta.bounds && meta.bytes && meta.materials ? { meta, defs: await materialDefs() } : null;
    },
    load: async (id, def, together, eye) => {
      const space = await load(id, def, together, eye);
      space.group.name = `space:${id}`;
      space.group.updateMatrixWorld(true);
      return space;
    },
    dispose() {
      if (ktx2) ktx2.dispose();
      if (pmrem) pmrem.dispose();
      decoders = ktx2 = pmrem = null;
    },
  };
}
