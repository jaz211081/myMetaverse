// 每一幀畫完後呼叫 fn：讓疊在畫面上的 HTML 用和這一幀相同的相機狀態定位。
// 每一幀畫之前呼叫 before(毫秒)：3D 空間的移動（只有進過 3D 才會設）。
/* global AFRAME */
AFRAME.registerComponent('after-render', {
  schema: {
    fn: { default: null, parse: v => v, stringify: () => '' },
    before: { default: null, parse: v => v, stringify: () => '' },
  },
  tick(t, dt) { if (this.data.before) this.data.before(dt); },
  tock() { if (this.data.fn) this.data.fn(); },
});
