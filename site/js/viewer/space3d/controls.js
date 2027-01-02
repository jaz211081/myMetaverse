// 3D 空間裡的視角與移動：拖曳轉視角（觸控也能上下轉）、WASD／方向鍵走路、點地板走過去、手機搖桿（steer）。
// 視角存在 look.yaw / look.pitch 兩個物件（和環景共用同一份狀態，換回環景時不用轉換）。
import { BODY } from './collision.js';

export const WALK = 1.4;
const RUN = 2.2;   // 公尺／秒
// 每 px 轉多少弧度；方向與左右速度都和環景（A-Frame look-controls）一致：滑鼠往哪拖就看哪，手指則像推著畫面走
const MOUSE_SPEED = -0.002;
const touchSpeed = canvas => Math.PI / canvas.clientWidth;
const TAP_PX = 6, TAP_MS = 400;
const RISE = 1.3;              // 從拍照的鏡頭位置回到站立高度：公尺／秒，至少 RISE_MIN 秒、最多 RISE_MAX 秒
const RISE_MIN = 0.4, RISE_MAX = 1.4;
const ARRIVE = 0.05;           // 離目的地這麼近就算到了
const KEYS = {
  KeyW: [0, 1], ArrowUp: [0, 1], KeyS: [0, -1], ArrowDown: [0, -1],
  KeyA: [-1, 0], ArrowLeft: [-1, 0], KeyD: [1, 0], ArrowRight: [1, 0],
};
const typing = t => t && t.closest && t.closest('input, textarea, select, [contenteditable]');

// rig：相機的 Object3D（位置＝眼睛）；onTap(x, y)：點了一下（沒拖曳），回傳要走去的地板位置或 null
export function createControls({ THREE, canvas, rig, look, collision, onTap }) {
  const feet = new THREE.Vector3(), held = new Set(), pointers = new Map();
  let enabled = false, running = false, target = null, ground = null;
  let still = false;            // 固定站點：只能轉頭，不能走
  // 剛到一站（從照片切過來、直接打開 3D、在 3D 裡換站）：鏡頭先停在拍照的位置（可能很低、相機可能歪一點），一開始走才平順回到站立高度
  let lens = null;              // { shift: 離站立的眼睛多遠, tilt: 相機歪多少, time: 回去要幾秒, left: 還剩多少（1～0）, going }
  const stand = new THREE.Vector3(), shift = new THREE.Vector3(), tilt = new THREE.Quaternion(), UPRIGHT = new THREE.Quaternion();
  let stick = null;             // 搖桿推到哪裡 { x: 右, y: 前 }，長度 0～1
  let oldTouchAction = '';

  const onKeyDown = e => {
    if (e.key === 'Shift') running = true;
    if (!KEYS[e.code] || e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return;
    e.preventDefault();                     // 方向鍵不要捲動頁面
    held.add(e.code);
    running = e.shiftKey;
    target = null;               // 自己走就取消「走過去」
  };
  const onKeyUp = e => { held.delete(e.code); running = e.shiftKey; };
  const onDown = e => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, t: performance.now(), dragged: false });
  };
  const onMove = e => {
    const p = pointers.get(e.pointerId);
    if (!p) return;
    if (Math.hypot(e.clientX - p.x0, e.clientY - p.y0) > TAP_PX) p.dragged = true;
    if (p.dragged && pointers.size === 1) {
      const k = e.pointerType === 'touch' ? touchSpeed(canvas) : MOUSE_SPEED;
      look.yaw.rotation.y += (e.clientX - p.x) * k;
      look.pitch.rotation.x = Math.max(-Math.PI / 2, Math.min(Math.PI / 2, look.pitch.rotation.x + (e.clientY - p.y) * k));
    }
    p.x = e.clientX; p.y = e.clientY;
  };
  const onUp = e => {
    const p = pointers.get(e.pointerId);
    pointers.delete(e.pointerId);
    if (!p || p.dragged || pointers.size || performance.now() - p.t > TAP_MS) return;
    const to = onTap(e.clientX, e.clientY);
    if (!to || still || stick) return;       // 正在推搖桿：點到地面不算，放開搖桿才會真的停
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) jump(to);
    else target = { point: to.clone(), stuck: 0 };
  };
  const onCancel = e => pointers.delete(e.pointerId);

  // 停下來：放開所有按鍵、取消走過去（視窗失去焦點、打開全螢幕圖片、換房時）
  function halt() {
    held.clear();
    pointers.clear();
    target = null;
    stick = null;
    running = false;
  }

  const LISTEN = [
    [document, 'keydown', onKeyDown], [document, 'keyup', onKeyUp], [window, 'blur', halt],
    [canvas, 'pointerdown', onDown], [window, 'pointermove', onMove], [window, 'pointerup', onUp], [window, 'pointercancel', onCancel],
  ];
  function setEnabled(on) {
    if (on === enabled) return;
    enabled = on;
    halt();
    for (const [t, type, fn] of LISTEN) t[on ? 'addEventListener' : 'removeEventListener'](type, fn);
    if (on) { oldTouchAction = canvas.style.touchAction; canvas.style.touchAction = 'none'; }
    else canvas.style.touchAction = oldTouchAction;
  }

  // 「減少動態效果」：不滑行，直接到那裡（路上有東西擋住就停在前面）
  function jump(to) {
    const r = collision.move(feet, to.x - feet.x, to.z - feet.z);
    if (r.ground) ground = r.ground;
    if (r.moved > 0.01) lens = null;        // 離開拍照的位置了，直接站好；被擋住沒走成就留在原地
  }

  function apply() {
    const k = lens ? lens.left * lens.left * (3 - 2 * lens.left) : 0;
    stand.set(feet.x, feet.y + BODY.eye, feet.z);
    if (lens) { shift.copy(lens.shift).multiplyScalar(k); tilt.slerpQuaternions(UPRIGHT, lens.tilt, k); } else { shift.set(0, 0, 0); tilt.identity(); }
    rig.position.copy(stand).add(shift);
    rig.rotation.set(look.pitch.rotation.x, look.yaw.rotation.y, 0, 'YXZ');
    if (lens) rig.quaternion.premultiply(tilt);
  }

  return {
    setEnabled,
    halt,
    get ground() { return ground; },        // 站在哪個空間
    feet,                                   // 腳的位置（只能讀）
    stand, shift, tilt,                     // 站著的眼睛；鏡頭離它多遠、歪多少（只能讀，平常是 0）
    get leaning() { return !!lens; },       // 鏡頭還在拍照的位置，或正在回到站立高度

    // 直接站好，不停在拍照的位置
    standUp() {
      lens = null;
      apply();
    },

    // 搖桿：x 向右、y 向前，各 -1～1；放開時給 (0, 0)
    steer(x, y) {
      if (!enabled) return;
      stick = x || y ? { x, y } : null;
      if (stick) target = null;
    },

    // 站到 eye（眼睛位置）。地面以碰撞模型為準，找不到地面才用眼高往下推。
    // fixed：固定站點（天花太低、站不直的地方），眼睛就在 eye，不看地面也不能走
    // photo（{ at, tilt }）：鏡頭先停在拍照的位置
    place(eye, spaceId, fixed = false, photo = null) {
      halt();
      lens = null;
      still = fixed;
      feet.set(eye.x, eye.y - BODY.eye, eye.z);
      const hit = fixed ? null : collision.ground(feet);
      if (hit) feet.y = hit.point.y;
      ground = hit ? hit.id : spaceId;
      if (photo) {
        const away = photo.at.clone().sub(new THREE.Vector3(feet.x, feet.y + BODY.eye, feet.z));
        lens = { shift: away, tilt: photo.tilt, time: Math.min(RISE_MAX, Math.max(RISE_MIN, away.length() / RISE)), left: 1, going: false };
      }
      apply();
    },

    update(dt) {
      if (enabled && !still) {
        let dx = 0, dz = 0;
        const dist = (running ? RUN : WALK) * Math.min(dt, 0.1);   // 分頁卡住後不要一次衝很遠
        if (held.size || stick) {
          let x = 0, y = 0, speed = 1;
          for (const k of held) { x += KEYS[k][0]; y += KEYS[k][1]; }
          if (!held.size) { ({ x, y } = stick); speed = Math.min(1, Math.hypot(x, y)); }   // 推一點點就慢慢走
          const len = Math.hypot(x, y) / speed, yaw = look.yaw.rotation.y;
          if (len) {
            dx = (x * Math.cos(yaw) - y * Math.sin(yaw)) / len * dist;
            dz = (-x * Math.sin(yaw) - y * Math.cos(yaw)) / len * dist;
          }
        } else if (target) {
          const tx = target.point.x - feet.x, tz = target.point.z - feet.z, len = Math.hypot(tx, tz);
          if (len <= ARRIVE) target = null;
          else { const s = Math.min(dist, len) / len; dx = tx * s; dz = tz * s; }
        }
        if (dx || dz) {
          if (lens) lens.going = true;
          const r = collision.move(feet, dx, dz);
          if (r.ground) ground = r.ground;
          // 走過去的路上被擋住：不找路，停在那裡
          if (target) {
            target.stuck = r.moved < Math.hypot(dx, dz) * 0.2 ? target.stuck + dt : 0;
            if (target.stuck > 0.2) target = null;
          }
        }
      }
      if (lens && lens.going) {
        lens.left = matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : lens.left - Math.min(dt, 0.1) / lens.time;
        if (lens.left <= 0) lens = null;
      }
      apply();
    },
  };
}
