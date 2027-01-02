// 導覽資料驗證：規則見 docs/tour-schema.md「驗證規則」。
// 這是唯一一份驗證邏輯：瀏覽器載入時與 tests/ 都用這個模組，不要在別處另寫一份。

import { IMAGE_ID_RE, PANO_SIZES, farUrl, imageUrl, materialUrl, panoUrl, spaceUrl } from './tour.js';

export const SCHEMA_VERSION = 1;
const EXIT_KINDS = ['door', 'stairs'];
const INFO_TYPES = ['text'];
const INTERACTIONS = ['info', 'goto', 'link', 'animation'];

const isNum = v => typeof v === 'number' && Number.isFinite(v);
const isStr = v => typeof v === 'string' && v.length > 0;
const isPoint = v => Array.isArray(v) && v.length === 3 && v.every(isNum);
const SPACE_STATUS = ['ready', 'draft'];

// 回傳 { errors: string[], warnings: string[] }
export function validateTour(t) {
  const errors = [], warnings = [];
  const err = m => errors.push(m), warn = m => warnings.push(m);

  if (t.schemaVersion !== SCHEMA_VERSION) err(`schemaVersion 是 ${t.schemaVersion}，本程式只支援 ${SCHEMA_VERSION}`);
  for (const k of ['id', 'title', 'start']) if (!isStr(t[k])) err(`缺少 ${k}`);
  if (!Array.isArray(t.floors) || !t.floors.length) err('缺少 floors');
  if (!t.nodes || typeof t.nodes !== 'object') { err('缺少 nodes'); return { errors, warnings }; }

  const floorIds = new Set();
  (t.floors || []).forEach((f, i) => {
    if (!isStr(f.id) || !isStr(f.label)) err(`floors[${i}] 缺少 id 或 label`);
    if (floorIds.has(f.id)) err(`floors 的 id「${f.id}」重複`);
    floorIds.add(f.id);
  });

  const nodes = t.nodes;
  if (t.start && !nodes[t.start]) err(`start「${t.start}」不存在`);

  const checkDir = (where, o) => {
    if (!isNum(o.yaw) || o.yaw <= -180 || o.yaw > 180) err(`${where}：yaw 必須在 (-180, 180]，目前是 ${o.yaw}`);
    if (o.pitch !== undefined && (!isNum(o.pitch) || o.pitch < -90 || o.pitch > 90)) err(`${where}：pitch 必須在 [-90, 90]，目前是 ${o.pitch}`);
  };

  // 3D 空間（選用）
  const spaces = t.spaces || {};
  for (const [id, s] of Object.entries(spaces)) {
    const at = `spaces.${id}`;
    if (!IMAGE_ID_RE.test(id)) err(`${at}：id 只能用小寫英數、_、-`);
    if (!floorIds.has(s.floor)) err(`${at}：floor「${s.floor}」不在 floors 裡`);
    if (!SPACE_STATUS.includes(s.status)) err(`${at}：status 必須是 ready 或 draft，目前是 ${s.status}`);
    if (s.generator !== undefined && s.status === 'ready') err(`${at}：generator 是測試用的假房間，不能設成 ready`);
    if (s.baked !== undefined && typeof s.baked !== 'boolean') err(`${at}：baked 必須是 true 或 false`);
    if (s.baked && s.generator !== undefined) err(`${at}：generator 與 baked 不能一起用`);
    for (const nb of s.neighbors || []) {
      if (!spaces[nb]) err(`${at}.neighbors：「${nb}」不存在`);
      else if (!(spaces[nb].neighbors || []).includes(id)) err(`${at}.neighbors：「${nb}」沒有把 ${id} 列為相鄰`);
    }
    for (const v of s.sees || []) if (v === id || !spaces[v] || ![id, ...(s.neighbors || [])].some(n => ((spaces[n] || {}).neighbors || []).includes(v))) err(`${at}.sees：「${v}」要是隔壁，或隔壁的隔壁`);
    if (s.far !== undefined && !(Array.isArray(s.far) && s.far.every(f => isStr(f) && /^far-[a-z0-9-]+$/.test(f)))) err(`${at}.far：要是遠景包名稱的清單，名稱是 far- 開頭`);
    if (s.simple !== undefined && !(Array.isArray(s.simple) && s.simple.every(v => v !== id && spaces[v]))) err(`${at}.simple：要是別的空間 id 的清單`);
    if (s.simpleNear !== undefined && !(s.simpleNear && typeof s.simpleNear === 'object' && !Array.isArray(s.simpleNear))) err(`${at}.simpleNear：要是 { 空間 id: [x, y, z] }`);
    else for (const [v, p] of Object.entries(s.simpleNear || {})) if (![s.simple].flat().includes(v) || !Array.isArray(p) || p.length !== 3 || !p.every(isNum)) err(`${at}.simpleNear：「${v}」要列在 simple，值是地面上的 [x, y, z]`);
    for (const [nb, h] of Object.entries(s.hides || {}).flatMap(([nb, v]) => [v].flat().map(h => [nb, h]))) {
      const a = h && h.area;
      if (!spaces[nb] || ![id, ...(s.neighbors || [])].some(n => ((spaces[n] || {}).neighbors || []).includes(nb))) err(`${at}.hides：「${nb}」要是隔壁，或隔壁的隔壁`);
      if (!h || !Array.isArray(h.parts) || !h.parts.length || !h.parts.every(isStr)) err(`${at}.hides.${nb}：parts 要是物件名稱的清單`);
      if (!Array.isArray(a) || a.length !== 4 || !a.every(isNum) || a[0] >= a[2] || a[1] >= a[3]) err(`${at}.hides.${nb}：area 要是 [x 最小, z 最小, x 最大, z 最大]`);
    }
    for (const [name, d] of Object.entries(s.autoDoors || {})) {
      const where = `${at}.autoDoors.${name}`;
      if (!/^door_/.test(name)) err(`${where}：名稱要是 door_ 開頭的門`);
      if (!d || !Array.isArray(d.at) || d.at.length !== 3 || !d.at.every(isNum)) err(`${where}：at 要是門口地面的 [x, y, z]`);
      if (!d || !(isNum(d.near) && d.near >= 0.6 && d.near <= 3)) err(`${where}：near 要在 0.6～3 公尺`);
      for (const k of ['openFrom', 'behind']) if (d && d[k] !== undefined && !(Array.isArray(d[k]) && d[k].every(v => v !== id && spaces[v]))) err(`${where}：${k} 要是別的空間 id 的清單`);
    }
    if (s.curtains !== undefined && !Array.isArray(s.curtains)) err(`${at}.curtains：要是清單`);
    else for (const [i, c] of (s.curtains || []).entries()) {
      const where = `${at}.curtains[${i}]`, xyz = v => Array.isArray(v) && v.length === 3 && v.every(isNum);
      if (!c || !Array.isArray(c.parts) || !c.parts.length || !c.parts.every(isStr)) err(`${where}：parts 要是物件名稱的清單`);
      if (!c || !xyz(c.at)) err(`${where}：at 要是門洞地面的 [x, y, z]`);
      if (!c || !xyz(c.min) || !xyz(c.max) || c.min.some((v, k) => v >= c.max[k])) err(`${where}：min、max 要是 [x, y, z]，而且 min 每一項都比 max 小`);
    }
    if (s.photo !== undefined && typeof s.photo !== 'boolean') err(`${at}：photo 必須是 true 或 false`);
    if (s.fixed !== undefined && typeof s.fixed !== 'boolean') err(`${at}：fixed 必須是 true 或 false`);
    if (s.bodyRadius !== undefined && !(isNum(s.bodyRadius) && s.bodyRadius >= 0.13 && s.bodyRadius <= 0.22)) err(`${at}：bodyRadius 要在 0.13～0.22 公尺`);
    if (s.slim !== undefined) {
      const { area: a, radius: r } = s.slim || {};
      if (!Array.isArray(a) || a.length !== 4 || !a.every(isNum) || a[0] >= a[2] || a[1] >= a[3]) err(`${at}.slim：area 要是 [x 最小, z 最小, x 最大, z 最大]`);
      if (!(isNum(r) && r >= 0.13 && r <= 0.22)) err(`${at}.slim：radius 要在 0.13～0.22 公尺`);
    }
    if (s.outsideLight !== undefined && !(isNum(s.outsideLight) && s.outsideLight > 0)) err(`${at}：outsideLight 要大於 0`);
    if (s.viewLight !== undefined) {
      if (!s.viewLight || typeof s.viewLight !== 'object' || Array.isArray(s.viewLight)) err(`${at}：viewLight 要是空間代號對應亮度倍率的物件`);
      else for (const [target, gain] of Object.entries(s.viewLight)) {
        if (!Object.hasOwn(spaces, target) || target === id) err(`${at}.viewLight：${target} 要是其他空間`);
        const list = Array.isArray(gain) ? gain : [gain];
        if ((Array.isArray(gain) && list.length !== 3) || !list.every(v => isNum(v) && v > 0)) err(`${at}.viewLight.${target}：倍率要大於 0，或是紅、綠、藍三個大於 0 的數`);
      }
    }
    if (s.viewFade !== undefined && !(isNum(s.viewFade) && s.viewFade >= 0.45 && s.viewFade <= 3)) err(`${at}：viewFade 要是 0.45～3 秒`);
    if (s.skyFrom !== undefined && (!isStr(s.skyFrom) || !Object.hasOwn(s.viewLight || {}, s.skyFrom) || Array.isArray(s.viewLight[s.skyFrom]))) err(`${at}：skyFrom 要指定 viewLight 裡的空間，而且倍率是一個數`);
    // 有列隔壁就算有用到：樓梯這種空間本來就沒有站點
    if (!(s.neighbors || []).length && !Object.values(nodes).some(n => n.space === id)) warn(`${at}：沒有任何 node 使用`);
  }

  const checkAt = (where, o) => { if (o.at !== undefined && !isPoint(o.at)) err(`${where}：at 必須是 3 個數字 [x, y, z]`); };

  for (const [id, n] of Object.entries(nodes)) {
    const at = `nodes.${id}`;
    if (n.space !== undefined && !spaces[n.space]) err(`${at}：space「${n.space}」不在 spaces 裡`);
    if ((n.space === undefined) !== (n.eye === undefined)) err(`${at}：space 與 eye 要一起出現`);
    if (n.eye !== undefined && !isPoint(n.eye)) err(`${at}：eye 必須是 3 個數字 [x, y, z]`);
    if (n.panoYaw !== undefined && !isNum(n.panoYaw)) err(`${at}：panoYaw 必須是數字`);
    if (n.photoEye !== undefined && (!isPoint(n.photoEye) || !isPoint(n.eye) || Math.hypot(...n.photoEye.map((v, i) => v - n.eye[i])) > 2)) err(`${at}：photoEye 必須是 [x, y, z]，離 eye 2 公尺以內`);
    if (n.photoUp !== undefined && (!isPoint(n.photoUp) || !n.photoEye || Math.abs(Math.hypot(...n.photoUp) - 1) > 0.01 || n.photoUp[2] < 0.98)) err(`${at}：photoUp 必須是長度 1、偏離正上方 11 度以內的 [右, 前, 上]，並和 photoEye 一起出現`);
    if (!isStr(n.label)) err(`${at}：缺少 label`);
    if (!floorIds.has(n.floor)) err(`${at}：floor「${n.floor}」不在 floors 裡`);
    if (!isStr(n.pano)) err(`${at}：缺少 pano`);
    if (n.initialView) checkDir(`${at}.initialView`, n.initialView);

    const targets = new Set();
    (n.exits || []).forEach((e, i) => {
      const w = `${at}.exits[${i}]`;
      if (!nodes[e.to]) err(`${w}：目標「${e.to}」不存在`);
      if (e.kind !== undefined && !EXIT_KINDS.includes(e.kind)) err(`${w}：kind「${e.kind}」不認得`);
      checkDir(w, e);
      checkAt(w, e);
      if (e.arriveView) checkDir(`${w}.arriveView`, e.arriveView);
      if (targets.has(e.to)) warn(`${w}：同一個 node 有兩個通往「${e.to}」的出口`);
      targets.add(e.to);
    });

    (n.infos || []).forEach((info, i) => {
      const w = `${at}.infos[${i}]`;
      if (!INFO_TYPES.includes(info.type)) err(`${w}：type「${info.type}」不認得`);
      if (info.type === 'text' && !isStr(info.text) && info.image === undefined) err(`${w}：缺少 text（或 image）`);
      if (info.image !== undefined && !(isStr(info.image) && IMAGE_ID_RE.test(info.image))) err(`${w}：image 必須是圖片 id（小寫英數、_、-），不能是路徑`);
      checkDir(w, info);
      checkAt(w, info);
    });

    const objIds = new Set();
    (n.objects || []).forEach((o, i) => {
      const w = `${at}.objects[${i}]`;
      if (!isStr(o.id)) err(`${w}：缺少 id`);
      else if (objIds.has(o.id)) err(`${w}：id「${o.id}」重複`);
      objIds.add(o.id);
      if (!isStr(o.model) || !o.model.endsWith('.glb')) err(`${w}：model 必須是 .glb 路徑`);
      checkDir(w, o);
      const it = o.interaction;
      if (it && !INTERACTIONS.includes(it.type)) err(`${w}：interaction.type「${it.type}」不認得`);
      if (it && it.type === 'goto' && !nodes[it.to]) err(`${w}：interaction.to「${it.to}」不存在`);
    });
  }

  // 警告：走不到的 node、單向出口
  const linksOf = n => [
    ...(n.exits || []).map(e => e.to),
    ...(n.objects || []).filter(o => o.interaction && o.interaction.type === 'goto').map(o => o.interaction.to),
  ];
  if (nodes[t.start]) {
    const seen = new Set([t.start]), queue = [t.start];
    while (queue.length) for (const to of linksOf(nodes[queue.shift()])) if (nodes[to] && !seen.has(to)) { seen.add(to); queue.push(to); }
    for (const id of Object.keys(nodes)) if (!seen.has(id)) warn(`nodes.${id}：從 start 走不到`);
  }
  for (const [id, n] of Object.entries(nodes)) {
    for (const e of n.exits || []) {
      const back = nodes[e.to];
      if (back && !(back.exits || []).some(x => x.to === id)) warn(`nodes.${id} → ${e.to} 是單向出口（${e.to} 沒有回到 ${id} 的出口）`);
    }
  }
  return { errors, warnings };
}

const spaceFiles = m => [...(m.backdrop ? [m.backdrop] : []), ...Object.values(m.lightmaps || {}).flat(), ...(m.probes || []).map(p => p.file)];

// space.json 的內容（格式見 docs/tour-schema.md）。回傳錯誤訊息陣列
export function checkSpaceMeta(m, defs = {}) {
  const errors = [], list = v => Array.isArray(v) && v.length > 0 && v.every(isStr);
  if (m.range !== undefined && !(isNum(m.range) && m.range > 0)) errors.push('range 必須是大於 0 的數字');
  if (m.lightmaps && !list(m.lightmaps.open)) errors.push('lightmaps.open 必須是檔名清單');
  if (m.lightmaps && m.lightmaps.closed !== undefined && !list(m.lightmaps.closed)) errors.push('lightmaps.closed 必須是檔名清單');
  if (!!(m.lightmaps && m.lightmaps.closed) !== !!m.door) errors.push('lightmaps.closed 與 door 要一起出現');
  if (m.door !== undefined && !/^[a-z0-9_-]+\/door_[a-z0-9_]+$/.test(m.door)) errors.push('door 的格式是「空間 id/door_名稱」');
  if (m.backdrop !== undefined && m.backdrop !== 'backdrop.glb') errors.push('backdrop 只能是 backdrop.glb');
  if ((m.probes || []).length > 2) errors.push('probes 最多 2 張');
  (m.probes || []).forEach((p, i) => {
    if (!isStr(p.file) || ![p.center, p.min, p.max].every(isPoint)) errors.push(`probes[${i}] 要有 file、center、min、max`);
    else if (!p.center.every((v, k) => p.min[k] < v && v < p.max[k])) errors.push(`probes[${i}] 的 center 不在 min～max 裡面`);
  });
  if (m.lights !== undefined && !(Array.isArray(m.lights) && m.lights.length <= 4 && m.lights.every(isPoint))) errors.push('lights 是最多 4 個座標');
  if (m.bounds !== undefined && !(isPoint(m.bounds.min) && isPoint(m.bounds.max))) errors.push('bounds 要有 min、max 兩個座標');
  if (m.bytes !== undefined && !['first', 'shape', 'detail'].every(k => isNum(m.bytes[k]) && m.bytes[k] >= 0)) errors.push('bytes 要有 first、shape、detail');
  if (m.materials !== undefined && !['shell', 'props'].every(k => Array.isArray(m.materials[k]) && m.materials[k].every(isStr))) errors.push('materials 要有 shell、props 兩個材質名稱清單');
  if (m.mirror !== undefined && !defs[m.mirror]) errors.push(`mirror「${m.mirror}」不在 materials.json 裡`);
  return errors;
}

// 檢查資料引用的檔案是否存在（會發 HEAD 請求）。回傳錯誤訊息陣列。
export async function checkAssets(t, fetchFn = fetch) {
  const urls = new Map();
  for (const [id, n] of Object.entries(t.nodes || {})) {
    for (const size of PANO_SIZES) urls.set(panoUrl(t, n.pano, size), `nodes.${id}.pano`);
    (n.infos || []).forEach((info, i) => { if (info.image) urls.set(imageUrl(t, info.image), `nodes.${id}.infos[${i}].image`); });
    for (const o of n.objects || []) urls.set(o.model, `nodes.${id}.objects.${o.id}.model`);
  }
  for (const [id, s] of Object.entries(t.spaces || {})) {
    if (!s.generator) for (const f of ['shell', 'col']) urls.set(spaceUrl(t, id, `${f}.glb`), `spaces.${id}`);
    for (const f of s.far || []) urls.set(farUrl(t, f), `spaces.${id}.far`);
    if (Array.isArray(s.simple)) for (const v of s.simple) urls.set(farUrl(t, `far-${v}`), `spaces.${id}.simple`);
  }
  const missing = [];
  // 烘好的空間：space.json 與 materials.json 列出的檔案也要在
  const json = async (url, where) => {
    const r = await fetchFn(url).catch(() => null);
    if (!r || !r.ok) { missing.push(`${where}：找不到檔案 ${url}`); return null; }
    try { return await r.json(); } catch { missing.push(`${where}：${url} 不是正確的 JSON`); return null; }
  };
  const baked = Object.entries(t.spaces || {}).filter(([, s]) => s.baked && !s.generator).map(([id]) => id);
  if (baked.length) {
    const defs = await json(materialUrl(t, 'materials.json'), 'materials');
    for (const [name, d] of Object.entries(defs || {})) {
      for (const f of [d.basecolor, d.small, d.normal, d.arm]) if (f) urls.set(materialUrl(t, f), `materials.${name}`);
    }
    await Promise.all(baked.map(async id => {
      const meta = await json(spaceUrl(t, id, 'space.json'), `spaces.${id}`);
      for (const f of meta ? spaceFiles(meta) : []) urls.set(spaceUrl(t, id, f), `spaces.${id}`);
      for (const m of meta ? checkSpaceMeta(meta, defs || {}) : []) missing.push(`spaces.${id}/space.json：${m}`);
    }));
  }
  await Promise.all([...urls].map(async ([url, where]) => {
    const r = await fetchFn(url, { method: 'HEAD' }).catch(() => null);
    if (!r || !r.ok) missing.push(`${where}：找不到檔案 ${url}`);
  }));
  return missing.sort();
}
