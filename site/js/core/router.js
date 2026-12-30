// 網址 ↔ 目前位置：?tour=<tour-id>&node=<node-id>&view=pano|3d&quality=high|low（後兩個可省略；draft=1 見 writeLocation；都見 docs/tour-schema.md「3D 空間」）

export function readLocation() {
  const q = new URLSearchParams(location.search);
  return {
    tour: q.get('tour'),
    node: q.get('node') || q.get('room'), // ?room= 是遷移前的舊網址，保留相容
    view: q.get('view'),
    quality: q.get('quality'),
    load: q.get('load'),
    draft: q.get('draft') === '1',
  };
}

// mode：'push'（可按上一頁返回）| 'replace'
// view：切換照片／3D 時才給 { mode: 'pano'|'3d', drafts, replace }；其他時候網址的 view 不變。
//   drafts：從 ?view=3d 進來、草稿空間也看得到的人，切到照片後用 draft=1 記住，重新整理才切得回來
// 在同一間來回切只多一筆紀錄：按一次上一頁就回到切換前，不用一路按回去
export function writeLocation(tourId, nodeId, mode, view) {
  const u = new URL(location.href);
  u.searchParams.set('tour', tourId);
  u.searchParams.set('node', nodeId);
  u.searchParams.delete('room');
  if (view) {
    if (view.mode === '3d') u.searchParams.set('view', '3d');
    else u.searchParams.delete('view');              // 沒寫就是照片
    if (view.mode === 'pano' && view.drafts) u.searchParams.set('draft', '1');
    else u.searchParams.delete('draft');
    if (history.state && history.state.switched) history.replaceState(history.state, '', u);
    else history.pushState({ switched: true }, '', u);
    return;
  }
  if (mode === 'push') history.pushState(null, '', u);
  else history.replaceState(history.state, '', u);
}

// 使用者按上一頁／下一頁
export function onHistory(fn) {
  window.addEventListener('popstate', () => fn(readLocation()));
}
