// 360 度照片的拍照點和 3D 位置怎麼對應。純資料計算，不碰 3D。
// 對照表就是 tour.json 裡每個 node 的 space、eye、panoYaw，見 docs/tour-schema.md。

const CLIMB = 3;               // 上下差 1 公尺當成走 3 公尺：最近的點要先找同一層的

// 站在 space（空間 id）的 at（[x, y, z]，眼睛）時，最近的拍照點：{ id, same: 是不是同一個空間 }。整份導覽都沒有就回傳 null
export function nearestPhoto(tour, space, at) {
  let best = null;
  for (const [id, n] of Object.entries(tour.nodes)) {
    if (!n.pano || !n.space || !n.eye) continue;
    const p = n.eye, same = n.space === space;
    const d = Math.hypot(p[0] - at[0], (p[1] - at[1]) * CLIMB, p[2] - at[2]);
    if (!best || (same && !best.same) || (same === best.same && d < best.d)) best = { id, same, d };
  }
  return best && { id: best.id, same: best.same };
}

// 看著 from 的照片方向 yaw 時，to 的照片裡同一個方向是多少。兩張照片朝 −Z 的 yaw（panoYaw）不同
export const sameDirection = (yaw, from, to) => yaw - (from.panoYaw || 0) + (to.panoYaw || 0);
