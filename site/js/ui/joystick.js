// 手機走路搖桿（左下角）。預設關閉，在跳轉面板打開；只在觸控裝置、3D 空間裡出現（顯示與否由 css/main.css 控制）。
// 一指推搖桿、另一指在畫面上拖曳轉視角，兩個可以同時。
import { on, emit } from '../core/events.js';

const REACH = 42;              // 推多少 px 算推到底
const DEAD = 0.12;             // 手指放著的小晃動不算
const KEY = 'myMetaverse:joystick';

export function initJoystick({ menu }) {
  const toggle = menu.querySelector('#stickToggle'), box = toggle.querySelector('input');
  toggle.classList.toggle('touch', matchMedia('(any-pointer: coarse)').matches);

  const pad = document.createElement('div'), knob = document.createElement('i');
  pad.id = 'joystick';
  pad.setAttribute('aria-hidden', 'true');       // 只有觸控能用；鍵盤與報讀軟體用選單和出口移動
  pad.append(knob);
  document.body.append(pad);

  let finger = null;
  function push(x, y) {
    knob.style.transform = `translate(${x * REACH}px, ${-y * REACH}px)`;
    emit('walk', Math.hypot(x, y) < DEAD ? { x: 0, y: 0 } : { x, y });
  }
  function release() {
    if (finger === null) return;
    finger = null;
    push(0, 0);
  }
  function move(e) {
    if (e.pointerId !== finger) return;
    const r = pad.getBoundingClientRect();
    const x = (e.clientX - r.left - r.width / 2) / REACH, y = -(e.clientY - r.top - r.height / 2) / REACH;
    const len = Math.max(1, Math.hypot(x, y));
    push(x / len, y / len);
  }
  pad.addEventListener('pointerdown', e => {
    if (finger !== null) return;
    finger = e.pointerId;
    pad.setPointerCapture(finger);
    move(e);
  });
  pad.addEventListener('pointermove', move);
  for (const t of ['pointerup', 'pointercancel', 'lostpointercapture']) pad.addEventListener(t, e => { if (e.pointerId === finger) release(); });

  function show(v) {
    release();
    pad.classList.toggle('on', v);
    box.checked = v;
  }
  box.addEventListener('change', () => {
    show(box.checked);
    try { localStorage.setItem(KEY, box.checked ? '1' : '0'); } catch { /* 無痕模式存不了：這次有效就好 */ }
  });
  let saved = null;
  try { saved = localStorage.getItem(KEY); } catch { /* 同上 */ }
  show(saved === '1' && toggle.classList.contains('touch'));

  on('transitionstart', release);
  on('image:open', release);
}
