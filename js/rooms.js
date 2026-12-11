// ============================================================
// 房間設定表：改這裡就能加/改房間，不用動 HTML/JS
//
// 每個房間：
//   label    : 顯示名稱
//   floor    : 樓層（傳送地圖用）
//   sky      : images/web/ 下的全景圖名（不含 .webp）
//   rotation : 天空球 Y 軸旋轉角度（度）。方向不對就調這個，
//              也可以在場景裡按 [ 和 ] 鍵微調，右下角會顯示數值
//   exits    : 出口熱區。to=目標房間 id, icon='go'|'stair',
//              yaw=水平角度(可不填，自動平均環繞排列)
//   infos    : 資訊熱區。yaw/pitch=位置(度), text=點選後顯示的文字
// ============================================================

const ROOMS = {
  outside: {
    label: '戶外／門口', floor: '戶外', sky: 'v2_123', rotation: 0,
    infos: [{ yaw: 0, pitch: 0, text: '門口停車場。按左上角按鈕可以跳到任何房間。' }],
    exits: [
      { to: 'foyer', icon: 'go', yaw: 0 },
    ],
  },
  foyer: {
    label: '一樓玄關', floor: '1F', sky: 'v2_125', rotation: 0,
    infos: [{ yaw: 0, pitch: 0, text: '一樓玄關，機車停在這裡。' }],
    exits: [
      { to: 'hall1', icon: 'go', yaw: 0 },
      { to: 'outside', icon: 'go', yaw: 180 },
    ],
  },
  hall1: {
    label: '一樓大廳', floor: '1F', sky: 'v2_126', rotation: 0,
    infos: [
      { yaw: 0, pitch: 0, text: '一樓大廳：客廳與餐桌。' },
      { yaw: 120, pitch: 10, text: '樓梯往二樓。' },
    ],
    exits: [
      { to: 'dining', icon: 'go', yaw: -40 },
      { to: 'kitchen', icon: 'go', yaw: 20 },
      { to: 'wc1', icon: 'go', yaw: 70 },
      { to: 'passage', icon: 'go', yaw: 120 },
      { to: 'hall2f', icon: 'stair', yaw: 160 },
    ],
  },
  dining: {
    label: '一樓餐廳', floor: '1F', sky: 'v2_118', rotation: 0,
    infos: [{ yaw: 0, pitch: 0, text: '餐廳與冰箱區域。' }],
    exits: [
      { to: 'hall1', icon: 'go', yaw: 0 },
      { to: 'kitchen', icon: 'go', yaw: 120 },
    ],
  },
  kitchen: {
    label: '一樓廚房', floor: '1F', sky: 'v2_119', rotation: 0,
    infos: [{ yaw: 0, pitch: 0, text: '綠色櫥櫃的廚房。' }],
    exits: [
      { to: 'hall1', icon: 'go', yaw: 0 },
      { to: 'dining', icon: 'go', yaw: 90 },
      { to: 'laundry', icon: 'go', yaw: 180 },
    ],
  },
  laundry: {
    label: '一樓洗衣／工作區', floor: '1F', sky: 'v2_079', rotation: 0,
    infos: [{ yaw: 0, pitch: 0, text: '洗衣與雜物工作區（旁邊有洗衣機特寫：按 [ ] 轉方向看看）。' }],
    exits: [
      { to: 'kitchen', icon: 'go', yaw: 0 },
    ],
  },
  wc1: {
    label: '1F 衛生間', floor: '1F', sky: 'v2_120', rotation: 0,
    exits: [{ to: 'hall1', icon: 'go', yaw: 0 }],
  },
  passage: {
    label: '一樓走廊（綠蓋）', floor: '1F', sky: 'v2_121', rotation: 0,
    exits: [
      { to: 'hall1', icon: 'go', yaw: 0 },
      { to: 'garden', icon: 'go', yaw: 150 },
    ],
  },
  garden: {
    label: '一樓花園', floor: '戶外', sky: 'v2_122', rotation: 0,
    infos: [{ yaw: 0, pitch: 0, text: '一樓後院花園。' }],
    exits: [
      { to: 'passage', icon: 'go', yaw: 0 },
    ],
  },

  hall2f: {
    label: '二樓樓梯口', floor: '2F', sky: 'v2_071', rotation: 0,
    infos: [{ yaw: 0, pitch: 0, text: '二樓魚骨磁磚走廊。' }],
    exits: [
      { to: 'room201', icon: 'go', yaw: -60 },
      { to: 'room202', icon: 'go', yaw: -20 },
      { to: 'room203', icon: 'go', yaw: 20 },
      { to: 'wc2', icon: 'go', yaw: 60 },
      { to: 'hall3f', icon: 'stair', yaw: 110 },
      { to: 'stairs2', icon: 'stair', yaw: 140 },
      { to: 'foyer', icon: 'stair', yaw: 170 },
    ],
  },
  stairs2: {
    label: '二樓往上看', floor: '2F', sky: 'v2_090', rotation: 0,
    exits: [
      { to: 'hall3f', icon: 'stair', yaw: 0 },
      { to: 'hall2f', icon: 'stair', yaw: 180 },
    ],
  },
  room201: {
    label: '2F 和室一', floor: '2F', sky: 'v2_073', rotation: 0,
    exits: [{ to: 'hall2f', icon: 'stair', yaw: 0 }],
  },
  room202: {
    label: '2F 房間（粉窗簾）', floor: '2F', sky: 'v2_089', rotation: 0,
    exits: [{ to: 'hall2f', icon: 'stair', yaw: 0 }],
  },
  room203: {
    label: '2F 房間（陽臺窗）', floor: '2F', sky: 'v2_104', rotation: 0,
    exits: [{ to: 'hall2f', icon: 'stair', yaw: 0 }],
  },
  wc2: {
    label: '2F 衛生間', floor: '2F', sky: 'v2_082', rotation: 0,
    exits: [{ to: 'hall2f', icon: 'stair', yaw: 0 }],
  },

  hall3f: {
    label: '三樓樓梯口', floor: '3F', sky: 'v2_106', rotation: 0,
    exits: [
      { to: 'tatami', icon: 'go', yaw: -60 },
      { to: 'room301', icon: 'go', yaw: -20 },
      { to: 'room302', icon: 'go', yaw: 20 },
      { to: 'terrace', icon: 'go', yaw: 70 },
      { to: 'hall4f', icon: 'stair', yaw: 120 },
      { to: 'hall2f', icon: 'stair', yaw: 175 },
    ],
  },
  tatami: {
    label: '3F 和室', floor: '3F', sky: 'v2_085', rotation: 0,
    infos: [{ yaw: 0, pitch: 0, text: '三樓和室，木柱與花磚天花板。' }],
    exits: [{ to: 'hall3f', icon: 'stair', yaw: 0 }],
  },
  room301: {
    label: '3F 房間（圓窗）', floor: '3F', sky: 'v2_093', rotation: 0,
    exits: [{ to: 'hall3f', icon: 'stair', yaw: 0 }],
  },
  room302: {
    label: '3F 房間（棋盤格）', floor: '3F', sky: 'v2_092', rotation: 0,
    exits: [{ to: 'hall3f', icon: 'stair', yaw: 0 }],
  },
  terrace: {
    label: '3F 露臺', floor: '戶外', sky: 'v2_094', rotation: 0,
    infos: [{ yaw: 0, pitch: 0, text: '三樓綠色人工草皮露臺，可以晾衣。' }],
    exits: [{ to: 'hall3f', icon: 'stair', yaw: 0 }],
  },

  hall4f: {
    label: '四樓閣樓入口', floor: '4F', sky: 'v2_108', rotation: 0,
    exits: [
      { to: 'room401', icon: 'go', yaw: -45 },
      { to: 'room402', icon: 'go', yaw: 15 },
      { to: 'wc4', icon: 'go', yaw: 75 },
      { to: 'hall3f', icon: 'stair', yaw: 170 },
    ],
  },
  room401: {
    label: '4F 房間一', floor: '4F', sky: 'v2_101', rotation: 0,
    exits: [{ to: 'hall4f', icon: 'stair', yaw: 0 }],
  },
  room402: {
    label: '4F 房間二', floor: '4F', sky: 'v2_110', rotation: 0,
    exits: [{ to: 'hall4f', icon: 'stair', yaw: 0 }],
  },
  wc4: {
    label: '4F 衛生間', floor: '4F', sky: 'v2_112', rotation: 0,
    exits: [{ to: 'hall4f', icon: 'stair', yaw: 0 }],
  },
};

// 房子資訊：給 AI 聊天當知識（照實際情況改）
const HOUSE_INFO = `
這是一棟四層樓老透天厝的 360 度虛擬導覽：
- 戶外/1F：門口停車場、玄關、大廳（客廳+餐桌）、綠色櫥櫃廚房、洗衣工作區、1F 衛生間、綠蓋走廊、後院花園。
- 2F：魚骨磁磚走廊、和室、兩間房間（一間有粉窗簾、一間有陽臺窗）、2F 衛生間。
- 3F：樓梯口、和室（木柱+花磚天花板）、圓窗房間、棋盤格房間、綠色人工草皮露臺（晾衣）。
- 4F：閣樓、兩間房間、4F 衛生間。
`;

// AI 聊天設定：填了 endpoint 就走 OpenAI 相容 API（不暴露 key 的話
// 建議指向自己的 proxy）；留空 endpoint 則用內建離線關鍵字回覆。
const AI_CONFIG = {
  endpoint: '',            // 例: 'https://api.openai.com/v1/chat/completions'
  model: 'gpt-4o-mini',    // 或任何 OpenAI 相容模型名
  apiKey: '',              // 注意：放前端會被看到，正式站請用 proxy
  extraSystem: '',         // 想補充給 AI 的設定
};