// 手機走路搖桿（左下角）。手機、平板在 3D 空間裡預設出現，不想看到可以在跳轉面板關掉（顯示與否由 css/main.css 控制）。
// 一指推搖桿、另一指在畫面上拖曳轉視角，兩個可以同時。推的方向以目前看的方向為前，推得淺走得慢。
import { on, emit } from '../core/events.js';

const REACH = 42;              // 推多少 px 算推到底
const DEAD = 0.12;             // 手指放著的小晃動不算
const KEY = 'myMetaverse:joystick:v2';
const OLD_KEY = 'myMetaverse:joystick';        // 預設關閉的舊版存的：只認「打開」，「關閉」不算使用者在新版裡的選擇

export function initJoystick({ menu }) {
  const toggle = menu.querySelector('#stickToggle'), box = toggle.querySelector('input');
  const handheld = matchMedia('(pointer: coarse)').matches;      // 主要用手指操作；有觸控螢幕的筆電不算，要自己打開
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
    pad.classList.remove('held');
    push(0, 0);
  }
  function move(e) {
    if (e.pointerId !== finger) return;
    if (e.clientX < 0 || e.clientY < 0 || e.clientX > innerWidth || e.clientY > innerHeight) { release(); return; }      // 滑出整個畫面
    const r = pad.getBoundingClientRect();
    const x = (e.clientX - r.left - r.width / 2) / REACH, y = -(e.clientY - r.top - r.height / 2) / REACH;
    const len = Math.max(1, Math.hypot(x, y));
    push(x / len, y / len);
  }
  pad.addEventListener('pointerdown', e => {
    if (finger !== null) return;
    finger = e.pointerId;
    pad.setPointerCapture(finger);               // 手指滑出圓盤也繼續跟著
    pad.classList.add('held');
    move(e);
  });
  pad.addEventListener('pointermove', move);
  for (const t of ['pointerup', 'pointercancel', 'lostpointercapture']) pad.addEventListener(t, e => { if (e.pointerId === finger) release(); });

  // 長按不要跳出選單、選到文字、放大；手指的預設動作全部擋掉
  pad.addEventListener('contextmenu', e => e.preventDefault());
  pad.addEventListener('touchstart', e => e.preventDefault(), { passive: false });

  // 切到別的 App、鎖屏、跳出視窗、旋轉手機：馬上停，要重新按才會再走（手指可能還放在螢幕上）
  for (const t of ['blur', 'pagehide', 'orientationchange']) window.addEventListener(t, release);
  let wide = innerWidth;          // 只有高度變（手機網址列收起、展開）就繼續走
  window.addEventListener('resize', () => { if (wide !== innerWidth) release(); wide = innerWidth; });
  for (const t of ['visibilitychange', 'fullscreenchange']) document.addEventListener(t, release);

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
  try { saved = localStorage.getItem(KEY) ?? (localStorage.getItem(OLD_KEY) === '1' ? '1' : null); } catch { /* 同上 */ }
  show(saved === null ? handheld : saved === '1' && toggle.classList.contains('touch'));

  on('transitionstart', release);
  on('vrmode', release);
  on('image:open', release);
}
