// 中文標籤元件：A-Frame 內建 text 元件的字型沒有中文字（會整個不顯示），
// 改用 canvas 以系統字型畫字再當貼圖，也省掉從 CDN 載 msdf 字型。
/* global AFRAME, THREE */

AFRAME.registerComponent('cjk-label', {
  schema: {
    value: { type: 'string' },
    height: { default: 0.14 },   // 世界座標中的字高
    color: { default: '#fff' },
    outline: { default: '#000' },
  },

  update() {
    this.remove();
    const d = this.data, px = 64, pad = 14;
    const font = 'bold ' + px + 'px "Microsoft JhengHei","PingFang TC","Noto Sans TC",sans-serif';
    const c = document.createElement('canvas');
    const ctx = c.getContext('2d');
    ctx.font = font;
    c.width = Math.ceil(ctx.measureText(d.value).width) + pad * 2;
    c.height = px + pad * 2;
    ctx.font = font; // 改 canvas 尺寸會重設 context
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.lineJoin = 'round';
    if (d.outline) {
      ctx.lineWidth = 10;
      ctx.strokeStyle = d.outline;
      ctx.strokeText(d.value, c.width / 2, c.height / 2);
    }
    ctx.fillStyle = d.color;
    ctx.fillText(d.value, c.width / 2, c.height / 2);

    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    const mesh = new THREE.Mesh(
      new THREE.PlaneGeometry(d.height * c.width / c.height, d.height),
      new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, toneMapped: false }));
    this.el.setObject3D('cjk', mesh);
  },

  remove() {
    const m = this.el.getObject3D('cjk');
    if (!m) return;
    m.geometry.dispose();
    m.material.map.dispose();
    m.material.dispose();
    this.el.removeObject3D('cjk');
  },
});
