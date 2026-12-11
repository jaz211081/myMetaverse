// 左上角「隱藏標示」按鈕＋H 鍵：暫時藏起所有門與資訊點，單純看照片。
import { emit } from '../core/events.js';

export function initHotspotToggle({ button }) {
  let visible = true;

  function set(v) {
    visible = v;
    button.textContent = visible ? '隱藏標示' : '顯示標示';
    button.title = (visible ? '隱藏' : '顯示') + '門與資訊點（H）';
    button.setAttribute('aria-pressed', String(!visible));
    emit('hotspots:visible', { visible });
    emit('toast', visible ? '已顯示標示' : '已隱藏標示（按 H 或按鈕顯示）');
  }

  button.textContent = '隱藏標示';
  button.title = '隱藏門與資訊點（H）';
  button.setAttribute('aria-pressed', 'false');
  button.addEventListener('click', () => set(!visible));

  document.addEventListener('keydown', e => {
    if (e.key !== 'h' && e.key !== 'H') return;
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
    const t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return; // 正在打字
    set(!visible);
  });
}
