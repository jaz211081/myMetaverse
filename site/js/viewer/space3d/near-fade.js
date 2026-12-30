// 只處理靜止掛物。獨立的世界座標三角面索引，不放進走路、視線或點擊的碰撞清單。
import { createCollider, positionsOf } from './collision.js';
import { MIRROR_LAYER } from './reflection.js';

const CLEAR = 0.25, SOLID = 0.60;   // 鏡頭到最近表面的公尺數

function makeGroup(THREE, id) {
  const surfaces = [], coverage = { value: 1 }, hit = {};
  const eye = new THREE.Vector3(), last = new THREE.Vector3(Infinity, 0, 0);
  let fraction = 1;
  function before(renderer, scene, camera) {
    // 倒影仍畫原物。VR 兩眼使用同一個頭部位置，不受左右眼距和轉頭影響。
    if (camera.layers.mask === (1 << MIRROR_LAYER)) { coverage.value = 1; return; }
    eye.setFromMatrixPosition((renderer.xr.isPresenting ? renderer.xr.getCamera() : camera).matrixWorld);
    if (!eye.equals(last)) {
      last.copy(eye);
      let distance = SOLID;
      for (const { bvh } of surfaces) {
        const near = bvh.closestPointToPoint(eye, hit, CLEAR, distance);
        if (near) distance = Math.min(distance, near.distance);
        if (distance <= CLEAR) break;
      }
      fraction = THREE.MathUtils.smoothstep(distance, CLEAR, SOLID);
    }
    coverage.value = fraction;
  }
  return { id, surfaces, coverage, before };
}

// GLTFLoader 會把多材質節點拆成群組。跨節點的一件掛物也可以指定相同的 nearFadeGroup。
export function hanging(THREE, nodes, trash) {
  if (!nodes.length) return null;
  const groups = new Map(), byMesh = new Map();
  for (const node of nodes) {
    const key = node.userData.nearFadeGroup;
    const name = typeof key === 'string' && key ? key : node;
    if (!groups.has(name)) groups.set(name, makeGroup(THREE, node.id));
    const group = groups.get(name);
    const shape = positionsOf(THREE, node);
    if (!shape.attributes.position.count) { shape.dispose(); continue; }
    const surface = createCollider(shape);
    trash.push(surface);
    group.surfaces.push(surface);
    node.traverse(o => {
      if (!o.isMesh) return;
      byMesh.set(o, group);
      o.onBeforeRender = group.before;
    });
  }
  return byMesh;
}
