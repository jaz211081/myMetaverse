// 3D 場景地上的拍照點記號：淡淡的一圈，點了切到那裡的照片。
// 看得到的全部合成一個物件：只多一次繪製、不用貼圖。走遠會淡掉，被牆或家具擋住就看不到。
const RING = [0.115, 0.15], EDGE = 0.162, DOT = 0.04;   // 公尺：白圈、圈外的細深邊（淺色地板才看得出來）、中間的點
const SIDES = 28;
const LIFT = 0.012;            // 離地面多高，才不會和地板閃爍
const NEAR = 2.5, FAR = 5.5;   // 公尺：近於 NEAR 完整顯示，遠於 FAR 看不到
const ALPHA = 0.5, EDGE_ALPHA = 0.22, HOVER = 1.7;
const REACH = 0.28;            // 點在離中心這麼近的地板上就算點到
const TOUCH_PX = 24;           // 遠的圈很小：離中心這麼多 px 以內也算
const SHOWN = 0.15;            // 淡到這個程度以下就點不到

export function createPhotoMarks({ THREE, scene }) {
  const material = new THREE.MeshBasicMaterial({
    vertexColors: true, transparent: true, depthWrite: false, toneMapped: false,
    polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
  });
  let mesh = null, spots = [], key = '', hover = null, enabled = true;

  function clear() {
    if (!mesh) return;
    scene.remove(mesh);
    mesh.geometry.dispose();
    mesh = null;
  }

  // list：[{ id, at: Vector3（地面上的點） }]
  function build(list) {
    clear();
    spots = list.map(s => ({ ...s, fade: -1 }));
    hover = null;
    if (!spots.length) return;
    const position = [], color = [], index = [];
    const band = (at, r0, r1, rgb, alpha) => {
      const first = position.length / 3;
      for (let i = 0; i < SIDES; i++) {
        const a = i / SIDES * Math.PI * 2, x = Math.cos(a), z = Math.sin(a);
        position.push(at.x + x * r0, at.y + LIFT, at.z + z * r0, at.x + x * r1, at.y + LIFT, at.z + z * r1);
        color.push(rgb, rgb, rgb, alpha, rgb, rgb, rgb, alpha);
        const p = first + i * 2, q = first + (i + 1) % SIDES * 2;
        index.push(p, q, p + 1, q, q + 1, p + 1);
      }
    };
    for (const s of spots) {
      s.from = color.length / 4;
      band(s.at, RING[0], RING[1], 0.9, ALPHA);
      band(s.at, RING[1], EDGE, 0.05, EDGE_ALPHA);
      band(s.at, 0, DOT, 0.9, ALPHA);
      s.to = color.length / 4;
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(position, 3));
    geometry.setAttribute('color', new THREE.Float32BufferAttribute(color, 4));
    geometry.setIndex(index);
    mesh = new THREE.Mesh(geometry, material);
    mesh.name = 'photo-marks';
    mesh.renderOrder = -1;                  // 先畫，前面的紗簾才會蓋在它上面
    mesh.visible = false;
    mesh.userData.base = Float32Array.from(color);
    scene.add(mesh);
  }

  const onScreen = (s, camera, rect) => {
    const v = s.at.clone().project(camera);
    return v.z < 1 ? { x: rect.left + (v.x + 1) / 2 * rect.width, y: rect.top + (1 - v.y) / 2 * rect.height } : null;
  };

  return {
    // 每一幀：state 變了（換空間、載好或釋放一間）才呼叫 collect() 重新找位置
    update(state, collect, eye) {
      if (state !== key) { key = state; build(collect()); }
      if (!mesh) return;
      let any = false, dirty = false;
      const { array } = mesh.geometry.attributes.color, { base } = mesh.userData;
      for (const s of spots) {
        const fade = Math.round(Math.max(0, Math.min(1, (FAR - s.at.distanceTo(eye)) / (FAR - NEAR))) * 50) / 50 * (s === hover ? HOVER : 1);
        if (fade) any = true;
        if (fade === s.fade) continue;
        s.fade = fade;
        dirty = true;
        for (let i = s.from; i < s.to; i++) array[i * 4 + 3] = base[i * 4 + 3] * fade;
      }
      if (dirty) mesh.geometry.attributes.color.needsUpdate = true;
      mesh.visible = enabled && any;
    },

    // 螢幕上 (x, y) 是哪一個記號；floor：那裡的地板位置（沒有就 null）；seen(點)：有沒有被擋住。沒點到回傳 null
    pick(x, y, camera, rect, floor, seen) {
      if (!mesh || !mesh.visible) return null;
      let best = null;
      for (const s of spots) {
        if (s.fade < SHOWN) continue;
        const p = onScreen(s, camera, rect), px = p ? Math.hypot(p.x - x, p.y - y) : Infinity;
        const on = floor && Math.abs(floor.y - s.at.y) < 0.2 && Math.hypot(floor.x - s.at.x, floor.z - s.at.z) < REACH;
        if ((on || px < TOUCH_PX) && (!best || px < best.px)) best = { s, px };
      }
      return best && seen(best.s.at) ? best.s.id : null;
    },
    hover(id) { hover = spots.find(s => s.id === id) || null; },
    show(on) { enabled = on; if (mesh && !on) mesh.visible = false; },
    get spots() { return spots.map(({ id, at }) => ({ id, at: at.toArray() })); },
    clear() { clear(); spots = []; key = ''; hover = null; },
    dispose() { this.clear(); material.dispose(); },
  };
}
