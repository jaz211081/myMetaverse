// 手機的視角控制：補 A-Frame look-controls 的兩個洞。要在 A-Frame 之後、場景開始初始化之前載入（viewer.js 直接 import 就會是這個順序）。

// 1. A-Frame 1.8 用 <script type="module"> 載入時，<a-scene> 在元件註冊之前就先加了預設元件，結果只有屬性、沒有真的建立。
//    瀏覽器有「動作感應器權限」功能時（iPhone、較新的 Android Chrome），相機初始化會讀這個元件而出錯：
//    進房視角不套用，手指也拖不動。所以在這裡先把它建立好。
const scene = document.querySelector('a-scene');
scene.setAttribute('device-orientation-permission-ui', '');

// 2. 沒有感應器資料時（沒允許權限、裝置沒有陀螺儀），A-Frame 仍當成「手機平放」來算，手機一轉橫向，鏡頭就朝向地板。
//    index.html 先把 magicWindowTrackingEnabled 關掉，收到第一筆真的資料才打開。
window.addEventListener('deviceorientation', function first(e) {
  if (e.alpha === null && e.beta === null && e.gamma === null) return;      // 沒有感應器的瀏覽器會送一筆空的
  window.removeEventListener('deviceorientation', first);
  document.querySelector('#camera').setAttribute('look-controls', 'magicWindowTrackingEnabled', true);
});
