// 編輯模式（?edit=1）：在全景圖上放置／調整出口與資訊點、設定進房視角、換全景圖、
// 新增／刪除 node，存回 tour.json。只在本機用 tools/serve.py 時使用
// （列出可用的全景圖要靠伺服器的目錄清單）。
//
// 規則：不碰 AFRAME / THREE；螢幕 ↔ 座標換算一律透過 viewer 的 pick() / getView() / setView()。
// 所有資料修改都經過 commit()，才會有復原、草稿自動保存、重畫。
import { on, emit } from '../core/events.js';
import { validateTour } from '../core/validate.js';
import { serializeTour, floorLabel, imageUrl } from '../core/tour.js';
import { normYaw, clampPitch } from '../core/angle.js';

const NUDGE = 1, NUDGE_BIG = 5;           // 方向鍵微調的角度（Shift = 大步）
const ID_RE = /^[a-z0-9][a-z0-9_-]*$/;
const UNDO_LIMIT = 200;
const NEW_INFO_TEXT = '（請輸入說明）';
const CLICK_TOLERANCE = 4;                 // 滑鼠移動超過幾 px 就算拖曳轉視角，不算點擊

// 建 DOM 的小工具：h('button', { onclick, class }, '文字', 子元素…)
function h(tag, props = {}, ...children) {
  const e = document.createElement(tag);
  let value;
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'value') value = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat(Infinity)) if (c !== null && c !== undefined && c !== false) e.append(c);
  if (value !== undefined) e.value = value; // select 要等 option 加好再設值
  return e;
}

const fmtView = v => (v ? `${v.yaw}° / ${v.pitch || 0}°` : '（未設定）');

export async function initEditor({ tour, viewer }) {
  document.head.append(h('link', { rel: 'stylesheet', href: 'css/editor.css' }));
  document.body.classList.add('editing');

  const draftKey = `myMetaverse:editor-draft:${tour.id}`;
  let savedText = serializeTour(tour);     // 目前檔案的內容，用來判斷有沒有未儲存的變更
  const panos = await listPanos(tour);
  const uploader = await findUploader();   // null：這個伺服器沒有上傳功能（例如公開網站），不顯示上傳按鈕
  const st = { current: null, sel: null, placing: null, focus: null, fileHandle: null, uploading: null, uploadError: null };
  const undoStack = [], redoStack = [];
  let lastCoalesce = null, lastCoalesceAt = 0;

  restoreDraft();

  const panel = h('div', { id: 'editorPanel' });
  const viewReadout = h('span', { class: 'ed-view' });
  document.body.append(panel);
  setInterval(() => { viewReadout.textContent = '目前視角（畫面中央 ＋）：' + fmtView(viewer.getView()); }, 200);

  // ---------- 資料存取 ----------
  const node = () => tour.nodes[st.current];
  const listOf = kind => (kind === 'exit' ? node().exits : node().infos) || [];
  const selItem = () => (st.sel && node() ? listOf(st.sel.kind)[st.sel.index] : null);
  const isSel = (kind, i) => st.sel && st.sel.kind === kind && st.sel.index === i;
  const usedBy = panoId => Object.keys(tour.nodes).filter(id => tour.nodes[id].pano === panoId);

  function replaceTour(data) {
    for (const k of Object.keys(tour)) delete tour[k];
    Object.assign(tour, data);
  }

  function nodeOptions(exclude) {
    const order = tour.floors.map(f => f.id);
    return Object.entries(tour.nodes)
      .filter(([id]) => id !== exclude)
      .sort(([, a], [, b]) => order.indexOf(a.floor) - order.indexOf(b.floor) || a.label.localeCompare(b.label, 'zh-Hant'))
      .map(([id, n]) => [id, `${floorLabel(tour, n.floor)} ${n.label}`]);
  }

  // ---------- 草稿（防止重新整理丟掉編輯） ----------
  function saveDraft() {
    const text = serializeTour(tour);
    if (text === savedText) localStorage.removeItem(draftKey);
    else localStorage.setItem(draftKey, JSON.stringify({ text, at: Date.now() }));
  }
  function restoreDraft() {
    let d = null;
    try { d = JSON.parse(localStorage.getItem(draftKey)); } catch { /* 壞掉的草稿當作沒有 */ }
    if (!d || !d.text) return;
    if (d.text === savedText) { localStorage.removeItem(draftKey); return; }
    if (confirm(`有 ${new Date(d.at).toLocaleString()} 未儲存的編輯草稿，要恢復嗎？\n（取消會丟掉這份草稿）`)) {
      replaceTour(JSON.parse(d.text));
    } else {
      localStorage.removeItem(draftKey);
    }
  }

  // ---------- 修改、復原 ----------
  // coalesce：同一個 key 在 1.5 秒內的連續修改（例如按住方向鍵）只記一筆復原
  function commit(fn, { coalesce, reloadPano } = {}) {
    const now = Date.now();
    if (!(coalesce && coalesce === lastCoalesce && now - lastCoalesceAt < 1500)) {
      undoStack.push(JSON.stringify(tour));
      if (undoStack.length > UNDO_LIMIT) undoStack.shift();
    }
    lastCoalesce = coalesce || null;
    lastCoalesceAt = now;
    redoStack.length = 0;
    fn();
    afterChange(reloadPano);
  }

  function afterChange(reloadPano) {
    saveDraft();
    if (node()) {
      if (reloadPano) viewer.reload().then(() => viewer.refresh(st.sel));
      else viewer.refresh(st.sel);
    }
    render();
  }

  function restoreFrom(from, to) {
    if (!from.length) return;
    const prevPano = node() && node().pano;
    to.push(JSON.stringify(tour));
    replaceTour(JSON.parse(from.pop()));
    lastCoalesce = null;
    st.placing = null;
    if (!node()) {            // 目前的 node 在這一步不存在
      st.sel = null;
      saveDraft();
      emit('navigate', { to: tour.start, via: 'teleport' });
      return;
    }
    if (!selItem()) st.sel = null;
    afterChange(node().pano !== prevPano);
  }
  const undo = () => restoreFrom(undoStack, redoStack);
  const redo = () => restoreFrom(redoStack, undoStack);

  // ---------- 操作 ----------
  function select(kind, index) {
    st.sel = isSel(kind, index) ? null : { kind, index };
    st.placing = null;
    viewer.refresh(st.sel);
    render();
  }

  function place(kind, index, to) {
    st.placing = { kind, index, to };
    render();
  }

  function cancel() {
    st.placing = null;
    st.sel = null;
    viewer.refresh(null);
    render();
  }

  function removeSelected() {
    const { kind, index } = st.sel;
    commit(() => { listOf(kind).splice(index, 1); st.sel = null; });
  }

  function walk(index) {
    const ex = (node().exits || [])[index];
    if (ex) emit('navigate', { to: ex.to, via: 'exit', arriveView: ex.arriveView });
  }

  function onPick(p) {
    const pl = st.placing;
    if (pl) {
      st.placing = null;
      commit(() => {
        const n = node();
        if (pl.kind === 'new-exit') {
          (n.exits = n.exits || []).push({ to: pl.to, kind: 'door', yaw: p.yaw, pitch: p.pitch });
          st.sel = { kind: 'exit', index: n.exits.length - 1 };
        } else if (pl.kind === 'new-info') {
          (n.infos = n.infos || []).push({ type: 'text', yaw: p.yaw, pitch: p.pitch, text: NEW_INFO_TEXT });
          st.sel = { kind: 'info', index: n.infos.length - 1 };
          st.focus = '#edInfoText';
        } else {
          const it = listOf(pl.kind)[pl.index];
          it.yaw = p.yaw;
          it.pitch = p.pitch;
          st.sel = { kind: pl.kind, index: pl.index };
        }
      });
      return;
    }
    if (p.hit) { select(p.hit.kind, p.hit.index); return; }
    cancel();
    emit('toast', `yaw ${p.yaw}° / pitch ${p.pitch}°`);
  }

  // 新 node 的 id 自動取「樓層-編號」（如 2f-3）：id 會出現在網址、發佈後不能改名，
  // 所以只用英數；給人看的名稱另外輸入，可以用中文、之後也能改。
  function newNodeId(floor) {
    const base = ID_RE.test(floor || '') ? floor : 'node';
    let i = 1;
    while (tour.nodes[`${base}-${i}`]) i++;
    return `${base}-${i}`;
  }

  function addNode() {
    const label = (prompt('新 node 的名稱（可以用中文，之後也能改）：', '') || '').trim();
    if (!label) return;
    const from = st.current, n = node();
    const id = newNodeId(n.floor);
    const pano = panos.find(p => !usedBy(p).length) || n.pano;
    commit(() => {
      // 先互相連一個出口（位置是佔位，進去後再調整），新 node 才不會走不到
      tour.nodes[id] = {
        label, floor: n.floor, pano,
        initialView: { yaw: 0, pitch: 0 },
        exits: [{ to: from, kind: 'door', yaw: 180, pitch: 6 }],
      };
      (n.exits = n.exits || []).push({ to: id, kind: 'door', yaw: viewer.getView().yaw, pitch: 6 });
    });
    // 換房過場會清掉 toast，所以進到新 node 之後才提示
    const off = on('nodechange', ({ id: now }) => {
      if (now !== id) return;
      off();
      emit('toast', `已新增「${label}」（id：${id}），並與原本的 node 互相連一個出口（位置待調整）`);
    });
    emit('navigate', { to: id, via: 'teleport' });
  }

  function deleteNode() {
    const id = st.current;
    if (id === tour.start) { alert('不能刪除起點。先把別的 node 設為起點。'); return; }
    if (!confirm(`刪除「${node().label}」？所有通往它的出口也會一起刪除。（可以復原）`)) return;
    const back = (node().exits || []).map(e => e.to).find(t => t !== id && tour.nodes[t]) || tour.start;
    commit(() => {
      delete tour.nodes[id];
      for (const n of Object.values(tour.nodes)) if (n.exits) n.exits = n.exits.filter(e => e.to !== id);
    });
    emit('navigate', { to: back, via: 'teleport' });
  }

  // ---------- 資訊點圖片 ----------
  // 選檔用的 input 不放在面板裡：面板每次重畫都會重建
  const fileInput = h('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp', id: 'edImageFile', hidden: true });
  let uploadTarget = null;
  document.body.append(fileInput);
  fileInput.addEventListener('change', () => {
    const file = fileInput.files[0];
    fileInput.value = '';          // 之後選同一個檔案也會觸發
    if (file && uploadTarget) upload(file, uploadTarget);
  });

  function chooseImage(info) {
    uploadTarget = info;
    fileInput.click();
  }

  async function upload(file, info) {
    if (st.uploading) return;
    const fail = message => { st.uploadError = { info, message }; };
    st.uploadError = null;
    if (file.size > uploader.maxBytes) {
      fail(`檔案太大（上限 ${Math.round(uploader.maxBytes / 1048576)} MB）`);
      render();
      return;
    }
    st.uploading = info;
    render();
    let image = null;
    try {
      const r = await fetch('__edit/images?tour=' + encodeURIComponent(tour.id), {
        method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file,
      });
      const j = await r.json().catch(() => ({}));
      if (r.ok && j.image) image = j.image;
      else fail(j.error || `上傳失敗（HTTP ${r.status}）`);
    } catch {
      fail('連不到本機伺服器。請確認「編輯.bat」的黑色視窗還開著，再試一次');
    }
    st.uploading = null;
    if (!image) { render(); return; }
    // 上傳中資訊點可能被刪除，或因為復原／重做換成新的物件：不要寫到別的資訊點上
    if (!Object.values(tour.nodes).some(n => (n.infos || []).includes(info))) {
      emit('toast', '上傳期間資訊點有變動，圖片沒有套用，請再選一次');
      render();
      return;
    }
    commit(() => { info.image = image; });
    emit('toast', '圖片已加入，記得按「儲存」');
  }

  // 同一張圖重複使用同一個預覽元素：面板重畫時不會閃爍或重新下載
  let preview = { url: null, el: null };
  function imagePreview(url) {
    if (preview.url !== url) {
      const img = h('img', { alt: '資訊點圖片預覽', class: 'ed-image' }), el = h('div', { id: 'edImagePreview' }, img);
      img.addEventListener('error', () => el.replaceChildren(h('span', { class: 'ed-err' }, '圖片載不到（檔案不在專案裡，或已經損壞）')));
      img.src = url;
      preview = { url, el };
    }
    return preview.el;
  }

  function imageField(info) {
    const busy = st.uploading === info, failed = st.uploadError && st.uploadError.info === info;
    if (!uploader && !info.image) return null;
    return field('圖片',
      info.image ? imagePreview(imageUrl(tour, info.image)) : null,
      h('div', { class: 'ed-row' },
        uploader && uploader.ready ? h('button', { id: 'edImageUpload', disabled: !!st.uploading, onclick: () => chooseImage(info) },
          busy ? '上傳中…' : info.image ? '更換圖片…' : '🖼 上傳圖片…') : null,
        info.image ? h('button', {
          id: 'edImageRemove', class: 'danger', disabled: busy, title: '只從資訊點拿掉，圖檔會留在專案資料夾',
          onclick: () => commit(() => { delete info.image; if (!info.text) info.text = NEW_INFO_TEXT; }),
        }, '移除圖片') : null),
      uploader && !uploader.ready ? h('div', { id: 'edImageHelp', class: 'ed-warn' },
        '這台電腦的 Python 少了處理圖片的套件「Pillow」，或版本太舊，所以不能上傳圖片；其他編輯功能照常。'
        + '安裝方式：打開「命令提示字元」，輸入 python -m pip install --upgrade Pillow，完成後重新雙擊「編輯.bat」。') : null,
      failed ? h('div', { id: 'edImageError', class: 'ed-err' }, '✖ ' + st.uploadError.message) : null);
  }

  // ---------- 儲存 ----------
  async function save() {
    const text = serializeTour(tour);
    if (window.showSaveFilePicker) {
      try {
        if (!st.fileHandle) {
          st.fileHandle = await window.showSaveFilePicker({
            suggestedName: 'tour.json',
            types: [{ description: 'tour.json', accept: { 'application/json': ['.json'] } }],
          });
        }
        const w = await st.fileHandle.createWritable();
        await w.write(text);
        await w.close();
        savedText = text;
        saveDraft();
        render();
        emit('toast', '已儲存到 ' + st.fileHandle.name);
        return;
      } catch (e) {
        if (e.name === 'AbortError') return;
        console.warn('[editor] 無法直接寫檔，改用下載', e);
      }
    }
    download(text);
  }

  function download(text) {
    const a = h('a', { href: URL.createObjectURL(new Blob([text], { type: 'application/json' })), download: 'tour.json' });
    a.click();
    URL.revokeObjectURL(a.href);
    emit('toast', '已下載 tour.json，請覆蓋 site/tours/' + tour.id + '/tour.json');
  }

  // ---------- 畫面 ----------
  const section = (title, ...children) => h('div', { class: 'ed-sec' }, h('h4', {}, title), ...children);
  const field = (name, ...controls) => h('div', { class: 'ed-field' }, h('label', {}, name), ...controls);
  const selectBox = (options, value, onChange, props = {}) =>
    h('select', { ...props, value, onchange: onChange ? e => onChange(e.target.value) : undefined },
      options.map(([v, t]) => h('option', { value: v }, t)));
  const num = (value, onChange) => h('input', {
    type: 'number', step: '0.1', value,
    onchange: e => { const v = parseFloat(e.target.value); if (Number.isFinite(v)) onChange(v); },
  });

  function header() {
    const dirty = serializeTour(tour) !== savedText;
    const pl = st.placing;
    let hint = null;
    if (pl) {
      const what = pl.kind === 'new-exit' ? `通往「${tour.nodes[pl.to].label}」的新出口`
        : pl.kind === 'new-info' ? '新的資訊點' : '選取的熱區';
      hint = h('div', { class: 'ed-placing' }, `📍 點全景圖放置${what}（Esc 取消）`);
    }
    return h('div', { class: 'ed-head' },
      h('b', {}, '✏️ 編輯模式'),
      h('span', { class: dirty ? 'ed-dirty' : 'ed-clean' }, dirty ? '● 未儲存' : '已儲存'),
      h('div', { class: 'ed-row' },
        h('button', { onclick: save, title: 'Ctrl+S；第一次會問要存到哪個檔案' }, '💾 儲存'),
        h('button', { onclick: () => download(serializeTour(tour)) }, '⬇ 下載'),
        h('button', { onclick: undo, disabled: !undoStack.length, title: '復原（Ctrl+Z）' }, '↶ 復原'),
        h('button', { onclick: redo, disabled: !redoStack.length, title: '重做（Ctrl+Shift+Z）' }, '↷')),
      viewReadout,
      hint);
  }

  function nodeSection(n) {
    const incoming = [];
    for (const from of Object.values(tour.nodes)) {
      for (const ex of from.exits || []) if (ex.to === st.current) incoming.push({ from, ex });
    }
    const panoOptions = panos.map(p => {
      const users = usedBy(p);
      return [p, users.length ? `${p}（${users.join('、')}）` : `${p}（未使用）`];
    });
    return section('這個 node',
      field('id', h('code', {}, st.current),
        tour.start === st.current ? h('span', { class: 'ed-num' }, '（起點）')
          : h('button', { onclick: () => commit(() => { tour.start = st.current; }) }, '設為起點')),
      field('名稱', h('input', {
        type: 'text', value: n.label,
        onchange: e => { const v = e.target.value.trim(); if (v) commit(() => { n.label = v; }); },
      })),
      field('樓層', selectBox(tour.floors.map(f => [f.id, f.label]), n.floor, v => commit(() => { n.floor = v; }))),
      field('房間', h('input', {
        type: 'text', value: n.room || '', placeholder: '選填：同一間房的多個拍攝點用同一個名稱',
        onchange: e => commit(() => { const v = e.target.value.trim(); if (v) n.room = v; else delete n.room; }),
      })),
      field('全景圖', selectBox(panoOptions, n.pano, v => commit(() => { n.pano = v; }, { reloadPano: true }), { id: 'edPano' })),
      field('進房視角', h('span', {}, fmtView(n.initialView)),
        h('button', { onclick: () => commit(() => { n.initialView = viewer.getView(); }) }, '設為目前視角'),
        n.initialView ? h('button', { onclick: () => viewer.setView(n.initialView) }, '看') : null),
      incoming.length ? h('details', { class: 'ed-sub' },
        h('summary', {}, `走進來時的視角（${incoming.filter(x => x.ex.arriveView).length}/${incoming.length} 已設定）`),
        h('div', { class: 'ed-num' }, '從別的 node 走出口進來時，面向哪裡。未設定就用上面的進房視角。'),
        incoming.map(({ from, ex }) => h('div', { class: 'ed-field' },
          h('label', {}, `從「${from.label}」`), h('span', {}, ex.arriveView ? fmtView(ex.arriveView) : '—'),
          h('button', { onclick: () => commit(() => { ex.arriveView = viewer.getView(); }) }, '設為目前視角'),
          ex.arriveView ? h('button', { onclick: () => commit(() => { delete ex.arriveView; }) }, '清除') : null))) : null,
      h('div', { class: 'ed-row' },
        h('button', { onclick: addNode }, '＋ 新增 node'),
        h('button', { class: 'danger', onclick: deleteNode }, '刪除這個 node')));
  }

  function exitsSection(n) {
    const exits = n.exits || [];
    const others = nodeOptions(st.current);
    return section(`出口（${exits.length}）`,
      exits.map((ex, i) => {
        const target = tour.nodes[ex.to];
        const row = h('div', { class: 'ed-item' + (isSel('exit', i) ? ' sel' : ''), 'data-exit': i, onclick: () => select('exit', i) },
          `${ex.kind === 'stairs' ? '🪜' : '🚪'} → ${target ? target.label : ex.to} `,
          h('span', { class: 'ed-num' }, `${ex.yaw}° / ${ex.pitch || 0}°`));
        if (!isSel('exit', i)) return row;
        return [row, h('div', { class: 'ed-detail' },
          field('目標', selectBox(nodeOptions(st.current), ex.to, v => commit(() => { ex.to = v; }))),
          field('類型', selectBox([['door', '門'], ['stairs', '樓梯']], ex.kind || 'door', v => commit(() => { ex.kind = v; }))),
          field('yaw/pitch',
            num(ex.yaw, v => commit(() => { ex.yaw = normYaw(v); })),
            num(ex.pitch || 0, v => commit(() => { ex.pitch = clampPitch(v); }))),
          h('div', { class: 'ed-row' },
            h('button', { onclick: () => place('exit', i), id: 'edPlace' }, '📍 點全景圖放置'),
            h('button', { onclick: () => walk(i) }, '走進去'),
            h('button', { class: 'danger', onclick: removeSelected }, '刪除')))];
      }),
      others.length ? h('div', { class: 'ed-row' },
        selectBox(others, others[0][0], null, { id: 'edNewExitTo' }),
        h('button', { onclick: () => place('new-exit', null, panel.querySelector('#edNewExitTo').value) }, '＋ 新增出口')) : null);
  }

  function infosSection(n) {
    const infos = n.infos || [];
    return section(`資訊點（${infos.length}）`,
      infos.map((info, i) => {
        const row = h('div', { class: 'ed-item' + (isSel('info', i) ? ' sel' : ''), onclick: () => select('info', i) },
          (info.image ? 'ⓘ 🖼 ' : 'ⓘ ') + (info.text || '').slice(0, 18) + ((info.text || '').length > 18 ? '…' : ''), ' ',
          h('span', { class: 'ed-num' }, `${info.yaw}° / ${info.pitch || 0}°`));
        if (!isSel('info', i)) return row;
        return [row, h('div', { class: 'ed-detail' },
          field('內容', h('textarea', {
            id: 'edInfoText', rows: 3, value: info.text || '', placeholder: info.image ? '選填：可以只有圖片' : '',
            onchange: e => commit(() => { if (e.target.value.trim()) info.text = e.target.value; else delete info.text; }),
          })),
          imageField(info),
          field('yaw/pitch',
            num(info.yaw, v => commit(() => { info.yaw = normYaw(v); })),
            num(info.pitch || 0, v => commit(() => { info.pitch = clampPitch(v); }))),
          h('div', { class: 'ed-row' },
            h('button', { onclick: () => place('info', i) }, '📍 點全景圖放置'),
            h('button', { class: 'danger', onclick: removeSelected }, '刪除')))];
      }),
      h('div', { class: 'ed-row' }, h('button', { onclick: () => place('new-info') }, '＋ 新增資訊點')));
  }

  function validationSection() {
    const { errors, warnings } = validateTour(tour);
    return h('details', { class: 'ed-sec', open: errors.length > 0 },
      h('summary', {}, h('b', {}, '資料檢查 '),
        h('span', { class: errors.length ? 'ed-err' : 'ed-num' }, `錯誤 ${errors.length}`), '・',
        h('span', { class: warnings.length ? 'ed-warn' : 'ed-num' }, `警告 ${warnings.length}`)),
      h('div', { class: 'ed-msgs' },
        errors.map(m => h('div', { class: 'ed-err' }, '✖ ' + m)),
        warnings.map(m => h('div', { class: 'ed-warn' }, '⚠ ' + m))));
  }

  function helpSection() {
    return h('details', { class: 'ed-sec' }, h('summary', {}, h('b', {}, '操作說明')),
      h('ul', { class: 'ed-help' },
        h('li', {}, '拖曳全景圖：轉視角。點一下：選取熱區，或在「📍 放置」時決定位置。'),
        h('li', {}, '雙擊門：走進去。左上角按鈕可以跳到任何 node。'),
        h('li', {}, '選取後：方向鍵微調 1°（Shift 5°），Delete 刪除，Esc 取消。'),
        h('li', {}, 'Ctrl+Z 復原、Ctrl+Shift+Z 重做、Ctrl+S 儲存。'),
        h('li', {}, '儲存：第一次請選 site/tours/' + tour.id + '/tour.json 覆蓋（之後直接寫入）。未儲存的修改會自動留草稿。'),
        uploader ? h('li', {}, '資訊點可以附一張圖片（JPG、PNG、WebP）：選取資訊點 → 上傳圖片 → 儲存。') : null,
        h('li', {}, '「設為目前視角」記錄的是畫面中央 ＋ 的方向。')));
  }

  // 在面板裡按住滑鼠時先不重畫：輸入框失焦會觸發 change → 重畫，按鈕被換掉，那一下點擊就會失效
  let pressing = false, renderLater = false;
  panel.addEventListener('pointerdown', e => { pressing = !!e.target.closest('button, .ed-item'); });
  for (const t of ['pointerup', 'pointercancel']) {
    window.addEventListener(t, () => setTimeout(() => {   // 等 click 處理完
      pressing = false;
      if (renderLater) render();
    }));
  }

  function render() {
    if (pressing) { renderLater = true; return; }
    renderLater = false;
    const n = node();
    panel.replaceChildren(
      header(),
      n ? nodeSection(n) : h('p', {}, '載入中…'),
      n ? exitsSection(n) : null,
      n ? infosSection(n) : null,
      validationSection(),
      helpSection());
    if (st.focus) {
      const f = panel.querySelector(st.focus);
      st.focus = null;
      if (f) { f.focus(); f.select(); }
    }
  }

  // ---------- 事件 ----------
  on('nodechange', ({ id }) => {
    st.current = id;
    st.sel = null;
    st.placing = null;
    render();
  });

  const canvas = viewer.canvas;
  let down = null;
  canvas.addEventListener('mousedown', e => { down = { x: e.clientX, y: e.clientY }; });
  canvas.addEventListener('mouseup', e => {
    if (!down || !node()) return;
    const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
    down = null;
    if (moved <= CLICK_TOLERANCE) onPick(viewer.pick(e.clientX, e.clientY));
  });
  canvas.addEventListener('dblclick', e => {
    const p = viewer.pick(e.clientX, e.clientY);
    if (p.hit && p.hit.kind === 'exit') walk(p.hit.index);
  });

  document.addEventListener('keydown', e => {
    if (e.target.closest && e.target.closest('input, textarea, select')) return;
    const mod = e.ctrlKey || e.metaKey, key = e.key.toLowerCase();
    if (mod && key === 'z') { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
    if (mod && key === 'y') { e.preventDefault(); redo(); return; }
    if (mod && key === 's') { e.preventDefault(); save(); return; }
    if (e.key === 'Escape') { cancel(); return; }
    const it = selItem();
    if (!it) return;
    if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); removeSelected(); return; }
    const step = e.shiftKey ? NUDGE_BIG : NUDGE;
    const d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] }[e.key];
    if (!d) return;
    e.preventDefault();
    commit(() => { it.yaw = normYaw(it.yaw + d[0]); it.pitch = clampPitch((it.pitch || 0) + d[1]); },
      { coalesce: `nudge:${st.current}:${st.sel.kind}:${st.sel.index}` });
  });

  render();
}

// 問伺服器能不能上傳圖片：tools/serve.py --edit 會在回應加標頭，其他伺服器沒有就回傳 null
async function findUploader() {
  try {
    const r = await fetch('tours/index.json', { method: 'HEAD', cache: 'no-store' });
    const state = r.headers.get('X-Edit-Upload');
    return state ? { ready: state === 'ready', maxBytes: Number(r.headers.get('X-Edit-Upload-Max')) } : null;
  } catch { return null; }
}

// 從 http.server 的目錄清單找出所有全景圖 id；拿不到就只列 tour.json 用到的
async function listPanos(tour) {
  const used = [...new Set(Object.values(tour.nodes).map(n => n.pano))];
  try {
    const r = await fetch(`tours/${encodeURIComponent(tour.id)}/pano/`);
    const html = await r.text();
    const ids = new Set();
    for (const m of html.matchAll(/href="([^"]+)"/g)) {
      const f = decodeURIComponent(m[1]).match(/^(.+)@(2k|4k)\.webp$/);
      if (f) ids.add(f[1]);
    }
    if (ids.size) return [...ids].sort();
  } catch { /* 不是 http.server（例如 GitHub Pages）就沒有目錄清單 */ }
  return used.sort();
}
