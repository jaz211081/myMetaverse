// 進入點：載入導覽資料、組裝各模組、負責換房流程。
import { on, emit } from './core/events.js';
import { missing, onGiveUp } from './core/download.js';
import { loadTourIndex, loadTour } from './core/tour.js';
import { validateTour } from './core/validate.js';
import * as router from './core/router.js';
import { createViewer } from './viewer/viewer.js';
import { initStatus } from './ui/status.js';
import { initInfo } from './ui/info.js';
import { initLightbox } from './ui/lightbox.js';
import { initTeleport } from './ui/teleport.js';
import { initHotspotToggle } from './ui/hotspot-toggle.js';
import { initJoystick } from './ui/joystick.js';
import { initChat } from './ui/chat.js';
import { initViewSwitch } from './ui/view-switch.js';
import { CONFIG } from './config.js';

const $ = id => document.getElementById(id);
const EDIT_MODE = new URLSearchParams(location.search).has('edit'); // ?edit=1：本機編輯模式
const status = initStatus({ loader: $('loader'), toast: $('toast'), failure: $('loadError'), slow: $('loadSlow') });

async function boot() {
  const state = document.documentElement.dataset;
  state.startup = '導覽清單';
  const index = await loadTourIndex();
  const loc = router.readLocation();
  const tourId = index.tours.some(t => t.id === loc.tour) ? loc.tour : index.default;
  state.startup = '導覽資料';
  const tour = await loadTour(tourId);

  const { errors, warnings } = validateTour(tour);
  warnings.forEach(w => console.warn('[tour]', w));
  errors.forEach(e => console.error('[tour]', e));
  document.title = tour.title;

  const scene = document.querySelector('a-scene');
  state.startup = '場景';
  if (!scene.hasLoaded) await new Promise(r => scene.addEventListener('loaded', r, { once: true }));

  const drafts = loc.view === '3d' || loc.draft;       // 還沒完成的 3D 空間也看得到
  const viewer = createViewer({
    scene, tour, startAtPhotoHeight: CONFIG.startAtPhotoHeight,
    world: $('world'), camera: $('camera'), fade: $('fade'),
    // 門的名稱：有滑鼠的裝置移上去才顯示；觸控裝置沒有 hover、編輯模式要一眼看到，所以一直顯示
    labels: EDIT_MODE || matchMedia('(hover: none)').matches ? 'always' : 'hover',
    // 編輯模式下點熱區由編輯器自己處理（選取），不換房也不開資訊視窗
    onExit: ex => { if (!EDIT_MODE) emit('navigate', { to: ex.to, via: 'exit', arriveView: ex.arriveView }); },
    // VR／全螢幕時看不到 HTML 說明框，所以不打開（圖示才不會消失）
    onInfo: (info, index) => { if (!EDIT_MODE && !scene.is('vr-mode')) emit('info:open', { info, index }); },
    onLoadStart: node => emit('loadstart', { node }),
    onLoadEnd: node => emit('loadend', { node }),
    // 編輯模式量的是全景圖上的位置，所以一律用環景
    // 網站預設先開照片，按了切換鈕（網址變成 view=3d）才用 3D
    viewMode: !EDIT_MODE && loc.view === '3d' ? '3d' : 'pano',
    drafts,
    onPhoto: id => emit('photo:open', { id }),
    quality: loc.quality,
    loadAll: loc.load === 'all',
    onStation: enterStation,
    onNotice: text => emit('toast', text),
    onFallback: node => {
      document.documentElement.dataset.view = 'pano';
      fallbackNotice = `${node.label}：3D 載入失敗，改用照片`;
      if (!busy) showFallback();      // 換房途中：等 nodechange 之後再顯示，才不會被房間名稱蓋掉
    },
  });
  initJoystick({ menu: $('teleportPanel') });
  initInfo({
    layer: $('infoLayer'), viewer, tour,
    avoid: ['teleportBtn', 'hideBtn', 'viewBtn', 'aiBtn'].map($),
    avoidIfRoom: ['teleportPanel', 'aiWindow', 'joystick'].map($),
  });
  initLightbox({ dialog: $('lightbox') });
  scene.addEventListener('enter-vr', () => emit('info:closeall'));
  for (const [type, worn] of [['stateadded', true], ['stateremoved', false]]) scene.addEventListener(type, e => {
    if (e.detail !== 'vr-mode') return;
    document.documentElement.toggleAttribute('data-vr', worn);
    emit('vrmode', { on: worn });
  });
  initTeleport({ button: $('teleportBtn'), panel: $('teleportPanel'), body: $('teleportBody'), tour });
  if (!EDIT_MODE) initHotspotToggle({ button: $('hideBtn') });   // 編輯模式要看得到標示才能選
  if (!EDIT_MODE) initViewSwitch({ button: $('viewBtn'), viewer, tour });
  on('walk', ({ x, y }) => viewer.steer(x, y));
  on('hotspots:visible', ({ visible }) => viewer.setHotspotsVisible(visible));
  initChat({
    button: $('aiBtn'), win: $('aiWindow'), log: $('aiLog'), input: $('aiInput'),
    send: $('aiSend'), close: $('aiClose'), tour, config: CONFIG,
  });

  // 換房：過場中又有要求時只記住最後一個，過場結束再處理（例如過場中按了上一頁）
  let current = null, busy = false, pending = null, fallbackNotice = null;
  function showFallback() {
    const id = current;
    if (fallbackNotice) emit('toast', { text: fallbackNotice, ms: 4000, again: viewer.has3d(id) && (() => emit('navigate', { to: id, via: 'switch', view: '3d' })) });      // 顯示卡重設過就不能再用 3D，不給重試
    fallbackNotice = null;
  }
  async function navigate(req) {
    const node = tour.nodes[req.to];
    if (!node) { emit('toast', '找不到 ' + req.to); return; }
    if (busy) { pending = req; return; }
    // 切換照片／3D。上一頁、下一頁也可能換到另一種
    const swap = current !== null && !!req.view && (req.view !== viewer.mode || (req.via === 'switch' && (req.view === '3d') !== viewer.in3d));
    if (req.to === current && !swap) return;
    const sameRoom = swap && (req.to === current || req.via === 'switch' || (node.space && node.space === tour.nodes[current].space));
    busy = true;
    // 點下去就寫網址：過場中按上一頁才不會被新網址蓋掉
    if (req.via === 'start') router.writeLocation(tour.id, req.to, 'replace');
    else if (req.via === 'switch') router.writeLocation(tour.id, req.to, 'push', { mode: req.view, drafts });
    else if (req.via !== 'history') router.writeLocation(tour.id, req.to, 'push');
    fallbackNotice = null;
    emit('transitionstart', { to: req.to });
    try {
      if (current === null) state.startup = '第一個房間';
      await viewer.show(req.to, {
        view: req.arriveView || node.initialView,
        zoom: req.via === 'exit',
        first: current === null,
        to: swap ? req.view : undefined,
        keep: sameRoom,
        level: req.level,
      });
      if (current === null) delete state.startup;
      current = req.to;
      document.documentElement.dataset.view = viewer.in3d ? '3d' : 'pano';   // CSS 用：搖桿只在 3D 出現
      document.documentElement.dataset.node = current; // 給測試與除錯看目前位置
      emit('nodechange', { id: current, node });
      if (req.notice && !fallbackNotice) emit('toast', { text: req.notice, ms: 4000 });
      showFallback();
    } catch (e) {
      console.error(e);
      emit('transitionfail', { to: req.to });
      if (current === null) status.fatal('載入失敗：' + node.label);      // 第一個房間就載不到：畫面是空的
      else emit('toast', { text: '載入失敗：' + node.label, again: () => navigate(req) });
    } finally {
      busy = false;
      tellMissing();
    }
    if (pending) { const p = pending; pending = null; navigate(p); }
  }
  on('navigate', navigate);

  // 3D 裡有檔案重抓後還是失敗（家具、貼圖、隔壁）：不影響走動，但畫面會缺東西，說清楚並讓人按一下重試
  let retrying = false;
  function tellMissing() {
    if (!missing.size || busy || retrying || !viewer.in3d) return;
    emit('toast', { text: '有些東西沒有下載完，畫面可能會缺東西', async again() {
      retrying = true;
      emit('toast', { text: '重新下載中…', ms: 30000 });
      try {
        await missing.refetch();              // 先確定抓得到才重載：網路還沒好就維持現在的畫面，照樣能走
        await viewer.retry3d();
      } catch (e) {
        console.warn('[main] 重試沒有成功', e);
      }
      retrying = false;
      document.documentElement.dataset.view = viewer.in3d ? '3d' : 'pano';
      emit('nodechange', { id: current, node: tour.nodes[current] });      // 還是缺的話會再說一次
      showFallback();
    } });
  }
  onGiveUp(tellMissing);
  on('nodechange', () => { if (viewer.in3d) tellMissing(); else missing.clear(); });

  // 在 3D 空間裡走到另一個站點：沒有過場。同一個空間內只改網址、不增加上一頁紀錄，走進另一個空間才增加
  function enterStation(id) {
    const sameSpace = tour.nodes[current].space === tour.nodes[id].space;
    emit('info:closeall');
    router.writeLocation(tour.id, id, sameSpace ? 'replace' : 'push');
    current = id;
    document.documentElement.dataset.node = id;
    emit('nodechange', { id, node: tour.nodes[id] });
  }
  on('image:open', () => viewer.halt());

  router.onHistory(l => {
    if (l.tour && l.tour !== tour.id) { location.reload(); return; }
    if (l.node) emit('navigate', { to: l.node, via: 'history', view: l.view === '3d' ? '3d' : 'pano' });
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
