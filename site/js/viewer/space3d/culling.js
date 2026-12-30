// 不在畫面裡的東西不畫：three.js 只用包圍球判斷，很多件合成一個的大物件（整面外牆）球會大到包住鏡頭，
// 背對它也照畫。這裡再用長方體多判斷一次，兩個都碰到畫面才畫。長方體包得住整個物件，所以畫面不會變。
const TIGHT = Symbol('tight');

// 讓 root 底下的物件用長方體判斷。形狀不會變、位置可以動（拉門）
export function cullByBox(THREE, root) {
  const proto = THREE.Frustum.prototype;
  if (!proto[TIGHT]) {
    const bySphere = proto.intersectsObject, box = new THREE.Box3();
    proto[TIGHT] = true;
    proto.intersectsObject = function (o) {
      return bySphere.call(this, o) && (!o[TIGHT] || this.intersectsBox(box.copy(o.geometry.boundingBox).applyMatrix4(o.matrixWorld)));
    };
  }
  root.traverse(o => {
    if (!o.isMesh || o.isSkinnedMesh || o.isInstancedMesh) return;
    if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
    o[TIGHT] = true;
  });
}
