// 極簡事件匯流排：模組之間只透過事件溝通，不直接呼叫彼此的函式。
//
// 目前使用的事件：
//   navigate        { to, via: 'start'|'exit'|'teleport'|'history', arriveView? }  要求換到某個 node
//   transitionstart { to }                         開始換房過場
//   loadstart       { node }                       開始載入全景圖
//   loadend         { node }                       全景圖已顯示（之後可能還會背景換成高解析度）
//   nodechange      { id, node }                   已進入新的 node
//   info:open       { info, index }                點了資訊點（index：在 node.infos 的順序），說明框在圖示位置打開（可同時開多個）
//   info:closeall   （無）                         關閉所有說明框，變回圖示
//   image:open      { url, alt }                   把圖片展開到全螢幕
//   image:close     （無）                         全螢幕圖片已關閉
//   hotspots:visible { visible }                   顯示／隱藏所有標示（門、資訊點）
//   toast           string                         顯示短訊息

const handlers = new Map();

export function on(type, fn) {
  if (!handlers.has(type)) handlers.set(type, new Set());
  handlers.get(type).add(fn);
  return () => handlers.get(type).delete(fn);
}

export function emit(type, detail) {
  (handlers.get(type) || []).forEach(fn => {
    try { fn(detail); } catch (e) { console.error(`[events] ${type} 處理失敗`, e); }
  });
}
