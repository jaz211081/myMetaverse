// 熱區標記：深色半透明圓底＋白框＋圖示（門／樓梯／資訊），用 canvas 畫，縮小也清楚。
// 圓形幾何，點擊判定就是看得到的圓。
/* global AFRAME, THREE */

const PX = 256;                       // canvas 邊長
const STYLE = {
  door: { fill: 'rgba(0,0,0,0.45)' },
  stairs: { fill: 'rgba(0,0,0,0.45)' },
  info: { fill: 'rgba(20,151,184,0.92)' },
};

function drawGlyph(ctx, icon) {
  const c = PX / 2;
  ctx.strokeStyle = ctx.fillStyle = '#fff';
  ctx.lineWidth = 13;
  ctx.lineJoin = ctx.lineCap = 'round';
  if (icon === 'door') {
    ctx.strokeRect(c - 34, c - 54, 68, 108);                  // 門框
    ctx.beginPath(); ctx.arc(c + 16, c + 4, 9, 0, Math.PI * 2); ctx.fill(); // 門把
  } else if (icon === 'stairs') {
    ctx.beginPath();                                          // 三階樓梯
    ctx.moveTo(c - 56, c + 46);
    ctx.lineTo(c - 22, c + 46); ctx.lineTo(c - 22, c + 12);
    ctx.lineTo(c + 12, c + 12); ctx.lineTo(c + 12, c - 22);
    ctx.lineTo(c + 46, c - 22); ctx.lineTo(c + 46, c - 52);
    ctx.stroke();
  } else {
    ctx.font = 'bold 150px Georgia, "Times New Roman", serif';  // 資訊「i」
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('i', c, c + 6);
  }
}

AFRAME.registerComponent('hotspot-marker', {
  schema: {
    icon: { default: 'door', oneOf: ['door', 'stairs', 'info'] },
    radius: { default: 0.1 },
    selected: { default: false },
  },

  update() {
    this.remove();
    const d = this.data, c = PX / 2;
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = PX;
    const ctx = canvas.getContext('2d');
    const ring = d.selected ? 22 : 15;
    ctx.beginPath();
    ctx.arc(c, c, c - ring / 2 - 2, 0, Math.PI * 2);
    ctx.fillStyle = (STYLE[d.icon] || STYLE.door).fill;
    ctx.fill();
    ctx.lineWidth = ring;
    ctx.strokeStyle = d.selected ? '#ffd54f' : '#fff';
    ctx.stroke();
    drawGlyph(ctx, d.icon);

    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    const mesh = new THREE.Mesh(
      new THREE.CircleGeometry(d.radius * (d.selected ? 1.2 : 1), 48),
      new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, toneMapped: false }));
    this.el.setObject3D('marker', mesh);
  },

  remove() {
    const m = this.el.getObject3D('marker');
    if (!m) return;
    m.geometry.dispose();
    m.material.map.dispose();
    m.material.dispose();
    this.el.removeObject3D('marker');
  },
});
