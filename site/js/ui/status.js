// 載入提示、toast、啟動失敗的提示（程式檔本身抓不到時，由 index.html 裡的那一小段顯示）
import { on } from '../core/events.js';

const SLOW_MS = 30000;      // 和 index.html 開頁那一段相同

export function initStatus({ loader, toast, failure, slow }) {
  let timer = 0;
  function showToast(msg, ms) {
    toast.textContent = msg;
    toast.classList.add('show');
    clearTimeout(timer);
    timer = setTimeout(() => toast.classList.remove('show'), ms || 1500);
  }

  on('toast', msg => (typeof msg === 'string' ? showToast(msg) : showToast(msg.text, msg.ms)));
  // 換房等太久（下載沒有回應、3D 模型解壓縮卡住）：提示可以重新載入，不取消、不重試。
  // 網址在點下去時已經換成新房間，重新載入會直接進那一間
  let slowTimer = 0;
  function settled() {
    clearTimeout(slowTimer);
    slow.hidden = true;
  }
  on('transitionstart', ({ to }) => {
    toast.classList.remove('show');
    clearTimeout(slowTimer);
    slowTimer = setTimeout(() => {
      slow.hidden = false;
      console.warn('[status] 換房等待超過 30 秒', to);
    }, SLOW_MS);
  });
  on('transitionfail', settled);
  on('loadstart', ({ node }) => {
    loader.textContent = '載入「' + node.label + '」…';
    loader.classList.add('on');
  });
  on('loadend', () => loader.classList.remove('on'));
  on('nodechange', ({ node }) => {
    settled();
    showToast(node.label);
  });

  return {
    fatal(msg) {
      settled();
      loader.classList.remove('on');
      failure.querySelector('.load-error-detail').textContent = msg;
      failure.hidden = false;
    },
  };
}
