// 自動降畫質：連續 2 秒太慢就降一級。順序是解析度 → 地板反射。
// 只在換空間時試著升回一級（走到一半畫質不會跳動）；升了又撐不住，這次就不再升。
const LOW_FPS = { desktop: 50, phone: 27 };
const SECONDS = 2;
const LONG_FRAME = 0.25;       // 比這久的是切換分頁或載入卡住，不算

// ratio：裝置的像素比；fixed：'high' | 'low' 固定畫質（比對截圖與測試用），其他值 = 自動
export function createQuality({ phone, ratio, fixed }) {
  const dpr = Math.min(ratio, 1.5), low = Math.min(ratio, 1);
  const levels = [{ dpr, mirror: !phone }];
  if (low < dpr) levels.push({ dpr: low, mirror: !phone });
  if (!phone) levels.push({ dpr: low, mirror: false });
  const auto = fixed !== 'high' && fixed !== 'low';
  let level = fixed === 'low' ? levels.length - 1 : 0, best = 0, raised = false, time = 0, frames = 0;
  const restart = () => { time = frames = 0; };

  return {
    get level() { return level; },
    get now() { return levels[level]; },
    // 每一幀呼叫；回傳 true 表示剛降了一級
    tick(dt) {
      if (!auto || dt > LONG_FRAME) { restart(); return false; }
      time += dt;
      frames++;
      if (time < SECONDS) return false;
      const slow = frames / time < LOW_FPS[phone ? 'phone' : 'desktop'];
      restart();
      if (!slow || level === levels.length - 1) return false;
      if (raised) best = level + 1;
      raised = false;
      level++;
      return true;
    },
    // 換空間、過場結束：重新計時；升得動就升一級，回傳 true 表示升了
    enterSpace() {
      restart();
      if (!auto || level <= best) return false;
      level--;
      raised = true;
      return true;
    },
    restart,
  };
}
