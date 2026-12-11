// 資訊視窗（點資訊點後顯示）
import { on } from '../core/events.js';

export function initInfo({ win, content, closeBtn }) {
  const hide = () => win.classList.remove('open');
  closeBtn.addEventListener('click', hide);
  on('transitionstart', hide);
  on('info:open', ({ info }) => {
    if (info.type === 'text') content.textContent = info.text; // 純文字，不用 innerHTML
    win.classList.add('open');
  });
}
