// 導覽資料驗證：規則見 docs/tour-schema.md「驗證規則」。
// 這是唯一一份驗證邏輯：瀏覽器載入時與 tests/ 都用這個模組，不要在別處另寫一份。

import { IMAGE_ID_RE, PANO_SIZES, imageUrl, panoUrl } from './tour.js';

export const SCHEMA_VERSION = 1;
const EXIT_KINDS = ['door', 'stairs'];
const INFO_TYPES = ['text'];
const INTERACTIONS = ['info', 'goto', 'link', 'animation'];

const isNum = v => typeof v === 'number' && Number.isFinite(v);
const isStr = v => typeof v === 'string' && v.length > 0;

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

  for (const [id, n] of Object.entries(nodes)) {
    const at = `nodes.${id}`;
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

// 檢查資料引用的檔案是否存在（會發 HEAD 請求）。回傳錯誤訊息陣列。
export async function checkAssets(t, fetchFn = fetch) {
  const urls = new Map();
  for (const [id, n] of Object.entries(t.nodes || {})) {
    for (const size of PANO_SIZES) urls.set(panoUrl(t, n.pano, size), `nodes.${id}.pano`);
    (n.infos || []).forEach((info, i) => { if (info.image) urls.set(imageUrl(t, info.image), `nodes.${id}.infos[${i}].image`); });
    for (const o of n.objects || []) urls.set(o.model, `nodes.${id}.objects.${o.id}.model`);
  }
  const missing = [];
  await Promise.all([...urls].map(async ([url, where]) => {
    const r = await fetchFn(url, { method: 'HEAD' }).catch(() => null);
    if (!r || !r.ok) missing.push(`${where}：找不到檔案 ${url}`);
  }));
  return missing.sort();
}
