# 第三方函式庫

升級 A-Frame 或 three 後請重跑 `tests/test_boot_wait.py`，確認[首頁環景的場景就緒與貼圖載入](../../docs/startup-wait.md)。

這裡的檔案都是原封不動從 npm 套件複製，不要直接改內容。升級時換新資料夾（名稱含版本），並更新本表、`site/index.html` 的 importmap 與 `AGENTS.md`。
SHA-256 用來確認檔案沒被改過：`git ls-files site/vendor | grep -E '\.(js|wasm)$' | xargs sha256sum`。

升級 A-Frame 時請重跑 `tests/test_info.py`。viewer 在滑鼠按下和放開時呼叫 cursor.onMouseMove 與 raycaster.checkIntersections，詳見[兩幀之間的點擊測試](../../docs/info-click.md)。

| 函式庫 | 版本 | 授權（檔案） | 來源 |
|---|---|---|---|
| A-Frame | 1.8.0（2026-06-23） | MIT（`aframe-1.8.0/LICENSE`） | https://registry.npmjs.org/aframe/-/aframe-1.8.0.tgz ・ https://github.com/aframevr/aframe |
| three.js（A-Frame 指定的 super-three） | 0.184.0 | MIT（`three-0.184.0/LICENSE`） | https://registry.npmjs.org/super-three/-/super-three-0.184.0.tgz ・ https://github.com/supermedium/three.js |
| three 附加模組：GLTFLoader、KTX2Loader 與它們的相依檔 | 同上 0.184.0（`examples/jsm/`） | MIT（`three-0.184.0/LICENSE`） | 同上 |
| ├ Basis Universal 解碼器 | 隨 super-three 0.184.0 附帶 | Apache-2.0（`addons/libs/basis/LICENSE`） | https://github.com/BinomialLLC/basis_universal |
| ├ KTX-Parse | 1.0.1（檔內標示） | MIT（`addons/libs/LICENSE.ktx-parse`） | https://github.com/donmccurdy/KTX-Parse |
| ├ zstddec（含 Zstandard） | 隨 super-three 0.184.0 附帶 | MIT＋BSD（`addons/libs/LICENSE.zstddec`） | https://github.com/donmccurdy/zstddec |
| └ meshopt 解碼器 | 1.1（檔內標示） | MIT（`addons/libs/LICENSE.meshoptimizer`） | https://github.com/zeux/meshoptimizer |
| three-mesh-bvh | 0.10.1（2026-12-09） | MIT（`three-mesh-bvh-0.10.1/LICENSE`） | https://registry.npmjs.org/three-mesh-bvh/-/three-mesh-bvh-0.10.1.tgz ・ https://github.com/gkjohnson/three-mesh-bvh |

附加模組與 three-mesh-bvh 只有進入 3D 空間時才下載。解碼器的授權檔從各自的 repo 取得（super-three 套件裡沒附）。

A-Frame 與 three 要一起升級：three 只能用該版 A-Frame 的 `package.json` 指定的 super-three 版本。

| 檔案 | 套件內的位置 | SHA-256 |
|---|---|---|
| `aframe-1.8.0/aframe-v1.8.0.module.min.js` | `dist/` | `245908d3506dd0947c3734993d901f16511013d87c4283fb37f2b75a936fecb3` |
| `three-0.184.0/three.module.min.js` | `build/` | `4075155f6a055f7d034f6ae6116ecb4f84c37cfcc6c55538565ddff56eab0be3` |
| `three-0.184.0/three.core.min.js` | `build/` | `0c6bbbb5901b51ef5ede07da0323daa4dd7ae4c8f16f55579a23f2302b83437d` |
| `three-0.184.0/addons/libs/basis/basis_transcoder.js` | `examples/jsm/libs/basis/basis_transcoder.js` | `8478b5b6d6b74e7d3082b89f6417321d8d1dc0307f2b30d4484bb11b441696a1` |
| `three-0.184.0/addons/libs/basis/basis_transcoder.wasm` | `examples/jsm/libs/basis/basis_transcoder.wasm` | `6cf17dc889352c42e9acf8897107978d127005fe3386c36a0e3845e27967630a` |
| `three-0.184.0/addons/libs/ktx-parse.module.js` | `examples/jsm/libs/ktx-parse.module.js` | `f40c491f6c44dde511268121f778a0050e73b1a15fd844c1ae2c78c73213eafc` |
| `three-0.184.0/addons/libs/meshopt_decoder.module.js` | `examples/jsm/libs/meshopt_decoder.module.js` | `d428e73a000057c6c94bfcedc3412d0c2dc14ca8800e88553aab05113ad2bf19` |
| `three-0.184.0/addons/libs/zstddec.module.js` | `examples/jsm/libs/zstddec.module.js` | `5cbf818e842628a4464e748594a6deae18ceddda3c2f541e7b3a0ff5fc7611e2` |
| `three-0.184.0/addons/loaders/GLTFLoader.js` | `examples/jsm/loaders/GLTFLoader.js` | `97642d720f16cc9a0c9844934198e4d0c023bea8e89576d0f7545d03b2d103d2` |
| `three-0.184.0/addons/loaders/KTX2Loader.js` | `examples/jsm/loaders/KTX2Loader.js` | `cc5b9be79563ff07035d6fb7681ee2675811a9556c3fdeaf85f519c81e95009f` |
| `three-0.184.0/addons/math/ColorSpaces.js` | `examples/jsm/math/ColorSpaces.js` | `cc35c01c793cd17ccded7bc8142abffd3ce0d60dd6de8d5d216983bd05aee262` |
| `three-0.184.0/addons/utils/BufferGeometryUtils.js` | `examples/jsm/utils/BufferGeometryUtils.js` | `d700b4c4584b9ff53a04692624d2363019f6d1df2978a207389168c6ae647a65` |
| `three-0.184.0/addons/utils/SkeletonUtils.js` | `examples/jsm/utils/SkeletonUtils.js` | `b1632a703206c3d830de9fcbe515696770d04b71a15ee6b50afa6d2c3298c86f` |
| `three-0.184.0/addons/utils/WorkerPool.js` | `examples/jsm/utils/WorkerPool.js` | `5ac7095fd566bc9ae48376055fd66edf27cb9ebbf9e1269dc206bfd4933ae9eb` |
| `three-mesh-bvh-0.10.1/index.module.js` | `build/` | `d73ee333c35f625a6bc1b13148feadc6c562225fac3e0986d818b5c63d6e01f4` |
