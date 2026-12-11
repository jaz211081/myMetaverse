// 網址 ↔ 目前位置：?tour=<tour-id>&node=<node-id>

export function readLocation() {
  const q = new URLSearchParams(location.search);
  return {
    tour: q.get('tour'),
    node: q.get('node') || q.get('room'), // ?room= 是遷移前的舊網址，保留相容
  };
}

// mode：'push'（可按上一頁返回）| 'replace'
export function writeLocation(tourId, nodeId, mode) {
  const u = new URL(location.href);
  u.searchParams.set('tour', tourId);
  u.searchParams.set('node', nodeId);
  u.searchParams.delete('room');
  if (mode === 'push') history.pushState(null, '', u);
  else history.replaceState(null, '', u);
}

// 使用者按上一頁／下一頁
export function onHistory(fn) {
  window.addEventListener('popstate', () => fn(readLocation()));
}
