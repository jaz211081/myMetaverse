// 資訊點的說明框：在圖示的位置打開，每一幀跟著全景圖上的位置走。可以同時開多個，各自按 X 關。
//
// 打開時框要完整入鏡（含 X）又不壓到角落的按鈕：
// 1. 以資訊點為中心就放得下 → 視角不動。
// 2. 放不下 → 轉最小的角度讓它放得下，框中心仍對準資訊點。
// 3. 碰到俯仰角限制轉不過去 → 才把框往內推；推的距離之後固定，轉視角時照樣跟著走。
// 只為剛點開的那個框轉視角，其他框跟著走。
//
// 重疊：最後點開或點到的在最上層。X 是獨立的元素、疊在所有框上面；自己的位置被別的框蓋住時，
// 就帶著名稱移到旁邊的空位，所以整個被蓋住的框也關得掉（點名稱可以把它叫到最上層）。
import { on, emit } from '../core/events.js';
import { imageUrl } from '../core/tour.js';

const MARGIN = 8;          // 框與畫面邊緣、按鈕的最小距離（px）
const SAMPLES = 16;        // 找最小轉動時，每個方向的取樣數
const X_SIZE = 32, X_INSET = 11;   // X 的大小、與框外緣的距離
const TAB_GAP = 4;         // 移出來的 X 與框、別的 X 之間的距離

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const hits = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const make = (tag, cls, text) => {
  const e = document.createElement(tag);
  e.className = cls;
  if (text !== undefined) e.textContent = text;   // 純文字，不用 innerHTML
  return e;
};

// avoid：不能壓到的按鈕；avoidIfRoom：打開中的面板，有空間才避開
export function initInfo({ layer, viewer, tour, avoid = [], avoidIfRoom = [] }) {
  // 打開中的框，陣列順序 = 疊放順序（最後一個在最上層）。每個框：
  //   index、dir { yaw, pitch, at }（at：3D 位置，環景時不用）；offset：框中心與資訊點的距離（只有情況 3 不是 0）；
  //   rect：目前位置；inView：是否完整在畫面內；seat：X 移出來時選的位置
  let boxes = [];
  let refit = null, resizeTimer = 0;
  let latest = null;               // 最後打開的框：只為它轉視角
  let zoomed = false;              // 全螢幕看圖中

  const screenSize = () => [document.documentElement.clientWidth, window.innerHeight];
  const shownRects = els => els.map(e => e.getBoundingClientRect()).filter(r => r.width && r.height)
    .map(r => ({ x: r.left, y: r.top, w: r.width, h: r.height }));
  const moveTo = (e, x, y) => { e.style.transform = `translate(${x}px, ${y}px)`; };

  function place() {
    if (!boxes.length) return;
    const [sw, sh] = screenSize();
    boxes.forEach((b, z) => {
      const p = viewer.project(b.dir), w = b.panel.offsetWidth, h = b.panel.offsetHeight;
      const x = Math.round(p.x + b.offset.x - w / 2), y = Math.round(p.y + b.offset.y - h / 2);
      b.rect = p.front ? { x, y, w, h } : null;       // 轉到背後就不顯示
      b.inView = p.front && x >= 0 && y >= 0 && x + w <= sw && y + h <= sh;
      b.panel.style.visibility = b.tab.style.visibility = p.front ? '' : 'hidden';
      b.panel.style.zIndex = z + 1;
      if (p.front) moveTo(b.panel, x, y);
    });
    placeTabs(sw, sh);
  }

  function placeTabs(sw, sh) {
    const shown = boxes.filter(b => b.rect);
    const taken = [];                                  // 已經排好的 X
    const covered = [];
    for (const b of shown) {
      const home = { x: b.rect.x + b.rect.w - X_INSET - X_SIZE, y: b.rect.y + X_INSET, w: X_SIZE, h: X_SIZE };
      const above = shown.slice(shown.indexOf(b) + 1).map(o => o.rect);
      const onScreen = hits(home, { x: 0, y: 0, w: sw, h: sh });
      const out = onScreen && above.some(r => hits(home, r));
      b.tab.classList.toggle('detached', out);
      if (out) covered.push({ b, home, above });
      else { b.seat = null; taken.push(home); moveTo(b.tab, home.x, home.y); }
    }
    if (!covered.length) return;
    const buttons = shownRects(avoid), panels = shown.map(b => b.rect);
    for (const { b, home, above } of covered) {
      const w = b.tab.offsetWidth, h = b.tab.offsetHeight;
      const usable = s => s.x >= 0 && s.y >= 0 && s.x + w <= sw && s.y + h <= sh
        && ![...taken, ...buttons].some(r => hits(s, r));
      const free = s => usable(s) && !panels.some(r => hits(s, r));
      const nearest = list => list.reduce((m, s) => {
        const d = Math.hypot(s.x - home.x, s.y - home.y);
        return !m || d < m.d ? { ...s, d } : m;
      }, null);
      // 蓋住它的框四周的空位（多個 X 時依序排開）
      const seats = above.flatMap((r, i) => Array.from({ length: 8 }, (_, k) => {
        const dx = k * (w + TAB_GAP), dy = k * (h + TAB_GAP);
        return [
          [r.x + r.w - w - dx, r.y - h - TAB_GAP], [r.x + r.w - w - dx, r.y + r.h + TAB_GAP],
          [r.x - w - TAB_GAP, r.y + dy], [r.x + r.w + TAB_GAP, r.y + dy],
        ].map(([x, y], side) => ({ x, y, w, h, key: `${above.length - i}:${side}:${k}` }));
      }).flat()).filter(free);
      let seat = seats.find(s => s.key === b.seat) || nearest(seats);   // 上一幀的位置還能用就不換邊
      if (!seat) {                                     // 四周都沒空位：直接疊在框上，仍然按得到
        const grid = [];
        for (let y = 0; y + h <= sh; y += 12) for (let x = 0; x + w <= sw; x += 12) grid.push({ x, y, w, h });
        seat = nearest(grid.filter(usable)) || { ...home, w, h };
      }
      b.seat = seat.key;
      taken.push({ x: seat.x, y: seat.y, w, h });
      moveTo(b.tab, seat.x, seat.y);
    }
  }

  // 框中心可以放的位置：畫面範圍扣掉障礙物（各邊往外加半個框）
  function freeArea(panel, obstacles) {
    const hw = panel.offsetWidth / 2 + MARGIN, hh = panel.offsetHeight / 2 + MARGIN, [sw, sh] = screenSize();
    const lo = { x: Math.min(hw, sw / 2), y: Math.min(hh, sh / 2) };
    const hi = { x: Math.max(sw - hw, sw / 2), y: Math.max(sh - hh, sh / 2) };
    const blocks = shownRects(obstacles)
      .map(r => ({ l: r.x - hw, r: r.x + r.w + hw, t: r.y - hh, b: r.y + r.h + hh }));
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

  function fit(box) {
    box.offset = { x: 0, y: 0 };
    box.mark = viewer.turnMark();
    const now = viewer.project(box.dir);
    // 太小的畫面避不開全部東西時，依序放棄：面板 → 按鈕
    for (const obstacles of [[...avoid, ...avoidIfRoom], avoid, []]) {
      const area = freeArea(box.panel, obstacles);
      if (now.front && area.free(now)) break;
      const points = area.points(now);
      const plan = points.length && viewer.planTurn(box.dir, points);
      if (!plan) continue;
      box.offset = { x: plan.target.x - plan.lands.x, y: plan.target.y - plan.lands.y };
      viewer.turn(plan);
      break;
    }
    place();
  }

  // 圖片載入（或載不到）後框的大小變了。剛點開、使用者還沒自己轉視角：重新入鏡；
  // 其他情況不動視角，只在原本整個看得到、變大後會超出畫面時把框往內推
  function resized(box, change) {
    const wasInView = box.inView;
    change();
    if (!boxes.includes(box)) return;
    if (box === latest && !zoomed && !viewer.turnedSince(box.mark)) { fit(box); return; }
    if (wasInView) {
      const p = viewer.project(box.dir), area = freeArea(box.panel, avoid);
      const at = { x: p.x + box.offset.x, y: p.y + box.offset.y };
      const to = area.free(at) ? at : area.points(at)
        .reduce((m, s) => (!m || Math.hypot(s.x - at.x, s.y - at.y) < Math.hypot(m.x - at.x, m.y - at.y) ? s : m), null);
      if (to) box.offset = { x: to.x - p.x, y: to.y - p.y };
    }
    place();
  }

  function addImage(box, content, url, alt) {
    const note = make('div', 'info-note', '圖片載入中…');
    const button = make('button', 'info-image'), img = document.createElement('img');
    button.type = 'button';
    button.title = '點一下放大到全螢幕';
    button.hidden = true;
    img.alt = alt;
    img.draggable = false;
    button.append(img);
    content.append(note, button);
    button.addEventListener('click', () => emit('image:open', { url, alt }));
    img.addEventListener('load', () => resized(box, () => { note.remove(); button.hidden = false; }));
    img.addEventListener('error', () => resized(box, () => { note.textContent = '圖片載不到'; button.remove(); }));
    img.src = url;
  }

  const sync = () => viewer.setOpenInfos(boxes.map(b => b.index));

  function toFront(box) {
    if (!boxes.includes(box) || boxes[boxes.length - 1] === box) return;
    boxes = [...boxes.filter(b => b !== box), box];
    place();
  }

  function open({ info, index }) {
    const opened = boxes.find(b => b.index === index);
    if (opened) { toFront(opened); return; }
    const text = info.type === 'text' ? info.text || '' : '';
    const panel = make('div', 'info-box'), content = make('div', 'info-content');
    const tab = make('div', 'info-tab');
    const label = make('button', 'info-label', text || '圖片'), closeBtn = make('button', 'close-button', 'X');
    const box = { index, dir: { yaw: info.yaw, pitch: info.pitch || 0, at: info.at }, offset: { x: 0, y: 0 }, panel, tab, rect: null, inView: false, seat: null };
    panel.dataset.index = tab.dataset.index = index;
    label.type = closeBtn.type = 'button';
    label.title = '移到最上層';
    closeBtn.title = '關閉';
    if (text) content.append(make('div', 'info-text', text));
    if (info.image) addImage(box, content, imageUrl(tour, info.image), text || '資訊點圖片');
    panel.append(content);
    tab.append(label, closeBtn);
    panel.addEventListener('pointerdown', () => toFront(box));
    label.addEventListener('click', () => toFront(box));
    closeBtn.addEventListener('click', () => close(box));

    boxes.push(box);
    latest = box;
    layer.append(panel, tab);
    sync();
    fit(box);
  }

  function remove(list) {
    if (!list.length) return;
    boxes = boxes.filter(b => !list.includes(b));
    for (const b of list) { b.panel.remove(); b.tab.remove(); }
    sync();
    place();
  }
  const close = box => remove([box]);
  const closeAll = () => remove(boxes);

  viewer.onFrame(place);
  on('info:open', open);
  on('info:closeall', closeAll);
  on('image:open', () => { zoomed = true; });
  on('image:close', () => { zoomed = false; });
  on('hotspots:visible', closeAll);
  on('transitionstart', closeAll);
  on('loadstart', closeAll);       // 過場中還點得到舊房間的圖示：真的換掉時再關一次

  // 改視窗大小、手機轉向：原本整個看得到的框裡，最上層那個轉完也要看得到（觸控不能自己上下轉視角）
  window.addEventListener('resize', () => {
    if (!boxes.length) return;
    if (!resizeTimer) refit = boxes.filter(b => b.inView).pop() || null;
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { resizeTimer = 0; if (boxes.includes(refit)) fit(refit); }, 150);
  });
}
