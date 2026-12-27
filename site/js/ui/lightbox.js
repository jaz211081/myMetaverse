// 全螢幕圖片：點說明框裡的圖片打開；X、Esc、點圖片外的空白處關閉。
// 用 <dialog> 的 showModal()：蓋在所有東西上面，後面的場景與按鈕都點不到、拖不動。
import { on, emit } from '../core/events.js';

export function initLightbox({ dialog }) {
  const img = dialog.querySelector('img'), note = dialog.querySelector('p');

  // 開著時鍵盤只給這裡用：在最外層先攔下，H 鍵、A-Frame 的快捷鍵都不會作用到後面
  function onKey(e) {
    e.stopImmediatePropagation();
    if (e.key === 'Escape' && e.type === 'keydown') { e.preventDefault(); close(); }
  }
  const KEYS = ['keydown', 'keyup', 'keypress'];

  on('image:open', ({ url, alt }) => {
    if (dialog.open) return;
    img.hidden = true;
    img.alt = alt || '';
    note.textContent = '圖片載入中…';
    img.src = url;
    dialog.showModal();
    shown = true;
    KEYS.forEach(k => window.addEventListener(k, onKey, true));
  });
  img.addEventListener('load', () => {
    img.style.setProperty('--ratio', img.naturalWidth / img.naturalHeight);
    img.hidden = false;
    note.textContent = '';
  });
  img.addEventListener('error', () => { if (dialog.open) note.textContent = '圖片載不到'; });

  // X 或空白處。從圖片上拖出來、在空白處拖曳都不算點
  let down = null;
  dialog.addEventListener('pointerdown', e => { down = e.target === img ? null : { x: e.clientX, y: e.clientY }; });
  dialog.addEventListener('click', e => {
    const byKeyboard = e.detail === 0;
    const tapped = down && Math.hypot(e.clientX - down.x, e.clientY - down.y) < 10;
    if (e.target !== img && (byKeyboard || tapped)) close();
  });
  // close 事件會晚一點才發生，所以自己關的時候立刻收尾；手機的返回手勢由瀏覽器關閉，靠 close 事件收尾
  let shown = false;
  function cleanup() {
    if (!shown || dialog.open) return;
    shown = false;
    KEYS.forEach(k => window.removeEventListener(k, onKey, true));
    img.removeAttribute('src');
    emit('image:close');
  }
  function close() {
    if (dialog.open) dialog.close();
    cleanup();
  }
  dialog.addEventListener('close', cleanup);
  on('transitionstart', close);    // 開著時按上一頁換房
  on('info:closeall', close);
}
