// 左上角：跳轉面板（依樓層列出所有 node）
import { on, emit } from '../core/events.js';
import { nodesByFloor } from '../core/tour.js';

export function initTeleport({ button, panel, body, tour }) {
  let current = null;

  function render() {
    body.replaceChildren();
    for (const { floor, nodes } of nodesByFloor(tour)) {
      const h = document.createElement('div');
      h.className = 'tp-floor';
      h.textContent = floor.label;
      const grid = document.createElement('div');
      grid.className = 'tp-grid';
      for (const [id, node] of nodes) {
        const b = document.createElement('button');
        b.className = 'tp-room' + (id === current ? ' here' : '');
        b.textContent = node.label;
        b.dataset.node = id;
        b.addEventListener('click', () => {
          panel.classList.remove('open');
          emit('navigate', { to: id, via: 'teleport' });
        });
        grid.appendChild(b);
      }
      body.append(h, grid);
    }
  }

  button.addEventListener('click', () => {
    panel.classList.toggle('open');
    if (panel.classList.contains('open')) render();
  });
  on('nodechange', ({ id }) => {
    current = id;
    if (panel.classList.contains('open')) render();
  });
}
