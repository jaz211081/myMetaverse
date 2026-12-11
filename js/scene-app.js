/* 榜's World — 資料驅動單頁場景
 * 依賴 A-Frame；設定在 js/rooms.js (ROOMS / HOUSE_INFO / AI_CONFIG)
 */
(function () {
  const SCENE = document.querySelector('a-scene');
  const world = document.getElementById('world');      // 每房內容容器
  const loader = document.getElementById('loader');
  const toast = document.getElementById('toast');
  const fade = document.getElementById('fade');
  const cam = document.querySelector('#camera');
  let currentRoom = null;
  let skyYaw = 0;
  let busy = false;

  const FLOOR_ORDER = ['戶外', '1F', '2F', '3F', '4F'];
  const DOOR_ICON = 'images/door-icon.png';

  function el(tag, attrs, children) {
    const e = document.createElement(tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    (children || []).forEach(c => e.appendChild(c));
    return e;
  }

  // ---------- 中文標籤 ----------
  // A-Frame 內建 text 字型沒有中文字，會整個不顯示；改用 canvas 畫字做貼圖。
  // 用系統字型，也省掉從 CDN 載 msdf 字型。
  AFRAME.registerComponent('cjk-label', {
    schema: {
      value: { type: 'string' },
      height: { default: 0.14 },   // 世界座標中的字高
      color: { default: '#fff' },
      outline: { default: '#000' },
    },
    update() {
      this.remove();
      const d = this.data, px = 64, pad = 14;
      const font = 'bold ' + px + 'px "Microsoft JhengHei","PingFang TC","Noto Sans TC",sans-serif';
      const c = document.createElement('canvas');
      const ctx = c.getContext('2d');
      ctx.font = font;
      c.width = Math.ceil(ctx.measureText(d.value).width) + pad * 2;
      c.height = px + pad * 2;
      ctx.font = font; // 改 canvas 尺寸會重設 context
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
      if (d.outline) { ctx.lineWidth = 10; ctx.strokeStyle = d.outline; ctx.strokeText(d.value, c.width / 2, c.height / 2); }
      ctx.fillStyle = d.color; ctx.fillText(d.value, c.width / 2, c.height / 2);
      const tex = new THREE.CanvasTexture(c);
      tex.colorSpace = THREE.SRGBColorSpace;
      const mesh = new THREE.Mesh(
        new THREE.PlaneGeometry(d.height * c.width / c.height, d.height),
        new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false }));
      this.el.setObject3D('cjk', mesh);
    },
    remove() {
      const m = this.el.getObject3D('cjk');
      if (!m) return;
      m.geometry.dispose(); m.material.map.dispose(); m.material.dispose();
      this.el.removeObject3D('cjk');
    },
  });
  function label(value, attrs, height) {
    const e = el('a-entity', attrs);
    e.setAttribute('cjk-label', { value: value, height: height || 0.14 });
    return e;
  }
  // 放在 (sin(yaw)cos(p), sin(p), -cos(yaw)cos(p)) 的平面，要面向原點(相機)的旋轉
  const faceCam = (yaw, pitch) => (pitch || 0) + ' ' + (-yaw) + ' 0';

  // hover 放大：A-Frame 1.x 的 animation 元件（<a-animation> 在 0.9 已移除）
  function hoverScale(k) {
    return {
      'animation__enter': 'property: scale; to: ' + k + ' ' + k + ' ' + k + '; dur: 150; startEvents: mouseenter',
      'animation__leave': 'property: scale; to: 1 1 1; dur: 150; startEvents: mouseleave',
    };
  }

  function showToast(msg, ms) {
    toast.textContent = msg;
    toast.classList.add('show');
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => toast.classList.remove('show'), ms || 1500);
  }

  // ---------- 過場：穿門推進＋淡出 ----------
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const ease = p => (p < .5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2);
  function tween(dur, fn) {
    return new Promise(res => {
      const t0 = performance.now();
      (function step() {
        const p = Math.min(1, (performance.now() - t0) / dur);
        fn(p);
        if (p < 1) requestAnimationFrame(step); else res();
      })();
    });
  }
  const FOV = 75; // 與 scene.html 的 camera="fov: 75" 一致
  // zoom=true：穿門推進（FOV 縮小像走近門口）＋淡出；false：純淡入淡出
  // history: 'push'（一般換房，可按上一頁返回）| 'replace'（啟動）| 'none'（由上一頁/下一頁觸發）
  async function enterRoom(roomId, zoom, histMode) {
    if (busy || roomId === currentRoom || !ROOMS[roomId]) return;
    busy = true;
    setURL(roomId, histMode || 'push'); // 點下去就寫網址，過場中按上一頁才不會被覆蓋
    hideInfo();
    toast.classList.remove('show');
    const zoomFwd = zoom ? tween(560, p => cam.setAttribute('camera', 'fov', FOV - 42 * ease(p))) : wait(360);
    fade.classList.add('on');
    await Promise.all([zoomFwd, wait(340)]);
    await goTo(roomId, 'none');
    if (zoom) {
      await tween(420, p => cam.setAttribute('camera', 'fov', 33 + (FOV - 33) * ease(p)));
    } else {
      cam.setAttribute('camera', 'fov', FOV);
    }
    fade.classList.remove('on');
    busy = false;
    syncFromURL(); // 過場中若按了上一頁，結束後補跳到網址指定的房間
  }

  // ---------- 網址 / 上一頁 ----------
  function roomFromURL() {
    return new URLSearchParams(location.search).get('room');
  }
  function setURL(roomId, mode) {
    if (mode === 'none') return;
    const u = new URL(location.href);
    u.searchParams.set('room', roomId);
    if (mode === 'push') history.pushState({ room: roomId }, '', u);
    else history.replaceState({ room: roomId }, '', u);
  }
  function syncFromURL() {
    const want = roomFromURL();
    if (want && want !== currentRoom && ROOMS[want]) enterRoom(want, false, 'none');
  }
  window.addEventListener('popstate', syncFromURL);

  // ---------- 房間構建 ----------
  let skyTex = null; // 目前天空球的 THREE 貼圖；換房時 dispose 釋放 GPU 記憶體
  function goTo(roomId, historyMode) {
    return new Promise(resolve => {
    const room = ROOMS[roomId];
    if (!room) { showToast('找不到房間 ' + roomId); resolve(); return; }
    currentRoom = roomId;
    setURL(roomId, historyMode || 'replace');
    skyYaw = room.rotation || 0;
    world.innerHTML = '';
    if (skyTex) { skyTex.dispose(); skyTex = null; }

    // 天空球（先預載再掛上，避免半張圖）
    loader.classList.add('on');
    loader.textContent = '載入「' + room.label + '」…';
    const url = 'images/web/' + room.sky + '.webp';
    const img = new Image();
    img.src = url;
    img.decode().catch(() => {}).then(() => {
      if (currentRoom !== roomId) { resolve(); return; } // 載入中已切到別的房間

      // 注意：a-sky 直接給 .webp URL 會被 A-Frame 認成 video，
      // 所以預載好 img 後直接掛 THREE texture 給 sky 的 mesh
      const tex = new THREE.Texture(img);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.needsUpdate = true;
      skyTex = tex;
      const sky = el('a-sky', { rotation: '0 ' + skyYaw + ' 0' });
      sky.addEventListener('loaded', () => {
        const mesh = sky.getObject3D('mesh');
        if (mesh) { mesh.material.map = tex; mesh.material.needsUpdate = true; }
      });
      world.appendChild(sky);
      loader.classList.remove('on');
      showToast(room.label);
      resolve();
    });

    // 房間名稱（環繞上方）
    world.appendChild(label(room.label, { position: '0 1.4 -3' }, 0.26));

    // 出口熱區
    const exits = room.exits || [];
    exits.forEach((ex, i) => {
      let yaw = ex.yaw;
      if (yaw == null) yaw = (360 / exits.length) * i; // 未指定就環繞平均排
      const yawR = yaw * Math.PI / 180, d = 2.0;
      const e = el('a-image', {
        src: DOOR_ICON,
        position: (Math.sin(yawR) * d).toFixed(2) + ' 0.22 ' + (-Math.cos(yawR) * d).toFixed(2),
        rotation: faceCam(yaw),
        width: 0.5, height: 0.875,
        class: 'hotspot',
        ...hoverScale(1.5), // hover 放大
      });
      e.addEventListener('click', () => enterRoom(ex.to, true)); // 穿門推進＋淡出
      world.appendChild(e);

      // 出口文字標籤（門下方）
      world.appendChild(label(ROOMS[ex.to] ? ROOMS[ex.to].label : ex.to, {
        position: (Math.sin(yawR) * d).toFixed(2) + ' -0.38 ' + (-Math.cos(yawR) * d).toFixed(2),
        rotation: faceCam(yaw),
      }));
    });

    // 資訊熱區
    (room.infos || []).forEach(info => {
      const yawR = info.yaw * Math.PI / 180, pR = (info.pitch || 0) * Math.PI / 180, d = 2.4;
      const pos = [
        (Math.sin(yawR) * Math.cos(pR) * d).toFixed(2),
        (Math.sin(pR) * d).toFixed(2),
        (-Math.cos(yawR) * Math.cos(pR) * d).toFixed(2),
      ].join(' ');
      const g = el('a-entity', {
        position: pos, rotation: faceCam(info.yaw, info.pitch),
        class: 'hotspot', ...hoverScale(1.4) });
      g.appendChild(el('a-circle', { radius: 0.09, color: '#1497b8', opacity: 0.9 }));
      g.appendChild(label('i', { position: '0 0 0.01' }, 0.13));
      g.addEventListener('click', () => openInfo(info.text));
      world.appendChild(g);
    });

    // 預載相鄰房間（效能：換房無感）。只保留相鄰房間的圖，避免快取無限增長
    const nextCache = {};
    exits.forEach(ex => {
      const r = ROOMS[ex.to];
      if (!r || nextCache[r.sky]) return;
      let im = goTo._cache[r.sky];
      if (!im) { im = new Image(); im.src = 'images/web/' + r.sky + '.webp'; }
      nextCache[r.sky] = im;
    });
    goTo._cache = nextCache;
    buildTeleportPanel();
    });
  }
  goTo._cache = {};

  // ---------- 資訊視窗 ----------
  const infoWin = document.getElementById('infoWindow');
  function hideInfo() { infoWin.style.display = 'none'; }
  function openInfo(text) {
    document.getElementById('infoContent').textContent = text;
    infoWin.style.display = 'block';
  }
  window.closeInfo = function () { infoWin.style.display = 'none'; };

  // ---------- 左上角：跳躍地圖 ----------
  const tpBtn = document.getElementById('teleportBtn');
  const tpPanel = document.getElementById('teleportPanel');
  tpBtn.addEventListener('click', () => {
    tpPanel.classList.toggle('open');
    if (tpPanel.classList.contains('open')) buildTeleportPanel();
  });

  function buildTeleportPanel() {
    const box = document.getElementById('teleportBody');
    if (!box) return;
    box.innerHTML = '';
    FLOOR_ORDER.forEach(fl => {
      const ids = Object.keys(ROOMS).filter(id => ROOMS[id].floor === fl);
      if (!ids.length) return;
      const h = document.createElement('div');
      h.className = 'tp-floor';
      h.textContent = fl;
      box.appendChild(h);
      const grid = document.createElement('div');
      grid.className = 'tp-grid';
      ids.forEach(id => {
        const b = document.createElement('button');
        b.className = 'tp-room' + (id === currentRoom ? ' here' : '');
        b.textContent = ROOMS[id].label;
        b.addEventListener('click', () => { enterRoom(id, false); tpPanel.classList.remove('open'); });
        grid.appendChild(b);
      });
      box.appendChild(grid);
    });
  }

  // ---------- 右下角：AI 聊天 ----------
  const aiBtn = document.getElementById('aiBtn');
  const aiWin = document.getElementById('aiWindow');
  const aiLog = document.getElementById('aiLog');
  const aiInput = document.getElementById('aiInput');
  aiBtn.addEventListener('click', () => {
    aiWin.classList.toggle('open');
    if (!aiLog.childElementCount) aiSay('你好！我是這棟房子的 AI 導覽，可以問我房間位置、樓層配置之類的問題。');
    if (aiWin.classList.contains('open')) aiInput.focus();
  });
  document.getElementById('aiClose').addEventListener('click', () => aiWin.classList.remove('open'));

  function aiSay(text, who) {
    const d = document.createElement('div');
    d.className = 'ai-msg ' + (who || 'ai');
    d.textContent = text;
    aiLog.appendChild(d);
    aiLog.scrollTop = aiLog.scrollHeight;
    return d;
  }

  function sendChat() {
    const q = aiInput.value.trim();
    if (!q) return;
    aiInput.value = '';
    aiSay(q, 'me');
    const pending = aiSay('思考中…');
    if (AI_CONFIG.endpoint) {
      fetch(AI_CONFIG.endpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(AI_CONFIG.apiKey ? { Authorization: 'Bearer ' + AI_CONFIG.apiKey } : {}),
        },
        body: JSON.stringify({
          model: AI_CONFIG.model,
          messages: [
            { role: 'system', content: '你是「榜\'s World」虛擬房屋的導覽 AI，用繁體中文簡短回答。房子資料：' + HOUSE_INFO + AI_CONFIG.extraSystem },
            { role: 'user', content: q },
          ],
        }),
      })
        .then(r => r.json().catch(() => ({})).then(j => {
          if (!r.ok) throw new Error('HTTP ' + r.status + ((j.error && j.error.message) ? '：' + j.error.message : ''));
          return j;
        }))
        .then(j => { pending.textContent = (j.choices && j.choices[0] && j.choices[0].message && j.choices[0].message.content) || '(API 沒回話)'; })
        .catch(e => { pending.textContent = '呼叫 AI 失敗：' + e.message; });
    } else {
      setTimeout(() => { pending.textContent = localBot(q); }, 200);
    }
  }
  aiInput.addEventListener('keydown', e => { if (e.key === 'Enter') sendChat(); });
  document.getElementById('aiSend').addEventListener('click', sendChat);

  // 離線 fallback：從 HOUSE_INFO 關鍵字搜
  function localBot(q) {
    const tips = [];
    if (/廁|廁所|wc|洗澡|尿|洗手間|衛生間/.test(q)) tips.push('1F、2F、4F 各有一間衛生間，可以用左上角地圖直接跳過去。');
    if (/廚|煮/.test(q)) tips.push('廚房在一樓大廳旁邊，是綠色櫥櫃那間。');
    if (/露臺|曬|曬|洗衣|陽臺|陽臺/.test(q)) tips.push('三樓有綠色草皮露臺可以晾衣，一樓廚房旁也有洗衣工作區，2F 還有一間有陽臺窗的房間。');
    if (/花園|院子|戶外|外面|花/.test(q)) tips.push('一樓有後院花園，從大廳旁的綠蓋走廊出去。');
    if (/和室|榻榻米/.test(q)) tips.push('二樓與三樓各有一間和室（木柱+花磚天花板）。');
    if (/幾樓|樓層|怎走|怎麼走|怎麼走|位置|透天/.test(q)) tips.push('這棟是四層樓透天厝：1F 公共空間、2F 房間與和室、3F 和室/露臺、4F 閣樓。點左上角按鈕可以看到所有房間清單。');
    if (!tips.length) tips.push('離線模式：我目前只認得房子裡的幾個關鍵字（廁所、廚房、露臺、和室、樓層…）。想要真的 AI 對話，在 js/rooms.js 的 AI_CONFIG 填入 endpoint 即可。');
    return tips.join('\n');
  }

  // ---------- 天空球方向微調 [ ] ----------
  document.addEventListener('keydown', e => {
    if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
    if (e.key !== '[' && e.key !== ']') return;
    const step = e.shiftKey ? 45 : 15;
    skyYaw += (e.key === ']' ? step : -step);
    const sky = world.querySelector('a-sky');
    if (sky) sky.setAttribute('rotation', '0 ' + skyYaw + ' 0');
    const room = ROOMS[currentRoom];
    if (room) room.rotation = skyYaw; // 方便照著 Toast 抄回 rooms.js
    showToast('rotation: ' + skyYaw + '（可抄回 rooms.js）');
  });

  // ---------- 啟動 ----------
  const start = roomFromURL();
  goTo(ROOMS[start] ? start : 'outside', 'replace');
})();