# myMetaverse 開發規範

給所有 AI agent（Claude Code、Codex…）與人類協作者。改東西前先讀完；規則有衝突時以本檔為準，並回報使用者。

360° 全景虛擬導覽（目前是一棟四層樓透天厝），之後會在全景中放許多 3D 互動物件。純靜態網站，無打包工具，viewer 用 A-Frame（見 `docs/decisions/0001-viewer-stays-aframe.md`）。
專案還在早期、會持續長大：**發現「越晚越難改」的結構問題（資料格式、資料夾、依賴、素材流程），主動提出並給建議，不要等使用者問。**

## ⚠️ 動手前必知

- **Repo 是公開的，推上 `main` 就會上線**（https://jaz211081.github.io/myMetaverse/）。
  一律在分支開發（`feat/…`、`fix/…`、`refactor/…`、`docs/…`），使用者同意後才合併到 `main`。不要 push 或 force push `main`，除非使用者明確要求。
- **空間資料（出口位置、房間↔全景圖對應）目前很多是錯的佔位值**，要用編輯模式（`?edit=1`）重新量。不要憑空猜 yaw。
- **使用者可能正在用編輯模式改 `tour.json`**：commit 前先看 `git diff site/tours/`，不是你改的就不要加進你的 commit（用 `git add <檔案>` 指定，不要 `git add -A`）。也不要關掉不是你開的本機伺服器——使用者的編輯分頁可能正連著它。
- 尚未完成的遷移項目見文末「遷移狀態」。

## 本機執行

```bash
python tools/serve.py                        # 本機伺服器＋自動開瀏覽器（--edit 開編輯模式；--no-browser）
                                             # 給人用的捷徑：雙擊根目錄的「編輯.bat」
pip install -r tests/requirements.txt && python -m playwright install chromium   # 第一次
python -m pytest tests -q                    # 全部測試（會自己開伺服器；各檔互不相依，可以分開同時跑）
python -m pytest tests/test_viewer.py::test_exit_and_history -q   # 單一測試
python tools/build_panos.py raw/v2 tpe-old-home --prefix v2_ --only-missing      # 從原圖產生全景圖（2025 拍的）
python tools/build_panos.py raw/legacy-2024 tpe-old-home --prefix v1_ --id-from name --only-missing   # 2024 舊照片
```

- 不能用 `file://` 開：WebGL 會拒絕跨來源的全景貼圖，ES modules 也不能載入。
- 用 `tools/serve.py`，不要用 `python -m http.server`：前者只開放本機、不快取（編輯器存檔後重新整理才拿得到新檔）、修正 Windows 上 `.js` 的 MIME、連接埠被占用會自動換。
- Windows 主控台是 cp950，測試輸出的中文若變亂碼，先設 `PYTHONIOENCODING=utf-8`。
- 沒有建置與 lint 步驟。`tests/test_tour_data.py` 會跑資料驗證：錯誤讓測試失敗，警告（如單向出口）列在 pytest 摘要。
- 測試**不寫死 node id**（使用者正在改資料，node 會改名、刪除）：用 `tests/conftest.py` 的 `tour()`、`two_way_pair()` 從目前的 `tour.json` 挑。

## 把舊的工作資料夾更新到上線版（停在 feat/editor 的那一份，只做一次）

不要用 `git pull`／`merge`／`switch`：未提交的 `tour.json` 與未追蹤的 `v1_1f_01` 會擋下它；硬排除後，移出 git 的 34 張 `v2_` 會從硬碟上被刪掉。下面的做法只移動分支與索引，再更新你沒改過的檔案，不刪任何檔案。

`tour.json` 只在內容確實等於 `26a82fd` 的版本時才換成新版（不等於就停下，不覆蓋），並在 `.git/info/exclude` 加一行 `site/tours/*/pano/*`。原本的 `tour.json` 與 exclude 會留一份在 `.git/sync-keep/` 供退回用。

做之前：關掉編輯分頁（先存檔），備份 `site/tours/<id>/pano/` 與 `raw/`。用 Git Bash 在 repo 根目錄整段貼上；阿榜同意才做。

<!-- sync:start -->
```bash
(
set -eo pipefail
git fetch origin
T=site/tours/tpe-old-home/tour.json
KEEP="$(git rev-parse --git-dir)/sync-keep"
EX="$(git rev-parse --git-path info/exclude)"
LINE='site/tours/*/pano/*'
# 檢查：任何一項不符就停在這裡，什麼都還沒改
test "$(git branch --show-current)" = feat/editor
git diff --cached --quiet
git merge-base --is-ancestor feat/editor origin/main
git merge-base --is-ancestor main origin/main
if [ "$(git hash-object "$T")" != "$(git rev-parse "26a82fd:$T")" ]; then
  echo "停下：$T 和 26a82fd 的版本不同，不覆蓋"; exit 1
fi
echo "同步前的 main：$(git rev-parse main)"
# 留一份原始內容；沒用到的全景圖改由本機 exclude 排除（已有就不重複加）
mkdir -p "$KEEP" "$(dirname "$EX")"
cp -p "$T" "$KEEP/tour.json"
rm -f "$KEEP/exclude"
touch "$EX"
if ! grep -qxF -e "$LINE" -e "$LINE"$'\r' "$EX"; then
  cp -p "$EX" "$KEEP/exclude"
  [ -z "$(tail -c1 "$EX")" ] || echo >> "$EX"
  echo "$LINE" >> "$EX"
fi
# 只移動分支指標與索引，不碰工作區
git branch -f main origin/main
git symbolic-ref HEAD refs/heads/main
git reset -q
# 只更新你沒改過的檔案（內容仍等於舊版，或檔案還不存在）
git diff -z --name-only --no-renames --diff-filter=AM feat/editor main |
while IFS= read -r -d '' f; do
  if [ ! -e "$f" ] || [ "$(git hash-object "$f")" = "$(git rev-parse -q --verify "feat/editor:$f")" ]; then
    git restore -- "$f"
  fi
done
# tour.json 上面檢查過是 26a82fd 的版本：換成新版（直接寫 LF，和編輯器存檔一樣）
git cat-file blob "main:$T" > "$KEEP/tour.new"
mv "$KEEP/tour.new" "$T"
git status --short
)
```
<!-- sync:end -->

完成後 `git status` 應該是乾淨的（沒用到的全景圖被本機 exclude 排除，檔案原地不動，編輯模式照樣選得到）。列為已修改的檔案是你自己改過的，保持原樣。`feat/editor` 仍指向舊版。

中途失敗或想退回：整段貼上下面這段（停在哪一步都可以跑）。最後一行的 `86cba8f` 換成上面印出的「同步前的 main」。

<!-- undo:start -->
```bash
(
set -eo pipefail
T=site/tours/tpe-old-home/tour.json
KEEP="$(git rev-parse --git-dir)/sync-keep"
EX="$(git rev-parse --git-path info/exclude)"
git symbolic-ref HEAD refs/heads/feat/editor
git reset -q
# tour.json 仍是同步換上的新版才還原成原本的內容（之後自己改過就不動）
if [ -f "$KEEP/tour.json" ] && [ "$(git hash-object "$T")" = "$(git rev-parse "main:$T")" ]; then
  cp -p "$KEEP/tour.json" "$T"
fi
if [ -f "$KEEP/exclude" ]; then cp -p "$KEEP/exclude" "$EX"; fi
# 全景圖維持在硬碟上，不還原
git diff -z --name-only --no-renames --diff-filter=M feat/editor main -- . ':(exclude)site/tours' |
while IFS= read -r -d '' f; do
  if [ "$(git hash-object "$f")" = "$(git rev-parse "main:$f")" ]; then git restore -- "$f"; fi
done
git branch -f main 86cba8f
git status --short
)
```
<!-- undo:end -->

退回後新版才有的檔案（例如 `tests/test_teleport.py`）會留著、列為未追蹤，不影響舊版。

## 架構

- `site/index.html` 載入 `vendor/aframe-1.5.0.min.js`（全域 `AFRAME`/`THREE`）後，以 module 載入 `js/main.js`。
- `main.js` 讀 `tours/index.json` → 依網址 `?tour=&node=` 載入 `tour.json` → 跑 `validateTour()`（結果印在主控台）→ 等 a-scene 載入 → 組裝 viewer 與 ui。
- **換房只有一條路**：任何模組 `emit('navigate', { to, via })` → `main.js` 的 `navigate()` 寫網址、呼叫 `viewer.show()`、完成後 `emit('nodechange')`。過場中的新要求只保留最後一個，結束後再處理（所以過場中按上一頁也正確）。事件清單在 `core/events.js` 開頭。
- 下載一律走 `core/download.js`（`download()`、`downloadJSON()`、動態載入程式檔用 `loadModule()`），不要直接 `fetch()` 或 `import()`。所有下載都安靜 8、8、9 秒才中止重抓，最多 3 次；慢但有在前進的不會被中止。3 次都失敗：換房和切換留在原本的畫面，3D 裡缺東西照樣能走，短訊息附「重試」。頁面裡的 `<script>` 和它們引用的檔案不在此列，照舊顯示「重新載入」（`tests/test_download.py`）。
- 進入 node 後 `main.js` 會設 `<html data-node="…">`，測試用它判斷換房完成。
- 舊網址 `?room=` 仍可用（`router.js` 轉成 `node`）。

### viewer（`site/js/viewer/viewer.js`）

- **座標換算**：資料是以全景圖為準的 image-space；A-Frame 的 a-sky 把圖片 yaw 90° 放在世界正前方（實測），所以 `世界 yaw = 圖片 yaw - 90`（`SKY_YAW_OFFSET`）。不要再加天空球旋轉。
- 天空球不用 `a-sky src=`（A-Frame 會把 `.webp` URL 當成 video）：先用 `Image` 載入，再手動建 `THREE.Texture` 掛到 mesh；換房或換解析度時 `dispose()` 舊貼圖。
- 解析度：顯示卡支援 4096 且記憶體不小就用 4k，否則 2k。4k 還沒預載好時先顯示 2k，背景載完再換。相鄰 node 的全景圖會預載（只保留相鄰的）。
- 進房視角：走出口進來用 `exit.arriveView`，其他（網址、跳轉、上一頁）用目標的 `initialView`。直接寫 look-controls 的 `yawObject`／`pitchObject`。
- 熱區標記：`hotspot-marker` 元件（`viewer/hotspot-marker.js`，canvas 畫的半透明小圓＋門／樓梯／i 圖示，`remove()` 自己釋放）。門的名稱平常隱藏、滑鼠移上去才顯示；觸控裝置（`hover: none`）與編輯模式一直顯示（`main.js` 傳 `labels`）。畫面裡不放房間名稱（換房時 toast 會顯示）。
- 說明框（`ui/info.js`）：點資訊點後圖示隱藏，HTML 說明框在同一位置打開，可同時開多個、各自按 X 關。viewer 的 `after-render` 元件每畫完一幀就回呼，用 `viewer.project()` 重算位置，所以轉視角、縮放、改視窗大小都跟著走。剛點開的框放不下時用 `planTurn()` 算最小轉動讓它完整入鏡；碰到俯仰限制才把框往內推。最後點開或點到的在最上層；X 是疊在所有框上面的獨立元素（`.info-tab`），被別的框蓋住時帶著名稱移到旁邊，所以一定按得到。A-Frame 的觸控拖曳只能左右轉，所以觸控時自動加的俯仰會在最後一個框關閉時還回去。
- 資訊點圖片：`infos[].image` → 說明框裡的縮圖；圖片晚載入時只有剛點開、使用者還沒自己轉視角的框會重新入鏡。點圖片 `emit('image:open')` → `ui/lightbox.js` 用 `<dialog>` 全螢幕顯示，開著時在 window 先攔下所有鍵盤事件，後面的場景不會動。
- 隱藏標示：左上「隱藏標示」按鈕或 H 鍵（`ui/hotspot-toggle.js`）→ `hotspots:visible` 事件 → `viewer.setHotspotsVisible()`；隱藏時根本不建熱區（換房後也維持）。編輯模式不提供。

### 編輯模式（`site/js/editor/`，`?edit=1` 才動態載入）

- 用途：在全景圖上點選放置／移動出口與資訊點、設定 `initialView`／`arriveView`、換 node 的全景圖、新增／刪除 node，存回 `tour.json`。面板裡的「操作說明」有快捷鍵。
- 存檔：Chromium 的 File System Access API 直接寫檔（第一次選 `site/tours/<id>/tour.json`），否則下載。輸出一律經過 `serializeTour()`（固定欄位順序），`tests/test_tour_data.py` 會檢查 `tour.json` 是這個格式。未儲存的修改自動存成 localStorage 草稿，重新整理時詢問是否恢復。
- 全景圖清單靠 `http.server` 的目錄清單取得（GitHub Pages 沒有，只會列出已使用的）。
- 資訊點圖片上傳：只有 `tools/serve.py --edit`（編輯.bat）有接口 `POST /__edit/images?tour=<id>`，編輯器靠回應標頭 `X-Edit-Upload` 判斷，沒有就不顯示上傳按鈕。伺服器檢查 Host／Origin／大小／導覽 id，用 Pillow 解碼、轉正、縮到長邊 2048、重新編碼（`tools/image_upload.py`）；沒有 Pillow 時其他功能照常，上傳處會說明怎麼安裝。改這裡要跑 `tests/test_upload_api.py`。
- 編輯器**不碰 AFRAME / THREE**：螢幕 ↔ 座標只透過 viewer 的 `pick()`、`getView()`、`setView()`、`refresh()`、`reload()`。所有資料修改都走 `commit()`（才有復原、草稿、重畫）。
- 編輯模式下 `main.js` 不會因為點熱區而換房；改用面板的「走進去」或雙擊門。
- 新增 node 只問名稱（可用中文）；id 自動取「樓層-編號」（如 `2f-3`），因為 id 會出現在網址、發佈後不能改名。

### A-Frame 陷阱（都踩過）

- `<a-animation>` 在 A-Frame 0.9 已移除，寫了不會報錯但沒效果 → 用 `animation__xxx` 元件（見 `hoverScale()`）。
- 內建 `text` 元件的字型沒有中文字，中文會整個不顯示 → 用 `cjk-label` 元件（`viewer/cjk-label.js`）。
- 游標的 raycaster 只偵測 `.hotspot`：可點的東西要加 `class="hotspot"`，不然點不到。
- 放在相機周圍的平面要面向相機：用 `faceCam(世界yaw, pitch)`，不要用 `180 - yaw`（會左右鏡像）。
- camera 預設 FOV 是 80；專案統一用 75（`index.html` 與 viewer 的 `FOV` 常數要一致）。
- 讀 `scene.renderer` 或 look-controls 之前要等 a-scene 的 `loaded`。

## 資料夾結構

```
myMetaverse/
├─ AGENTS.md  CLAUDE.md
├─ 編輯.bat                    給人雙擊用：開伺服器＋編輯模式（呼叫 tools/serve.py）
├─ site/                       ← 唯一發佈到 GitHub Pages 的資料夾（用 Actions 部署）
│  ├─ index.html
│  ├─ css/
│  ├─ js/
│  │  ├─ main.js               進入點：載入資料、組裝各模組、換房流程
│  │  ├─ config.js             網站設定（AI proxy 網址；公開檔案，不放金鑰）
│  │  ├─ core/                 與畫面無關：tour.js（讀取）、download.js（下載、停住重抓）、validate.js、router.js、events.js
│  │  ├─ viewer/               唯一可以使用 AFRAME / THREE 的地方
│  │  ├─ ui/                   HTML 介面：teleport、info、lightbox、chat、hotspot-toggle、status
│  │  └─ editor/               ?edit=1 才載入的編輯模式
│  ├─ vendor/                  固定版本的第三方函式庫（如 aframe-1.5.0.min.js）
│  ├─ assets/ui/               圖示等 UI 素材
│  └─ tours/
│     ├─ index.json            導覽清單與預設導覽
│     └─ <tour-id>/
│        ├─ tour.json          格式見 docs/tour-schema.md
│        ├─ pano/<pano-id>@2k.webp, <pano-id>@4k.webp
│        ├─ images/<image-id>.webp   資訊點圖片（編輯模式上傳產生）
│        └─ models/*.glb       此導覽專屬的 3D 模型（共用模型放 site/assets/models/）
├─ tools/                      Python 工具：serve.py（本機伺服器）、image_upload.py（圖片上傳處理）、build_panos.py（全景圖產生）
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
- 全景圖 id 依拍攝批次加前綴，發佈後不改名：`v1_` = 2024 年（`raw/legacy-2024`，id 取整個檔名，如 `v1_1f_01-1`）；`v2_` = 2025 年（`raw/v2`，id 取相機檔名最後的編號，如 `v2_071`）。新的一批用 `v3_`。
- **全景圖只提交 `tour.json` 有用到的**：產生出來還沒選用的留在本機，靠本機 `.git/info/exclude` 的 `site/tours/*/pano/*` 排除（不在 repo 裡，新 clone 要自己加），編輯模式照樣選得到。選用後 commit 時那張的 `@2k` 和 `@4k` 兩個檔都要 `git add -f`。**不要跑 `git clean -X`（或 `-x`）**：沒用到的圖是靠 exclude 排除的，clean 會把它們從硬碟刪掉。`tests/test_tour_data.py` 會用警告列出「用到但沒加入 git」與「加入 git 但沒用到」的圖。
- **資訊點圖片**（`site/tours/<id>/images/`）由編輯模式上傳產生，檔名自動、不覆蓋。更換或移除時不刪硬碟上的檔案；沒用到的由 `tests/test_tour_data.py` 警告列出。這個資料夾**沒有**被 git 排除，commit 時只加 `tour.json` 有用到的（公開網站，不留多餘照片）。
- **3D 模型**只用 `.glb`；單檔盡量 ≤ 2MB（用 Draco 或 meshopt 壓縮），貼圖 ≤ 2048。只載入目前 node 的物件，離開時連同模型的 geometry / material / texture 一起 `dispose()`（A-Frame 的 `gltf-model` 移除時不會幫你釋放）。
- 網站是公開的：新照片上線前確認畫面中沒有不想公開的人臉、證件、文件、門牌、車牌。
- 前端程式不放任何 API key。AI 聊天要接真的模型，必須經過後端 proxy。

### 文件與決策
- 架構性決定（新依賴、資料夾調整、座標或格式變更、換 viewer）寫成 `docs/decisions/NNNN-標題.md`：背景、決定、理由、取捨。
- 交接說明放 `docs/`，不放根目錄；內容過時就更新或刪除。

## 完成前檢查

1. `python -m pytest tests -q` 全部通過（含資料驗證、換房、上一頁、GPU 資源不累積）。新功能要補測試。
2. 本機開網站實際點過改到的地方，瀏覽器主控台沒有錯誤。
3. 動到資料格式：`docs/tour-schema.md` 與 `core/validate.js` 已同步更新。
4. 沒有提交 `raw/`、原圖、金鑰或本機路徑。

## 遷移狀態

已完成：`site/` 結構、`tour.json`（image-space）、模組拆分、刪除舊版、2k/4k 全景圖、資料驗證、`tests/`、`.github/workflows/pages.yml`。原圖已移到 `raw/` 並停止追蹤。

| 項目 | 現況 | 待做 |
|---|---|---|
| 空間資料 | 出口與資訊點位置是從舊資料換算的佔位值；有單向出口（見測試警告） | 用編輯模式（已完成）重新量 |
| git 歷史 | 阿榜決定先不清：`images/v2/` 原圖（114MB）與舊版圖片仍在公開的歷史中 | 無（要清需 force push，先問阿榜） |
| 部署 | Pages 用 GitHub Actions 部署 `site/`（2026-12-26 起） | 無 |
| 未使用的全景圖 | git 裡只有 `tour.json` 用到的 24 張（48 個檔）；其他 `v1_`／`v2_` 只在本機，由 `.git/info/exclude` 排除 | 換圖後不再用到的，用 `git rm --cached` 移出（檔案留在本機） |
| 3D 物件 | `objects` 只有規格草案 | 依 `docs/tour-schema.md` 實作 |

## 已決定

- viewer 繼續用 A-Frame（全景導覽＋大量 3D 互動物件）：`docs/decisions/0001-viewer-stays-aframe.md`。
- 現有房子的導覽 id：`tpe-old-home`。
- 2026-12-26 阿榜決定：照片維持原樣上線（不打碼），git 歷史先不清。

## 待決定（不要自行決定，先問使用者）

- AI 後端 proxy 的平台。
