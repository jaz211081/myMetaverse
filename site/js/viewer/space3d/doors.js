// 會動的門：動畫、跟著門走的碰撞、門縫太窄不能過。拉門（滑）和轉軸門（轉）都在這裡。
//
// 模型的約定（GLB 節點的 extras）：slide_axis＝沿本地哪一軸滑；slide_open、slide_closed＝打開與關上時離滑軌起點多遠（公尺）。
// 檔案裡的門停在「打開」的位置；slide_start: 'closed' ＝第一次看到時是關著的（檔案裡的位置不變）。節點名稱 door_<門>_<哪一片>；碰撞用 col_door_<門>_<哪一片>，只有真的會讓出通道的那幾片才有。
// 同一個空間裡 door_<門> 相同的是同一扇門，一起開關。代號是「空間 id/door_<門>」，光影圖也用它對應（space.json 的 door）。
// 轉軸門的 extras：turn_at＝轉軸位置 [x, 高, z]（全屋座標，軸是垂直的）；turn_open、turn_closed＝打開與關上時離檔案裡的位置轉幾度（從上往下看，逆時針是正的）。
// 檔案停在哪一邊，那一邊就寫 0；第一次看到時照檔案裡的樣子。
import { createCollider, positionsOf } from './collision.js';

export const DOOR = { seconds: 0.9, minGap: 0.6, swung: 0.6 };      // swung：轉軸門開到這個比例以上才過得去
const ease = p => (p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2);
const nameOf = o => (o.userData && o.userData.name) || o.name;    // GLTFLoader 會改掉重複的名稱，原名在 userData

const turns = o => !!o.userData && Array.isArray(o.userData.turn_at);
export const isDoor = o => !!o.userData && (o.userData.slide_axis !== undefined || turns(o));
export const doorKey = (spaceId, name) => `${spaceId}/${name.replace(/^col_/, '').replace(/_[^_]+$/, '')}`;

// touches(feet, colliders)：站在 feet 的人有沒有碰到；onChange(key, ratio)：開門比例變了（1 = 全開）
export function createDoors({ THREE, touches, onChange }) {
  const doors = new Map();    // key → { key, space, leaves, blocks, ratio, … }（所屬空間載入期間才有）
  const ratios = new Map();   // key → 開門比例。空間釋放後再回來，門要維持原樣

  function doorOf(spaceId, o) {
    const key = doorKey(spaceId, nameOf(o));
    if (!doors.has(key)) {
      const ratio = ratios.get(key) ?? 1;
      doors.set(key, { key, space: spaceId, leaves: [], blocks: [], ratio, from: ratio, to: ratio, t: 0, seconds: 0, fresh: !ratios.has(key) });
    }
    const door = doors.get(key);
    if (door.fresh && (o.userData.slide_start === 'closed' || turns(o) && !o.userData.turn_closed && o.userData.turn_open)) Object.assign(door, { ratio: 0, from: 0, to: 0, fresh: false });
    return door;
  }

  const find = root => { const out = []; root.traverse(o => { if (isDoor(o)) out.push(o); }); return out; };
  const slideOf = o => ({ open: o.userData.slide_open, closed: o.userData.slide_closed || 0 });
  const axisOf = (o, q) => new THREE.Vector3(...['x', 'y', 'z'].map(a => (a === o.userData.slide_axis ? 1 : 0))).applyQuaternion(q);
  const shift = (m, ratio) => (m.closed - m.open) * (1 - ratio);  // 離檔案裡的位置（打開）多遠

  // 轉軸門：把檔案裡的位置（home）繞轉軸轉到開門比例 ratio
  const UP = new THREE.Vector3(0, 1, 0), turn = new THREE.Quaternion();
  const turnOf = o => ({ pivot: new THREE.Vector3(...o.userData.turn_at), open: o.userData.turn_open || 0, closed: o.userData.turn_closed || 0 });
  const angle = (t, ratio) => (t.closed + (t.open - t.closed) * ratio) * Math.PI / 180;
  function swing(l, ratio) {
    turn.setFromAxisAngle(UP, angle(l.turn, ratio));
    l.object.position.copy(l.home).sub(l.turn.pivot).applyQuaternion(turn).add(l.turn.pivot);
    l.object.quaternion.copy(turn).multiply(l.pose);
  }

  // 門縫：關上時蓋住的範圍裡，現在最寬的空隙
  function gapOf(door) {
    const spans = door.blocks.map(b => { const d = shift(b, door.ratio); return [b.lo + d, b.hi + d]; }).sort((a, b) => a[0] - b[0]);
    let at = Math.min(...door.blocks.map(b => b.lo + shift(b, 0))), gap = 0;
    const end = Math.max(...door.blocks.map(b => b.hi + shift(b, 0)));
    for (const [lo, hi] of spans) { gap = Math.max(gap, Math.min(lo, end) - at); at = Math.max(at, hi); }
    return Math.max(gap, end - at);
  }

  function apply(door) {
    for (const l of door.leaves) if (l.turn) swing(l, door.ratio); else l.object.position.copy(l.home).addScaledVector(l.axis, shift(l, door.ratio));
    if (door.turns) { door.passable = !door.blocks.length || door.ratio >= DOOR.swung; return; }
    for (const b of door.blocks) b.offset.copy(b.axis).multiplyScalar(shift(b, door.ratio));
    door.passable = !door.blocks.length || door.ratio === 1 || gapOf(door) >= DOOR.minGap;
  }

  const inLeaf = (d, feet) => touches(feet, d.blocks.map(b => ({ id: d.space, collider: b.opened })));

  return {
    // 看得到的門片（props.glb 的節點）
    addLeaves(spaceId, root) {
      for (const o of find(root)) {
        const door = doorOf(spaceId, o);
        if (turns(o)) { door.turns = true; door.leaves.push({ object: o, home: o.position.clone(), pose: o.quaternion.clone(), turn: turnOf(o) }); }
        else door.leaves.push({ object: o, home: o.position.clone(), axis: axisOf(o, o.quaternion), ...slideOf(o) });
        apply(door);
      }
    },

    // 門片的碰撞（col.glb 的節點）
    addBlocks(spaceId, root) {
      root.updateWorldMatrix(true, true);
      for (const o of find(root)) {
        const door = doorOf(spaceId, o);
        if (turns(o)) {         // 關上和打開各一份形狀，轉的途中不另外算
          const t = turnOf(o), at = ratio => createCollider(positionsOf(THREE, o).translate(-t.pivot.x, -t.pivot.y, -t.pivot.z).rotateY(angle(t, ratio)).translate(t.pivot.x, t.pivot.y, t.pivot.z));
          door.turns = true;
          door.blocks.push({ collider: at(0), opened: at(1) });
          apply(door);
          continue;
        }
        const axis = axisOf(o, o.getWorldQuaternion(new THREE.Quaternion()));
        const geometry = positionsOf(THREE, o), pos = geometry.attributes.position, v = new THREE.Vector3();
        let lo = Infinity, hi = -Infinity;
        for (let i = 0; i < pos.count; i++) { const d = v.fromBufferAttribute(pos, i).dot(axis); lo = Math.min(lo, d); hi = Math.max(hi, d); }
        const slide = slideOf(o);
        door.blocks.push({ collider: createCollider(geometry), axis, lo, hi, ...slide, offset: new THREE.Vector3(), shut: axis.clone().multiplyScalar(slide.closed - slide.open) });
        apply(door);
      }
    },

    remove(spaceId) {
      for (const [key, d] of doors) {
        if (d.space !== spaceId) continue;
        ratios.set(key, d.to);            // 開到一半就離開：回來時當作已經到底
        d.blocks.forEach(b => { b.collider.dispose(); if (b.opened) b.opened.dispose(); });
        doors.delete(key);
      }
    },

    ratio: key => (doors.has(key) ? doors.get(key).ratio : ratios.get(key) ?? 1),
    // 門要不要用到「關上」那組光影
    needsClosed: key => (doors.has(key) ? Math.min(doors.get(key).ratio, doors.get(key).to) : ratios.get(key) ?? 1) < 1,

    // 給碰撞用。門縫太窄時，擋人的範圍改成門全關的樣子（視線仍照實際位置）
    colliders() {
      const out = [];
      for (const d of doors.values()) {
        for (const b of d.blocks) {
          if (d.turns) { out.push({ id: d.space, collider: d.passable ? b.opened : b.collider, body: !(d.passable && d.within) }); continue; }
          out.push({ id: d.space, collider: b.collider, offset: b.offset, body: d.passable });
          if (!d.passable) out.push({ id: d.space, collider: b.collider, offset: b.shut, ray: false });
        }
      }
      return out;
    },

    // 射線（THREE.Raycaster）點到哪扇門：{ key, distance } 或 null
    pick(caster) {
      let best = null;
      for (const d of doors.values()) {
        const [hit] = caster.intersectObjects(d.leaves.map(l => l.object), true);
        if (hit && (!best || hit.distance < best.distance)) best = { key: d.key, distance: hit.distance };
      }
      return best;
    },

    // 下一次要變成開（1）還是關（0）
    next: key => (doors.has(key) ? (doors.get(key).to === 1 ? 0 : 1) : null),
    // 還沒載入的門：先記著，載入時就是那個樣子
    put(key, to) { if (!doors.has(key)) ratios.set(key, to); },
    start(key, to, instant) {
      const d = doors.get(key);
      if (!d || d.to === to) return;
      Object.assign(d, { fresh: false, from: d.ratio, to, t: 0, seconds: instant ? 0 : Math.max(0.2, DOOR.seconds * Math.abs(to - d.ratio)) });
    },

    update(dt, feet) {
      for (const d of doors.values()) {
        // 轉軸門打開時門片掃到人：門照開，打開的門片先不擋這個人，等人離開門片才算數（不然會被推進牆裡或夾在牆和門片中間）
        if (d.within) d.within = d.passable && inLeaf(d, feet);
        if (d.ratio === d.to) continue;
        // 有人站在門口：不夾人，退回打開
        if (d.to === 0 && touches(feet, d.blocks.map(b => ({ id: d.space, collider: b.collider, offset: b.shut })))) {
          if (d.ratio === 1) { d.to = d.from = 1; continue; }
          Object.assign(d, { from: d.ratio, to: 1, t: 0, seconds: Math.max(0.2, DOOR.seconds * (1 - d.ratio)) });
        }
        d.t += dt;
        d.ratio = d.t >= d.seconds ? d.to : d.from + (d.to - d.from) * ease(d.t / d.seconds);
        const shut = !d.passable;
        apply(d);
        if (d.turns && shut && d.passable) d.within = inLeaf(d, feet);
        onChange(d.key, d.ratio);
      }
    },
  };
}
