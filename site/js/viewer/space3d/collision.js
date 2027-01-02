// 碰撞：每個空間一份簡化模型（three-mesh-bvh），人是一根直立的膠囊。
//
// 沒有重力與跳躍：膠囊的下緣抬高 STEP，低於 STEP 的高低差直接跨過去，再用往下的射線貼住地面；
// 腳下沒有地面（還沒載入的隔壁、樓梯口）就不讓走，所以不會掉下去。
// 三角面推擠的寫法參考 three-mesh-bvh 的 characterMovement 範例。
import { MeshBVH } from 'three-mesh-bvh';

// 身體大小（公尺）只在這裡設定。HEIGHT 是頭頂碰撞高度：門楣比它低的門走不過去。
// 角色高 1.65 m，眼睛 1.6 m；房子裡最矮的開口約 1.72 m，留有餘裕。要改只改這個數字，眼高會自動不超過它。
const HEIGHT = 1.65;
// 東西堆得很滿的房間可以在 tour.json 用 spaces.<id>.bodyRadius 單獨改小（下限 validate.js：要大於 MAX_MOVE，鏡頭貼牆也不能看穿）。
export const BODY = { height: HEIGHT, eye: Math.min(1.6, HEIGHT), radius: 0.22, step: 0.2 };
const SLIM_EDGE = 0.25;        // 離開 slim 範圍這麼遠，身體恢復原本大小（中間慢慢變，才不會突然被牆推開）

// 站在 feet 時，碰到這個空間的東西用多大的半徑。space：tour.json 的 spaces.<id>；slim 是只在一小塊範圍改小
export function radiusAt(space, feet) {
  const base = space?.bodyRadius || BODY.radius, slim = space?.slim;
  if (!slim) return base;
  const [x0, z0, x1, z1] = slim.area, out = Math.hypot(Math.max(x0 - feet.x, 0, feet.x - x1), Math.max(z0 - feet.z, 0, feet.z - z1));
  return slim.radius + (base - slim.radius) * Math.min(1, out / SLIM_EDGE);
}
const DROP = 0.35;             // 一步最多往下這麼多（樓梯做成斜面，正常不會用到）
const MAX_MOVE = 0.1;          // 一次最多移動這麼遠，小於膠囊半徑才不會穿牆
const FLOOR_NORMAL = 0.6;      // 法線 y 大於這個值才算能站的地面（約 53° 以內）

// root 底下所有面的位置合成一個 geometry（世界座標）。skip(object)：這個物件（含底下的）不要算進去
export function positionsOf(THREE, root, skip = () => false) {
  root.updateWorldMatrix(true, true);
  const out = [], v = new THREE.Vector3();
  (function walk(o) {
    if (skip(o)) return;
    if (o.isMesh) {
      const pos = o.geometry.attributes.position, idx = o.geometry.index;
      for (let i = 0, n = idx ? idx.count : pos.count; i < n; i++) {
        v.fromBufferAttribute(pos, idx ? idx.getX(i) : i).applyMatrix4(o.matrixWorld);
        out.push(v.x, v.y, v.z);
      }
    }
    o.children.forEach(walk);
  })(root);
  return new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(out, 3));
}

// geometry：已經套好世界座標的 BufferGeometry。之後由這裡負責釋放
export function createCollider(geometry) {
  const bvh = new MeshBVH(geometry);
  return { bvh, dispose() { geometry.dispose(); } };
}

// colliders()：目前要算碰撞的 [{ id, collider, offset?, body?, ray? }]
//   id：屬於哪個空間；offset：整塊平移多少（Vector3，拉門用）；
//   body: false 不擋人、ray: false 不擋視線（省略都算會擋）
// radiusOf(id, feet)：碰到這個空間的牆和家具時，身體半徑多少。看的是「碰到誰」而不是「站在哪」：
//   每一面牆的距離固定，在門口進出不會突然被推開
export function createCollision({ THREE, colliders, radiusOf = () => BODY.radius }) {
  const ray = new THREE.Ray(), box = new THREE.Box3(), seg = new THREE.Line3();
  const onTri = new THREE.Vector3(), onSeg = new THREE.Vector3(), push = new THREE.Vector3();
  const DOWN = new THREE.Vector3(0, -1, 0);

  // 最近的交點：{ id, point, normal, distance } 或 null
  function cast(origin, direction, far) {
    ray.direction.copy(direction);
    let best = null;
    for (const { id, collider, offset, ray: seen } of colliders()) {
      if (seen === false) continue;
      ray.origin.copy(origin);
      if (offset) ray.origin.sub(offset);
      const hit = collider.bvh.raycastFirst(ray, THREE.DoubleSide, 0, far);
      if (hit && (!best || hit.distance < best.distance)) best = { id, point: offset ? hit.point.add(offset) : hit.point, normal: hit.face.normal, distance: hit.distance };
    }
    return best;
  }

  // 腳下的地面。雙面都算（碰撞模型的面朝向不一定正確），所以法線取絕對值
  function ground(feet) {
    const hit = cast(new THREE.Vector3(feet.x, feet.y + BODY.step + 0.01, feet.z), DOWN, BODY.step + DROP);
    return hit && Math.abs(hit.normal.y) >= FLOOR_NORMAL ? hit : null;
  }

  // 膠囊陷進 list 裡最深的那一面多少公尺，並把推開的方向放進 push。沒碰到就回傳 0；淺於 least 的不算
  function deepest(feet, list, least = 0) {
    let depth = least;
    for (const { id, collider, offset, body } of list) {
      if (body === false) continue;
      const r = radiusOf(id, feet);
      seg.start.set(feet.x, feet.y + BODY.step + r, feet.z);
      seg.end.set(feet.x, feet.y + BODY.height - r, feet.z);
      if (offset) { seg.start.sub(offset); seg.end.sub(offset); }
      box.setFromPoints([seg.start, seg.end]).expandByScalar(r);
      collider.bvh.shapecast({
        intersectsBounds: b => b.intersectsBox(box),
        intersectsTriangle: tri => {
          const dist = tri.closestPointToSegment(seg, onTri, onSeg);
          if (r - dist <= depth || dist < 1e-6) return false;
          // 幾乎正上方或正下方（天花板、地面）：不影響水平移動
          if (Math.abs(onSeg.y - onTri.y) > dist * 0.9) return false;
          depth = r - dist;
          push.subVectors(onSeg, onTri);
          return false;
        },
      });
    }
    return depth > least ? depth : 0;
  }

  // 把膠囊從牆與家具裡水平推出來（直接改 feet）。每次只處理卡得最深的那一面：
  // 照順序逐面推的話，同一面牆的兩個三角形會互相推歪，正面撞牆也會往旁邊滑
  function pushOut(feet) {
    for (let pass = 0; pass < 6; pass++) {
      const depth = deepest(feet, colliders(), 1e-5);
      if (!depth) return;
      push.y = 0;
      feet.add(push.setLength(depth));
    }
  }

  // 站在 feet 的人有沒有碰到 list 裡的任何一塊
  const touches = (feet, list) => deepest(feet, list) > 0;

  // 從 feet 水平移動 (dx, dz)，直接改 feet。回傳 { moved: 實際水平距離, ground: 站在哪個空間 }
  function move(feet, dx, dz) {
    const from = feet.clone(), steps = Math.max(1, Math.ceil(Math.hypot(dx, dz) / MAX_MOVE));
    let under = null;
    for (let i = 0; i < steps; i++) {
      const before = feet.clone();
      feet.x += dx / steps;
      feet.z += dz / steps;
      pushOut(feet);
      const hit = ground(feet);
      if (!hit) { feet.copy(before); break; }
      feet.y = hit.point.y;
      under = hit.id;
    }
    return { moved: Math.hypot(feet.x - from.x, feet.z - from.z), ground: under };
  }

  // from 看 to 有沒有被擋住。to 通常就貼在表面上，所以最後 0.1 m 不算
  function blocked(from, to) {
    const dir = new THREE.Vector3().subVectors(to, from), len = dir.length();
    return len > 0.1 && !!cast(from, dir.divideScalar(len), len - 0.1);
  }

  return { cast, ground, move, blocked, touches };
}
