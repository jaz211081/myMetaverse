// 「VR 實景」（360 度照片）和「3D 場景」的切換鈕，以及 3D 地上拍照點記號的點擊。
// 先在背景載好另一邊，好了才換；載不到就留在原地並說明，所以不會有黑畫面。
import { on, emit } from '../core/events.js';
import { nearestPhoto } from '../core/photo-spots.js';

const TIMEOUT_MS = 45000;      // 載這麼久還沒好就放棄，留在原地
const LOOK_MS = 300;           // 3D 裡多久看一次腳下是哪個空間（走上樓梯不會換 node）
const STEEP = 20;              // 手指拖照片只能左右轉：抬頭或低頭超過這個角度切過去，到了要轉回水平

export function initViewSwitch({ button, viewer, tour }) {
  if (!Object.values(tour.nodes).some(n => n.space) || !Object.keys(tour.spaces || {}).length) return;     // 沒有 3D 的導覽
  const title = button.querySelector('b'), hint = button.querySelector('small');
  let node = null, job = null, drawn = '';
  const label = id => tour.nodes[id].label;

  // 現在按下去會怎樣：{ view, to, same } 或 { why: 不能切的原因 }
  function plan() {
    if (viewer.in3d) {
      const { space, eye } = viewer.here, best = nearestPhoto(tour, space, eye);
      return best ? { view: 'pano', to: best.id, same: best.same } : { why: '這裡沒有實景照片' };
    }
    if (viewer.has3d(node)) return { view: '3d', to: node, same: true };
    return { why: viewer.lost3d ? '3D 剛才停掉了，請重新整理網頁' : '這裡還沒有 3D 場景' };
  }

  function draw() {
    if (!node) return;
    const p = plan(), text = job
      ? [job.view === 'pano' ? 'VR 實景載入中' : '3D 場景載入中', `${Math.round(job.done * 100)}%`]
      : [viewer.in3d ? '切到 VR 實景' : '切到 3D 場景', p.why || (p.same ? '' : `這裡沒有照片，到「${label(p.to)}」`)];
    const state = [...text, !!job, !!p.why].join('|');
    button.hidden = false;
    if (job) button.style.setProperty('--done', job.done);
    if (state === drawn) return;
    drawn = state;
    [title.textContent, hint.textContent] = text;
    button.title = text.filter(Boolean).join('：');
    button.setAttribute('aria-busy', String(!!job));
    button.setAttribute('aria-disabled', String(!job && !!p.why));
  }

  function stop(text) {
    if (!job) return;
    if (job.view === '3d') viewer.dropPreloaded();
    clearTimeout(job.timer);
    job = null;
    draw();
    if (text) emit('toast', { text, ms: 4000 });
  }

  async function go({ view, to, same }, level) {
    if (job) return;                       // 連按：載入中的不重來
    const mine = job = { view, done: 0, timer: 0 };
    draw();
    try {
      await Promise.race([
        viewer.preloadView(to, view, done => { if (job === mine) { mine.done = done; draw(); } }),
        new Promise((_, fail) => { mine.timer = setTimeout(() => fail(new Error('等太久')), TIMEOUT_MS); }),
      ]);
    } catch (e) {
      console.warn('[view-switch] 載入失敗', e);
      if (job === mine) stop(view === '3d' ? '這裡的 3D 場景載不進來，先留在 VR 實景' : 'VR 實景的照片載不進來，先留在 3D 場景');
      return;
    }
    if (job !== mine) { if (view === '3d' && job === null) viewer.dropPreloaded(); return; }          // 途中改去別間了
    clearTimeout(mine.timer);
    job = null;
    emit('navigate', { to, via: 'switch', view, level,
      notice: same ? '' : `剛才的位置沒有實景照片，這是最近的「${label(to)}」` });
  }

  button.addEventListener('click', () => {
    button.blur();                         // 之後按空白鍵、Enter 不要又切一次
    if (job || !node) return;
    const p = plan();
    if (p.why) emit('toast', { text: p.why, ms: 3000 });
    else go(p, p.view === 'pano' && viewer.touch && Math.abs(viewer.getView().pitch) > STEEP);
  });
  // 點記號時視線朝著地板，到了一律轉回水平
  on('photo:open', ({ id }) => go({ view: 'pano', to: id, same: true }, true));
  on('transitionstart', () => stop());
  on('transitionfail', draw);
  on('nodechange', ({ id }) => { node = id; draw(); });
  setInterval(() => { if (viewer.in3d && !document.hidden) draw(); }, LOOK_MS);
}
