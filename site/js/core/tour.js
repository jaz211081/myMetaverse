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

async function fetchJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`讀取 ${url} 失敗：HTTP ${r.status}`);
  return r.json();
}
