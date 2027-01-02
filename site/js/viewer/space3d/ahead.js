// 隔壁要多早開始抓：用走路速度和一般手機網速推算，走到門口時剛好大致到齊。
// 大小、範圍來自隔壁的 space.json（bounds、bytes、materials，壓縮時算好）。沒有這些資料的（灰模、測試房間）不歸這裡管。
const MBPS = 10;               // 一般手機網速
const LATENCY = 0.3;           // 秒：開始抓到第一個檔案回來
const CLIMB = 1.8;             // 樓梯每上升 1 公尺大約要走幾公尺
const STOREY = 1;              // 高低差超過這麼多公尺：樓梯的另一頭
const STAIRS = 4.5;            // 空間從地板到頂超過這麼多公尺：是樓梯
const SIMPLE = 0.5e6;          // 簡化版一份最多約 0.25 MB，多算一倍給解壓
const LEFT = 0.3;              // 離開剛站上的位置這麼多公尺：開始走了，看不到的隔壁才開始抓
const SET_OFF = 0.4;           // 往上或往下走了這麼多公尺：確定要去那一頭
const LEAVE = 1.7;             // 在樓梯上離開出發那層這麼多公尺：往下走時眼睛（1.6）已經低於那層的地板，看不進房間了

// speed：走路速度（公尺／秒）；loadAll：不等走近，全部馬上抓（驗收用）
export function createAhead({ tour, loader, usableSpace, speed, loadAll }) {
  const hints = new Map();     // space id → { meta, defs }、null（沒有資料）或 undefined（還在讀）
  let under = null, from = 0;  // 腳下的空間，與踏進它時腳的高度
  let left = false;            // 在樓梯上，已經離開出發的那一層
  let stand = null;            // 剛站上的位置；走開了就是 null

  function look(id) {
    if (hints.has(id)) return hints.get(id);
    hints.set(id, undefined);
    loader.hint(id).then(h => hints.set(id, h), () => hints.set(id, null));
    return undefined;
  }

  const gap = (v, lo, hi) => Math.max(lo - v, 0, v - hi);
  // 離這個空間至少還要走幾公尺
  function away({ min, max }, p) {
    return Math.hypot(gap(p.x, min[0], max[0]), gap(p.z, min[2], max[2]), gap(p.y, min[1], max[1]) * CLIMB);
  }
  const lead = bytes => speed * (LATENCY + bytes * 8 / (MBPS * 1e6));

  // 人在樓梯裡時，樓梯的另一頭：往那邊走了一段，或已經過了一半才需要。
  // 站在房間裡看得到的樓梯、夾層不算（夾層走不上去，不能等人往上走才載）
  function heading(bounds, here, p) {
    if (!here || here.max[1] - here.min[1] < STAIRS) return true;
    const floor = bounds.min[1], up = floor - from;
    if (Math.abs(floor - p.y) < STOREY || Math.abs(up) < STOREY) return true;
    const moved = (p.y - from) * Math.sign(up), middle = (here.min[1] + floor) / 2;
    return moved > SET_OFF || (up > 0 ? p.y > middle : p.y < middle);
  }

  return {
    lead,

    // 還在讀的也算知道：等它讀完再決定，才不會先當成不知道而全部抓
    knows: id => look(id) !== null,

    // 剛站上一個站點：站著不動時，看不到的隔壁完全不抓
    arrive(p) { stand = { x: p.x, y: p.y, z: p.z }; },

    // 每一幀：腳踩在哪個空間（樓梯沒有站點，不會變成「目前空間」）
    step(id, p) {
      if (stand && Math.hypot(p.x - stand.x, p.y - stand.y, p.z - stand.z) > LEFT) stand = null;
      if (id !== under) { under = id; from = p.y; left = false; }
      const h = look(id), stairs = h && h.meta.bounds.max[1] - h.meta.bounds.min[1] >= STAIRS;
      left = !!stairs && !loadAll && Math.abs(p.y - from) > (left ? LEAVE - SET_OFF : LEAVE);      // 往回走一段才算回來：站在交界不會一直重載
    },

    // 在樓梯上已經離開出發的那一層：那層只留樓梯自己看得到的
    leftFloor: () => left,

    // space 的隔壁裡，現在該抓外殼的，看得到的排前面
    first(space, p) {
      const s = tour.spaces[space], sees = s.sees || [], here = look(space);
      return [...new Set([...sees, ...(s.neighbors || [])])].filter(id => {
        const h = usableSpace(id) && look(id);                 // here 還沒讀到：不知道自己是不是樓梯，下一幀再決定
        if (h && loadAll) return true;
        if (!h || here === undefined || !heading(h.meta.bounds, here && here.meta.bounds, p)) return false;
        const c = loader.cost(h.meta, h.defs, tour.spaces[id]);
        return sees.includes(id) || !stand && away(h.meta.bounds, p) < lead(c.first + c.shape);
      });
    },

    // 只在 at 附近才看得到的簡化版（simpleNear）：現在該不該抓
    reaches: (at, p) => loadAll || Math.hypot(p.x - at[0], p.z - at[2], (p.y - at[1]) * CLIMB) < lead(SIMPLE),

    // 現在該不該抓這個隔壁的家具貼圖
    detail(id, p) {
      const h = look(id);
      if (h === null || loadAll) return true;
      return !!h && away(h.meta.bounds, p) < lead(loader.cost(h.meta, h.defs, tour.spaces[id]).detail);
    },
  };
}
