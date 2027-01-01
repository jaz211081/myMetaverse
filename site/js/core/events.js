// 極簡事件匯流排：模組之間只透過事件溝通，不直接呼叫彼此的函式。
//
// 目前使用的事件：
//   navigate        { to, via: 'start'|'exit'|'teleport'|'history'|'switch', arriveView?, view?, level?, notice? }  要求換到某個 node
//                   view：'pano'|'3d' 同時換成照片或 3D（保持看的方向）；level：到了把視線轉回水平；notice：到了顯示的說明
//   transitionstart { to }                         開始換房過場
//   transitionfail  { to }                         換房失敗，留在原地
//   loadstart       { node }                       開始載入全景圖
//   loadend         { node }                       全景圖已顯示（之後可能還會背景換成高解析度）
//   nodechange      { id, node }                   已進入新的 node（3D 空間裡走到另一個站點也會發）
//   info:open       { info, index }                點了資訊點（index：在 node.infos 的順序），說明框在圖示位置打開（可同時開多個）
//   info:closeall   （無）                         關閉所有說明框，變回圖示
//   image:open      { url, alt }                   把圖片展開到全螢幕
//   image:close     （無）                         全螢幕圖片已關閉
//   hotspots:visible { visible }                   顯示／隱藏所有標示（門、資訊點）
//   walk            { x, y }                       手機搖桿：x 向右、y 向前，各 -1～1；放開是 (0, 0)
//   vrmode          { on }                         戴上／離開 VR 眼鏡（同時設定 <html data-vr>，CSS 用）
//   photo:open      { id }                         點了 3D 地上的拍照點記號：切到那裡的照片
//   toast           string 或 { text, ms, again }  顯示短訊息（ms：顯示多久；again：附「重試」按鈕，按了呼叫它，不會自己消失）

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
