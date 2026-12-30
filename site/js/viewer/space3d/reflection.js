// 電腦版的地板平面反射：每一幀先從地板下的鏡像位置，把外殼、燈與門用半解析度畫一次，再由地板材質取樣。
// 只畫 MIRROR_LAYER 上的東西（loader.js 標記）；地板不在畫面裡就不畫。算法參考 three.js 的 Reflector（MIT）。
export const MIRROR_LAYER = 3;      // 1、2 是 three.js 給 VR 左右眼用的
const SCALE = 0.5;                  // 相對於畫面的解析度
const SINK = 0.02;                  // 裁切面比地板低這麼多（公尺）：踢腳板往下多做的那一截要入鏡，牆腳才不會透出屋外的亮光

// floor：{ box: 地板的世界範圍（THREE.Box3）, uniforms: 材質的 mirrorMap／mirrorMatrix／mirrorOn }
export function createReflection({ THREE, renderer, scene }) {
  let target = null;
  const clear = new THREE.Color();
  const eye = new THREE.PerspectiveCamera(), size = new THREE.Vector2();
  const frustum = new THREE.Frustum(), m = new THREE.Matrix4(), rot = new THREE.Matrix4();
  const at = new THREE.Vector3(), pos = new THREE.Vector3(), plane = new THREE.Plane(), clip = new THREE.Vector4(), q = new THREE.Vector4();
  eye.layers.set(MIRROR_LAYER);
  eye.matrixAutoUpdate = true;

  function aim(camera, h) {
    const flip = v => v.set(v.x, 2 * h - v.y, v.z);
    pos.setFromMatrixPosition(camera.matrixWorld);
    rot.extractRotation(camera.matrixWorld);
    at.set(0, 0, -1).applyMatrix4(rot).add(pos);
    eye.up.set(0, 1, 0).applyMatrix4(rot);
    eye.up.y *= -1;
    eye.position.copy(flip(pos));
    eye.lookAt(flip(at));
    eye.updateMatrixWorld();
    eye.projectionMatrix.copy(camera.projectionMatrix);
  }

  // 把近平面換成地板平面，地板下面的東西才不會入鏡（Lengyel 的 oblique near plane）
  function clipAt(h) {
    plane.set(at.set(0, 1, 0), -h).applyMatrix4(eye.matrixWorldInverse);
    clip.set(plane.normal.x, plane.normal.y, plane.normal.z, plane.constant);
    const e = eye.projectionMatrix.elements;
    q.set((Math.sign(clip.x) + e[8]) / e[0], (Math.sign(clip.y) + e[9]) / e[5], -1, (1 + e[10]) / e[14]);
    clip.multiplyScalar(2 / clip.dot(q));
    e[2] = clip.x; e[6] = clip.y; e[10] = clip.z + 1; e[14] = clip.w;
    eye.projectionMatrixInverse.copy(eye.projectionMatrix).invert();
  }

  return {
    // 回傳有沒有畫。on = false：這個空間的地板改用反射圖
    render(camera, floor, on, sky = false) {
      const u = floor.uniforms, h = floor.box.max.y;
      camera.updateWorldMatrix(true, false);
      frustum.setFromProjectionMatrix(m.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
      const visible = on && camera.matrixWorld.elements[13] > h && frustum.intersectsBox(floor.box);
      u.mirrorOn.value = visible ? 1 : 0;
      if (!visible) return false;

      renderer.getDrawingBufferSize(size).multiplyScalar(SCALE).floor();
      target ||= new THREE.WebGLRenderTarget(size.x, size.y, {
        type: THREE.HalfFloatType, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter,
        depthTexture: new THREE.DepthTexture(size.x, size.y),       // 地板材質用它算倒影裡的東西有多遠
      });
      if (target.width !== size.x || target.height !== size.y) target.setSize(size.x, size.y);

      aim(camera, h);
      u.mirrorMatrix.value.set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1)
        .multiply(eye.projectionMatrix).multiply(eye.matrixWorldInverse);
      clipAt(h - SINK);
      u.mirrorInverse.value.copy(eye.matrixWorld).multiply(eye.projectionMatrixInverse);

      u.mirrorMap.value = u.mirrorDepth.value = null;      // 不可以一邊畫一邊讀同一張
      const old = renderer.getRenderTarget(), xr = renderer.xr.enabled;
      // 天空留透明，由地板補上同方向的天光。半透明窗紗和模糊的邊緣也能保留正確比例。
      const background = scene.background, alpha = renderer.getClearAlpha();
      if (sky) renderer.getClearColor(clear);
      try {
        if (sky) {
          u.mirrorBackground.value.copy(background);
          u.mirrorVR.value = false;
          scene.background = null;
          renderer.setClearColor(0, 0);
        }
        renderer.xr.enabled = false;
        renderer.setRenderTarget(target);
        renderer.render(scene, eye);
      } finally {
        renderer.setRenderTarget(old);
        renderer.xr.enabled = xr;
        if (sky) {
          scene.background = background;
          renderer.setClearColor(clear, alpha);
        }
      }
      u.mirrorMap.value = target.texture;
      u.mirrorDepth.value = target.depthTexture;
      return true;
    },
    // 關掉反射或離開 3D 時釋放
    dispose() { if (target) { target.depthTexture.dispose(); target.dispose(); } target = null; },
  };
}
