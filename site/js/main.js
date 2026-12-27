// 進入點：載入導覽資料、組裝各模組、負責換房流程。
import { on, emit } from './core/events.js';
import { loadTourIndex, loadTour } from './core/tour.js';
import { validateTour } from './core/validate.js';
import * as router from './core/router.js';
import { createViewer } from './viewer/viewer.js';
import { initStatus } from './ui/status.js';
import { initInfo } from './ui/info.js';
import { initLightbox } from './ui/lightbox.js';
import { initTeleport } from './ui/teleport.js';
import { initHotspotToggle } from './ui/hotspot-toggle.js';
import { initChat } from './ui/chat.js';
import { CONFIG } from './config.js';

const $ = id => document.getElementById(id);
const EDIT_MODE = new URLSearchParams(location.search).has('edit'); // ?edit=1：本機編輯模式
const status = initStatus({ loader: $('loader'), toast: $('toast') });

async function boot() {
  const index = await loadTourIndex();
  const loc = router.readLocation();
  const tourId = index.tours.some(t => t.id === loc.tour) ? loc.tour : index.default;
  const tour = await loadTour(tourId);

  const { errors, warnings } = validateTour(tour);
  warnings.forEach(w => console.warn('[tour]', w));
  errors.forEach(e => console.error('[tour]', e));
  document.title = tour.title;

  const scene = document.querySelector('a-scene');
  if (!scene.hasLoaded) await new Promise(r => scene.addEventListener('loaded', r, { once: true }));

  const viewer = createViewer({
    scene, tour,
    world: $('world'), camera: $('camera'), fade: $('fade'),
    // 門的名稱：有滑鼠的裝置移上去才顯示；觸控裝置沒有 hover、編輯模式要一眼看到，所以一直顯示
    labels: EDIT_MODE || matchMedia('(hover: none)').matches ? 'always' : 'hover',
    // 編輯模式下點熱區由編輯器自己處理（選取），不換房也不開資訊視窗
    onExit: ex => { if (!EDIT_MODE) emit('navigate', { to: ex.to, via: 'exit', arriveView: ex.arriveView }); },
    // VR／全螢幕時看不到 HTML 說明框，所以不打開（圖示才不會消失）
    onInfo: (info, index) => { if (!EDIT_MODE && !scene.is('vr-mode')) emit('info:open', { info, index }); },
    onLoadStart: node => emit('loadstart', { node }),
    onLoadEnd: node => emit('loadend', { node }),
  });
  initInfo({
    layer: $('infoLayer'), viewer, tour,
    avoid: ['teleportBtn', 'hideBtn', 'aiBtn'].map($),
    avoidIfRoom: ['teleportPanel', 'aiWindow'].map($),
  });
  initLightbox({ dialog: $('lightbox') });
  scene.addEventListener('enter-vr', () => emit('info:closeall'));
  initTeleport({ button: $('teleportBtn'), panel: $('teleportPanel'), body: $('teleportBody'), tour });
  if (!EDIT_MODE) initHotspotToggle({ button: $('hideBtn') });   // 編輯模式要看得到標示才能選
  on('hotspots:visible', ({ visible }) => viewer.setHotspotsVisible(visible));
  initChat({
    button: $('aiBtn'), win: $('aiWindow'), log: $('aiLog'), input: $('aiInput'),
    send: $('aiSend'), close: $('aiClose'), tour, config: CONFIG,
  });

  // 換房：過場中又有要求時只記住最後一個，過場結束再處理（例如過場中按了上一頁）
  let current = null, busy = false, pending = null;
  async function navigate(req) {
    const node = tour.nodes[req.to];
    if (!node) { emit('toast', '找不到 ' + req.to); return; }
    if (busy) { pending = req; return; }
    if (req.to === current) return;
    busy = true;
    // 點下去就寫網址：過場中按上一頁才不會被新網址蓋掉
    if (req.via === 'start') router.writeLocation(tour.id, req.to, 'replace');
    else if (req.via !== 'history') router.writeLocation(tour.id, req.to, 'push');
    emit('transitionstart', { to: req.to });
    try {
      await viewer.show(req.to, {
        view: req.arriveView || node.initialView,
        zoom: req.via === 'exit',
        first: current === null,
      });
      current = req.to;
      document.documentElement.dataset.node = current; // 給測試與除錯看目前位置
      emit('nodechange', { id: current, node });
    } catch (e) {
      console.error(e);
      emit('toast', '載入失敗：' + node.label);
    } finally {
      busy = false;
    }
    if (pending) { const p = pending; pending = null; navigate(p); }
  }
  on('navigate', navigate);

  router.onHistory(l => {
    if (l.tour && l.tour !== tour.id) { location.reload(); return; }
    if (l.node) emit('navigate', { to: l.node, via: 'history' });
  });

  if (EDIT_MODE) {
    // 先初始化編輯器：它可能會恢復上次未儲存的草稿（改掉 tour 的內容）
    const { initEditor } = await import('./editor/editor.js');
    await initEditor({ tour, viewer });
  }
  emit('navigate', { to: tour.nodes[loc.node] ? loc.node : tour.start, via: 'start' });
}

boot().catch(e => {
  console.error(e);
  status.fatal('載入失敗：' + e.message);
});
