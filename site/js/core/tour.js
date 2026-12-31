// 讀取導覽資料（格式見 docs/tour-schema.md）

export const PANO_SIZES = ['2k', '4k'];

export async function loadTourIndex() {
  return fetchJSON('tours/index.json');
}

export async function loadTour(tourId) {
  const tour = await fetchJSON(`tours/${encodeURIComponent(tourId)}/tour.json`);
  if (tour.id !== tourId) console.error(`[tour] tour.json 的 id「${tour.id}」與資料夾「${tourId}」不同`);
  return tour;
}

export function panoUrl(tour, panoId, size) {
  return `tours/${encodeURIComponent(tour.id)}/pano/${encodeURIComponent(panoId)}@${size}.webp`;
}

// 資訊點圖片 id：檔名不含副檔名，只允許這些字元（所以不可能跳出 images/ 資料夾）
export const IMAGE_ID_RE = /^[a-z0-9][a-z0-9_-]*$/;

export function imageUrl(tour, imageId) {
  return `tours/${encodeURIComponent(tour.id)}/images/${encodeURIComponent(imageId)}.webp`;
}

// 3D 空間的檔案（格式見 docs/tour-schema.md「3D 空間」）
export function spaceUrl(tour, spaceId, file) {
  return `tours/${encodeURIComponent(tour.id)}/spaces/${encodeURIComponent(spaceId)}/${file}`;
}

// 窗外遠景共用包（spaces.<id>.far）
export function farUrl(tour, farId) {
  return `tours/${encodeURIComponent(tour.id)}/far/${encodeURIComponent(farId)}.glb`;
}

// 全屋共用的 3D 材質：materials.json 與它列出的貼圖
export function materialUrl(tour, file) {
  return `tours/${encodeURIComponent(tour.id)}/materials/${file}`;
}

export function floorLabel(tour, floorId) {
  const f = tour.floors.find(x => x.id === floorId);
  return f ? f.label : floorId;
}

// 依 tour.floors 的順序把 node 分組：[{ floor, nodes: [[id, node], …] }]
export function nodesByFloor(tour) {
  return tour.floors
    .map(floor => ({ floor, nodes: Object.entries(tour.nodes).filter(([, n]) => n.floor === floor.id) }))
    .filter(g => g.nodes.length);
}

// 輸出成 tour.json 文字：欄位順序固定、省略空陣列，讓編輯後的 git diff 乾淨。
// 不認得的欄位原樣保留在最後。
const KEY_ORDER = {
  tour: ['schemaVersion', 'id', 'title', 'start', 'floors', 'aiNotes', 'spaces', 'nodes'],
  space: ['floor', 'status', 'baked', 'photo', 'generator', 'neighbors', 'sees', 'simple', 'far', 'hides', 'autoDoors', 'fixed', 'bodyRadius', 'outsideLight', 'viewLight', 'skyFrom', 'viewFade'],
  node: ['label', 'floor', 'room', 'pano', 'space', 'eye', 'panoYaw', 'photoEye', 'photoUp', 'initialView', 'exits', 'infos', 'objects'],
  exit: ['to', 'kind', 'yaw', 'pitch', 'at', 'arriveView'],
  info: ['type', 'yaw', 'pitch', 'at', 'text', 'image'],
  view: ['yaw', 'pitch'],
};
function ordered(o, keys) {
  const r = {};
  const keep = k => o[k] !== undefined && !(Array.isArray(o[k]) && o[k].length === 0);
  for (const k of keys) if (keep(k)) r[k] = o[k];
  for (const k of Object.keys(o)) if (!keys.includes(k) && keep(k)) r[k] = o[k];
  return r;
}
export function serializeTour(t) {
  const out = ordered(t, KEY_ORDER.tour);
  if (out.spaces) out.spaces = Object.fromEntries(Object.entries(out.spaces).map(([id, s]) => [id, ordered(s, KEY_ORDER.space)]));
  out.nodes = {};
  for (const [id, n] of Object.entries(t.nodes)) {
    const node = ordered(n, KEY_ORDER.node);
    if (node.initialView) node.initialView = ordered(node.initialView, KEY_ORDER.view);
    if (node.exits) node.exits = node.exits.map(e => {
      const x = ordered(e, KEY_ORDER.exit);
      if (x.arriveView) x.arriveView = ordered(x.arriveView, KEY_ORDER.view);
      return x;
    });
    if (node.infos) node.infos = node.infos.map(i => ordered(i, KEY_ORDER.info));
    out.nodes[id] = node;
  }
  return JSON.stringify(out, null, 2) + '\n';
}

async function fetchJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`讀取 ${url} 失敗：HTTP ${r.status}`);
  return r.json();
}
