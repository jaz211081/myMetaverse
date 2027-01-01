// 載入提示、toast、啟動失敗的提示（程式檔本身抓不到時，由 index.html 裡的那一小段顯示）
import { on } from '../core/events.js';

const SLOW_MS = 30000;      // 和 index.html 開頁那一段相同

export function initStatus({ loader, toast, failure, slow }) {
  let timer = 0;
  let offer = null;           // 下載失敗的說明 { text, again }：一直留著，直到按了重試、關掉或換房
  function showToast(msg, ms) {
    toast.textContent = msg;
    toast.classList.remove('ask');
    toast.classList.add('show');
    clearTimeout(timer);
    timer = setTimeout(() => (offer ? showOffer() : toast.classList.remove('show')), ms || 1500);
  }
  function showOffer() {
    clearTimeout(timer);
    const { text, again } = offer, make = (label, title, fn) => {
      const b = document.createElement('button');
      Object.assign(b, { type: 'button', textContent: label, title });
      b.addEventListener('click', () => { offer = null; toast.classList.remove('show', 'ask'); fn(); });
      return b;
    };
    toast.replaceChildren(text, make('重試', '再下載一次', again), make('X', '關閉', () => {}));
    toast.classList.add('show', 'ask');
  }

  on('toast', msg => {
    if (msg.again) { offer = msg; showOffer(); }
    else if (typeof msg === 'string') showToast(msg);
    else showToast(msg.text, msg.ms);
  });
  // 換房等太久（下載沒有回應、3D 模型解壓縮卡住）：提示可以重新載入，不取消、不重試。
  // 網址在點下去時已經換成新房間，重新載入會直接進那一間
  let slowTimer = 0;
  function settled() {
    clearTimeout(slowTimer);
    slow.hidden = true;
  }
  on('transitionstart', ({ to }) => {
    offer = null;
    toast.classList.remove('show', 'ask');
    clearTimeout(slowTimer);
    slowTimer = setTimeout(() => {
      slow.hidden = false;
      console.warn('[status] 換房等待超過 30 秒', to);
    }, SLOW_MS);
  });
  on('transitionfail', () => { settled(); loader.classList.remove('on'); });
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
