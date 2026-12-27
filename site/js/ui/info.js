// 資訊點的說明框：在圖示的位置打開，每一幀跟著全景圖上的位置走。
//
// 打開時框要完整入鏡（含 X）又不壓到角落的按鈕：
// 1. 以資訊點為中心就放得下 → 視角不動。
// 2. 放不下 → 轉最小的角度讓它放得下，框中心仍對準資訊點。
// 3. 碰到俯仰角限制轉不過去 → 才把框往內推；推的距離之後固定，轉視角時照樣跟著走。
import { on, emit } from '../core/events.js';

const MARGIN = 8;          // 框與畫面邊緣、按鈕的最小距離（px）
const SAMPLES = 16;        // 找最小轉動時，每個方向的取樣數

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

// avoid：不能壓到的按鈕；avoidIfRoom：打開中的面板，有空間才避開
export function initInfo({ win, content, closeBtn, viewer, avoid = [], avoidIfRoom = [] }) {
  let dir = null;                  // 打開中的資訊點方向 { yaw, pitch }；null：沒打開
  let offset = { x: 0, y: 0 };     // 框中心與資訊點的距離（只有情況 3 不是 0）
  let inView = false;              // 框目前是否完整在畫面內
  let refit = false, resizeTimer = 0;

  const screenSize = () => [document.documentElement.clientWidth, window.innerHeight];

  function place() {
    if (!dir) return;
    const p = viewer.project(dir);
    const w = win.offsetWidth, h = win.offsetHeight, [sw, sh] = screenSize();
    const x = Math.round(p.x + offset.x - w / 2), y = Math.round(p.y + offset.y - h / 2);
    win.style.visibility = p.front ? '' : 'hidden';   // 轉到背後
    win.style.transform = p.front ? `translate(${x}px, ${y}px)` : '';
    inView = p.front && x >= 0 && y >= 0 && x + w <= sw && y + h <= sh;
  }

  // 框中心可以放的位置：畫面範圍扣掉障礙物（各邊往外加半個框）
  function freeArea(obstacles) {
    const hw = win.offsetWidth / 2 + MARGIN, hh = win.offsetHeight / 2 + MARGIN, [sw, sh] = screenSize();
    const lo = { x: Math.min(hw, sw / 2), y: Math.min(hh, sh / 2) };
    const hi = { x: Math.max(sw - hw, sw / 2), y: Math.max(sh - hh, sh / 2) };
    const blocks = obstacles.map(e => e.getBoundingClientRect()).filter(r => r.width && r.height)
      .map(r => ({ l: r.left - hw, r: r.right + hw, t: r.top - hh, b: r.bottom + hh }));
    const free = p => p.x >= lo.x && p.x <= hi.x && p.y >= lo.y && p.y <= hi.y
      && !blocks.some(b => p.x > b.l && p.x < b.r && p.y > b.t && p.y < b.b);
    return {
      free,
      // 候選位置：均勻取樣，加上各條邊界（最近的位置通常貼著邊界）
      points(near) {
        const axis = (k, edges) => [
          clamp(near[k], lo[k], hi[k]), ...edges,
          ...Array.from({ length: SAMPLES + 1 }, (_, i) => lo[k] + (hi[k] - lo[k]) * i / SAMPLES),
        ];
        const xs = axis('x', blocks.flatMap(b => [b.l, b.r])), ys = axis('y', blocks.flatMap(b => [b.t, b.b]));
        return xs.flatMap(x => ys.map(y => ({ x, y }))).filter(free);
      },
    };
  }

  function fit() {
    offset = { x: 0, y: 0 };
    const now = viewer.project(dir);
    // 太小的畫面避不開全部東西時，依序放棄：面板 → 按鈕
    for (const obstacles of [[...avoid, ...avoidIfRoom], avoid, []]) {
      const area = freeArea(obstacles);
      if (now.front && area.free(now)) break;
      const points = area.points(now);
      const plan = points.length && viewer.planTurn(dir, points);
      if (!plan) continue;
      offset = { x: plan.target.x - plan.lands.x, y: plan.target.y - plan.lands.y };
      viewer.turn(plan);
      break;
    }
    place();
  }

  function open({ info, index }) {
    dir = { yaw: info.yaw, pitch: info.pitch || 0 };
    content.textContent = info.type === 'text' ? info.text : ''; // 純文字，不用 innerHTML
    viewer.setOpenInfo(index);     // 前一個打開的會變回圖示
    win.classList.add('open');
    content.scrollTop = 0;
    fit();
  }

  function close() {
    if (!dir) return;
    dir = null;
    win.classList.remove('open');
    viewer.setOpenInfo(null);
  }

  viewer.onFrame(place);
  closeBtn.addEventListener('click', () => emit('info:close'));
  on('info:open', open);
  on('info:close', close);
  on('hotspots:visible', close);
  on('transitionstart', close);
  on('loadstart', close);          // 過場中還點得到舊房間的圖示：真的換掉時再關一次

  // 改視窗大小、手機轉向：原本整個框看得到的，轉完也要看得到（觸控不能自己上下轉視角）
  window.addEventListener('resize', () => {
    if (!dir) return;
    if (!resizeTimer) refit = inView;
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { resizeTimer = 0; if (dir && refit) fit(); }, 150);
  });
}
