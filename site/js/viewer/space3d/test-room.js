// 測試用的方塊房間（公尺）：尺寸與配置都是自編的，和真實房子無關；只能用在 draft 空間。
//
// 灰模（和沒烘光的空間走同一條路）：
// A：x 0～6、z -4～0。中間有箱子（擋路）、左後角有 0.15 m 平台（跨得上去）、左前角有 0.5 m 高台（上不去）。
// E：和 A 一樣，門洞多一扇往屋裡開的轉軸門，檔案停在關上的位置。
// B：x 6.2～10.2，和 A 之間有一個 1 m 寬的門洞（z -2.5～-1.5）。
//
// 烘好的空間（光影圖、反射圖、共用材質都用程式產生的小圖）：
// C：x 0～7、z -2～0，地板會反射。D：x 1～6、z -6～-2.2。中間是 2.4 m 寬的四片拉門，中間兩片會動。
const COLORS = { floor: '#8a5a3c', wall: '#d9d2c4', box: '#5c7f8f' };

// [材質, x0, x1, y0, y1, z0, z1]
const ROOMS = {
  'test-a': [
    ['floor', 0, 6.2, -0.1, 0, -4, 0],
    ['wall', 0, 6.2, 2.6, 2.7, -4, 0],
    ['wall', -0.2, 0, 0, 2.6, -4, 0],
    ['wall', 0, 6.2, 0, 2.6, -4.2, -4],
    ['wall', 0, 6.2, 0, 2.6, 0, 0.2],
    ['wall', 6, 6.2, 0, 2.6, -4, -2.5],
    ['wall', 6, 6.2, 0, 2.6, -1.5, 0],
    ['wall', 6, 6.2, 2.1, 2.6, -2.5, -1.5],
    ['box', 2.6, 3.4, 0, 0.8, -2.4, -1.6],
    ['box', 0, 1, 0, 0.15, -4, -3],
    ['box', 0, 1, 0, 0.5, -1, 0],
  ],
  'test-b': [
    ['floor', 6.2, 10.2, -0.1, 0, -4, 0],
    ['wall', 6.2, 10.2, 2.6, 2.7, -4, 0],
    ['wall', 10.2, 10.4, 0, 2.6, -4, 0],
    ['wall', 6.2, 10.2, 0, 2.6, -4.2, -4],
    ['wall', 6.2, 10.2, 0, 2.6, 0, 0.2],
  ],
  'test-c': [
    ['T_mirror', 0, 7, -0.1, 0, -2, 0],
    ['T_wall', 0, 7, 2.5, 2.6, -2, 0],
    ['T_wall', -0.2, 0, 0, 2.5, -2, 0],
    ['T_wall', 7, 7.2, 0, 2.5, -2, 0],
    ['T_wall', 0, 7, 0, 2.5, 0, 0.2],
  ],
  'test-d': [
    ['T_floor', 1, 6, -0.1, 0, -6, -2],
    ['T_floor_red', 5.6, 6, 0, 0.4, -6, -5.6],
    ['T_wall', 1, 6, 2.5, 2.6, -6, -2.2],
    ['T_wall', 0.8, 1, 0, 2.5, -6, -2.2],
    ['T_wall', 6, 6.2, 0, 2.5, -6, -2.2],
    ['T_wall', 0.8, 6.2, 0, 2.5, -6.2, -6],
    ['T_wall', 0, 2, 0, 2.5, -2.2, -2],
    ['T_wall', 4.4, 7, 0, 2.5, -2.2, -2],
    ['T_wall', 2, 4.4, 1.9, 2.5, -2.2, -2],
  ],
};

ROOMS['test-e'] = ROOMS['test-a'];
// 窄走道，中間 x 2.5 的隔牆有一扇往人這邊（-x）開的門，盡頭 x 6.1 是通到 B 的門
ROOMS['test-f'] = [
  ['floor', 0, 6.2, -0.1, 0, -2.6, -1.4],
  ['wall', 0, 6.2, 2.6, 2.7, -2.6, -1.4],
  ['wall', -0.2, 0, 0, 2.6, -2.6, -1.4],
  ['wall', 0, 6.2, 0, 2.6, -2.8, -2.6],
  ['wall', 0, 6.2, 0, 2.6, -1.4, -1.2],
  ['wall', 2.45, 2.55, 0, 2.6, -2.6, -2.5],
  ['wall', 2.45, 2.55, 0, 2.6, -1.5, -1.4],
  ['wall', 2.45, 2.55, 2.1, 2.6, -2.5, -1.5],
  ['wall', 6, 6.2, 0, 2.6, -2.6, -2.5],
  ['wall', 6, 6.2, 0, 2.6, -1.5, -1.4],
  ['wall', 6, 6.2, 2.1, 2.6, -2.5, -1.5],
];
// 同上，隔間裡多一塊擋住大半的東西，旁邊只剩 0.34 公尺
ROOMS['test-g'] = [...ROOMS['test-f'], ['box', 4, 4.4, 0, 0.9, -2.6, -1.74]];
// 同 F，盡頭沒有門，兩個門洞都掛門簾；盡頭的門洞左邊有一件高家具擋住一部分
ROOMS['test-h'] = [...ROOMS['test-f'], ['box', 5.7, 5.85, 0, 2, -2.6, -2.3]];
// 門簾（不擋路，碰撞模型沒有）：[名稱, x0, x1, y0, y1, z0, z1]。最後一塊和盡頭的門簾同名，掛在旁邊的牆上，不在門洞裡
const CURTAINS = {
  'test-h': [
    ['prop_curtain_stall', 2.29, 2.3, 0.05, 2.05, -2.5, -1.5],
    ['prop_curtain_end', 5.95, 5.96, 0.5, 2.05, -2.5, -1.5],
    ['prop_curtain_end', 5, 5.3, 1, 2, -1.42, -1.41],
  ],
};
// 各測試房間的轉軸門：[名稱, 轉軸的 x]
const GATES = { 'test-e': [['door_gate_a', 6.1]], 'test-f': [['door_gate_a', 6.1], ['door_stall_a', 2.5]] };
GATES['test-g'] = GATES['test-f'];
GATES['test-h'] = [['door_stall_a', 2.5]];

// 拉門：[名稱, 關上時的 x0, x1, z, 打開時移動多少]。左右兩片固定，中間兩片滑到它們後面
const LEAVES = [
  ['door_paper_fl', 2, 2.62, -2.07, 0],
  ['door_paper_l', 2.6, 3.21, -2.13, -0.5],
  ['door_paper_r', 3.19, 3.8, -2.13, 0.5],
  ['door_paper_fr', 3.78, 4.4, -2.07, 0],
];
const DOOR_H = 1.88, DOOR_T = 0.03;

// 變色版：共用另一個材質的貼圖，只乘一個顏色（和 GLB 的 extras.texture 一樣）
const TINTS = { T_floor_red: { texture: 'T_floor', color: '#ff8080' } };

const DEFS = {
  T_mirror: { basecolor: 'checker', roughness: 0.2 },
  T_floor: { basecolor: 'checker', normal: 'bump', roughness: 0.8, relief: true },
  T_stain: { basecolor: 'stain', average: { basecolor: [40, 30, 20, 12] }, blend: true },
  T_floor_red: { basecolor: 'bump' },       // 自己名稱也有貼圖：要用 TINTS 指定的那組，不能被這個蓋掉
  T_paper: {
    basecolor: 'paper', average: { basecolor: [236, 229, 214, 206] }, roughness: 0.7, blend: true,
    paper: { cover: 0.25, front: 0.1, leaf: { color: [1, 1, 1], reflect: [0.6, 0.6, 0.6], transmit: [0.3, 0.3, 0.3] }, base: { color: [0.79, 0.72, 0.58], reflect: [0.1, 0.1, 0.1], transmit: [0.45, 0.4, 0.3] } },
  },
};
const LIGHT = { range: 8, lightmaps: { open: ['lm_open@low', 'lm_open'], closed: ['lm_closed'] }, door: 'test-d/door_paper' };
const META = {
  'test-c': {
    ...LIGHT, mirror: 'T_mirror', backdrop: 'backdrop.glb',
    probes: [
      { file: 'probe', center: [1.75, 1.5, -1], min: [0, 0, -2], max: [3.5, 2.5, 0] },
      { file: 'probe', center: [5.25, 1.5, -1], min: [3.5, 0, -2], max: [7, 2.5, 0] },
    ],
  },
  'test-d': { ...LIGHT, lights: [[3.5, 2.4, -4]], probes: [{ file: 'probe', center: [3.5, 1.5, -4], min: [1, 0, -6], max: [6, 2.5, -2.2] }] },
};

// 小圖：每個像素由 pixel(x, y) 決定，[r, g, b, a] 0～255
const IMAGES = {
  checker: [8, 8, (x, y) => ((x + y) % 2 ? [150, 90, 60, 255] : [110, 60, 40, 255])],
  paper: [8, 8, x => (x % 4 ? [230, 220, 200, 190] : [255, 255, 255, 255])],
  stain: [8, 8, x => [40, 30, 20, x ? 0 : 96]],
  bump: [8, 8, x => [x % 4 < 2 ? 80 : 176, 128, 230, 255]],
  'lm_open@low': [4, 4, () => [110, 100, 90, 255]],
  lm_open: [16, 16, () => [110, 100, 90, 255]],
  lm_closed: [16, 16, () => [40, 45, 60, 255]],
  probe: [64, 32, (x, y) => (y > 24 ? [160, 150, 130, 255] : [70, 60, 50, 255])],
};

// 回傳和 loader.js 的檔案來源相同的介面。texture 的呼叫紀錄在 testRoom.loads（測試用來看第二組光影什麼時候才載）
export function testRoom({ THREE, name }) {
  const parts = ROOMS[name];
  if (!parts) throw new Error(`沒有測試房間「${name}」`);

  function box(material, x0, x1, y0, y1, z0, z1) {
    const g = new THREE.BoxGeometry(x1 - x0, y1 - y0, z1 - z0);
    g.setAttribute('uv1', g.attributes.uv.clone());
    const mesh = new THREE.Mesh(g, material);
    mesh.position.set((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2);
    return mesh;
  }
  function room() {
    const group = new THREE.Group(), materials = {};
    for (const [mat, ...size] of parts) {
      if (!materials[mat]) {
        const tint = TINTS[mat];
        materials[mat] = new THREE.MeshStandardMaterial({ name: mat, color: (tint && tint.color) || COLORS[mat] || '#d9d2c4', roughness: 0.8 });
        if (tint) materials[mat].userData.texture = tint.texture;
        if (testRoom.lend && mat === testRoom.lend.material) materials[mat].userData.probe = testRoom.lend.space;
        if (testRoom.follow && mat === testRoom.follow.material) materials[mat].userData.lightAs = testRoom.follow.space;
      }
      group.add(box(materials[mat], ...size));
    }
    if (testRoom.stain && name === 'test-c') group.add(box(new THREE.MeshStandardMaterial({ name: 'T_stain' }), 1, 2, 1, 2, -1.96, -1.95));
    return group;
  }
  // 和匯出的 GLB 一樣：門停在打開的位置
  function door([id, x0, x1, z, open], prefix = '') {
    const leaf = new THREE.Group();
    leaf.name = prefix + id;
    leaf.userData = { slide_axis: 'x', slide_open: open, slide_closed: 0 };
    leaf.add(box(new THREE.MeshStandardMaterial({ name: 'T_paper' }), 0, x1 - x0, 0, DOOR_H, -DOOR_T / 2, DOOR_T / 2));
    leaf.position.set(x0 + open, 0.01, z);
    return leaf;
  }

  // 轉軸門：軸在門洞的 z -2.5 那一邊
  function gate([id, x], prefix = '') {
    const g = new THREE.Group();
    g.name = prefix + id;
    g.userData = { turn_at: [x, 0, -2.5], turn_closed: 0, turn_open: -80 };
    g.add(box(new THREE.MeshStandardMaterial({ name: 'T_wall' }), x - 0.02, x + 0.02, 0, 2.1, -2.5, -1.5));
    return g;
  }

  const scenes = {
    shell: room,
    col() {
      const g = room();
      for (const d of GATES[name] || []) g.add(gate(d, 'col_'));
      if (name !== 'test-d') return g;
      for (const l of LEAVES) {
        const [, x0, x1, z, open] = l;
        g.add(open ? door(l, 'col_') : box(new THREE.MeshStandardMaterial(), x0, x1, 0, DOOR_H, z - DOOR_T / 2, z + DOOR_T / 2));   // 固定的兩片不用動
      }
      return g;
    },
    // 隔壁載好前墊著的替身：門洞後面一片藍色
    backdrop() {
      const g = new THREE.Group(), geometry = new THREE.PlaneGeometry(4, 3);
      geometry.setAttribute('color', new THREE.BufferAttribute(new Float32Array(12).map((_, i) => [0.01, 0.02, 0.08][i % 3]), 3));
      const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ vertexColors: true }));
      mesh.name = 'backdrop_test-d';
      mesh.userData.color_scale = 8;
      mesh.position.set(3.2, 1.25, -3);
      const outside = mesh.clone(), street = mesh.clone();
      outside.name = 'backdrop_outside';
      outside.position.z = -7;
      street.name = 'backdrop_far-street';
      street.position.z = -8;
      g.add(mesh, outside, street);
      return g;
    },
    async props() {
      if (name === 'test-d') await testRoom.slow;                // 測試用：家具慢慢才到
      const g = new THREE.Group();
      for (const d of GATES[name] || []) g.add(gate(d));
      if (name === 'test-d') LEAVES.forEach(l => g.add(door(l)));
      for (const [id, ...size] of CURTAINS[name] || []) {
        const o = box(new THREE.MeshStandardMaterial({ name: 'T_wall' }), ...size);
        o.name = id;
        g.add(o);
      }
      if (testRoom.leaf) for (const marked of [true, false]) {
        const o = box(new THREE.MeshStandardMaterial({ name: 'T_wall' }), 0, 0.1, 0, 1, 0, 0.1);
        o.name = marked ? 'prop_leaf' : 'prop_box';
        if (marked) o.userData.mirror = true;
        g.add(o);
      }
      return g;
    },
  };
  async function texture(file, srgb) {
    testRoom.loads.push(`${name}/${file}`);
    if (testRoom.lost.includes(file)) throw new Error('測試：貼圖抓不到');
    if (file === 'lm_closed') await testRoom.holdClosed;     // 測試用：關門的光影慢慢才到
    if (file === 'paper') await testRoom.hold;               // 測試用：貼圖慢慢才到
    const [w, h, pixel] = IMAGES[file], data = new Uint8Array(w * h * 4);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) data.set(pixel(x, y), (y * w + x) * 4);
    const t = new THREE.DataTexture(data, w, h);
    t.magFilter = t.minFilter = THREE.LinearFilter;
    if (srgb) t.colorSpace = THREE.SRGBColorSpace;
    t.needsUpdate = true;
    return t;
  }
  return { scene: async s => scenes[s](), meta: META[name] || null, defs: DEFS, texture, shared: texture };
}
testRoom.loads = [];
testRoom.lost = [];        // 測試用：這幾張貼圖載入失敗
testRoom.stain = false;    // 測試用：牆上多一片污漬
testRoom.leaf = false;     // 測試用：放兩件家具，prop_leaf 標了 extras.mirror，prop_box 沒標
testRoom.lend = null;      // 測試用：{ material, space }，那個材質借別間的反射圖
testRoom.follow = null;    // 測試用：{ material, space }，那個材質的明暗跟別間
