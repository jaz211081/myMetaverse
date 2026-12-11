// 載入提示與 toast
import { on } from '../core/events.js';

export function initStatus({ loader, toast }) {
  let timer = 0;
  function showToast(msg, ms) {
    toast.textContent = msg;
    toast.classList.add('show');
    clearTimeout(timer);
    timer = setTimeout(() => toast.classList.remove('show'), ms || 1500);
  }

  on('toast', msg => showToast(msg));
  on('transitionstart', () => toast.classList.remove('show'));
  on('loadstart', ({ node }) => {
    loader.textContent = '載入「' + node.label + '」…';
    loader.classList.add('on');
  });
  on('loadend', () => loader.classList.remove('on'));
  on('nodechange', ({ node }) => showToast(node.label));

  return {
    fatal(msg) {
      loader.textContent = msg;
      loader.classList.add('on');
    },
  };
}
