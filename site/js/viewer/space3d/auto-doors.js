// 自動門（tour.json 的 spaces.<id>.autoDoors）：平常關著，人走近才開，離開後關上；站在 openFrom 列的空間裡就一直開著。
// 關著的時候，behind 列的空間（門外）不載入，用簡化版代替。
const LEAVE = 0.5;             // 離門比 near 再遠這麼多公尺才關，才不會在門口來回開關
const COME = 0.25;             // 站點本來就在 near 以內時，往門走近這麼多公尺才算走過去
const LEVEL = 1.5;             // 高低差超過這麼多公尺：樓上，不算走近

export function createAutoDoors({ spaces, doors }) {
  const list = Object.entries(spaces || {}).flatMap(([id, s]) => Object.entries(s.autoDoors || {}).map(([name, d]) => ({
    key: `${id}/${name}`, behind: [], openFrom: [], ...d, open: false, from: Infinity,       // from：近到幾公尺才開
  })));
  const away = (d, p) => (Math.abs(p.y - d.at[1]) > LEVEL ? Infinity : Math.hypot(p.x - d.at[0], p.z - d.at[2]));

  return {
    // 剛站上一個站點（here：腳下的空間）：馬上變成該有的樣子
    arrive(here, p) {
      for (const d of list) {
        d.open = d.openFrom.includes(here);
        d.from = Math.min(d.near, away(d, p) - COME);
        doors.put(d.key, d.open ? 1 : 0);
        doors.start(d.key, d.open ? 1 : 0, true);
      }
    },

    // 每一幀
    update(here, p, instant) {
      for (const d of list) {
        const m = away(d, p);
        if (m > d.near) d.from = d.near;
        d.open = d.openFrom.includes(here) || m < (d.open ? d.near + LEAVE : d.from);
        doors.put(d.key, d.open ? 1 : 0);
        doors.start(d.key, d.open ? 1 : 0, instant);
      }
    },

    // 門關著，這個空間先不載。人在門外那一邊（here 就是 behind）不受影響
    shuts: (id, here) => list.some(d => !d.open && d.behind.includes(id) && !d.behind.includes(here)),
    // 點到自動門：走過去的位置；不是自動門就是 null
    spot: key => { const d = list.find(x => x.key === key); return d ? d.at : null; },
  };
}
