// 門洞裡的門簾（tour.json 的 spaces.<id>.curtains）：門簾不擋路，所以碰撞模型裡沒有它，點了要靠這裡認出來。
// 一個物件常常不只門簾（同一塊布料合成一件），所以點到的位置還要在 min～max 的長方體裡才算。
export function createCurtains({ spaces, loaded }) {
  const shown = o => { for (; o; o = o.parent) if (!o.visible) return false; return true; };
  const inside = (p, { min, max }) => p.toArray().every((v, i) => v >= min[i] && v <= max[i]);

  return {
    // 沿著射線最先碰到的門簾：{ distance, at: 門洞地面 }；沒有就是 null
    pick(caster) {
      let best = null;
      for (const [id, s] of loaded) for (const c of (spaces[id] || {}).curtains || []) {
        const parts = [];
        s.group.traverse(o => { if (c.parts.includes(o.userData.name || o.name) && shown(o)) parts.push(o); });
        const hit = caster.intersectObjects(parts, true).find(h => inside(h.point, c));
        if (hit && (!best || hit.distance < best.distance)) best = { distance: hit.distance, at: c.at };
      }
      return best;
    },
  };
}
