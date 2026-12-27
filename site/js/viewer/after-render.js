// 每一幀畫完後呼叫 fn：讓疊在畫面上的 HTML 用和這一幀相同的相機狀態定位。
/* global AFRAME */
AFRAME.registerComponent('after-render', {
  schema: { fn: { default: null, parse: v => v, stringify: () => '' } },
  tock() { if (this.data.fn) this.data.fn(); },
});
