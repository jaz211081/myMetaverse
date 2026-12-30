// 只在有方向性亮度的導覽啟用。以腳下空間決定曝光，不靠最近站點（樓梯可以沒有站點）。
const HOLD = 0.08, FADE = 0.45;
const WHITE = [1, 1, 1];
const valid = g => (Array.isArray(g) ? g : [g]).every(v => Number.isFinite(v) && v > 0);
// 倍率可以是一個數，或紅、綠、藍三個數（照片裡壓暗的木牆比較紅）。拆成最大的那個數和色偏
const split = g => {
  if (!Array.isArray(g)) return { to: g, tintTo: WHITE };
  const to = Math.max(...g);
  return { to, tintTo: g.map(v => v / to) };
};

export function createViewLight(spaces) {
  if (!Object.values(spaces).some(s => s.viewLight || s.outsideLight > 1)) return null;
  const levels = new Map();
  let here, candidate, held = 0, elapsed = 0, duration = FADE;

  function change(id, snap) {
    // 進出都算：兩邊有一邊要慢慢適應（viewFade），就用比較長的那個
    duration = Math.max(spaces[here]?.viewFade ?? FADE, spaces[id]?.viewFade ?? FADE);
    here = candidate = id;
    held = 0;
    elapsed = snap ? duration : 0;
    const source = spaces[id] || {}, gains = source.viewLight || {};
    const targets = new Map();
    for (const [name, room] of Object.entries(spaces)) {
      const gain = gains[name];
      targets.set(name, split(name === id ? 1 : valid(gain) ? gain : room.outsideLight ?? 1));
    }
    // 天空和遠景共用一個倍率。明確指定從哪間看出去，才不會連反向看室內也讓天空變暗。
    targets.set(':sky', { to: targets.get(source.skyFrom)?.to ?? 1, tintTo: WHITE });
    for (const [key, { to, tintTo }] of targets) {
      const now = levels.get(key), from = snap ? to : now?.value ?? 1, tintFrom = snap ? tintTo : now?.tint ?? WHITE;
      levels.set(key, { from, to, value: from, tintFrom, tintTo, tint: tintFrom });
    }
  }

  return {
    enter(id) { change(id, true); },  // 直接跳站已有遮罩，不從上一個房間的曝光起跑
    update(id, dt) {
      const step = Math.min(dt, 1 / 30);
      if (candidate !== id) { candidate = id; held = 0; }
      if (id !== here && (held += step) >= HOLD) change(id, false);
      if (elapsed === duration) return;
      elapsed = Math.min(duration, elapsed + step);
      const t = elapsed / duration, w = t * t * (3 - 2 * t);
      for (const v of levels.values()) {
        // 用曝光級數內插。中途回頭從當下的亮度反向，不重設到端點。
        if (v.value !== v.to) v.value = t === 1 ? v.to : v.from * Math.pow(v.to / v.from, w);
        if (v.tint !== v.tintTo) v.tint = t === 1 ? v.tintTo : v.tintFrom.map((c, i) => c * Math.pow(v.tintTo[i] / c, w));
      }
    },
    room: id => levels.get(id)?.value ?? 1,
    tint: id => levels.get(id)?.tint ?? WHITE,
    sky: () => levels.get(':sky').value,
  };
}
