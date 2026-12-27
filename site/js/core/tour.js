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
  tour: ['schemaVersion', 'id', 'title', 'start', 'floors', 'aiNotes', 'nodes'],
  node: ['label', 'floor', 'room', 'pano', 'initialView', 'exits', 'infos', 'objects'],
  exit: ['to', 'kind', 'yaw', 'pitch', 'arriveView'],
  info: ['type', 'yaw', 'pitch', 'text', 'image'],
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
