# myMetaverse 開發規範

給所有 AI agent（Claude Code、Codex…）與人類協作者。改東西前先讀完；規則有衝突時以本檔為準，並回報使用者。

360° 全景虛擬導覽（目前是一棟四層樓透天厝），之後會在全景中放許多 3D 互動物件。純靜態網站，無打包工具，viewer 用 A-Frame（見 `docs/decisions/0001-viewer-stays-aframe.md`）。
專案還在早期、會持續長大：**發現「越晚越難改」的結構問題（資料格式、資料夾、依賴、素材流程），主動提出並給建議，不要等使用者問。**

## ⚠️ 動手前必知

- **Repo 是公開的，`main` 就是正式站**：GitHub Pages 直接發佈 `main` 根目錄（https://jaz211081.github.io/myMetaverse/）。
  一律在分支開發（`feat/…`、`fix/…`、`refactor/…`、`docs/…`），使用者同意後才合併到 `main`。不要 force push `main`，除非使用者明確要求。
- **專案正在遷移中**：下方「資料夾結構」是**目標**，「遷移狀態」表列出現況。新程式照目標規範寫；不要擴充舊版頁面。
- **空間資料（出口 yaw、房間↔全景圖對應）目前很多是錯的佔位值**。在改成以全景圖為準的座標（見 `docs/tour-schema.md`）之前，不要在現行 `js/rooms.js` 格式下大量校準 yaw——座標系一改就全部作廢。

## 本機執行

```bash
python -m http.server 8765          # 在專案根目錄（遷移後改在 site/）
# http://localhost:8765/scene.html?room=hall1
```

不能用 `file://` 開：WebGL 會拒絕跨來源的全景貼圖，ES modules 也不能載入。
目前沒有建置、lint 或自動測試指令（目標見下方 `tests/`）。

## 現行架構（遷移前）

- `scene.html` 依序載入：A-Frame 1.5.0（CDN）→ `js/rooms.js`（全域 `ROOMS` / `HOUSE_INFO` / `AI_CONFIG`）→ `js/scene-app.js`（單一 IIFE）。
- 換房流程：`enterRoom()`（淡出＋FOV 推進過場、寫入網址 `?room=`）→ `goTo()`（清空 `#world`、預載全景圖、建天空球與熱區、預載相鄰房間）。上一頁／下一頁由 `popstate` → `syncFromURL()` 處理。
- 天空球不用 `a-sky src=`（A-Frame 會把 `.webp` URL 當成 video）：先用 `Image` 預載，再手動建 `THREE.Texture` 掛到 mesh 上；換房時要 `dispose()` 舊貼圖。
- 現行座標問題：出口 `yaw` 是**世界座標**，天空球另有 `rotation`。旋轉天空球（`[` `]` 鍵）時圖會轉、門不會轉 → 這正是要遷移成以全景圖為準座標的原因。
- 根目錄的 `index.html`、`1f_1.html`～`4f_wc.html`、`js/aframeMyJS.js`、`css/aframeMyCSS.CSS`、`images/*.webp` 是**舊版**（每頁寫死一張全景圖），正在被 `scene.html` 取代。

### A-Frame 陷阱（都踩過）

- `<a-animation>` 在 A-Frame 0.9 已移除，寫了不會報錯但沒效果 → 用 `animation__xxx` 元件（見 `hoverScale()`）。
- 內建 `text` 元件的字型沒有中文字，中文會整個不顯示 → 用 `cjk-label` 元件（canvas 畫字貼圖）。
- 游標的 raycaster 只偵測 `.hotspot`：可點的東西要加 `class="hotspot"`，不然點不到。
- 放在相機周圍的平面要面向相機：用 `faceCam(yaw, pitch)`，不要用 `180 - yaw`（會左右鏡像）。
- camera 預設 FOV 是 80；專案統一用 75（`scene.html` 與 `FOV` 常數要一致）。

## 資料夾結構（目標）

```
myMetaverse/
├─ AGENTS.md  CLAUDE.md
├─ site/                       ← 唯一發佈到 GitHub Pages 的資料夾（用 Actions 部署）
│  ├─ index.html
│  ├─ css/
│  ├─ js/
│  │  ├─ main.js               進入點：載入資料、組裝各模組
│  │  ├─ core/                 與畫面無關：tour.js（讀取）、validate.js、router.js、events.js
│  │  ├─ viewer/               唯一可以使用 AFRAME / THREE 的地方
│  │  ├─ ui/                   HTML 介面：teleport、info、chat
│  │  └─ editor/               ?edit=1 才載入的編輯模式
│  ├─ vendor/                  固定版本的第三方函式庫（如 aframe-1.5.0.min.js）
│  ├─ assets/ui/               圖示等 UI 素材
│  └─ tours/
│     ├─ index.json            導覽清單與預設導覽
│     └─ <tour-id>/
│        ├─ tour.json          格式見 docs/tour-schema.md
│        ├─ pano/<pano-id>@2k.webp, <pano-id>@4k.webp
│        └─ models/*.glb       此導覽專屬的 3D 模型（共用模型放 site/assets/models/）
├─ tools/                      Python 工具：全景圖產生、雜項腳本
├─ tests/                      Python + Playwright 測試
├─ docs/
│  ├─ tour-schema.md           tour.json 規格（資料格式的唯一依據）
│  └─ decisions/NNNN-標題.md   架構決策紀錄
├─ raw/                        本機原圖（.gitignore，永不提交）
└─ .github/workflows/          部署 site/、跑驗證與測試
```

## 規則

### 程式
- 原生 ES modules（`<script type="module">`），不用全域變數。目前**不引入打包工具或 npm 執行期依賴**；要引入先寫決策紀錄並取得使用者同意。
- **只有 `viewer/` 可以碰 AFRAME / THREE。** `core/`、`ui/` 不碰 3D。萬一以後要從 A-Frame 改成直接用 three.js，應該只動 `viewer/`。
- 模組間用 `core/events.js` 的事件溝通（如 `nodechange`），不要直接呼叫別的模組的 UI 函式。
- **不在程式裡寫死房間、樓層、房屋資訊**，全部來自 `tour.json`（包括樓層順序、AI 的房屋知識）。
- 資料或使用者輸入放進 DOM 一律用 `textContent`；不用 `innerHTML` 塞資料內容。
- 自己建立的 texture / geometry / material 要自己 `dispose()`。換房後 `renderer.info.memory` 不可持續增加。
- 程式識別字用英文；註解、UI 文字用繁體中文（zh-Hant）。
- 第三方函式庫固定版本，放進 `site/vendor/`，不用 CDN 的 latest。

### 資料（tour.json）
- 格式以 `docs/tour-schema.md` 為唯一依據。格式有不相容的變更時：更新規格、遞增 `schemaVersion`、同一個 commit 內遷移所有既有資料。
- 熱區座標以**全景圖為準**（image-space），進房朝向另外用 `initialView` / `arriveView`，兩者互不影響。
- **導覽 id、拍攝點 id、全景圖 id 一旦發佈就不改名**：它們會出現在網址與書籤裡。
- 改完資料要跑驗證（`site/js/core/validate.js`；驗證邏輯只寫這一份，瀏覽器與測試共用）。

### 圖片與隱私
- **原圖永不提交**（放 `raw/` 或 repo 外）。網頁版用 `tools/` 的腳本從原圖產生：`<pano-id>@2k.webp`（2048×1024）、`<pano-id>@4k.webp`（4096×2048），單檔盡量 ≤ 1MB，去除 EXIF/GPS 等中繼資料。
- **3D 模型**只用 `.glb`；單檔盡量 ≤ 2MB（用 Draco 或 meshopt 壓縮），貼圖 ≤ 2048。只載入目前 node 的物件，離開時連同模型的 geometry / material / texture 一起 `dispose()`（A-Frame 的 `gltf-model` 移除時不會幫你釋放）。
- 網站是公開的：新照片上線前確認畫面中沒有不想公開的人臉、證件、文件、門牌、車牌。
- 前端程式不放任何 API key。AI 聊天要接真的模型，必須經過後端 proxy。

### 文件與決策
- 架構性決定（新依賴、資料夾調整、座標或格式變更、換 viewer）寫成 `docs/decisions/NNNN-標題.md`：背景、決定、理由、取捨。
- 交接說明放 `docs/`，不放根目錄；內容過時就更新或刪除。

## 完成前檢查

1. 本機開 `?room=`（遷移後是 `?node=`）至少走過 3 個房間：瀏覽器主控台沒有錯誤，上一頁／下一頁正常。
2. 動到 viewer：來回換房數次，`document.querySelector('a-scene').renderer.info.memory` 的 textures/geometries 不持續增加。
3. 動到資料格式：`docs/tour-schema.md` 已同步更新。
4. 沒有提交 `raw/`、原圖、金鑰或本機路徑。

## 遷移狀態

| 項目 | 現況 | 目標 |
|---|---|---|
| 檔案位置 | 根目錄：`scene.html`、`js/`、`css/`、`images/web/` | `site/` 底下 |
| 房間資料 | `js/rooms.js`（JS 全域、世界座標 yaw、`rotation`） | `site/tours/<id>/tour.json`（image-space） |
| 程式 | `js/scene-app.js` 單一 IIFE | `site/js/` 依 core / viewer / ui / editor 拆分 |
| 舊版 | 25 個 `*f_*.html`、根目錄 `index.html`、`aframeMyJS.js/CSS`、`images/*.webp` | 刪除，`scene.html` 改為 `site/index.html` |
| 原圖 | `images/v2/`（114MB，已在 git 歷史中） | 移出 repo，並用 `git filter-repo` 清除歷史（需使用者同意，會 force push） |
| 部署 | Pages 發佈 `main` 根目錄（含工具與文件） | GitHub Actions 只部署 `site/` |
| 校準工具 | `tools_calibrate_doors.py` + `DOOR_YAW_HANDOFF.md`（世界座標、截圖流程） | 由編輯模式（`?edit=1`）取代後刪除 |
| 測試 | 無 | `tests/`（Python + Playwright）＋ Actions |

## 已決定

- viewer 繼續用 A-Frame（全景導覽＋大量 3D 互動物件）：`docs/decisions/0001-viewer-stays-aframe.md`。
- 現有房子的導覽 id：`tpe-old-home`。
- **第一次 push 前**用 `git filter-repo` 從歷史清除 `images/v2/` 原圖（原圖先移到 `raw/`），連同遷移與空間調整完成後一起 force push。在那之前不要 push `main`。

## 待決定（不要自行決定，先問使用者）

- AI 後端 proxy 的平台。
